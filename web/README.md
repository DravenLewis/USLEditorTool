# USL Studio Web

The browser edition of the desktop USL material and shader editor. Static HTML,
CSS and JavaScript use the native C++ compiler compiled to WebAssembly. No
Node.js runtime, compilation server or repository access token is required.
The deployed site is https://dravenlewis.github.io/USLEditorTool/.

## Build locally

With Emscripten SDK activated, CMake and Ninja available, from the repository root:

```sh
emcmake cmake -S vendor/usl -B build/usl-web -G Ninja -DCMAKE_BUILD_TYPE=Release -DUSL_BUILD_TESTS=OFF
cmake --build build/usl-web --target usl_web
mkdir -p web/compiler
cp build/usl-web/usl.js build/usl-web/usl.wasm web/compiler/
python -m http.server 8000 --directory web
```

Visit http://localhost:8000. The HTTP server serves static files only. WebGL 2
is required for rendering; the HLSL and GLSL compiler can be used independently.
Generated compiler binaries are ignored in Git. GitHub Actions creates them.

## Workspaces

**USL Code:** project file tree, local file open/save, tabs, line numbers, syntax
highlighting, outline, scoped completion, module aliases, find/replace,
indentation, line comments, definition navigation, and clickable compiler
diagnostics. Compile to native HLSL or GLSL ES 3.00. F7 checks code; F5 previews
the active shader. Preview contracts include Surface, Fullscreen, Scene material
and Post-process, with image selection, exposure/vignette/time controls and PNG
capture. A shader with no vertex entry uses a compatible generated vertex stage.
The scene contract uses a browser-native demonstration mesh and uniform setup,
not the desktop Core scene or its complete shadow renderer.

**Material Graph:** typed sockets with drag and click wiring, validation, node
search, undo/redo, selection and group clipboard, zoom/pan, overview navigation,
reroutes, generated USL, named inputs, and image/module resources. Material
documents use the desktop ignis.material v1 and graph v2 schemas. Reference and
Principled samples and the original desktop USL library modules are included.
The Principled surface runs the same GGX/Schlick shader library. Additional
surface programs and multi-output custom functions are read from module
metadata. The preview supports five desktop mesh choices plus Quad; the shader
is compiled by native USL and linked by WebGL 2. Collapsible output thumbnails
are rendered in a shared GPU atlas of up to 64 selected outputs. Layout-only
changes reuse the compiled shader. Last successful render stays visible after
a compilation error.

**Custom nodes:** create/edit module source directly or use the visual designer
for typed port definitions, stable identifiers, display metadata, nested calls,
and output expressions. The designer validates generated source through WASM.
Compatible port edits migrate graph sockets. The original handwritten body is
preserved by a wrapper when the designer edits its interface. Local project
files persist in browser storage.

**Interchange:** open .material documents, relink their image/module dependencies,
export a material with a companion JSON bundle containing referenced resources
and project source, or export plain USL plus compressed layout metadata. Raw
USL graph import reconstructs editable expressions and retains complex
control-flow blocks as source. The tolerant browser importer is not the
desktop Python AST parser; uncommon syntax may remain a source block or require
manual repair. Native desktop rendering and browser rendering are not pixel
identical. Unusual desktop document variants have not all been tested.

## Platform boundary

The browser uses actual compiled GLSL ES, not a JS approximation of shader
expressions. Compute, storage buffers and other GPU operations absent from
WebGL 2 remain HLSL compilation targets, not browser preview targets. D3D12,
Vulkan and desktop Core process/docking integration remain desktop features.
The browser is a static site, not a replacement native GPU engine.
Project files use local storage and images use IndexedDB; export a bundle
before clearing browser data. The compiler rejects deprecated syntax unless
the user explicitly enables compatibility mode.

## Verification and deployment

```sh
pip install playwright
python -m playwright install chromium
python web/tests/browser_smoke.py
python web/tests/browser_smoke.py --wasm
```

CI runs the graph and code workspace tests, compiles the pinned native compiler,
then runs Chromium integration and WebGL readback tests. Only a successful
main build may deploy to Pages. The compiler submodule and the snapshot under
vendor/usl must point to the same source revision. The workflow checks the
snapshot pin against the gitlink. The source files are not published as part of
the compiler artifact; only the generated compiler JavaScript and WASM are.
The repository's Pages source must be GitHub Actions.

## Responsive Studio layout
The browser uses the desktop application's Fusion colors, menu and workspace toolbar, left library, central graph/code, Inspector/Core viewport stack and tabbed output docks. At 900 CSS pixels or below, panel tabs expose the same live controls one at a time. Touch graph navigation supports drag-to-pan and two-finger pinch; tap sockets to connect. WebGL remains the browser-only renderer. Native Qt docking and OS file dialogs are not reproduced.
