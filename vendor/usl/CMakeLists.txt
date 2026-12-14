cmake_minimum_required(VERSION 3.24)
project(USL VERSION 0.1.0 LANGUAGES CXX)
set(CMAKE_CXX_EXTENSIONS OFF)
option(USL_BUILD_TESTS "Build language tests" ON)
add_library(USL STATIC src/Compiler.cpp src/PythonSyntax.cpp)
add_library(usl::USL ALIAS USL)
target_compile_features(USL PUBLIC cxx_std_20)
set_target_properties(USL PROPERTIES POSITION_INDEPENDENT_CODE ON)
include(GNUInstallDirs)
include(CMakePackageConfigHelpers)
target_include_directories(USL PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)
if(EMSCRIPTEN)
    add_executable(usl_web src/WebCompiler.cpp)
    target_link_libraries(usl_web PRIVATE USL)
    target_link_options(usl_web PRIVATE
        "-sMODULARIZE=1" "-sEXPORT_NAME=createUSL"
        "-sALLOW_MEMORY_GROWTH=1" "-sSTACK_SIZE=2097152" "-sENVIRONMENT=web,worker"
        "-sFORCE_FILESYSTEM=1"
        "-sEXPORTED_RUNTIME_METHODS=['cwrap','FS']"
        "-sDISABLE_EXCEPTION_CATCHING=0")
    target_compile_options(USL PRIVATE -fexceptions)
    target_compile_options(usl_web PRIVATE -fexceptions)
    set_target_properties(usl_web PROPERTIES OUTPUT_NAME usl SUFFIX ".js")
    return()
endif()
add_executable(uslc src/Main.cpp)
target_link_libraries(uslc PRIVATE USL ${CMAKE_DL_LIBS})
add_library(USLBackendHLSL SHARED src/PluginHLSL.cpp)
target_link_libraries(USLBackendHLSL PRIVATE USL)
if(USL_BUILD_TESTS)
    enable_testing()
    add_executable(USLTests tests/CompilerTests.cpp)
    target_link_libraries(USLTests PRIVATE USL)
    add_test(NAME USLLanguage COMMAND USLTests)
    add_executable(USLImportTests tests/ImportTests.cpp)
    target_link_libraries(USLImportTests PRIVATE USL)
    add_test(NAME USLImports COMMAND USLImportTests)
endif()

install(TARGETS USL uslc USLBackendHLSL EXPORT USLTargets
    RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}
    LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
    ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(DIRECTORY include/ DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(EXPORT USLTargets NAMESPACE usl:: DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/USL)
configure_package_config_file(cmake/USLConfig.cmake.in ${CMAKE_CURRENT_BINARY_DIR}/USLConfig.cmake
    INSTALL_DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/USL)
write_basic_package_version_file(${CMAKE_CURRENT_BINARY_DIR}/USLConfigVersion.cmake
    VERSION ${PROJECT_VERSION} COMPATIBILITY SameMajorVersion)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/USLConfig.cmake ${CMAKE_CURRENT_BINARY_DIR}/USLConfigVersion.cmake
    DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/USL)
