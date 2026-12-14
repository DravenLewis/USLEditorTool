#include <usl/usl.h>
#include <usl/plugin.h>
namespace {
int compile(const char* source, size_t size, const char* file, uint32_t stage, USLResolve resolve,
            void* resolveUser, USLWrite output, USLWrite diagnostic, void* user) {
    try {
        if (!source || !output || stage > 2)
            return 2;
        usl::Compiler compiler;
        usl::ImportResolver resolver;
        if (resolve)
            resolver = [&](const std::string& request, const std::string& importer) {
                struct Result {
                    std::string source, path, error;
                } result;
                auto sourceOut = [](void* user, const char* bytes, size_t count) {
                    static_cast<Result*>(user)->source.append(bytes, count);
                };
                auto pathOut = [](void* user, const char* bytes, size_t count) {
                    static_cast<Result*>(user)->path.append(bytes, count);
                };
                auto errorOut = [](void* user, const char* bytes, size_t count) {
                    static_cast<Result*>(user)->error.append(bytes, count);
                };
                if (resolve(resolveUser, request.c_str(), importer.c_str(), sourceOut, pathOut, errorOut,
                            &result))
                    throw std::runtime_error(result.error.empty() ? "Import resolution failed"
                                                                  : result.error);
                return usl::SourceFile{std::move(result.source), std::move(result.path)};
            };
        auto module = compiler.parse(std::string(source, size), file ? file : "<plugin>", resolver);
        auto result = compiler.hlsl(module, usl::Stage(stage));
        output(user, result.data(), result.size());
        return 0;
    } catch (const std::exception& e) {
        if (diagnostic)
            diagnostic(user, e.what(), std::char_traits<char>::length(e.what()));
        return 1;
    }
}
const USLBackendV2 api{USL_BACKEND_ABI_VERSION, "USL HLSL backend", "hlsl", compile};
} // namespace
extern "C" USL_PLUGIN_EXPORT const USLBackendV2* usl_backend_v2(void) {
    return &api;
}
