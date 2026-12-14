#include <usl/usl.h>
#include "PythonSyntax.h"
#include <filesystem>
#include <fstream>
#include <algorithm>
#include <array>
#include <cctype>
#include <charconv>
#include <cmath>
#include <functional>
#include <map>
#include <locale>
#include <set>
#include <sstream>
#include <unordered_map>

namespace usl {
CompileError::CompileError(Diagnostic d)
    : std::runtime_error(d.file + ":" + std::to_string(d.location.line) + ":" +
                         std::to_string(d.location.column) + ": " + d.message),
      diagnostic(std::move(d)) {
}
const char* stageName(Stage s) {
    return s == Stage::Vertex ? "vert" : s == Stage::Fragment ? "frag" : "compute";
}
namespace detail {
struct Token {
    std::string text;
    Location at;
    std::string file;
};
struct Expr {
    enum Kind { Literal, Name, Call, MethodCall, Member, Index, Unary, Binary, Conditional } kind;
    Token token;
    std::vector<std::unique_ptr<Expr>> args;
    std::string type;
    bool writable = false;
};
using EP = std::unique_ptr<Expr>;
struct Statement {
    enum Kind { Block, Declare, Assign, Expression, Return, If, For, While, Break, Continue, Discard } kind;
    Token token;
    std::string type, name, op;
    EP expr, right;
    std::vector<std::unique_ptr<Statement>> children;
};
using SP = std::unique_ptr<Statement>;
struct Struct {
    std::string name;
    std::vector<Field> fields;
    Token token;
    std::map<std::string, std::string> methods;
};
struct Function {
    std::string name, result;
    std::vector<Field> params;
    SP body;
    Token token;
    std::array<unsigned, 3> group{1, 1, 1};
    bool method = false;
};
struct Module {
    std::string source, file, name;
    ModuleKind kind = ModuleKind::Shader;
    struct Import {
        std::string path;
        Token token;
        std::string alias;
    };
    std::vector<Import> imports;
    std::vector<SourceFile> sources;
    std::vector<Resource> resources;
    std::vector<Entry> entries;
    std::map<std::string, Struct> structs;
    std::vector<Function> functions;
    std::map<std::string, std::map<std::string, std::string>> symbolsByFile;
};
class Parser {
    Module module_;
    TargetLimits limits_;
    bool allowDeprecatedSyntax_;
    std::string lexed_;
    std::vector<Token> tokens_;
    std::size_t pos_ = 0;
    [[noreturn]] void fail(const Token& t, const std::string& error) const {
        throw CompileError({t.file.empty() ? module_.file : t.file, error, t.at});
    }
    void deprecated(const Token& token, const std::string& replacement) const {
        if (!allowDeprecatedSyntax_)
            fail(token, "USL-E-DEPRECATED: Deprecated syntax '" + token.text + "'; use " +
                        replacement + " (or explicitly enable legacy compatibility)");
    }
    const Token& peek(std::size_t offset = 0) const {
        return tokens_[std::min(pos_ + offset, tokens_.size() - 1)];
    }
    Token take() {
        auto t = peek();
        if (pos_ + 1 < tokens_.size())
            ++pos_;
        return t;
    }
    bool consume(const std::string& text) {
        if (peek().text != text)
            return false;
        take();
        return true;
    }
    Token expect(const std::string& text) {
        auto t = take();
        if (t.text != text)
            fail(t, "Expected '" + text + "', found '" + t.text + "'");
        return t;
    }
    Token identifier() {
        auto t = take();
        if (t.text.empty() || !(std::isalpha(static_cast<unsigned char>(t.text[0])) || t.text[0] == '_'))
            fail(t, "Expected an identifier");
        if (t.text.starts_with("usl_"))
            fail(t, "Names beginning with usl_ are reserved");
        return t;
    }
    Token qualifiedIdentifier() {
        auto result = identifier();
        while (consume("::"))
            result.text += "::" + identifier().text;
        return result;
    }
    unsigned number(const std::string& prefix = {}) {
        auto t = take();
        if (!prefix.empty() && t.text.starts_with(prefix))
            t.text.erase(0, prefix.size());
        unsigned n = 0;
        auto [end, error] = std::from_chars(t.text.data(), t.text.data() + t.text.size(), n);
        if (error != std::errc{} || end != t.text.data() + t.text.size())
            fail(t, "Expected a non-negative integer");
        return n;
    }
    void lex() {
        auto& s = lexed_;
        std::size_t i = 0, line = 1, column = 1;
        auto advance = [&] {
            if (s[i] == '\n') {
                ++line;
                column = 1;
            } else
                ++column;
            ++i;
        };
        while (i < s.size()) {
            if (std::isspace(static_cast<unsigned char>(s[i]))) {
                advance();
                continue;
            }
            if (s[i] == '/' && i + 1 < s.size() && s[i + 1] == '/') {
                while (i < s.size() && s[i] != '\n')
                    advance();
                continue;
            }
            if (s[i] == '/' && i + 1 < s.size() && s[i + 1] == '*') {
                Token start{"/*", {line, column}};
                advance();
                advance();
                bool closed = false;
                while (i < s.size()) {
                    if (s[i] == '*' && i + 1 < s.size() && s[i + 1] == '/') {
                        advance();
                        advance();
                        closed = true;
                        break;
                    }
                    advance();
                }
                if (!closed)
                    fail(start, "Unterminated block comment");
                continue;
            }
            auto begin = i;
            Location at{line, column};
            if (s[i] == '"') {
                advance();
                while (i < s.size() && s[i] != '"') {
                    if (s[i] == '\n' || s[i] == '\r')
                        fail({"", at}, "Import path cannot span lines");
                    if (s[i] == '\\')
                        fail({"", at}, "Use forward slashes in import paths");
                    advance();
                }
                if (i == s.size())
                    fail({"", at}, "Unterminated import path");
                advance();
            } else if (std::isalpha(static_cast<unsigned char>(s[i])) || s[i] == '_') {
                while (i < s.size() && (std::isalnum(static_cast<unsigned char>(s[i])) || s[i] == '_'))
                    advance();
            } else if (std::isdigit(static_cast<unsigned char>(s[i])) ||
                       (s[i] == '.' && i + 1 < s.size() &&
                        std::isdigit(static_cast<unsigned char>(s[i + 1])))) {
                bool exponent = false;
                while (i < s.size()) {
                    char c = s[i];
                    if (std::isdigit(static_cast<unsigned char>(c)) || c == '.')
                        advance();
                    else if ((c == 'e' || c == 'E') && !exponent) {
                        exponent = true;
                        advance();
                        if (i < s.size() && (s[i] == '+' || s[i] == '-'))
                            advance();
                    } else
                        break;
                }
                if (i < s.size() && (s[i] == 'u' || s[i] == 'f'))
                    advance();
            } else {
                static const std::set<std::string> two{
                    "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "++", "--", "<<", ">>", "::"};
                if (i + 1 < s.size() && two.contains(s.substr(i, 2))) {
                    advance();
                    advance();
                } else {
                    if (std::string("{}()[];,.@:+-*/%=<>!?&|^~").find(s[i]) == std::string::npos)
                        fail({s.substr(i, 1), at}, "Unexpected character");
                    advance();
                }
            }
            tokens_.push_back({s.substr(begin, i - begin), at, module_.file});
        }
        tokens_.push_back({"<end>", {line, column}, module_.file});
    }
    static int precedence(const std::string& op) {
        if (op == "||")
            return 1;
        if (op == "&&")
            return 2;
        if (op == "|")
            return 3;
        if (op == "^")
            return 4;
        if (op == "&")
            return 5;
        if (op == "==" || op == "!=")
            return 6;
        if (op == "<" || op == ">" || op == "<=" || op == ">=")
            return 7;
        if (op == "<<" || op == ">>")
            return 8;
        if (op == "+" || op == "-")
            return 9;
        if (op == "*" || op == "/" || op == "%")
            return 10;
        return 0;
    }
    EP expression(int minimum = 1) {
        EP left;
        if (peek().text == "-" || peek().text == "+" || peek().text == "!" || peek().text == "~" ||
            peek().text == "not") {
            auto t = take();
            bool pythonNot = t.text == "not";
            if (pythonNot)
                t.text = "!";
            left = std::make_unique<Expr>();
            left->kind = Expr::Unary;
            left->token = t;
            left->args.push_back(expression(pythonNot ? 3 : 11));
        } else if (consume("(")) {
            left = expression();
            expect(")");
        } else {
            auto t = take();
            left = std::make_unique<Expr>();
            left->token = t;
            left->kind = (!t.text.empty() && (std::isdigit(static_cast<unsigned char>(t.text[0])) ||
                                              t.text[0] == '.' || t.text == "true" || t.text == "false"))
                             ? Expr::Literal
                             : Expr::Name;
            if (t.text == "<end>")
                fail(t, "Expected an expression");
        }
        for (;;) {
            if (consume("::")) {
                if (left->kind != Expr::Name)
                    fail(left->token, "Scope resolution requires a namespace name");
                left->token.text += "::" + identifier().text;
            } else if (consume("(")) {
                auto call = std::make_unique<Expr>();
                call->kind = left->kind == Expr::Member ? Expr::MethodCall : Expr::Call;
                call->token = left->token;
                if (left->kind == Expr::Member)
                    call->args.push_back(std::move(left->args[0]));
                else if (left->kind != Expr::Name)
                    fail(left->token, "Only named functions or methods may be called");
                if (!consume(")")) {
                    do {
                        call->args.push_back(expression());
                    } while (consume(","));
                    expect(")");
                }
                left = std::move(call);
            } else if (consume(".")) {
                auto member = std::make_unique<Expr>();
                member->kind = Expr::Member;
                member->token = identifier();
                member->args.push_back(std::move(left));
                left = std::move(member);
            } else if (consume("[")) {
                auto index = std::make_unique<Expr>();
                index->kind = Expr::Index;
                index->token = left->token;
                index->args.push_back(std::move(left));
                index->args.push_back(expression());
                expect("]");
                left = std::move(index);
            } else
                break;
        }
        while (precedence(peek().text) >= minimum && precedence(peek().text) > 0) {
            auto op = take();
            auto binary = std::make_unique<Expr>();
            binary->kind = Expr::Binary;
            binary->token = op;
            binary->args.push_back(std::move(left));
            binary->args.push_back(expression(precedence(op.text) + 1));
            left = std::move(binary);
        }
        if (minimum == 1 && consume("?")) {
            auto conditional = std::make_unique<Expr>();
            conditional->kind = Expr::Conditional;
            conditional->token = left->token;
            conditional->args.push_back(std::move(left));
            conditional->args.push_back(expression());
            expect(":");
            conditional->args.push_back(expression());
            left = std::move(conditional);
        }
        return left;
    }
    bool builtinType(const std::string& t) const {
        static const std::set<std::string> types{"void",  "bool",  "int",   "uint",  "float", "vec2",
                                                 "vec3",  "vec4",  "ivec2", "ivec3", "ivec4", "uvec2",
                                                 "uvec3", "uvec4", "mat2",  "mat3",  "mat4"};
        return types.contains(t);
    }
    bool isType(const std::string& t) const { return builtinType(t) || module_.structs.contains(t); }
    void setInterfaceLocation(Field& f, const Token& token, unsigned location) {
        if (location >= limits_.interfaceLocations || location > 2147483647u)
            fail(token, "Interface location exceeds target limit");
        f.location = int(location);
    }
    void annotation(Field& f) {
        static const std::map<std::string, std::string> semantics{
            {"POSITION", "position"}, {"VERTEX_ID", "vertex_id"},
            {"INSTANCE_ID", "instance_id"}, {"GLOBAL_ID", "global_id"},
            {"LOCAL_ID", "local_id"}, {"GROUP_ID", "group_id"}};
        if (consume("(")) {
            auto name = identifier();
            if (name.text.starts_with("LOCATION_") || name.text.starts_with("TARGET_")) {
                const bool target = name.text.starts_with("TARGET_");
                const auto suffix = name.text.substr(target ? 7 : 9);
                unsigned location = 0;
                auto [end, ec] = std::from_chars(suffix.data(), suffix.data() + suffix.size(), location);
                if (ec != std::errc{} || end != suffix.data() + suffix.size())
                    fail(name, "Expected a non-negative interface index");
                f.semantic = target ? "target" : "location";
                setInterfaceLocation(f, name, location);
            } else if (auto found = semantics.find(name.text); found != semantics.end())
                f.semantic = found->second;
            else
                fail(name, "Unknown interface semantic '" + name.text + "'");
            expect(")");
            return;
        }
        if (!consume("@"))
            return;
        auto name = identifier();
        f.semantic = name.text;
        if (name.text == "location" || name.text == "target") {
            expect("(");
            auto location = number(name.text == "target" ? "TARGET_" : "LOCATION_");
            expect(")");
            deprecated(name, "(" + std::string(name.text == "target" ? "TARGET_" : "LOCATION_") +
                             std::to_string(location) + ")");
            setInterfaceLocation(f, name, location);
        } else {
            for (const auto& [modern, old] : semantics)
                if (old == name.text) {
                    deprecated(name, "(" + modern + ")");
                    return;
                }
            fail(name, "Unknown interface annotation");
        }
    }
    std::vector<Field> fields() {
        expect("{");
        std::vector<Field> result;
        std::set<std::string> names;
        while (!consume("}")) {
            auto type = qualifiedIdentifier();
            auto name = identifier();
            if (!names.insert(name.text).second)
                fail(name, "Duplicate field");
            Field f{type.text, name.text};
            if (consume("[")) {
                f.arraySize = number();
                expect("]");
                if (!f.arraySize || f.arraySize > 4096)
                    fail(name, "Invalid array length");
            }
            annotation(f);
            expect(";");
            result.push_back(f);
        }
        return result;
    }
    unsigned binding(ResourceKind kind) {
        auto token = peek();
        if (consume("@")) {
            deprecated(token, "(BINDING_n)");
            expect("binding");
        }
        expect("(");
        if (consume("binding")) {
            deprecated(token, "(BINDING_n)");
            expect("=");
        }
        auto value = number("BINDING_");
        expect(")");
        unsigned category = limits_.resourceBindings;
        switch (kind) {
        case ResourceKind::Uniform: category = limits_.uniformBindings; break;
        case ResourceKind::Texture2D: category = limits_.textureBindings; break;
        case ResourceKind::Sampler: category = limits_.samplerBindings; break;
        case ResourceKind::Storage: category = limits_.storageBindings; break;
        case ResourceKind::ReadWriteStorage: category = limits_.writableStorageBindings; break;
        }
        if (value >= std::min(category, limits_.resourceBindings))
            fail(token, "Binding index exceeds target limit");
        return value;
    }
    SP simple(bool semicolon = true) {
        auto result = std::make_unique<Statement>();
        result->token = peek();
        std::size_t afterType = 1;
        while (peek(afterType).text == "::")
            afterType += 2;
        if ((isType(peek().text) ||
             (!peek(afterType).text.empty() &&
              (std::isalpha(static_cast<unsigned char>(peek(afterType).text[0])) || peek(afterType).text[0] == '_'))) &&
            peek(afterType).text != "(") {
            result->kind = Statement::Declare;
            result->type = qualifiedIdentifier().text;
            result->name = identifier().text;
            if (consume("="))
                result->expr = expression();
        } else {
            result->expr = expression();
            auto op = peek().text;
            if (op == "=" || op == "+=" || op == "-=" || op == "*=" || op == "/=" || op == "++" ||
                op == "--") {
                result->kind = Statement::Assign;
                result->op = take().text;
                if (op != "++" && op != "--")
                    result->right = expression();
            } else
                result->kind = Statement::Expression;
        }
        if (semicolon)
            expect(";");
        return result;
    }
    SP statement() {
        auto result = std::make_unique<Statement>();
        result->token = peek();
        if (consume("{")) {
            result->kind = Statement::Block;
            while (!consume("}")) {
                if (peek().text == "<end>")
                    fail(peek(), "Unterminated function body");
                result->children.push_back(statement());
            }
        } else if (consume("return")) {
            result->kind = Statement::Return;
            if (!consume(";")) {
                result->expr = expression();
                expect(";");
            }
        } else if (consume("if")) {
            result->kind = Statement::If;
            expect("(");
            result->expr = expression();
            expect(")");
            result->children.push_back(statement());
            if (consume("else"))
                result->children.push_back(statement());
        } else if (consume("for")) {
            result->kind = Statement::For;
            expect("(");
            result->children.push_back(simple());
            result->expr = expression();
            expect(";");
            result->children.push_back(simple(false));
            expect(")");
            result->children.push_back(statement());
        } else if (consume("while")) {
            result->kind = Statement::While;
            expect("(");
            result->expr = expression();
            expect(")");
            result->children.push_back(statement());
        } else if (consume("break")) {
            result->kind = Statement::Break;
            expect(";");
        } else if (consume("continue")) {
            result->kind = Statement::Continue;
            expect(";");
        } else if (consume("discard")) {
            result->kind = Statement::Discard;
            expect(";");
        } else
            return simple();
        return result;
    }

    Function function(Token result, Token name, const std::string& owner = {}) {
        Function f;
        f.name = name.text;
        f.result = result.text;
        f.token = name;
        if (!owner.empty()) {
            f.name = "usl_method_" + owner + "_" + name.text;
            f.params.push_back({owner, "self"});
            f.method = true;
        }
        expect("(");
        if (!consume(")")) {
            do {
                auto type = qualifiedIdentifier();
                auto param = identifier();
                Field field{type.text, param.text};
                annotation(field);
                f.params.push_back(field);
            } while (consume(","));
            expect(")");
        }
        const bool oldWorkgroup = consume("@");
        if (oldWorkgroup || peek().text == "workgroup") {
            auto keyword = expect("workgroup");
            if (oldWorkgroup)
                deprecated(keyword, "workgroup(x, y, z)");
            expect("(");
            f.group[0] = number();
            expect(",");
            f.group[1] = number();
            expect(",");
            f.group[2] = number();
            expect(")");
        }
        f.body = statement();
        if (f.body->kind != Statement::Block)
            fail(name, "Function body must be a block");
        return f;
    }

  public:
    Parser(std::string source, std::string file, TargetLimits limits, bool allowDeprecatedSyntax)
        : limits_(limits), allowDeprecatedSyntax_(allowDeprecatedSyntax) {
        module_.source = std::move(source);
        module_.file = std::move(file);
        lexed_ = normalizePython(module_.source, module_.file, allowDeprecatedSyntax_);
        lex();
    }
    Module parse() {
        if (peek().text == "shader" || peek().text == "module") {
            module_.kind = take().text == "module" ? ModuleKind::Helper : ModuleKind::Shader;
            module_.name = identifier().text;
            expect(";");
        }
        std::set<std::string> globals;
        std::set<unsigned> bindings;
        while (peek().text != "<end>") {
            if (consume("import")) {
                auto path = take();
                if (path.text.size() < 3 || path.text.front() != '"' || path.text.back() != '"')
                    fail(path, "Expected import \"relative/file.usl\"");
                auto alias = consume("as") ? identifier().text : std::string{};
                module_.imports.push_back({path.text.substr(1, path.text.size() - 2), path, alias});
                expect(";");
            } else if (consume("class")) {
                auto name = identifier();
                if (isType(name.text))
                    fail(name, "Duplicate type");
                auto& value = module_.structs.emplace(name.text, Struct{name.text, {}, name}).first->second;
                expect("{");
                std::set<std::string> names;
                while (!consume("}")) {
                    auto type = qualifiedIdentifier(), member = identifier();
                    if (!names.insert(member.text).second)
                        fail(member, "Duplicate class member");
                    // Semantic fields contain a single identifier in parentheses;
                    // methods have typed parameters (or an empty argument list).
                    if (peek().text == "(" && peek(2).text != ")") {
                        auto method = function(type, member, name.text);
                        value.methods[member.text] = method.name;
                        module_.functions.push_back(std::move(method));
                    } else {
                        Field field{type.text, member.text};
                        if (consume("[")) {
                            field.arraySize = number();
                            expect("]");
                            if (!field.arraySize || field.arraySize > 4096)
                                fail(member, "Invalid array length");
                        }
                        annotation(field);
                        expect(";");
                        value.fields.push_back(field);
                    }
                }
                expect(";");
            } else if (consume("struct")) {
                auto name = identifier();
                if (isType(name.text))
                    fail(name, "Duplicate type");
                auto f = fields();
                expect(";");
                module_.structs.emplace(name.text, Struct{name.text, std::move(f), name});
            } else if (peek().text == "uniform" || peek().text == "storage" || peek().text == "rwstorage" ||
                       ((peek().text == "input" || peek().text == "buffer") && peek(1).text == "<") ||
                       ((peek().text == "texture2D" || peek().text == "sampler") && peek(2).text != "(")) {
                auto kind = take();
                if (kind.text == "storage")
                    deprecated(kind, "input<T>");
                else if (kind.text == "rwstorage")
                    deprecated(kind, "buffer<T>");
                else if (kind.text == "texture2D")
                    deprecated(kind, "input<Texture2D>");
                else if (kind.text == "sampler")
                    deprecated(kind, "input<Sampler>");
                Resource r{};
                r.kind = kind.text == "uniform"     ? ResourceKind::Uniform
                         : kind.text == "storage"   ? ResourceKind::Storage
                         : kind.text == "rwstorage" ? ResourceKind::ReadWriteStorage
                         : kind.text == "texture2D" ? ResourceKind::Texture2D
                                                    : ResourceKind::Sampler;
                if (kind.text == "input" || kind.text == "buffer") {
                    expect("<");
                    auto type = qualifiedIdentifier();
                    if (kind.text == "input" && type.text == "Texture2D")
                        r.kind = ResourceKind::Texture2D;
                    else if (kind.text == "input" && type.text == "Sampler")
                        r.kind = ResourceKind::Sampler;
                    else {
                        r.kind = kind.text == "input" ? ResourceKind::Storage : ResourceKind::ReadWriteStorage;
                        r.elementType = type.text;
                        // A buffer is already an indexed resource; [] is optional notation.
                        if (consume("["))
                            expect("]");
                    }
                    expect(">");
                } else if (r.kind == ResourceKind::Storage || r.kind == ResourceKind::ReadWriteStorage) {
                    expect("<");
                    r.elementType = qualifiedIdentifier().text;
                    expect(">");
                }
                auto name = identifier();
                r.name = name.text;
                r.file = name.file;
                r.location = name.at;
                if (!globals.insert(r.name).second)
                    fail(name, "Duplicate global name");
                r.binding = binding(r.kind);
                if (!bindings.insert(r.binding).second)
                    fail(name, "Duplicate resource binding");
                if (r.kind == ResourceKind::Uniform)
                    r.fields = fields();
                expect(";");
                module_.resources.push_back(std::move(r));
            } else {
                auto result = qualifiedIdentifier();
                auto name = identifier();
                if (!globals.insert(name.text).second)
                    fail(name, "Duplicate function/global name");
                module_.functions.push_back(function(result, name));
            }
        }
        if (module_.kind == ModuleKind::Helper)
            for (auto& f : module_.functions)
                if (f.name == "vert" || f.name == "frag" || f.name == "compute")
                    fail(f.token, "A module cannot define render stages");
        return std::move(module_);
    }
};
struct Symbol {
    std::string type;
    bool writable;
};
class Checker {
    Module& m_;
    std::vector<std::unordered_map<std::string, Symbol>> scopes_;
    std::unordered_map<std::string, Symbol> globals_;
    std::map<std::string, Function*> functions_;
    [[noreturn]] void fail(const Token& t, const std::string& s) const {
        throw CompileError({t.file.empty() ? m_.file : t.file, s, t.at});
    }
    static bool scalar(const std::string& t) { return t == "float" || t == "int" || t == "uint"; }
    static bool vector(const std::string& t) {
        static const std::set<std::string> types{"vec2",  "vec3",  "vec4",  "ivec2", "ivec3",
                                                 "ivec4", "uvec2", "uvec3", "uvec4"};
        return types.contains(t);
    }
    static bool matrix(const std::string& t) { return t == "mat2" || t == "mat3" || t == "mat4"; }
    static int width(const std::string& t) { return vector(t) || matrix(t) ? t.back() - '0' : 1; }
    static bool numeric(const std::string& t) { return scalar(t) || vector(t) || matrix(t); }
    bool known(const std::string& t) const {
        return numeric(t) || t == "void" || t == "bool" || m_.structs.contains(t);
    }
    bool valueType(const std::string& t) const {
        return known(t) || t == "texture2D" || t == "sampler";
    }
    static bool compatible(const std::string& target, const std::string& value) {
        return target == value || (scalar(target) && scalar(value));
    }
    std::string globalName(const Token& t) const {
        auto scope = m_.symbolsByFile.find(t.file);
        if (scope != m_.symbolsByFile.end())
            if (auto symbol = scope->second.find(t.text); symbol != scope->second.end())
                return symbol->second;
        return t.text;
    }
    Symbol lookup(Token& t) {
        for (auto it = scopes_.rbegin(); it != scopes_.rend(); ++it)
            if (auto s = it->find(t.text); s != it->end())
                return s->second;
        auto resolved = globalName(t);
        if (auto g = globals_.find(resolved); g != globals_.end()) {
            t.text = resolved;
            return g->second;
        }
        fail(t, "Unknown name '" + t.text + "'");
    }
    const Field& field(const std::vector<Field>& fields, const Token& t) {
        for (auto& f : fields)
            if (f.name == t.text)
                return f;
        fail(t, "Unknown field '" + t.text + "'");
    }
    std::string fieldType(const Field& f) {
        return f.type + (f.arraySize ? "[" + std::to_string(f.arraySize) + "]" : "");
    }
    std::string expr(Expr& e) {
        std::vector<std::string> args;
        for (auto& a : e.args)
            args.push_back(expr(*a));
        auto name = e.token.text;
        switch (e.kind) {
        case Expr::Literal:
            if (name != "true" && name != "false") {
                auto literal = name;
                bool unsignedValue = literal.ends_with("u"), floatSuffix = literal.ends_with("f");
                if (unsignedValue || floatSuffix)
                    literal.pop_back();
                if (!unsignedValue && (floatSuffix || literal.find_first_of(".eE") != std::string::npos)) {
                    // Older libc++/Emscripten does not implement floating-point from_chars.
                    // Use a classic-locale stream on every target for consistent decimal parsing.
                    float value = 0;
                    std::istringstream input(literal);
                    input.imbue(std::locale::classic());
                    input >> std::noskipws >> value;
                    const auto mantissa = literal.substr(0, literal.find_first_of("eE"));
                    if (!input || !input.eof() || !std::isfinite(value) ||
                        (value == 0 && mantissa.find_first_of("123456789") != std::string::npos))
                        fail(e.token, "Invalid floating-point literal");
                } else {
                    std::uint32_t value = 0;
                    auto [end, error] =
                        std::from_chars(literal.data(), literal.data() + literal.size(), value);
                    if (error != std::errc{} || end != literal.data() + literal.size())
                        fail(e.token, "Invalid integer literal");
                }
            }
            e.type = name == "true" || name == "false"                 ? "bool"
                     : name.ends_with("u")                             ? "uint"
                     : name.find_first_of(".eEf") != std::string::npos ? "float"
                                                                       : "int";
            break;
        case Expr::Name: {
            auto s = lookup(e.token);
            e.type = s.type;
            e.writable = s.writable;
            break;
        }
        case Expr::Member: {
            e.writable = e.args[0]->writable;
            if (args[0].starts_with("uniform:")) {
                auto n = args[0].substr(8);
                auto r = std::find_if(m_.resources.begin(), m_.resources.end(),
                                      [&](auto& r) { return r.name == n; });
                e.type = fieldType(field(r->fields, e.token));
                e.writable = false;
            } else if (m_.structs.contains(args[0]))
                e.type = fieldType(field(m_.structs.at(args[0]).fields, e.token));
            else if (vector(args[0])) {
                if (name.empty() || name.size() > 4)
                    fail(e.token, "Invalid swizzle");
                auto alphabet = std::string("xyzw").find(name[0]) != std::string::npos ? "xyzw" : "rgba";
                std::set<char> used;
                for (char c : name) {
                    auto index = std::string(alphabet).find(c);
                    if (index >= std::size_t(width(args[0])))
                        fail(e.token, "Swizzle component is outside vector width");
                    if (!used.insert(c).second)
                        e.writable = false;
                }
                auto base = args[0].starts_with("ivec")   ? "int"
                            : args[0].starts_with("uvec") ? "uint"
                                                          : "float";
                e.type = name.size() == 1 ? base
                                          : std::string(base == std::string("int")    ? "ivec"
                                                        : base == std::string("uint") ? "uvec"
                                                                                      : "vec") +
                                                std::to_string(name.size());
            } else
                fail(e.token, "Member access requires a structure/vector");
            break;
        }
        case Expr::Index:
            if (args[1] != "int" && args[1] != "uint")
                fail(e.token, "Index must be integer");
            if (args[0].starts_with("storage:") || args[0].starts_with("rwstorage:")) {
                e.type = args[0].substr(args[0].find(':') + 1);
                e.writable = args[0].starts_with("rwstorage:");
            } else if (auto bracket = args[0].find('['); bracket != std::string::npos) {
                e.type = args[0].substr(0, bracket);
                e.writable = e.args[0]->writable;
            } else if (vector(args[0])) {
                e.type = args[0].starts_with("ivec") ? "int" : args[0].starts_with("uvec") ? "uint" : "float";
                e.writable = e.args[0]->writable;
            } else if (matrix(args[0])) {
                e.type = "vec" + std::to_string(width(args[0]));
                e.writable = e.args[0]->writable;
            } else
                fail(e.token, "Value is not indexable");
            break;
        case Expr::Unary:
            if (name == "!") {
                if (args[0] != "bool")
                    fail(e.token, "Logical negation requires bool");
                e.type = "bool";
            } else {
                if (!numeric(args[0]))
                    fail(e.token, "Numeric unary operator requires a number");
                if (name == "~" && !(args[0] == "int" || args[0] == "uint" || args[0].starts_with("ivec") ||
                                     args[0].starts_with("uvec")))
                    fail(e.token, "Bitwise operators require integer operands");
                e.type = args[0];
            }
            break;
        case Expr::Binary:
            if (name == "&&" || name == "||") {
                if (args[0] != "bool" || args[1] != "bool")
                    fail(e.token, "Logical operators require bool operands");
                e.type = "bool";
            } else if (name == "==" || name == "!=" || name == "<" || name == ">" || name == "<=" ||
                       name == ">=") {
                if (!compatible(args[0], args[1]) || vector(args[0]) || matrix(args[0]))
                    fail(e.token, "Comparison requires matching scalar operands");
                e.type = "bool";
            } else {
                if (!numeric(args[0]) || !numeric(args[1]))
                    fail(e.token, "Arithmetic requires numeric operands");
                if (name == "&" || name == "|" || name == "^" || name == "<<" || name == ">>" ||
                    name == "%") {
                    auto integer = [](const std::string& t) {
                        return t == "int" || t == "uint" || t.starts_with("ivec") || t.starts_with("uvec");
                    };
                    if (!integer(args[0]) || !integer(args[1]))
                        fail(e.token, "Bitwise/remainder operators require integer operands");
                }
                if (name == "*" && matrix(args[0]) && vector(args[1]) && width(args[0]) == width(args[1]))
                    e.type = args[1];
                else if (name == "*" && vector(args[0]) && matrix(args[1]) &&
                         width(args[0]) == width(args[1]))
                    e.type = args[0];
                else if (args[0] == args[1])
                    e.type = args[0];
                else if (scalar(args[0]))
                    e.type = args[1];
                else if (scalar(args[1]))
                    e.type = args[0];
                else
                    fail(e.token, "Arithmetic operands have incompatible shapes");
            }
            break;
        case Expr::Conditional:
            if (args[0] != "bool" || !compatible(args[1], args[2]))
                fail(e.token, "Conditional expression has incompatible types");
            e.type = args[1];
            break;
        case Expr::MethodCall: {
            if (args.empty() || !m_.structs.contains(args[0]))
                fail(e.token, "Method receiver must be a class value");
            auto& methods = m_.structs.at(args[0]).methods;
            auto method = methods.find(name);
            if (method == methods.end())
                fail(e.token, "Unknown method '" + name + "'");
            auto* function = functions_.at(method->second);
            if (args.size() != function->params.size())
                fail(e.token, "Method argument count mismatch");
            for (std::size_t i = 0; i < args.size(); ++i)
                if (!compatible(function->params[i].type, args[i]))
                    fail(e.token, "Method argument type mismatch");
            e.kind = Expr::Call;
            e.token.text = method->second;
            e.type = function->result;
            break;
        }
        case Expr::Call:
            if (known(name) && name != "void") {
                if (m_.structs.contains(name)) {
                    auto& fields = m_.structs.at(name).fields;
                    if (!args.empty() && args.size() != fields.size())
                        fail(e.token, "Structure constructor field count mismatch");
                    for (std::size_t i = 0; i < args.size(); ++i)
                        if (fields[i].arraySize || !compatible(fields[i].type, args[i]))
                            fail(e.token, "Structure constructor type mismatch");
                } else if (name == "bool") {
                    if (args.size() != 1 || (args[0] != "bool" && !scalar(args[0])))
                        fail(e.token, "Invalid bool constructor");
                } else {
                    int components = 0;
                    for (auto& a : args) {
                        if (!numeric(a))
                            fail(e.token, "Numeric constructor requires numeric arguments");
                        components += matrix(a) ? width(a) * width(a) : width(a);
                    }
                    int expected = matrix(name) ? width(name) * width(name) : width(name);
                    if (!(components == expected || (args.size() == 1 && scalar(args[0]))))
                        fail(e.token, "Numeric constructor component count mismatch");
                }
                e.type = name;
                if (m_.structs.contains(name))
                    e.token.text = "usl_make_" + name;
                if (matrix(name) && args.size() == 1 && scalar(args[0]))
                    e.token.text = "usl_diagonal_" + name;
            } else if (name == "sample" || name == "sampleLevel") {
                if (args.size() != (name == "sample" ? 3u : 4u) || args[0] != "texture2D" ||
                    args[1] != "sampler" || args[2] != "vec2" || (args.size() == 4 && !scalar(args[3])))
                    fail(e.token, "sample requires (texture2D, sampler, vec2 [, float level])");
                e.type = "vec4";
            } else if (auto f = functions_.find(name); f != functions_.end()) {
                if (args.size() != f->second->params.size())
                    fail(e.token, "Function argument count mismatch");
                for (std::size_t i = 0; i < args.size(); ++i)
                    if (!compatible(f->second->params[i].type, args[i]))
                        fail(e.token, "Function argument type mismatch");
                e.type = f->second->result;
            } else {
                static const std::set<std::string> unary{
                    "sin",   "cos",  "tan",   "asin",  "acos",      "atan",     "sqrt", "abs",
                    "floor", "ceil", "round", "fract", "normalize", "saturate", "exp",  "exp2",
                    "log",   "log2", "sign",  "dFdx",  "dFdy",      "transpose"};
                static const std::set<std::string> binary{"min",     "max",  "pow",      "atan2", "mod",
                                                          "reflect", "step", "distance", "dot",   "cross"};
                static const std::set<std::string> ternary{"clamp", "mix", "smoothstep"};
                auto count = unary.contains(name)     ? 1
                             : binary.contains(name)  ? 2
                             : ternary.contains(name) ? 3
                             : name == "length"       ? 1
                                                      : 0;
                if (!count)
                    fail(e.token, "Unknown function '" + name + "'");
                if (args.size() != std::size_t(count))
                    fail(e.token, "Builtin argument count mismatch");
                for (auto& a : args)
                    if (!numeric(a))
                        fail(e.token, "Builtin requires numeric arguments");
                if ((name == "dot" || name == "distance") && (args[0] != args[1] || !vector(args[0])))
                    fail(e.token, "dot/distance require matching vectors");
                if (name == "cross" && (args[0] != "vec3" || args[1] != "vec3"))
                    fail(e.token, "cross requires vec3 operands");
                if (name == "transpose") {
                    if (!matrix(args[0]))
                        fail(e.token, "transpose requires a matrix");
                } else {
                    for (auto& a : args)
                        if (matrix(a))
                            fail(e.token, "Builtin does not accept matrices");
                    for (std::size_t i = 1; i < args.size(); ++i)
                        if (args[i] != args[0] && !scalar(args[i]))
                            fail(e.token, "Builtin argument shapes must match");
                }
                if ((name == "normalize" || name == "reflect") &&
                    (!vector(args[0]) || !args[0].starts_with("vec")))
                    fail(e.token, "normalize/reflect require floating-point vectors");
                if (name == "reflect" && args[0] != args[1])
                    fail(e.token, "reflect requires matching vectors");
                e.type = name == "length" || name == "dot" || name == "distance" ? "float" : args[0];
            }
            break;
        }
        return e.type;
    }
    bool returns(const Statement& s) const {
        if (s.kind == Statement::Return)
            return true;
        if (s.kind == Statement::If)
            return s.children.size() == 2 && returns(*s.children[0]) && returns(*s.children[1]);
        if (s.kind == Statement::Block)
            for (auto& c : s.children)
                if (returns(*c))
                    return true;
        return false;
    }
    void statement(Statement& s, const Function& f, int loops = 0) {
        switch (s.kind) {
        case Statement::Block:
            scopes_.push_back({});
            for (auto& c : s.children)
                statement(*c, f, loops);
            scopes_.pop_back();
            break;
        case Statement::Declare:
            if (!valueType(s.type) || s.type == "void")
                fail(s.token, "Unknown variable type");
            if (scopes_.back().contains(s.name))
                fail(s.token, "Duplicate local variable");
            if (s.expr && !compatible(s.type, expr(*s.expr)))
                fail(s.token, "Initializer type mismatch");
            scopes_.back()[s.name] = {s.type, true};
            break;
        case Statement::Assign: {
            if (s.op == "=" && s.expr->kind == Expr::Name) {
                bool exists = globals_.contains(globalName(s.expr->token));
                for (auto& scope : scopes_)
                    exists |= scope.contains(s.expr->token.text);
                if (!exists) {
                    if (s.expr->token.text.find("::") != std::string::npos)
                        fail(s.token, "Unknown qualified assignment target");
                    auto type = expr(*s.right);
                    if (!valueType(type) || type == "void")
                        fail(s.token, "Cannot infer this local variable type");
                    s.kind = Statement::Declare;
                    s.type = type;
                    s.name = s.expr->token.text;
                    s.expr = std::move(s.right);
                    scopes_.back()[s.name] = {type, true};
                    break;
                }
            }
            auto left = expr(*s.expr);
            if (!s.expr->writable)
                fail(s.token, "Assignment target is read-only");
            if (s.right) {
                auto right = expr(*s.right);
                if (!compatible(left, right) && !(s.op != "=" && numeric(left) && scalar(right)))
                    fail(s.token, "Assignment type mismatch");
                if (s.op != "=" && !numeric(left))
                    fail(s.token, "Compound assignment requires numbers");
            }
            if (!s.right && !numeric(left))
                fail(s.token, "Increment requires a number");
            break;
        }
        case Statement::Expression:
            expr(*s.expr);
            break;
        case Statement::Return:
            if (!compatible(f.result, s.expr ? expr(*s.expr) : "void"))
                fail(s.token, "Return type mismatch");
            break;
        case Statement::If:
        case Statement::While:
            if (expr(*s.expr) != "bool")
                fail(s.token, "Condition must be bool");
            for (auto& c : s.children) {
                scopes_.push_back({});
                statement(*c, f, loops + (s.kind == Statement::While));
                scopes_.pop_back();
            }
            break;
        case Statement::For:
            scopes_.push_back({});
            statement(*s.children[0], f, loops);
            if (expr(*s.expr) != "bool")
                fail(s.token, "Loop condition must be bool");
            statement(*s.children[1], f, loops + 1);
            statement(*s.children[2], f, loops + 1);
            scopes_.pop_back();
            break;
        case Statement::Break:
        case Statement::Continue:
            if (!loops)
                fail(s.token, "break/continue requires a loop");
            break;
        case Statement::Discard:
            if (f.name == "vert" || f.name == "compute")
                fail(s.token, "discard is only valid in fragment code");
            break;
        }
    }
    void validateFields(const std::vector<Field>& fields, const Token& token, bool io = false) {
        std::set<int> locations;
        bool position = false;
        for (auto& f : fields) {
            if (!known(f.type) || f.type == "void")
                fail(token, "Unknown field type '" + f.type + "'");
            if (f.location >= 0 && !locations.insert(f.location).second)
                fail(token, "Duplicate interface location");
            if (f.semantic == "position") {
                if (position || f.type != "vec4")
                    fail(token, "Position must be a unique vec4");
                position = true;
            }
            if (io && f.arraySize)
                fail(token, "Interface arrays are not supported in USL v1");
        }
    }

