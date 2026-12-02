# Optional native Core bridge, built by the consuming Ignis project.
add_library(IgnisViewport SHARED "${IGNIS_USL_EDITOR_SOURCE}/native/ViewportBridge.cpp")
set_target_properties(IgnisViewport PROPERTIES PREFIX "")
target_link_libraries(IgnisViewport PRIVATE IgnisCore)
if(MINGW)
    get_filename_component(compiler_bin "${CMAKE_CXX_COMPILER}" DIRECTORY)
    foreach(runtime libgcc_s_seh-1.dll libstdc++-6.dll libwinpthread-1.dll)
        set(runtime_path "${compiler_bin}/${runtime}")
        if(EXISTS "${runtime_path}")
            add_custom_command(TARGET IgnisViewport POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different "${runtime_path}" "$<TARGET_FILE_DIR:IgnisViewport>")
        endif()
    endforeach()
endif()
add_dependencies(IgnisViewport IgnisShaders IgnisResources)
add_dependencies(IgnisEditor IgnisViewport)
if(WIN32)
    add_custom_target(USLEditorPackage
        COMMAND "${Python3_EXECUTABLE}" "${IGNIS_USL_EDITOR_SOURCE}/tools/package_usl_editor.py"
            --engine-root "${CMAKE_SOURCE_DIR}" --build-dir "${CMAKE_BINARY_DIR}" --output-dir "${CMAKE_SOURCE_DIR}/tools/usleditor" --skip-build
        DEPENDS IgnisViewport IgnisRuntime USLBackendHLSL
        WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}" USES_TERMINAL VERBATIM)
endif()
