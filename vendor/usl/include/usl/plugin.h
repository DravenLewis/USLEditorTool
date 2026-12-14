#pragma once
#include <stddef.h>
#include <stdint.h>
#if defined(_WIN32)
#define USL_PLUGIN_EXPORT __declspec(dllexport)
#else
#define USL_PLUGIN_EXPORT __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif
#define USL_BACKEND_ABI_VERSION 2u
typedef void (*USLWrite)(void* user, const char* bytes, size_t count);
/* Resolve from the caller's immutable source snapshot. Return 0 on success. */
typedef int (*USLResolve)(void* user, const char* request, const char* importer, USLWrite contents,
                          USLWrite identity, USLWrite diagnostic, void* output_user);
typedef struct USLBackendV2 {
    uint32_t abi_version;
    const char* name;
    const char* target;
    /* stage: 0=vertex, 1=fragment, 2=compute. Borrowed UTF-8 input, output via callbacks. */
    int (*compile)(const char* source, size_t size, const char* file, uint32_t stage, USLResolve resolve,
                   void* resolve_user, USLWrite output, USLWrite diagnostic, void* user);
} USLBackendV2;
typedef const USLBackendV2* (*USLBackendEntry)(void);
USL_PLUGIN_EXPORT const USLBackendV2* usl_backend_v2(void);
#ifdef __cplusplus
}
#endif
