# USLEditorTool

A standalone USL code and material editor with a visual node designer, typed graph
connections, source navigation, reusable custom nodes and live GPU previews.

The compiler is a pinned Git submodule from
[USLCompiler](https://github.com/DravenLewis/USLCompiler) at `lib/usl`. Language-service
JavaScript and snippets live in `language/`; the VS Code extension is not a dependency.

## Checkout

```sh
git clone --recurse-submodules https://github.com/DravenLewis/USLEditorTool.git
cd USLEditorTool
```

For an existing checkout run `git submodule update --init --recursive`. Access to
both private GitHub repositories is required.

## Run from source

Requires Python 3.13 and the pinned PySide6 dependency. GPU previews use the Ignis
Core renderer through the bridge in `native/ViewportBridge.cpp`. An Ignis checkout
with its native dependencies is needed to build that runtime. The compiler itself
remains independent of Ignis.

```sh
python tools/configure.py --ignis-root "../Project Ignis" --build-dir "../Project Ignis/build/Release"
python tools/setup_graph_editor.py
cmake -S lib/usl -B build/compiler -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/compiler
python USLEditor.py --build-dir "../Project Ignis/build/Release"
```

Configure Ignis with `-DIGNIS_USL_EDITOR_SOURCE=<this checkout>` and build
`IgnisViewport` and `IgnisRuntime`. `cmake/IgnisViewport.cmake` supplies the bridge
target; `cmake/IgnisIntegration.cmake` supplies optional integration tests. Ignis
can build without the editor source checkout.

`tools/configure.py` writes ignored local paths to `.tools/engine.json`. They are
not committed. `USL_EDITOR_TOOLS_ROOT` and `USL_EDITOR_BUILD_DIR` can override the
toolchain/runtime locations. Source launches prefer the compiler in `build/compiler`;
`USL_EDITOR_COMPILER_BUILD` can select a different build of the pinned dependency.
Ignis integration can fall back to the consuming engine's compiler build. Assets, built-in nodes, example materials and shaders
belong to this repository under `assets/res`.

## Build the portable editor

```sh
python tools/package_usl_editor.py --engine-root "../Project Ignis" --build-dir "../Project Ignis/build/Release" --output-dir "../Project Ignis/tools/usleditor"
```

The package builds its compiler from the `lib/usl` GitHub dependency, includes
Python, Qt, shader tools and the native runtime, and verifies a relocated copy on
the configured OpenGL/Vulkan/D3D12 backends. No global Python installation is
needed to use the packaged editor. Keep `USLEditor.exe` and `_internal` together.

Ignis uses the built application from `tools/usleditor/`. Ignis's entire `tools/`
folder is ignored; source code and build scripts stay in their owning repositories.
Settings and custom nodes remain under `%LOCALAPPDATA%/Ignis/USLEditor` across
application upgrades.

## Node authoring

Choose **New > Custom node** or **Graph > Create custom node**. Configure metadata,
colors, typed inputs/defaults and outputs using the form. Internal nodes can call
other custom or built-in nodes and expose their results. Saving generates imports,
arguments, returns and `@node`, then checks the USL in the background.

Use **Edit node interface** from a node header, palette card, Inspector or code
toolbar to change an existing definition. Handwritten implementations are preserved;
compatible renamed/reordered sockets keep their material connections. Undo/redo
restores definitions, generated callers and the current material together.

See [the editor guide](docs/editor-guide.md), [material authoring](docs/material-studio.md)
and [built-in node provenance/licenses](assets/res/usl/nodes/README.md).

## Tests

Run an individual integration test against a native runtime build:

```sh
python tests/NodeDesignerTests.py --build-dir "../Project Ignis/build/Release" --backend OpenGL
```

The optional Ignis CTest integration registers the full editor, material, shader
and backend suite. Packaging separately verifies the frozen application after
relocation, with the development tools removed from PATH.
