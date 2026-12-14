#include <usl/usl.h>
#include <emscripten/emscripten.h>
#include <string>

// Strings are copied by cwrap on return. Use one module instance per worker.
namespace { std::string response, error; }
extern "C" {
EMSCRIPTEN_KEEPALIVE const char* usl_web_compile(const char* path, int stage, unsigned bindingLimit, int allowDeprecated) {
    response.clear();
    error.clear();
    try {
        usl::TargetLimits limits;
        limits.resourceBindings = bindingLimit;
        usl::Compiler compiler(limits, allowDeprecated != 0);
        auto module = compiler.load(path);
        if (stage < 0 || stage > 2)
            throw std::runtime_error("Invalid shader stage");
        response = compiler.hlsl(module, static_cast<usl::Stage>(stage));
    } catch (const std::exception& e) {
        error = e.what();
    }
    return response.c_str();
}
EMSCRIPTEN_KEEPALIVE const char* usl_web_compile_glsl(const char* path, int stage, unsigned bindingLimit, int allowDeprecated) {
    response.clear();
    error.clear();
    try {
        usl::TargetLimits limits;
        limits.resourceBindings = bindingLimit;
        usl::Compiler compiler(limits, allowDeprecated != 0);
        if (stage < 0 || stage > 2)
            throw std::runtime_error("Invalid shader stage");
        response = compiler.glsl(compiler.load(path), static_cast<usl::Stage>(stage));
    } catch (const std::exception& e) {
        error = e.what();
    }
    return response.c_str();
}
EMSCRIPTEN_KEEPALIVE const char* usl_web_error() { return error.c_str(); }
}
int main() { return 0; }
