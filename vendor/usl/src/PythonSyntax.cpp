#include "PythonSyntax.h"
#include <usl/usl.h>
#include <algorithm>
#include <regex>
#include <sstream>
#include <vector>
#include <map>

namespace usl::detail {
namespace {
const std::regex& pattern(const std::string& text) {
    thread_local std::map<std::string, std::regex> cache;
    auto found = cache.find(text);
    if (found == cache.end())
        found = cache.emplace(text, std::regex(text)).first;
    return found->second;
}
std::string trim(const std::string& value) {
    auto first = value.find_first_not_of(" \t\r\n");
    return first == std::string::npos ? ""
                                      : value.substr(first, value.find_last_not_of(" \t\r\n") - first + 1);
}
std::string expression(std::string value) {
    for (auto [from, to] : {std::pair{"True", "true"}, {"False", "false"}, {"and", "&&"}, {"or", "||"}})
        value = std::regex_replace(value, pattern(std::string("\\b") + from + "\\b"), to);
    // @ is Python's matrix multiplication operator; the typed AST lowers it to mul().
    std::replace(value.begin(), value.end(), '@', '*');
    return value;
}
} // namespace
std::string normalizePython(const std::string& source, const std::string& file, bool allowDeprecatedSyntax) {
    static const std::regex python(
        R"((^|\n)[ \t]*(def[ \t]+|class[ \t]+[A-Za-z_][A-Za-z_0-9]*[ \t]*:|(?:shader|module)[ \t]+[A-Za-z_][A-Za-z_0-9]*[ \t]*\r?(?:\n|$)))");
    if (!std::regex_search(source, python))
        return source;
    struct Block {
        int indent, body = -1;
        std::string close;
        bool type;
    };
    std::vector<Block> blocks;
    std::istringstream input(source);
    std::string output, physical, logical, decorator;
    int balance = 0, indent = 0;
    std::size_t line = 0, start = 0, continuation = 0;
    auto fail = [&](const std::string& message) {
        throw CompileError({file, message, {start, std::size_t(indent + 1)}});
    };
    while (std::getline(input, physical)) {
        ++line;
        if (physical.find('\t') != std::string::npos) {
            start = line;
            fail("Use spaces for indentation");
        }
        bool quoted = false, escaped = false;
        std::string clean;
        for (char c : physical) {
            if (!quoted && c == '#')
                break;
            clean += c;
            if (quoted && escaped) {
                escaped = false;
                continue;
            }
            if (quoted && c == '\\') {
                escaped = true;
                continue;
            }
            if (c == '"')
                quoted = !quoted;
            if (!quoted) {
                if (c == '(' || c == '[')
                    ++balance;
                if (c == ')' || c == ']')
                    --balance;
            }
        }
        if (logical.empty()) {
            indent =
                int(clean.find_first_not_of(' ') == std::string::npos ? 0 : clean.find_first_not_of(' '));
            start = line;
        } else
            ++continuation;
        logical += (logical.empty() ? "" : " ") + trim(clean);
        if (balance > 0)
            continue;
        if (balance < 0)
            fail("Unmatched closing parenthesis or bracket");
        auto text = trim(logical);
        logical.clear();
        if (text.empty()) {
            output += '\n';
            continue;
        }
        std::string prefix;
        while (!blocks.empty() && indent <= blocks.back().indent) {
            if (blocks.back().body < 0)
                fail("Expected an indented block (use pass for an empty block)");
            prefix += blocks.back().close + " ";
            blocks.pop_back();
        }
        if (blocks.empty()) {
            if (indent)
                fail("Unexpected indentation");
        } else {
            if (blocks.back().body < 0)
                blocks.back().body = indent;
            if (indent != blocks.back().body)
                fail("Indentation does not match an enclosing block");
        }
        std::smatch match;
        bool opens = false, typeBlock = false;
        std::string close = "}", converted;
        if (text.starts_with("@") || text.starts_with("workgroup(")) {
            if (!decorator.empty())
                fail("Only one workgroup decorator is supported");
            if (!text.starts_with("@workgroup(") && !text.starts_with("workgroup("))
                fail("Unknown decorator; use workgroup(x, y, z)");
            if (text.starts_with("@") && !allowDeprecatedSyntax)
                fail("USL-E-DEPRECATED: Deprecated syntax '@workgroup'; use workgroup(x, y, z)");
            decorator = text;
            output += prefix + '\n';
            continue;
        }
        if (std::regex_match(text, match, pattern(R"((shader|module)\s+(\w+))")))
            converted = text + ";";
        else if (std::regex_match(text, match, pattern(R"usl(import\s+"([^"\r\n]+)"(?:\s+as\s+\w+)?)usl")))
            converted = text + ";";
        else if (std::regex_match(text, match, pattern(R"(import\s+(\w+(?:\.\w+)*))"))) {
            auto path = match[1].str();
            std::replace(path.begin(), path.end(), '.', '/');
            converted = "import \"" + path + ".usl\";";
        } else if (std::regex_match(text, match, pattern(R"((class|struct)\s+(\w+)\s*:)"))) {
            converted = match[1].str() + " " + match[2].str() + " {";
            opens = typeBlock = true;
            close = "};";
        } else if (std::regex_match(text, match,
                                    pattern(R"(uniform\s+(\w+)\s*\(\s*(?:binding\s*=\s*)?((?:BINDING_)?\d+)\s*\)\s*:)"))) {
            if (!allowDeprecatedSyntax && std::regex_search(text, pattern(R"(\bbinding\s*=)")))
                fail("USL-E-DEPRECATED: Deprecated syntax 'binding='; use (BINDING_n)");
            converted = "uniform " + match[1].str() + "(" + match[2].str() + ") {";
            opens = typeBlock = true;
            close = "};";
        } else if (
            std::regex_match(
                text, match,
                pattern(
                    R"((texture2D|sampler|(?:storage|rwstorage|input|buffer)<\s*(?:\w+::)*\w+(?:\[\])?\s*>)\s+(\w+)\s*\(\s*(?:binding\s*=\s*)?((?:BINDING_)?\d+)\s*\))"))) {
            if (!allowDeprecatedSyntax && std::regex_search(text, pattern(R"(\bbinding\s*=)")))
                fail("USL-E-DEPRECATED: Deprecated syntax 'binding='; use (BINDING_n)");
            converted = match[1].str() + " " + match[2].str() + "(" + match[3].str() + ");";
        } else if (std::regex_match(text, match,
                                    pattern(R"(def\s+(\w+)\s*\((.*)\)\s*(?:->\s*((?:\w+::)*\w+))?\s*:)"))) {
            auto name = match[1].str(), params = match[2].str(), result = match[3].str();
            converted = (result.empty() || result == "None" ? "void" : result) + " " + name + "(";
            std::istringstream arguments(params);
            std::string param;
            bool first = true, seenSelf = false;
            while (std::getline(arguments, param, ',')) {
                param = trim(param);
                if (param.empty())
                    continue;
                if (param == "self") {
                    if (blocks.empty() || !blocks.back().type || !first || seenSelf)
                        fail("self must be the first class method parameter");
                    seenSelf = true;
                    continue;
                }
                std::smatch p;
                if (!std::regex_match(param, p, pattern(R"((\w+)\s*:\s*((?:\w+::)*\w+)(\s*(?:@\w+(?:\([^)]*\))?|\(\w+\)))?)")))
                    fail("Function parameters need type hints: name: type");
                converted += (first ? "" : ", ") + p[2].str() + " " + p[1].str() + p[3].str();
                first = false;
            }
            converted += ")" + (decorator.empty() ? "" : " " + decorator) + " {";
            decorator.clear();
            opens = true;
        } else if (std::regex_match(text, match, pattern(R"((if|elif|while)\s+(.+)\s*:)"))) {
            converted =
                (match[1] == "elif" ? "else if" : match[1].str()) + " (" + expression(trim(match[2])) + ") {";
            opens = true;
        } else if (text == "else:") {
            converted = "else {";
            opens = true;
        } else if (std::regex_match(text, match, pattern(R"(for\s+(\w+)\s+in\s+range\((.*)\)\s*:)"))) {
            std::vector<std::string> args;
            std::istringstream range(match[2]);
            std::string arg;
            while (std::getline(range, arg, ','))
                args.push_back(trim(arg));
            if (args.empty() || args.size() > 3)
                fail("range expects stop, start/stop, or start/stop/step");
            auto begin = args.size() == 1 ? "0" : args[0], end = args.size() == 1 ? args[0] : args[1];
            int step = 1;
            if (args.size() == 3) {
                if (!std::regex_match(args[2], pattern(R"(-?\d{1,8})")))
                    fail("range step must be a nonzero integer constant");
                step = std::stoi(args[2]);
                if (!step)
                    fail("range step cannot be zero");
            }
            auto variable = match[1].str();
            converted = "for (int " + variable + " = " + expression(begin) + "; " + variable +
                        (step > 0 ? " < " : " > ") + expression(end) + "; " + variable +
                        " += " + std::to_string(step) + ") {";
            opens = true;
        } else if (std::regex_match(
                       text, match,
                       pattern(R"((\w+)\s*:\s*((?:\w+::)*\w+)(\[\d+\])?\s*((?:@\w+(?:\([^)]*\))?|\(\w+\)))?(?:\s*=\s*(.+))?)"))) {
            converted = match[2].str() + " " + match[1].str() + match[3].str() + " " + match[4].str();
            if (match[5].matched)
                converted += " = " + expression(match[5]);
            converted += ";";
        } else if (text == "pass")
            converted = "";
        else {
            if (text.ends_with(":"))
                fail("Unsupported block syntax");
            converted = expression(text) + ";";
        }
        if (!decorator.empty())
            fail("A workgroup decorator must precede a function");
        output += prefix + converted + '\n';
        output.append(continuation, '\n');
        continuation = 0;
        if (opens)
            blocks.push_back({indent, -1, close, typeBlock});
    }
    if (balance || !logical.empty()) {
        start = line;
        fail("Unterminated parenthesized expression");
    }
    if (!decorator.empty()) {
        start = line;
        fail("A workgroup decorator must precede a function");
    }
    while (!blocks.empty()) {
        if (blocks.back().body < 0) {
            start = line;
            fail("Expected an indented block");
        }
        output += blocks.back().close + " ";
        blocks.pop_back();
    }
    return output;
}
} // namespace usl::detail
