# USL standalone editor

The code and material application is maintained in USLEditorTool. From this repository root,
configure the native renderer path as described in [the README](../README.md), then run:

```bat
python tools/setup_graph_editor.py
python USLEditor.py assets/res/materials/Reference.material --build-dir "../Project Ignis/build/Release"
python USLEditor.py --code assets/res/usl/nodes/material.usl --build-dir "../Project Ignis/build/Release"
```

Qt is installed in the configured toolchain directory under `.tools/graph-ui`. Material
previews use Core through the built IgnisViewport shared library; source checks and cooking use uslc. The native
`IgnisEditor --shader-graph` launcher prefers the packaged editor in Ignis `tools/usleditor/`,
then falls back to this checkout. Python implementation files live in `src/`.

- `graph_editor.py`: graph workspace, dependency management and native preview controls.
- `code_editor.py`: tabbed source editing, completions, snippets, signatures and diagnostics.
- `language_service.py`: loads the language engine/catalog from `language/` in Qt's JS engine.
- `preview_widget.py`, `render_worker.py`, `renderer_process.py`, `native_viewport.py`: Qt presentation, queued GPU process and C ABI binding.
- `embedded_nodes.py`: editable USL implementations for embedded graph operations.
- `preview_session.py`: headless image-preview compatibility and GPU regression tests.
- `graph_navigation.py`: canvas overview, viewport dragging and zoom controls.
- `material_controls.py`: named input and USL surface output controls.
- `node_item.py`, `node_values.py`: painted node fields, expandable vectors and lazy numeric editors.
- `node_previews.py`: debounced USL output atlases rendered on the existing Core device.
- `custom_nodes.py`, `node_metadata.py`: persistent user catalog and declarative port labels/style.
- `node_designer.py`, `node_definition.py`, `node_authoring.py`: visual node interfaces, USL generation, nested calls and socket migration.
- `material_document.py`, `graph_document.py`: material ownership and source-preserving graphs.
- `shader_graph.py`: CLI, native preview/cooking and compatibility graph import.

Language tooling is owned by this repository in `language/`; no VS Code extension is required.
USL buffers are data supplied to the parser; the application never executes shader source. Code
checks remove their temporary source after checking. Source launches place it beside the original;
the portable app uses its writable cache and passes the original import directory to uslc.
Completion sees unsaved imported buffers; compiler checks use saved imports.

Build the native viewport with `cmake --build "../Project Ignis/build/Release" --target IgnisEditor` (or IgnisViewport).
One persistent, disposable process owns the Core device, GPU configuration, frames and thumbnail
readbacks. A broker thread handles its requests; Qt paints copied RGBA frames and owns camera input.
The GUI has no foreign native child window or synchronous docking barrier, so a compiling or stalled
driver cannot block editing, docking or the loading spinner. Cooking also runs in the background.
Frames are requested at 30 Hz, coalesced to one pending request, and capped at 2048 pixels per axis;
GPU readback and local image transfer add overhead compared with direct window presentation. No
image files are written in the frame loop. Compatible shader changes reuse the device; a failed
configuration retains the previous shader. A crashed renderer can be restarted by refreshing.

Choose Material graph, Post-process shader, Fullscreen shader, Scene material shader or Surface
shader in Core viewport. The code workspace's Preview button previews the current unsaved shader.
Post-processing uses SceneRenderer's actual HDR scene, shadow and final post pass. Start with
`res/shaders/post.usl` or `res/shaders/forward.usl`. Exposure and vignette update without compilation.
Preview meshes are Plane, Cube, Sphere, Torus and Blender Suzanne, plus a flat Quad. Blender is
needed only to regenerate fixtures. The CLI `--preview` image exporter remains available for tests.

`res/materials/Principled.material` demonstrates named inputs and a USL-defined GGX surface output.
Choose the surface in the Inspector or the pink header's Change surface menu. Drag additional
surfaces from Output in the palette; choose Set active output to select the one compiled. The final
pink output is protected from deletion. Define scalar/vector/time/texture inputs in the Inputs tab.
`res/usl/nodes/outputs.usl` owns the surface implementation and its socket defaults.

Edit USL source on embedded values, math, coordinates and sampling nodes creates an editable
wrapper under the built-in `embedded/` directory and connects that node to the function. Existing
wires and per-node defaults are preserved. Further edits change the implementation used by the
compiler; compatible nodes share that implementation. Portable builds keep these files in the
user's writable built-in library across upgrades.

