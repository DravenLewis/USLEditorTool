#include <usl/usl.h>
#include <usl/plugin.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <dlfcn.h>
#endif
namespace {
void write(const std::string& name, const std::string& data) {
    std::filesystem::path path(name);
    if (path.has_parent_path())
        std::filesystem::create_directories(path.parent_path());
    std::ofstream stream(path, std::ios::binary);
    if (!stream || !stream.write(data.data(), std::streamsize(data.size())))
        throw std::runtime_error("Cannot write " + name);
}
struct Plugin {
#if defined(_WIN32)
    HMODULE handle = nullptr;
    ~Plugin() {
        if (handle)
            FreeLibrary(handle);
    }
#else
    void* handle = nullptr;
    ~Plugin() {
        if (handle)
            dlclose(handle);
    }
#endif
    const USLBackendV2* load(const std::string& path) {
#if defined(_WIN32)
        handle = LoadLibraryW(std::filesystem::absolute(path).wstring().c_str());
        auto entry =
            handle ? reinterpret_cast<USLBackendEntry>(GetProcAddress(handle, "usl_backend_v2")) : nullptr;
#else
        handle = dlopen(std::filesystem::absolute(path).c_str(), RTLD_NOW | RTLD_LOCAL);
        auto entry = handle ? reinterpret_cast<USLBackendEntry>(dlsym(handle, "usl_backend_v2")) : nullptr;
#endif
        if (!entry)
            throw std::runtime_error("Cannot load USL backend: " + path);
        auto* api = entry();
        if (!api || api->abi_version != USL_BACKEND_ABI_VERSION || !api->name || !api->target ||
            !api->compile)
            throw std::runtime_error("Incompatible USL backend ABI");
        return api;
    }
};
} // namespace
int main(int argc, char** argv) {
    try {
        std::string sourcePath, output, reflection, plugin;
        usl::Stage stage = usl::Stage::Vertex;
        bool check = false, allowDeprecated = false, glsl = false;
        std::vector<std::string> includes;
        for (int i = 1; i < argc; ++i) {
            std::string arg = argv[i];
            auto value = [&]() {
                if (++i >= argc)
                    throw std::runtime_error("Missing value for " + arg);
                return std::string(argv[i]);
            };
            if (arg == "--check")
                check = true;
            else if (arg == "--glsl")
                glsl = true;
            else if (arg == "--allow-deprecated")
                allowDeprecated = true;
            else if (arg == "-I" || arg == "--include")
                includes.push_back(value());
            else if (arg == "--stage") {
                auto s = value();
                if (s == "vert")
                    stage = usl::Stage::Vertex;
                else if (s == "frag")
                    stage = usl::Stage::Fragment;
                else if (s == "compute")
                    stage = usl::Stage::Compute;
                else
                    throw std::runtime_error("Unknown stage: " + s);
            } else if (arg == "-o" || arg == "--output")
                output = value();
            else if (arg == "--reflection")
                reflection = value();
            else if (arg == "--backend")
                plugin = value();
            else if (arg.starts_with("-"))
                throw std::runtime_error("Unknown argument: " + arg);
            else if (sourcePath.empty())
                sourcePath = arg;
            else
                throw std::runtime_error("Only one source file is accepted");
        }
        if (sourcePath.empty() || (!check && output.empty()))
            throw std::runtime_error("Usage: uslc source.usl --stage vert|frag|compute -o output.hlsl "
                                     "[--reflection output.json] [--backend module.dll] [--allow-deprecated] [--glsl]");
        if (glsl && !plugin.empty())
            throw std::runtime_error("--glsl selects the built-in GLSL backend");
        if (allowDeprecated && !plugin.empty())
            throw std::runtime_error("--allow-deprecated is not supported with backend ABI v2; use the built-in backend");
        usl::Compiler compiler(usl::TargetLimits{}, allowDeprecated);
        auto module = compiler.load(sourcePath, includes);
        if (check) {
            if (!reflection.empty())
                write(reflection, module.reflectionJSON());
            return 0;
        }
        std::string result;
        if (plugin.empty())
            result = glsl ? compiler.glsl(module, stage) : compiler.hlsl(module, stage);
        else {
            Plugin loaded;
            auto* backend = loaded.load(plugin);
            struct Output {
                std::string source, error;
            } sink;
            auto out = [](void* user, const char* data, size_t count) {
                static_cast<Output*>(user)->source.append(data, count);
            };
            auto err = [](void* user, const char* data, size_t count) {
                static_cast<Output*>(user)->error.append(data, count);
            };
            struct Snapshot {
                const usl::Module* module;
                const std::vector<std::string>* includes;
            } snapshot{&module, &includes};
            auto resolve = [](void* user, const char* request, const char* importer, USLWrite contents,
                              USLWrite identity, USLWrite diagnostic, void* sink) -> int {
                try {
                    auto& snapshot = *static_cast<Snapshot*>(user);
                    std::vector<std::filesystem::path> candidates{
                        std::filesystem::path(importer).parent_path() / request};
                    for (auto& path : *snapshot.includes)
                        candidates.push_back(std::filesystem::path(path) / request);
                    for (auto& path : candidates) {
                        auto canonical = std::filesystem::weakly_canonical(path);
                        for (auto& source : snapshot.module->sources())
                            if (std::error_code ignored;
                                std::filesystem::equivalent(canonical, source.path, ignored)) {
                                contents(sink, source.text.data(), source.text.size());
                                identity(sink, source.path.data(), source.path.size());
                                return 0;
                            }
                    }
                    throw std::runtime_error(std::string("Import missing from source snapshot: ") + request);
                } catch (const std::exception& error) {
                    diagnostic(sink, error.what(), std::char_traits<char>::length(error.what()));
                    return 1;
                }
            };
            auto source = module.source();
            if (backend->compile(source.data(), source.size(), module.file().c_str(), std::uint32_t(stage),
                                 resolve, &snapshot, out, err, &sink) != 0)
                throw std::runtime_error(sink.error.empty() ? "Backend compilation failed" : sink.error);
            result = std::move(sink.source);
        }
        write(output, result);
        if (!reflection.empty())
            write(reflection, module.reflectionJSON());
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
