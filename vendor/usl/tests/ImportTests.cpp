#include <usl/usl.h>
#include <filesystem>
#include <iostream>
#include <map>
#include <stdexcept>
void require(bool value, const char* message) {
    if (!value)
        throw std::runtime_error(message);
}
template <class F> void rejects(F action, const std::string& message, const std::string& file = "") {
    try {
        action();
    } catch (const usl::CompileError& error) {
        require(error.diagnostic.message.find(message) != std::string::npos, error.what());
        if (!file.empty())
            require(error.diagnostic.file == file, "Imported diagnostic lost its source file");
        return;
    }
    throw std::runtime_error("Expected rejection: " + message);
}
int main() {
    try {
        usl::Compiler compiler(usl::TargetLimits{}, true);
        std::map<std::string, std::string> files{{"virtual/common.usl", R"(module Common
class Scale:
    amount: float

    def apply(self, value: float) -> float:
        return value * self.amount
)"},
                                                 {"virtual/a.usl", "module A\nimport common\n"},
                                                 {"virtual/b.usl", "module B\nimport common\n"}};
        auto resolve = [&](const std::string& request, const std::string& importer) {
            auto path =
                (std::filesystem::path(importer).parent_path() / request).lexically_normal().generic_string();
            if (!files.contains(path))
                throw std::runtime_error("Missing test import " + path);
            return usl::SourceFile{files.at(path), path};
        };
        const std::string root = R"(shader Main
import a
import "b.usl"

class Pixel:
    position: vec4 @position

def frag(input: Pixel) -> vec4:
    scale = Scale(0.5)
    value: float = scale.apply(2.0)
    for i in range(3, 0, -1):
        value += 0.1
    if value > 1.0 and not value == 0.0:
        return vec4(value)
    elif value < 0.0:
        return vec4(0.0)
    else:
        return vec4(1.0)
)";
        auto module = compiler.parse(root, "virtual/main.usl", resolve);
        require(module.sources().size() == 4, "Diamond imports were not deduplicated");
        require(module.name() == "Main" && module.kind() == usl::ModuleKind::Shader, "Shader header missing");
        auto hlsl = compiler.hlsl(module, usl::Stage::Fragment);
        require(hlsl.find("usl_method_Scale_apply(scale, 2.0)") != std::string::npos,
                "Class method was not lowered with its receiver");
        require(hlsl.find("i += (-1)") != std::string::npos && hlsl.find("i > 0") != std::string::npos,
                "Descending range was not lowered correctly");
        auto helper = compiler.parse(files.at("virtual/common.usl"), "virtual/common.usl");
        require(helper.entries().empty() && helper.kind() == usl::ModuleKind::Helper,
                "A helper requires render stages");
        rejects([&] { compiler.hlsl(helper, usl::Stage::Fragment); }, "Missing frag");
        rejects([&] { compiler.parse(root, "virtual/main.usl"); }, "Imports need");
        files["virtual/common.usl"] = "module Common\nimport a\n";
        rejects([&] { compiler.parse(root, "virtual/main.usl", resolve); }, "Import cycle");
        files["virtual/common.usl"] = "shader Wrong\n";
        rejects([&] { compiler.parse(root, "virtual/main.usl", resolve); },
                "Imported files must start with module");
        files["virtual/common.usl"] = "module Bad\ndef vert(input: Missing) -> Missing:\n    return input\n";
        rejects([&] { compiler.parse(root, "virtual/main.usl", resolve); }, "cannot define render stages",
                "virtual/common.usl");
        files["virtual/common.usl"] =
            "module Bad\ndef broken(value: float) -> float:\n    return missing(value)\n";
        rejects([&] { compiler.parse(root, "virtual/main.usl", resolve); }, "Unknown function",
                "virtual/common.usl");
        rejects(
            [&] {
                compiler.parse("module Bad\nclass Value:\n    x: float\n    def set(self, x: float):\n       "
                               " self.x = x\n");
            },
            "read-only");
        rejects(
            [&] {
                compiler.parse("module Bad\ndef bad(x: float) -> float:\n  value = x\n   return value\n");
            },
            "Indentation");
        rejects(
            [&] {
                compiler.parse("module Bad\ndef bad(x: float) -> float:\n    for i in range(0, 3, 0):\n      "
                               "  pass\n    return x\n");
            },
            "cannot be zero");
        rejects(
            [&] { compiler.parse("struct Pixel{vec4 p @position;};vec4 frag(Pixel p){return vec4(1..2);}"); },
            "Invalid floating");
        rejects([&] { compiler.parse("module Bad\nclass Value:\n    x: vec999\n"); }, "Unknown field");
        files["virtual/red.usl"] = "module Red\ndef tint(value: vec4) -> vec4:\n    return value\n";
        files["virtual/blue.usl"] = "module Blue\ndef tint(value: vec4) -> vec4:\n    return value * 0.5\n";
        auto aliased = compiler.parse(R"(shader Aliases
import "red.usl" as Red
import "blue.usl" as Blue
class Pixel:
    position: vec4 @position
def frag(p: Pixel) -> vec4:
    return Red::tint(Blue::tint(vec4(1.0)))
)", "virtual/main.usl", resolve);
        auto namespaced = compiler.hlsl(aliased, usl::Stage::Fragment);
        require(namespaced.find("usl_module_1_tint") != std::string::npos &&
                namespaced.find("usl_module_2_tint") != std::string::npos,
                "Aliased module functions were not isolated");
        rejects([&] {
            compiler.parse("module M\nimport \"red.usl\" as Color\nimport \"blue.usl\" as Color\n",
                           "virtual/main.usl", resolve);
        }, "Duplicate import alias");
        std::cout << "Python-style syntax, value classes, transitive imports, cycle detection and source "
                     "diagnostics passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
