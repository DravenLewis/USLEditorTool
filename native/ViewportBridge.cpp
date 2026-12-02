// Narrow C ABI for toolkits without a C++ binding. Each device stays on its owning render thread.
#include <Ignis/ShaderViewport.h>
#include <filesystem>
#include <cstring>
#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

#if defined(_WIN32)
#define VIEWPORT_API extern "C" __declspec(dllexport)
#else
#define VIEWPORT_API extern "C" __attribute__((visibility("default")))
#endif
namespace {
thread_local std::string lastError;
struct Viewport {
    std::unique_ptr<Ignis::RenderDevice> device;
    std::unique_ptr<Ignis::ShaderViewport> view;
    std::unique_ptr<Ignis::ShaderViewport> thumbnails;
    std::string resources, thumbnailBundle;
};
Viewport& checkedViewport(void* handle) {
    if (!handle)
        throw std::invalid_argument("Viewport is closed");
    return *static_cast<Viewport*>(handle);
}
template <class F> int guarded(F&& operation) {
    try {
        operation();
        lastError.clear();
        return 1;
    } catch (const std::exception& error) {
        lastError = error.what();
        return 0;
    } catch (...) {
        lastError = "Unknown native viewport error";
        return 0;
    }
}
} // namespace
VIEWPORT_API unsigned ignis_viewport_api_version() {
    return 4;
}
VIEWPORT_API void ignis_viewport_pump(void* handle) {
    if (!handle)
        return;
#if defined(_WIN32)
    // An embedded window must service synchronous parent/docking messages even
    // when no frame is queued. Leave SDL's translated input events for render().
    MSG message;
    while (PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE)) {
        TranslateMessage(&message);
        DispatchMessageW(&message);
    }
