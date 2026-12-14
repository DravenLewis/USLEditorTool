# USLCompiler

USL is a C++20 shader compiler with Python-style syntax: typed functions, indentation,
value classes, imports, vertex/fragment/compute entry points and checked GPU expressions.
It builds independently of Ignis, Qt, SDL and graphics SDKs.

The compiler resolves imports, checks types and emits HLSL plus reflection. DXC and
SPIRV-Cross can turn that HLSL into DXIL, SPIR-V and GLSL. This repository contains
the static library, public C++ headers, `uslc`, the versioned backend plugin ABI,
the HLSL backend plugin, examples and tests.

## Build and test

Requires CMake 3.24+, a C++20 compiler and a build tool such as Ninja.

```sh
git clone https://github.com/DravenLewis/USLCompiler.git
cd USLCompiler
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build
ctest --test-dir build --output-on-failure
```

On Windows executables end in `.exe` and the backend plugin is a `.dll`.

```sh
build/uslc examples/textured.usl --stage vert -o build/vertex.hlsl
build/uslc examples/common/color.usl --check --reflection build/helper.json
```

The CLI also accepts `--stage frag|compute`, `-I` / `--include`, and
`--backend <plugin>`. `USLBackendHLSL` uses the same compiler as the built-in emitter.
`tests/ToolchainTests.py` optionally tests DXC/SPIRV-Cross and a consuming engine's
shader cooker; its tool paths are explicit command-line arguments.

## Consume the library

Use this repository as a Git submodule and link `usl::USL`:

```cmake
set(USL_BUILD_TESTS OFF CACHE BOOL "" FORCE)
add_subdirectory(lib/usl)
target_link_libraries(MyApplication PRIVATE usl::USL)
```

Alternatively install a build and use `find_package(USL CONFIG REQUIRED)`:

```sh
cmake --install build --prefix install
```

Public headers are `include/usl/usl.h` and `include/usl/plugin.h`. The installed
package exports `usl::USL`; the CLI and backend plugin are installed too.

```cpp
#include <usl/usl.h>
usl::Compiler compiler;
auto program = compiler.load("shader.usl");
auto hlsl = compiler.hlsl(program, usl::Stage::Fragment);
auto reflection = program.reflectionJSON();
```

See [the language and API guide](docs/language.md) and [examples](examples/).
The compiler accepts a statically typed subset of Python-style syntax; shader
source is parsed as data and is never executed as Python.

## Repository boundaries

- Ignis consumes this repository at `lib/usl`, preserving its library/header paths.
- [USLEditorTool](https://github.com/DravenLewis/USLEditorTool) consumes this same
  repository as its own `lib/usl` submodule.
- The editor application, node designer, renderer bridge and editor assets are
  maintained in USLEditorTool, outside the compiler source tree.
- Local VS Code extension files under `editors/` and `.vscode/` are ignored and
  are not required to compile or use USL.

## USL 2 development syntax

Interface fields use `position: vec4(POSITION)` and `uv: vec2(LOCATION_0)`.
Legacy annotations and resource declarations report `USL-E-DEPRECATED` by default.
The built-in CLI supports `--allow-deprecated` to compile older assets explicitly.