  public:
    explicit Checker(Module& m) : m_(m) {}
    void run() {
        for (auto& [name, s] : m_.structs)
            validateFields(s.fields, s.token);
        for (auto& r : m_.resources) {
            std::string type;
            switch (r.kind) {
            case ResourceKind::Uniform:
                validateFields(r.fields, {r.name, r.location, r.file});
                type = "uniform:" + r.name;
                break;
            case ResourceKind::Storage:
            case ResourceKind::ReadWriteStorage:
                if (!known(r.elementType) || r.elementType == "void" || r.elementType == "bool")
                    throw CompileError({m_.file, "Invalid storage element type", {}});
                type = (r.kind == ResourceKind::Storage ? "storage:" : "rwstorage:") + r.elementType;
                break;
            case ResourceKind::Texture2D:
                type = "texture2D";
                break;
            case ResourceKind::Sampler:
                type = "sampler";
                break;
            }
            globals_[r.name] = {type, false};
        }
        for (auto& f : m_.functions) {
            if (!valueType(f.result))
                fail(f.token, "Unknown return type");
            functions_[f.name] = &f;
            for (auto& p : f.params)
                if (!valueType(p.type) || p.type == "void")
                    fail(f.token, "Unknown parameter type");
        }
        for (auto& f : m_.functions) {
            scopes_.push_back({});
            for (auto& p : f.params) {
                if (scopes_.back().contains(p.name))
                    fail(f.token, "Duplicate parameter");
                scopes_.back()[p.name] = {p.type, !(f.method && p.name == "self")};
            }
            statement(*f.body, f);
            if (f.result != "void" && !returns(*f.body))
                fail(f.token, "Function must return a value on all paths");
            scopes_.pop_back();
            if (f.name == "vert" || f.name == "frag" || f.name == "compute") {
                Stage stage = f.name == "vert"   ? Stage::Vertex
                              : f.name == "frag" ? Stage::Fragment
                                                 : Stage::Compute;
                if (stage == Stage::Compute) {
                    if (f.result != "void" || f.params.size() != 1 || f.params[0].type != "uvec3" ||
                        f.params[0].semantic != "global_id")
                        fail(f.token, "compute requires void compute(uvec3 id @global_id)");
                    auto& g = f.group;
                    if (!g[0] || !g[1] || !g[2] || g[0] > 1024 || g[1] > 1024 || g[2] > 64 ||
                        std::uint64_t(g[0]) * g[1] * g[2] > 1024)
                        fail(f.token, "Invalid compute workgroup");
                } else {
                    if (f.params.size() != 1 || !m_.structs.contains(f.params[0].type))
                        fail(f.token, "Graphics stage requires one interface structure parameter");
                    validateFields(m_.structs.at(f.params[0].type).fields, f.token, true);
                    if (stage == Stage::Vertex) {
                        if (!m_.structs.contains(f.result))
                            fail(f.token, "vert must return an interface structure");
                        validateFields(m_.structs.at(f.result).fields, f.token, true);
                        bool hasPosition = false;
                        for (auto& p : m_.structs.at(f.result).fields) {
                            hasPosition |= p.semantic == "position";
                            if (p.semantic != "position" && p.semantic != "location")
                                fail(f.token, "Vertex outputs need @position or @location");
                        }
                        if (!hasPosition)
                            fail(f.token, "Vertex output needs a vec4 @position field");
                        for (auto& p : m_.structs.at(f.params[0].type).fields)
                            if (p.semantic != "location" && p.semantic != "vertex_id" &&
                                p.semantic != "instance_id")
                                fail(f.token, "Vertex inputs need @location or a vertex/instance ID");
                    } else {
                        for (auto& p : m_.structs.at(f.params[0].type).fields)
                            if (p.semantic != "position" && p.semantic != "location")
                                fail(f.token, "Fragment inputs need @position or @location");
                        if (f.result != "vec4" && !m_.structs.contains(f.result))
                            fail(f.token, "frag must return vec4 or an annotated output structure");
                        if (m_.structs.contains(f.result)) {
                            validateFields(m_.structs.at(f.result).fields, f.token, true);
                            for (auto& p : m_.structs.at(f.result).fields)
                                if (p.semantic != "target" || p.type != "vec4")
                                    fail(f.token, "Fragment outputs need vec4 @target fields");
                        }
                    }
                }
                m_.entries.push_back(
                    {stage, f.name, f.params[0].type, f.result, f.group[0], f.group[1], f.group[2]});
            }
        }
        if (m_.entries.empty() && m_.kind == ModuleKind::Shader)
            throw CompileError({m_.file, "Define a vert, frag or compute function", {}});
        const Entry* vert = nullptr;
        const Entry* frag = nullptr;
        for (auto& e : m_.entries) {
            if (e.stage == Stage::Vertex)
                vert = &e;
            if (e.stage == Stage::Fragment)
                frag = &e;
        }
        if (vert && frag && vert->outputType != frag->inputType)
            throw CompileError({m_.file, "vert output and frag input structures must match", {}});
        // Recursion is not portable to GPU shader targets.
        std::map<std::string, int> visited;
        std::function<void(const Function&)> visit;
        std::function<void(const Expr&)> walkExpr = [&](const Expr& e) {
            if (e.kind == Expr::Call && functions_.contains(e.token.text))
                visit(*functions_.at(e.token.text));
            for (auto& a : e.args)
                walkExpr(*a);
        };
        std::function<void(const Statement&)> walkStmt = [&](const Statement& s) {
            if (s.expr)
                walkExpr(*s.expr);
            if (s.right)
                walkExpr(*s.right);
            for (auto& c : s.children)
                walkStmt(*c);
        };
        visit = [&](const Function& f) {
            if (visited[f.name] == 1)
                fail(f.token, "Recursive shader functions are not supported");
            if (visited[f.name] == 2)
                return;
            visited[f.name] = 1;
            walkStmt(*f.body);
            visited[f.name] = 2;
        };
        for (auto& f : m_.functions)
            visit(f);
    }
};
std::string hlslType(std::string type) {
    static const std::map<std::string, std::string> types{
        {"vec2", "float2"}, {"vec3", "float3"},   {"vec4", "float4"},   {"ivec2", "int2"},
        {"ivec3", "int3"},  {"ivec4", "int4"},    {"uvec2", "uint2"},   {"uvec3", "uint3"},
        {"uvec4", "uint4"}, {"mat2", "float2x2"}, {"mat3", "float3x3"}, {"mat4", "float4x4"},
        {"texture2D", "Texture2D<float4>"}, {"sampler", "SamplerState"}};
    auto it = types.find(type);
    return it == types.end() ? type : it->second;
}
std::string semantic(const Field& f) {
    if (f.semantic == "location")
        return "TEXCOORD" + std::to_string(f.location);
    if (f.semantic == "target")
        return "SV_Target" + std::to_string(f.location);
    if (f.semantic == "position")
        return "SV_Position";
    if (f.semantic == "vertex_id")
        return "SV_VertexID";
    if (f.semantic == "instance_id")
        return "SV_InstanceID";
    if (f.semantic == "global_id")
        return "SV_DispatchThreadID";
    if (f.semantic == "local_id")
        return "SV_GroupThreadID";
    if (f.semantic == "group_id")
        return "SV_GroupID";
    return {};
}
std::string emitExpr(const Expr& e) {
    const auto& name = e.token.text;
    std::vector<std::string> a;
    for (auto& x : e.args)
        a.push_back(emitExpr(*x));
    switch (e.kind) {
    case Expr::Name:
    case Expr::Literal:
        return name;
    case Expr::Member:
        return "(" + a[0] + ")." + name;
    case Expr::Index:
        return "(" + a[0] + ")[" + a[1] + "]";
    case Expr::Unary:
        return "(" + name + a[0] + ")";
    case Expr::Binary:
        if (name == "*" && (e.args[0]->type.starts_with("mat") || e.args[1]->type.starts_with("mat")))
            return "mul(" + a[0] + ", " + a[1] + ")";
        return "(" + a[0] + " " + name + " " + a[1] + ")";
    case Expr::Conditional:
        return "(" + a[0] + " ? " + a[1] + " : " + a[2] + ")";
    case Expr::MethodCall:
        throw std::logic_error("Unresolved USL method");
    case Expr::Call:
        if (a.size() == 1 && name == e.type &&
            (name.starts_with("vec") || name.starts_with("ivec") || name.starts_with("uvec")) &&
            (e.args[0]->type == "float" || e.args[0]->type == "int" || e.args[0]->type == "uint"))
            return "((" + hlslType(name) + ")(" + a[0] + "))";
        if (name == "sample" || name == "sampleLevel")
            return a[0] + (name == "sample" ? ".Sample(" : ".SampleLevel(") + a[1] + ", " + a[2] +
                   (a.size() == 4 ? ", " + a[3] : "") + ")";
        {
            auto target = hlslType(name);
            if (target == "mix")
                target = "lerp";
            if (target == "fract")
                target = "frac";
            if (target == "mod")
                target = "fmod";
            if (target == "dFdx")
                target = "ddx";
            if (target == "dFdy")
                target = "ddy";
            std::string out = target + "(";
            for (std::size_t i = 0; i < a.size(); ++i)
                out += (i ? ", " : "") + a[i];
            return out + ")";
        }
    }
    return {};
}
std::string emitStatement(const Statement& s, int indent = 0) {
    auto pad = std::string(indent * 4, ' ');
    std::string out = pad;
    switch (s.kind) {
    case Statement::Block:
        out += "{\n";
        for (auto& c : s.children)
            out += emitStatement(*c, indent + 1);
        return out + pad + "}\n";
    case Statement::Declare:
        out += hlslType(s.type) + " " + s.name + " = " +
               (s.expr ? emitExpr(*s.expr) : "(" + hlslType(s.type) + ")0");
        break;
    case Statement::Assign:
        out += emitExpr(*s.expr) + " " + s.op + (s.right ? " " + emitExpr(*s.right) : "");
        break;
    case Statement::Expression:
        out += emitExpr(*s.expr);
        break;
    case Statement::Return:
        out += "return" + (s.expr ? " " + emitExpr(*s.expr) : "");
        break;
    case Statement::If:
        out += "if (" + emitExpr(*s.expr) + ")\n" + emitStatement(*s.children[0], indent);
        if (s.children.size() == 2)
            out += pad + "else\n" + emitStatement(*s.children[1], indent);
        return out;
    case Statement::While:
        return out + "while (" + emitExpr(*s.expr) + ")\n" + emitStatement(*s.children[0], indent);
    case Statement::For: {
        auto init = emitStatement(*s.children[0]);
        auto step = emitStatement(*s.children[1]);
        init.resize(init.size() - 2);
        step.resize(step.size() - 2);
        return out + "for (" + init + "; " + emitExpr(*s.expr) + "; " + step + ")\n" +
               emitStatement(*s.children[2], indent);
    }
    case Statement::Break:
        out += "break";
        break;
    case Statement::Continue:
        out += "continue";
        break;
    case Statement::Discard:
        out += "discard";
        break;
    }
    return out + ";\n";
}
std::string escaped(const std::string& s) {
    std::string out = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\')
            out += '\\';
        if (c == '\n')
            out += "\\n";
        else if (c == '\r')
            out += "\\r";
        else if (c == '\t')
            out += "\\t";
        else
            out += c;
    }
    return out + '"';
}
} // namespace detail
Module::Module(std::shared_ptr<const detail::Module> data) : data_(std::move(data)) {
}
const std::vector<Resource>& Module::resources() const {
    return data_->resources;
}
const std::vector<Entry>& Module::entries() const {
    return data_->entries;
}
const std::string& Module::source() const {
    return data_->source;
}
const std::string& Module::file() const {
    return data_->file;
}
std::vector<Field> Module::vertexInputs() const {
    for (auto& e : entries())
        if (e.stage == Stage::Vertex)
            return data_->structs.at(e.inputType).fields;
    return {};
}
ModuleKind Module::kind() const {
    return data_->kind;
}
const std::string& Module::name() const {
    return data_->name;
}
const std::vector<SourceFile>& Module::sources() const {
    return data_->sources;
}
std::string Module::reflectionJSON() const {
    std::string out =
        "{\"version\":1,\"kind\":" + detail::escaped(kind() == ModuleKind::Helper ? "module" : "shader") +
        ",\"name\":" + detail::escaped(name()) + ",\"dependencies\":[";
    for (std::size_t i = 0; i < sources().size(); ++i)
        out += (i ? "," : "") + detail::escaped(sources()[i].path);
    out += "],\"resources\":[";
    bool first = true;
    for (auto& r : resources()) {
        if (!first)
            out += ",";
        first = false;
        const char* kinds[]{"uniform", "storage", "rwstorage", "texture2D", "sampler"};
        out += "{\"name\":" + detail::escaped(r.name) + ",\"kind\":" + detail::escaped(kinds[int(r.kind)]) +
               ",\"binding\":" + std::to_string(r.binding) +
               ",\"elementType\":" + detail::escaped(r.elementType) + ",\"fields\":[";
        for (std::size_t i = 0; i < r.fields.size(); ++i) {
            const auto& f = r.fields[i];
            out += (i ? "," : "") + std::string("{\"name\":") + detail::escaped(f.name) +
                   ",\"type\":" + detail::escaped(f.type) + ",\"arraySize\":" + std::to_string(f.arraySize) +
                   "}";
        }
        out += "]}";
    }
    out += "],\"vertexInputs\":[";
    first = true;
    for (auto& f : vertexInputs()) {
        if (!first)
            out += ",";
        first = false;
        out += "{\"name\":" + detail::escaped(f.name) + ",\"type\":" + detail::escaped(f.type) +
               ",\"location\":" + std::to_string(f.location) + "}";
    }
    out += "],\"entries\":[";
    first = true;
    for (auto& e : entries()) {
        if (!first)
            out += ",";
        first = false;
        out += "{\"stage\":" + detail::escaped(stageName(e.stage)) + ",\"name\":" + detail::escaped(e.name) +
               ",\"inputType\":" + detail::escaped(e.inputType) +
               ",\"outputType\":" + detail::escaped(e.outputType) + ",\"workgroup\":[" +
               std::to_string(e.groupX) + "," + std::to_string(e.groupY) + "," + std::to_string(e.groupZ) +
               "]}";
    }
    return out + "]}\n";
}
Module Compiler::parse(const std::string& source, const std::string& file, ImportResolver resolver) const {
    auto linked = std::make_shared<detail::Module>();
    std::set<std::string> loaded, active, names;
    std::set<unsigned> bindings;
    std::vector<std::string> chain;
    auto key = [](std::string path) {
#if defined(_WIN32)
        std::transform(path.begin(), path.end(), path.begin(),
                       [](unsigned char c) { return char(std::tolower(c)); });
#endif
        return path;
    };
    auto fail = [](const detail::Token& token, const std::string& message) {
        throw CompileError({token.file, message, token.at});
    };
    using Symbols = std::map<std::string, std::string>;
    std::map<std::string, Symbols> exports;
    unsigned moduleNumber = 0;
    std::function<void(SourceFile, const detail::Token*, bool, bool)> visit;
    visit = [&](SourceFile input, const detail::Token* importedAt, bool root, bool isolate) {
        if (input.path.empty())
            throw CompileError({file, "Import resolver returned an empty source identity", {}});
        auto identity = key(input.path);
        if (active.contains(identity)) {
            std::string message = "Import cycle: ";
            for (auto& path : chain)
                message += path + " -> ";
            fail(*importedAt, message + input.path);
        }
        if (loaded.contains(identity))
            return;
        if (chain.size() >= 64)
            fail(*importedAt, "Import nesting exceeds 64 modules");
        active.insert(identity);
        chain.push_back(input.path);
        auto parsed = detail::Parser(input.text, input.path, limits_, allowDeprecatedSyntax_).parse();
        if (!root && parsed.kind != ModuleKind::Helper)
            fail(*importedAt, "Imported files must start with module, not shader");
        if (root) {
            linked->source = input.text;
            linked->file = input.path;
            linked->kind = parsed.kind;
            linked->name = parsed.name;
        }
        linked->sources.push_back(input);
        Symbols visible, exported;
        std::set<std::string> aliases;
        auto addSymbol = [&](Symbols& destination, const std::string& name,
                             const std::string& canonical, const detail::Token& token) {
            auto [it, inserted] = destination.emplace(name, canonical);
            if (!inserted && it->second != canonical)
                fail(token, "Duplicate imported/global name '" + name + "'");
        };
        for (auto& import : parsed.imports) {
            if (!resolver)
                fail(import.token, "Imports need Compiler::load() or an ImportResolver");
            SourceFile dependency;
            try {
                dependency = resolver(import.path, input.path);
            } catch (const CompileError&) {
                throw;
            } catch (const std::exception& error) {
                fail(import.token, error.what());
            }
            auto dependencyKey = key(dependency.path);
            visit(std::move(dependency), &import.token, false, isolate || !import.alias.empty());
            if (!import.alias.empty() && !aliases.insert(import.alias).second)
                fail(import.token, "Duplicate import alias '" + import.alias + "'");
            for (const auto& [name, canonical] : exports.at(dependencyKey)) {
                if (import.alias.empty()) {
                    addSymbol(visible, name, canonical, import.token);
                    addSymbol(exported, name, canonical, import.token);
                } else {
                    addSymbol(visible, import.alias + "::" + name, canonical, import.token);
                }
            }
        }
        const auto prefix = isolate ? "usl_module_" + std::to_string(++moduleNumber) + "_" : "";
        auto own = [&](const std::string& name, const detail::Token& token) {
            auto canonical = prefix + name;
            addSymbol(visible, name, canonical, token);
            addSymbol(exported, name, canonical, token);
        };
        for (auto& [name, type] : parsed.structs)
            own(name, type.token);
        for (auto& r : parsed.resources)
            own(r.name, {r.name, r.location, r.file});
        for (auto& f : parsed.functions)
            if (!f.method)
                own(f.name, f.token);
        auto resolve = [&](const std::string& name) {
            auto it = visible.find(name);
            return it == visible.end() ? name : it->second;
        };
        std::function<void(detail::Expr&)> rewriteExpr = [&](detail::Expr& e) {
            if (e.kind == detail::Expr::Call)
                e.token.text = resolve(e.token.text);
            for (auto& arg : e.args)
                rewriteExpr(*arg);
        };
        std::function<void(detail::Statement&)> rewriteStatement = [&](detail::Statement& s) {
            s.type = resolve(s.type);
            if (s.expr) rewriteExpr(*s.expr);
            if (s.right) rewriteExpr(*s.right);
            for (auto& child : s.children)
                rewriteStatement(*child);
        };
        auto rewriteFields = [&](std::vector<Field>& fields) {
            for (auto& f : fields)
                f.type = resolve(f.type);
        };
        for (auto& [name, type] : parsed.structs) {
            type.name = prefix + name;
            rewriteFields(type.fields);
            for (auto& [method, function] : type.methods)
                function = prefix + function;
        }
        for (auto& r : parsed.resources) {
            r.name = prefix + r.name;
            r.elementType = resolve(r.elementType);
            rewriteFields(r.fields);
        }
        for (auto& f : parsed.functions) {
            f.name = prefix + f.name;
            f.result = resolve(f.result);
            rewriteFields(f.params);
            rewriteStatement(*f.body);
        }
        linked->symbolsByFile[input.path] = std::move(visible);
        exports[identity] = std::move(exported);
        auto unique = [&](const std::string& name, const detail::Token& token) {
            if (!names.insert(name).second)
                fail(token, "Duplicate imported/global name '" + name + "'");
        };
        for (auto& [name, type] : parsed.structs) {
            unique(type.name, type.token);
            auto canonical = type.name;
            linked->structs.emplace(std::move(canonical), std::move(type));
        }
        for (auto& resource : parsed.resources) {
            detail::Token token{resource.name, resource.location, resource.file};
            unique(resource.name, token);
            if (!bindings.insert(resource.binding).second)
                fail(token, "Duplicate resource binding across imports");
            linked->resources.push_back(std::move(resource));
        }
        for (auto& function : parsed.functions) {
            unique(function.name, function.token);
            linked->functions.push_back(std::move(function));
        }
        chain.pop_back();
        active.erase(identity);
        loaded.insert(identity);
    };
    visit({source, file}, nullptr, true, false);
    detail::Checker(*linked).run();
    return Module(std::move(linked));
}
Module Compiler::load(const std::string& file, const std::vector<std::string>& directories) const {
    auto read = [](const std::filesystem::path& path) {
        auto canonical = std::filesystem::canonical(path);
        std::ifstream stream(canonical, std::ios::binary);
        if (!stream)
            throw std::runtime_error("Cannot read USL source: " + canonical.string());
        std::ostringstream text;
        text << stream.rdbuf();
        return SourceFile{text.str(), canonical.generic_string()};
    };
    SourceFile root;
    try {
        root = read(file);
    } catch (const std::exception& error) {
        throw CompileError({file, error.what(), {}});
    }
    return parse(root.text, root.path, [&](const std::string& request, const std::string& importer) {
        std::vector<std::filesystem::path> candidates{std::filesystem::path(importer).parent_path() /
                                                      request};
        for (auto& directory : directories)
            candidates.push_back(std::filesystem::path(directory) / request);
        for (auto& candidate : candidates)
            if (std::filesystem::is_regular_file(candidate))
                return read(candidate);
        throw std::runtime_error("Cannot resolve import '" + request + "' from " + importer);
    });
}
std::string Compiler::hlsl(const Module& module, Stage stage) const {
    const auto& m = *module.data_;
    const Entry* entry = nullptr;
    for (auto& e : m.entries)
        if (e.stage == stage)
            entry = &e;
    if (!entry)
        throw CompileError({m.file, std::string("Missing ") + stageName(stage) + " stage", {}});
    // Stage-local reachability on the checked AST. Keep all resource declarations
    // for the existing reflection/binding contract; never discard reachable side effects.
    std::set<std::string> liveFunctions, liveTypes;
    std::map<std::string, const detail::Function*> functions;
    for (const auto& f : m.functions)
        functions.emplace(f.name, &f);
    std::function<void(const std::string&)> markType = [&](const std::string& type) {
        if (!m.structs.contains(type) || !liveTypes.insert(type).second)
            return;
        for (const auto& field : m.structs.at(type).fields)
            markType(field.type);
    };
    std::function<void(const detail::Function&)> markFunction;
    std::function<void(const detail::Expr&)> markExpr = [&](const detail::Expr& e) {
        markType(e.type);
        if (e.kind == detail::Expr::Call && functions.contains(e.token.text))
            markFunction(*functions.at(e.token.text));
        for (const auto& arg : e.args)
            markExpr(*arg);
    };
    std::function<void(const detail::Statement&)> markStatement = [&](const detail::Statement& s) {
        markType(s.type);
        if (s.expr) markExpr(*s.expr);
        if (s.right) markExpr(*s.right);
        for (const auto& child : s.children)
            markStatement(*child);
    };
    markFunction = [&](const detail::Function& f) {
        if (!liveFunctions.insert(f.name).second)
            return;
        markType(f.result);
        for (const auto& param : f.params)
            markType(param.type);
        markStatement(*f.body);
    };
    markFunction(*functions.at(entry->name));
    for (const auto& r : m.resources) {
        markType(r.elementType);
        for (const auto& field : r.fields)
            markType(field.type);
    }
    std::string out = "// Generated by USL; edit the .usl source.\n#pragma pack_matrix(column_major)\n";
    for (int width = 2; width <= 4; ++width) {
        auto type = "float" + std::to_string(width) + "x" + std::to_string(width);
        out += type + " usl_diagonal_mat" + std::to_string(width) + "(float value) { return " + type + "(";
        for (int row = 0; row < width; ++row)
            for (int column = 0; column < width; ++column)
                out += (row || column ? ", " : "") + std::string(row == column ? "value" : "0.0");
        out += "); }\n";
    }
    // Topologically order structures so forward-declared nested field types remain valid HLSL.
    std::set<std::string> emitted, visiting;
    std::function<void(const detail::Struct&)> emitStruct = [&](const detail::Struct& s) {
        if (emitted.contains(s.name))
            return;
        if (!visiting.insert(s.name).second)
            throw CompileError(
                {s.token.file.empty() ? m.file : s.token.file, "Recursive structure type", s.token.at});
        for (auto& f : s.fields)
            if (m.structs.contains(f.type))
                emitStruct(m.structs.at(f.type));
        out += "struct " + s.name + " {\n";
        for (auto& f : s.fields) {
            if (f.location >= 0 && f.semantic == "location")
                out += "    [[vk::location(" + std::to_string(f.location) + ")]] ";
            else
                out += "    ";
            out += detail::hlslType(f.type) + " " + f.name +
                   (f.arraySize ? "[" + std::to_string(f.arraySize) + "]" : "");
            auto semantic = detail::semantic(f);
            if (!semantic.empty())
                out += " : " + semantic;
            out += ";\n";
        }
        out += "};\n";
        visiting.erase(s.name);
        emitted.insert(s.name);
    };
    for (auto& [name, s] : m.structs)
        if (liveTypes.contains(name))
            emitStruct(s);
    for (auto& [name, s] : m.structs) {
        if (!liveTypes.contains(name))
            continue;
        bool arrays = std::any_of(s.fields.begin(), s.fields.end(), [](auto& f) { return f.arraySize != 0; });
        out += name + " usl_make_" + name + "() { return (" + name + ")0; }\n";
        if (arrays)
            continue;
        if (s.fields.empty())
            continue;
        out += name + " usl_make_" + name + "(";
        for (std::size_t i = 0; i < s.fields.size(); ++i)
            out += (i ? ", " : "") + detail::hlslType(s.fields[i].type) + " usl_arg_" + std::to_string(i);
        out += ") { " + name + " usl_result = (" + name + ")0; ";
        for (std::size_t i = 0; i < s.fields.size(); ++i)
            out += "usl_result." + s.fields[i].name + " = usl_arg_" + std::to_string(i) + "; ";
        out += "return usl_result; }\n";
    }
    for (auto& r : m.resources) {
        if (r.kind == ResourceKind::Uniform) {
            out += "struct usl_" + r.name + " {\n";
            for (auto& f : r.fields)
                out += "    " + detail::hlslType(f.type) + " " + f.name +
                       (f.arraySize ? "[" + std::to_string(f.arraySize) + "]" : "") + ";\n";
            out += "};\n";
        }
        out += "[[vk::binding(" + std::to_string(r.binding) + ", 0)]] ";
        if (r.kind == ResourceKind::Uniform)
            out += "ConstantBuffer<usl_" + r.name + "> " + r.name + " : register(b";
        else if (r.kind == ResourceKind::Texture2D)
            out += "Texture2D<float4> " + r.name + " : register(t";
        else if (r.kind == ResourceKind::Sampler)
            out += "SamplerState " + r.name + " : register(s";
        else
            out += (r.kind == ResourceKind::Storage ? "StructuredBuffer<" : "RWStructuredBuffer<") +
                   detail::hlslType(r.elementType) + "> " + r.name +
                   (r.kind == ResourceKind::Storage ? " : register(t" : " : register(u");
        out += std::to_string(r.binding) + ");\n";
    }
    auto signature = [](const detail::Function& f) {
        std::string s = detail::hlslType(f.result) + " " + f.name + "(";
        for (std::size_t i = 0; i < f.params.size(); ++i)
            s += (i ? ", " : "") + detail::hlslType(f.params[i].type) + " " + f.params[i].name;
        return s + ")";
    };
    for (auto& f : m.functions)
        if (liveFunctions.contains(f.name))
            out += signature(f) + ";\n";
    for (auto& f : m.functions)
        if (liveFunctions.contains(f.name))
            out += signature(f) + "\n" + detail::emitStatement(*f.body);
    const auto& f =
        *std::find_if(m.functions.begin(), m.functions.end(), [&](auto& f) { return f.name == entry->name; });
    if (stage == Stage::Compute)
        out += "[numthreads(" + std::to_string(entry->groupX) + ", " + std::to_string(entry->groupY) + ", " +
               std::to_string(entry->groupZ) + ")]\n";
    out +=
        detail::hlslType(f.result) + " main(" + detail::hlslType(f.params[0].type) + " " + f.params[0].name;
    auto sem = detail::semantic(f.params[0]);
    if (!sem.empty())
        out += " : " + sem;
    out += ")";
    if (stage == Stage::Fragment && f.result == "vec4")
        out += " : SV_Target0";
    out += " { ";
    if (f.result != "void")
        out += "return ";
    out += f.name + "(" + f.params[0].name + "); }\n";
    return out;
}
// Shares the checked and linked AST with the HLSL emitter.
#include "GLSLEmitter.inl"
} // namespace usl