#endif
}
VIEWPORT_API void ignis_viewport_idle(void* handle, std::uintptr_t wakeEvent, std::uintptr_t readyEvent) {
#if defined(_WIN32)
    auto wake = reinterpret_cast<HANDLE>(wakeEvent);
    SetEvent(reinterpret_cast<HANDLE>(readyEvent));
    // Stay in native code while idle: Qt can hold Python's GIL during native
    // docking, but this window must still answer cross-thread Windows messages.
    while (MsgWaitForMultipleObjects(1, &wake, FALSE, INFINITE, QS_ALLINPUT) == WAIT_OBJECT_0 + 1)
        ignis_viewport_pump(handle);
#else
    (void)handle;
    (void)wakeEvent;
    (void)readyEvent;
#endif
}
VIEWPORT_API const char* ignis_viewport_error() {
    return lastError.c_str();
}
VIEWPORT_API void* ignis_viewport_create(const char* backend, const char* resources, std::uintptr_t* window) {
    std::unique_ptr<Viewport> viewport;
    if (!guarded([&] {
            if (!backend || !resources || !window)
                throw std::invalid_argument("Invalid viewport creation arguments");
            Ignis::Backend selected;
            std::string name(backend);
            if (name == "OpenGL")
                selected = Ignis::Backend::OpenGL;
            else if (name == "Vulkan")
                selected = Ignis::Backend::Vulkan;
            else if (name == "D3D12")
                selected = Ignis::Backend::D3D12;
            else
                throw std::invalid_argument("Unknown viewport backend");
            viewport = std::make_unique<Viewport>();
            Ignis::DeviceDesc desc{selected, false, true, false};
            desc.profiling = true;
            viewport->device = std::make_unique<Ignis::RenderDevice>(
                desc, Ignis::WindowDesc{"USL Core viewport", {256, 256}, true, true});
            viewport->resources = std::filesystem::absolute(resources).string();
            viewport->view = std::make_unique<Ignis::ShaderViewport>(*viewport->device, viewport->resources);
            *window = viewport->device->window().nativeHandle();
        }))
        return nullptr;
    return viewport.release();
}
VIEWPORT_API void ignis_viewport_destroy(void* handle) {
    delete static_cast<Viewport*>(handle);
}
VIEWPORT_API int ignis_viewport_embed(void* handle, std::uintptr_t parent) {
    return guarded([&] { checkedViewport(handle).device->window().embed(parent); });
}
VIEWPORT_API int ignis_viewport_resize(void* handle, unsigned width, unsigned height) {
    return guarded([&] {
        auto& window = checkedViewport(handle).device->window();
        if (window.logicalSize() != Ignis::Extent{width, height})
            window.resize({width, height});
    });
}
VIEWPORT_API int ignis_viewport_configure(void* handle, const char* bundle, const char* mesh, unsigned mode) {
    return guarded([&] {
        if (!handle || mode > 3)
            throw std::invalid_argument("Invalid viewport configuration");
        checkedViewport(handle).view->configure(bundle, mesh, Ignis::ShaderViewMode(mode));
    });
}
VIEWPORT_API int ignis_viewport_render(void* handle, unsigned width, unsigned height, float* values,
                                       const std::uint8_t* inputs, std::size_t inputSize) {
    return guarded([&] {
        if (!handle || !values)
            throw std::invalid_argument("Invalid viewport frame");
        Ignis::ShaderViewSettings settings{values[0], values[1], values[2], values[3], values[4], values[5]};
        checkedViewport(handle).view->render({width, height}, settings, {inputs, inputSize});
        values[0] = settings.yaw;
        values[1] = settings.pitch;
        values[2] = settings.distance;
    });
}
VIEWPORT_API int ignis_viewport_capture(void* handle, const char* destination) {
    return guarded([&] { Ignis::Assets::writePNG(destination, checkedViewport(handle).view->capture()); });
}
// Isolated editor renderers present a copied image in Qt. No foreign HWND is
// parented to the GUI, so pipeline loading cannot block Qt's window messages.
VIEWPORT_API int ignis_viewport_frame(void* handle, unsigned width, unsigned height, float* values,
                                     const std::uint8_t* inputs, std::size_t inputSize,
                                     std::uint8_t* pixels, std::size_t pixelSize) {
    return guarded([&] {
        if (!values || !pixels || !width || !height || width > 4096 || height > 4096 ||
            pixelSize != std::size_t(width) * height * 4)
            throw std::invalid_argument("Invalid viewport image");
        auto& viewport = checkedViewport(handle);
        Ignis::ShaderViewSettings settings{values[0], values[1], values[2], values[3], values[4], values[5]};
        viewport.view->render({width, height}, settings, {inputs, inputSize}, false, false);
        auto image = viewport.view->capture();
        std::memcpy(pixels, image.pixels.data(), pixelSize);
        values[0] = settings.yaw;
        values[1] = settings.pitch;
        values[2] = settings.distance;
    });
}
VIEWPORT_API int ignis_viewport_stats(void* handle, double* values) {
    return guarded([&] {
        if (!values)
            throw std::invalid_argument("Invalid stats output");
        const auto& stats = checkedViewport(handle).view->stats();
        values[0] = stats.cpuMilliseconds;
        values[1] = stats.gpuMilliseconds;
        values[2] = stats.draws;
        values[3] = stats.triangles;
        values[4] = double(stats.submission);
    });
}
// One cached atlas on the existing device. No second window, per-node device,
// presentation, or input consumption; readback happens only when thumbnails change.
VIEWPORT_API int ignis_viewport_thumbnails(void* handle, const char* bundle, unsigned width, unsigned height,
                                           const std::uint8_t* inputs, std::size_t inputSize,
                                           std::uint8_t* pixels, std::size_t pixelSize) {
    return guarded([&] {
        auto& viewport = checkedViewport(handle);
        if (!bundle || !pixels || !width || !height || width > 2048 || height > 2048 ||
            pixelSize != std::size_t(width) * height * 4)
            throw std::invalid_argument("Invalid thumbnail atlas");
        if (!viewport.thumbnails)
            viewport.thumbnails =
                std::make_unique<Ignis::ShaderViewport>(*viewport.device, viewport.resources);
        if (viewport.thumbnailBundle != bundle) {
            viewport.thumbnails->configure(bundle, "Quad", Ignis::ShaderViewMode::Material);
            viewport.thumbnailBundle = bundle;
        }
        Ignis::ShaderViewSettings settings;
        viewport.thumbnails->render({width, height}, settings, {inputs, inputSize}, false, false);
        auto image = viewport.thumbnails->capture();
        std::memcpy(pixels, image.pixels.data(), pixelSize);
    });
}