Click the foldout on Vector 2/3/4 nodes or unconnected vector inputs to edit their components
directly. Click Output preview to collapse a node thumbnail. `# @node` supports `preview` modes
`color`, `scalar`, `normal` and `off`; previews run the real USL output on Core. See
`res/usl/nodes/material.usl` for the Checker Pattern and UV Gradient examples. View > Node output
previews disables the atlas work. Camera movement and expanding vector fields do not cook shaders.

Create reusable nodes with **USL code > New > Custom node…** or the Nodes tab's **Custom/** section.
Ctrl+S publishes the saved USL file to the palette automatically. Function parameters define typed
inputs; a simple return defines one output, or a class return exposes its typed fields as multiple
outputs. `# @node` metadata sets labels, categories, defaults, header color, node width, subtitle and
output preview. Right-click a custom entry to edit it or open the library folder. Source launches use
the project's `custom/` directory; packaged launches use `%LOCALAPPDATA%\Ignis\USLEditor\custom\`.
User nodes persist across materials, restarts and package upgrades. See the
[custom node schema and example](material-studio.md#persistent-custom-node-library).

See the repository's `docs/material-studio.md` for controls, material/node formats and verification.

The node tree starts collapsed. Search opens matching categories; entries are colored cards that
can be dragged onto the canvas. Click a node header's arrow, double-click the header, or right-click
it to collapse/expand. The header menu also offers deletion and source inspection. Collapsing keeps
connections, saves with the material and supports undo without compiling. Expanded Vector 2/3/4
constants expose scalar input/output sockets for each component alongside the complete vector.
The overview stays anchored in the viewport and uses a fixed graph mapping while panning.

USL text starts at 13pt. Ctrl+wheel or Ctrl++/Ctrl+- zooms; Ctrl+0 resets. Click or drag the code
overview at the right to navigate. Hover names and numeric values for signatures/documentation.
Stage functions `vert`, `frag`, `compute` are bold pink. The compiler uses lowercase stage names.

Use **Nodes > Edit built-in USL library…** to edit the actual shipped USL implementations, or
right-click a built-in card to edit its source. The library includes Perlin, periodic/fBM noise,
Voronoi, Fresnel, normal helpers, color adjustments, math and UV tools. New annotated modules are
discovered automatically. See [the library guide](../assets/res/usl/nodes/README.md) for authoring,
the `@color` override, source provenance and licenses. Packaged builds keep editable built-ins in
`%LOCALAPPDATA%\Ignis\USLEditor\builtins` and preserve existing edits across upgrades.

Create custom nodes with **Graph > Create custom node** or **USL code > New > Custom node**.
The visual editor provides Appearance, Inputs, Internal nodes and Outputs tabs. Configure labels,
defaults, colors, preview settings and socket types. Add existing custom or built-in nodes under
Internal nodes, bind their inputs to public inputs or earlier results, and choose which results
the Outputs tab exposes. Expressions remain available for calculations. The editor generates
`@node`, function arguments, imports, return structures and return statements, then checks USL in
the background before saving. New nodes immediately appear under Custom/.

Use **Edit node interface** from a node header, palette card, Inspector or the code toolbar to
reopen the form. Existing handwritten implementations are preserved in a private helper; their
values appear as Original result. Text edits to a previously generated body are preserved too.
Compatible renamed/reordered ports retain material connections through stable identities saved
with the sockets. Removed or incompatible connections are disconnected and reported. Generated
custom callers update when contained nodes change; handwritten callers can still require source
changes for incompatible signatures. Undo/redo restores changed definitions, generated callers
and the current material together.

## Windows executable

Build the portable editor from a configured Release build:

```powershell
python tools/package_usl_editor.py --engine-root "../Project Ignis" --build-dir "../Project Ignis/build/Release"
```

Double-click `../Project Ignis/tools/usleditor/USLEditor.exe`. Python, Qt, the embedded Core
viewport and the USL/DXC/SPIRV-Cross tools are included. Keep the EXE and `_internal`
folder together. `../Project Ignis/tools/usleditor-Windows-x64.zip` contains the portable folder.
The editor uses the project's icon and starts without a console window.

The equivalent CMake target is `cmake --build "../Project Ignis/build/Release" --target USLEditorPackage`.
The packaging command installs pinned build tools locally, builds the native dependencies,
and verifies the relocated application with the available GPU backends. Test reports and
captures are in `build/Release/artifacts/package/`. `--skip-build` reuses current native
outputs; `--skip-verify` explicitly omits the GPU integration check.
Use `--output-dir build/Release/USLEditorUpdated` to produce a separate application folder
while an older package is running. The ZIP is written alongside the selected folder.

Packaged settings, shader caches and `editor.log` live in
`%LOCALAPPDATA%\Ignis\USLEditor`; the source checkout keeps its existing development paths.
