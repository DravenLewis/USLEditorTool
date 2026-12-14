#pragma once
#include <cstdint>
#include <functional>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace usl {
enum class Stage { Vertex, Fragment, Compute };
enum class ResourceKind { Uniform, Storage, ReadWriteStorage, Texture2D, Sampler };
enum class ModuleKind { Shader, Helper };
struct SourceFile {
    std::string text, path;
};
using ImportResolver = std::function<SourceFile(const std::string& request, const std::string& importer)>;
struct Location {
    std::size_t line = 1, column = 1;
};
struct Diagnostic {
    std::string file, message;
    Location location;
};
class CompileError : public std::runtime_error {
  public:
    Diagnostic diagnostic;
    explicit CompileError(Diagnostic);
};
struct Field {
    std::string type, name, semantic;
    int location = -1;
    unsigned arraySize = 0;
};
struct Resource {
    ResourceKind kind;
    std::string name, elementType;
    unsigned binding = 0;
    std::vector<Field> fields;
    std::string file;
    Location location;
};
struct Entry {
    Stage stage;
    std::string name, inputType, outputType;
    unsigned groupX = 1, groupY = 1, groupZ = 1;
};
namespace detail {
struct Module;
}
class Module {
  public:
    const std::vector<Resource>& resources() const;
    const std::vector<Entry>& entries() const;
    std::vector<Field> vertexInputs() const;
    std::string reflectionJSON() const;
    const std::string& source() const;
    const std::string& file() const;
    ModuleKind kind() const;
    const std::string& name() const;
    const std::vector<SourceFile>& sources() const;

  private:
    std::shared_ptr<const detail::Module> data_;
    explicit Module(std::shared_ptr<const detail::Module>);
    friend class Compiler;
};
// Limits are exclusive slot counts, supplied by the consuming graphics backend.
// The defaults preserve the original USL validation limits; they are not GPU detection.
struct TargetLimits {
    unsigned resourceBindings = 32;
    unsigned interfaceLocations = 32;
    unsigned uniformBindings = 32;
    unsigned textureBindings = 32;
    unsigned samplerBindings = 32;
    unsigned storageBindings = 32;
    unsigned writableStorageBindings = 32;
};
// Lexer -> AST -> semantic/type validation -> target emitter. No graphics/engine dependency.
class Compiler {
    TargetLimits limits_;
    bool allowDeprecatedSyntax_ = false;
  public:
    Compiler() = default;
    explicit Compiler(TargetLimits limits, bool allowDeprecatedSyntax = false)
        : limits_(limits), allowDeprecatedSyntax_(allowDeprecatedSyntax) {}
    Module parse(const std::string& source, const std::string& file = "<memory>", ImportResolver = {}) const;
    Module load(const std::string& file, const std::vector<std::string>& includeDirectories = {}) const;
    std::string hlsl(const Module&, Stage) const;
    // WebGL 2 / GLSL ES 3.00 graphics target. Unsupported GPU features fail explicitly.
    std::string glsl(const Module&, Stage) const;
};
const char* stageName(Stage);
} // namespace usl
