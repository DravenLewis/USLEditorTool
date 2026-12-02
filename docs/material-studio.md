# Material Studio

A material is the authoring document. USL modules define reusable nodes; a material connects their
calls with built-in values, image samples and an output. `assets/res/materials/Reference.material` is a working
example. After [configuring the renderer](../README.md#run-from-source), run
`python USLEditor.py assets/res/materials/Reference.material`. The Ignis launcher also opens
materials through `IgnisEditor --shader-graph`. Headless compilation and export do not need Qt.
The resource paths below are relative to `assets/`.

## Ownership and format

The JSON document starts with `format: "ignis.material"`, `version: 1`, and `meta` containing the name,
description, domain and source preservation policy. `images` contains stable IDs, relative paths and
`srgb`/`linear` color space. `usl` contains relative module references. `graph` stores typed nodes,
connections, function source blocks and canvas positions. USL function bodies and image pixels stay
in the referenced files. Saving to a new directory rebases references without copying dependencies.

The sidebar has **Inputs**, **Nodes**, and **Resources** tabs. Use **Image +** in Resources to reference an image and double-click its dependency entry to add a sample node.
Select the reference to relink its path or change color space. Color images normally use sRGB;
data images should use linear. Delete dependent sample/call nodes before removing a dependency.
Use **USL +** to import a library and **Graph > Create custom node** to create one. Double-click a USL
dependency or a call node to open its source in the USL code tab. Library changes reload
and update the palette. The visual node editor migrates compatible sockets by stable identity.
Direct text changes to signatures without those identities can require repairing call nodes.

## Define a node in USL

```python
module MyMaterialNodes

# @node {"title":"Tint Strength","category":"Color","defaults":{"strength":"1.0"}}
def tint_strength(color: vec4, strength: float) -> vec4:
    return color * strength
```

Every top-level function in an imported module becomes a node. Parameter names and types become
inputs; its return type becomes the output. Optional `# @node` JSON supplies `title`, `category`,
`description` and per-parameter USL `defaults`. Modules may import other modules; signatures are
resolved transitively. Duplicate function names across distinct modules are rejected. Definitions
must follow the USL compiler's typing and recursion rules. Preview compiles USL; the editor never
executes node definitions as Python.

## Persistent custom node library

The Nodes tab has a **Custom/** section that is independent of the open material. Choose
**Create custom node…** there, **Graph > Create custom node…**, or **USL code > New > Custom node…**.
Configure the node's appearance, typed ports and internal node calls in the visual editor.
Saving generates and checks its USL and publishes it to the palette. Double-click the palette entry to add a node;
right-click it and choose **Edit node in USL code** to return to its source. The same menu can open the custom
folder or refresh the catalog. External file changes are discovered automatically, including nested
directories. Only functions with an explicit `# @node {…}` annotation appear in Custom; helper
functions stay hidden.

When launched from source, user nodes live in the project's `custom/` directory. The packaged EXE
uses `%LOCALAPPDATA%\Ignis\USLEditor\custom\`, outside the portable application folder, so replacing
the app keeps the user's nodes. The folder is created automatically. Files remain ordinary USL
modules and can be backed up or shared. A material references a module only after one of its nodes
is used. Saving a material does not copy that module; distribute its referenced custom files too.

Parameters determine input names and types. A simple return exposes a port named `value`; a local
class return exposes a separate output for each typed field. This example has two outputs:

```python
module CustomChannels

class ChannelResult:
    color: vec4
    mask: float

# @node {"title":"Color and Mask","category":"Color/Channels","inputs":{"tint":"Base Color"},"outputs":{"color":"RGBA","mask":"Mask"},"defaults":{"tint":"vec4(0.2, 0.4, 0.8, 1.0)"},"preview":{"mode":"color","output":"color"},"style":{"color":"#375a98","width":340,"preview_size":144,"subtitle":"Two outputs"}}
def custom_channels(tint: vec4) -> ChannelResult:
    result = ChannelResult()
    result.color = tint
    result.mask = tint.r
    return result
```

Metadata controls presentation without executable UI scripts:

| Option | Meaning |
| --- | --- |
| `title`, `description` | Node title and tooltip |
| `category` | Subfolders beneath Custom/; defaults to the file's subdirectory |
| `inputs`, `outputs` | Maps declared port names to display labels; wiring keeps the internal names |
| `defaults` | Maps parameter names to USL expressions; `null` requires a connection |
| `preview` | Selects a numeric output and `color`, `scalar`, `normal`, or `off` rendering |
| `style.color` | Header color as `#RRGGBB` |
| `style.width` | Node width, 220–480 canvas units |
| `style.preview_size` | Preview square size, 64–256 canvas units, limited by node width |
| `style.subtitle` | Text beneath the header |

Saving label, style or implementation changes updates existing nodes while preserving their wiring
and edited defaults. Visual port edits preserve compatible connections and disconnect removed
or incompatible sockets; direct text edits can still require repair. Invalid drafts stay saved and appear in Custom/
with an error entry that opens their source for correction. F7 checks the shader body; catalog
discovery validates signatures and presentation metadata without compiling every file.

`CustomNodes_<backend>` drives creation and saving through the code workspace, palette insertion,
live label/style reload, nested file discovery, invalid draft recovery and restart persistence.
It also compiles class outputs, checks both output pixels on the GPU and renders a graph thumbnail
using Core on OpenGL, Vulkan and D3D12.

Loops and branches inside these functions stay in their USL file. Advanced raw USL imports display
expressions and custom-function calls as nodes, while structured statements and mutations retain
source blocks with explicit input/output dependencies. Re-exported USL has a small material metadata
comment and a compressed layout comment keyed to the source hash. When code is edited externally,
the importer ignores stale layout metadata and reconstructs the source graph. Exported files still
reference external USL modules; distribute those modules with the material.

## Workspace

Drag an output socket to an input. Drag an existing input connection into empty canvas to remove it;
Escape restores it. Alt-click a socket or wire to disconnect, and double-click a wire for a reroute.
Connections reject incompatible types and cycles before committing. Details edits literal values,
colors, labels, swizzles and defaults on unconnected sockets. Failed compilation retains the last
successful preview. Diagnostics can focus the corresponding node for errors in generated functions.

Middle mouse pans; the wheel zooms around the cursor. F frames selected nodes, Home frames all,
Tab/right-click searches nodes, Ctrl+D duplicates, and Ctrl+Z/Ctrl+Y undo/redo. Node selection supports
rubber-band selection and copy/paste. Dock layout and window geometry persist locally.

Materials support Unlit Color, USL-defined Unlit Surface, and Principled BSDF outputs. Select the
material output or empty canvas and choose **Surface** in the Inspector. USL functions annotated
with `"output": true` become surface choices; their parameters define the output sockets. The
Principled example is `res/materials/Principled.material`. Choose
**Plane**, **Cube**, **Sphere**, **Torus** or **Suzanne** for a native 3D preview, or **Quad** for the
flat reference view. Drag the preview to orbit, scroll to zoom and double-click or press Reset to
restore the camera. Studio light adds preview-only diffuse lighting; switching it off displays the
material's unlit output. These controls do not alter material export. A persistent renderer process
owns Core through IgnisViewport.dll; Qt presents copied RGBA images at up to 30 Hz. This uses GPU
readback and local image transfer, avoiding cross-thread native-window waits during loading and docking.
Shader cooking and the renderer request broker run in the background. Qt displays an animated
spinner during cooking and GPU setup and remains available for editing. The device remains alive
across shader and mesh changes. Failed configuration preserves the previous Core program. Graph
layout edits and their undo/redo never regenerate or compile USL. The headless CLI exporter still
produces images for regression tests and explicit exports.

Suzanne is exported from Blender 4.2.1's actual monkey primitive with two subdivision levels. All five
UV-mapped meshes are reproducible with `scripts/generate_preview_meshes.py` in the Ignis checkout through Blender's
background Python runner. `res/models/preview/SOURCE.json` records triangle counts and SHA-256.
Per-image samplers, subgraph assets, full Disney BSDF features and collaborative editing remain
future work. This workspace is an optional Qt
authoring tool; the Core's runtime UI remains its native retained tree.

## Verification

`MaterialDocuments` checks save/reopen/Save As, dependency ownership, custom function metadata,
signature changes, type/cycle rejection, draft graphs, exported layout hashes and reconstruction of
all shipped shaders and USL examples. `Material_<backend>` renders a two-image material with a
user-defined loop/branch node, then compares an original shader to its reconstructed graph on the
GPU. `MaterialImageParity` compares native backend results. `ShaderGraphUI` uses Qt pointer and
keyboard events to test disconnect/reconnect, Escape, type rejection, undo, clipboard, material save
and stale asynchronous preview rejection. The resulting UI screenshot is in
`build/<configuration>/artifacts/graph-editor/material-studio.png`.


## Standalone code editing

Launch `python USLEditor.py`, the packaged `USLEditor.exe`, or the Ignis
`IgnisEditor --shader-graph` entry point. `--code file.usl` opens source immediately. The **USL code** tab keeps multiple files open independently
of the material graph. Closing the app or a tab asks about unsaved source. Generated USL stays in
its separate read-only dock.

The editor owns its parser, catalog and snippets under `language/`.
The same tolerant parser, scope rules, imported symbols, class/uniform fields and vector swizzles
power autocomplete. Qt's JavaScript engine runs this trusted language tooling; USL source is parsed
as data and is never executed as Python or JavaScript. No Node runtime is needed by the app.

Use Ctrl+Space for suggestions, F12 for definitions, Ctrl+F to find, Ctrl+/ to toggle the current
line's comment, Tab/Shift+Tab to indent, and Ctrl+S to save the focused code document. Functions
complete with parameter names and the first argument selected; typing `(` displays a signature hint.
Starter snippets use the VS Code extension's `usl-` prefixes. F7 checks the current buffer with uslc
without overwriting its saved file. Checks resolve imports from disk; autocomplete also sees unsaved
open import buffers. Diagnostics mark the relevant line and can open imported files at their error.
**Use in material** saves the source and imports its module as a node library. Saving node definitions
refreshes the material palette; signature changes preserve old call sockets for explicit repair.

`StandaloneEditor` exercises the shared language engine and real Qt editing shortcuts/diagnostics.
`Preview3D_<backend>` renders all five primitives with depth and checks orbit, lighting and material
preservation. `Preview3DParity` compares all five across OpenGL, Vulkan and D3D12. Screenshots and
native renders are under `build/<configuration>/artifacts/standalone-editor/` and `preview-3d/`.


## Named material inputs and surface programs

The Inputs tab defines up to 64 named `float` (Vector1), `vec2`, `vec3`, `vec4`, `int`, `uint`, `bool`
and `texture2D` values. Input IDs remain stable when display names change. Double-click a definition
to add a read node, or select a read node and choose another input in the Inspector. Retargeting
rejects incompatible existing connections. Vector preview values use JSON arrays, such as
`[0.7, 0.2, 0.1]`. Texture values reference an image in Resources; connect them to Sample Texture2D.
Float inputs can read Time in seconds; enable Animate time inputs in the preview to advance them.

Numeric values use a uniform block at binding 14 with one aligned 16-byte slot per value; signed and
unsigned integer slots retain their full 32-bit representation. Changing preview values does not
change shader source. Texture inputs use the existing image bindings and shared sampler at 15.
The Principled output uses a scene eye position at binding 13. These portable binding reservations
allow 14 images for plain Unlit, 13 with numeric inputs, or 12 for Principled materials. Exported USL
contains the declarations; runtime consumers supply values through the normal uniform binding API.
The material document and USL layout metadata preserve the editable input definitions.

`res/usl/nodes/outputs.usl` defines the surface programs. The Principled BSDF implements GGX
metallic/roughness shading, Schlick Fresnel, specular strength, world-space normals, emission,
occlusion and alpha. It uses a fixed studio light and ambient approximation, without environment
IBL, clearcoat, transmission, anisotropy or tangent-space normal conversion. Alpha is an output
channel; the preview currently uses an opaque pipeline. This is a useful PBR core rather than a full
Disney Principled implementation. Additional surface programs can be imported from USL modules:

```python
# @node {"title":"Emission Surface","category":"Output","output":true,"domain":"unlit","defaults":{"color":"vec3(1.0)","strength":"1.0"}}
def emission_surface(color: vec3, strength: float) -> vec4:
    return vec4(color * strength, 1.0)
```

The overview is anchored at the bottom left of the graph canvas. It fades when idle and becomes
opaque on hover. Nodes, wires and the current viewport rectangle share a scene-to-map transform.
Drag the rectangle to pan, click elsewhere to navigate, and scroll over the map to zoom. Compact
Frame/zoom controls sit at the bottom right. Space + left drag and middle mouse both pan the canvas.
Generated USL and Diagnostics are available in View; errors reveal Diagnostics automatically.

## Architecture review (2026-12-01)

The original editor was extensible at the USL function boundary: typed sockets and external module
ownership were real, and shader source was parsed as data. The main weaknesses were concentrated
in UI orchestration, resource assumptions and the preview lifecycle.

- **High, fixed:** every camera frame ran a redundant uslc check and launched a complete renderer.
  The Qt viewport now embeds Core in-process through a C ABI and presents directly to its dock.
  Camera frames bypass graph emission and cooking. Compilation stays on a worker, independently
  of the live render loop; stale compilation results cannot replace a newer document.
- **High, fixed:** dragging one node rebuilt every wire, copied the complete document into undo,
  regenerated USL and scheduled a render. Movement now updates incident wires and records position
  changes only. Bounds/map updates are coalesced. Type validation and emission reuse node maps
  instead of rebuilding them at every connected socket.
- **High, fixed:** material output was hardcoded to a single RGBA return and numeric material controls
  used literal nodes. Named typed inputs now have stable definitions and runtime uniforms; surface parameters,
  defaults and implementation come from annotated USL signatures. Existing version 1 documents
  remain readable and save their new interface in an optional `inputs` field.
- **Medium, fixed:** compiler diagnostics counted the entire generated header as one source line.
  Source maps now count physical lines, including multiline headers and function signatures.
- **Medium, fixed:** same-typed renamed/reordered function arguments escaped signature validation.
  Library reload compares both names and types, preserves old sockets for explicit repair, and
  watches transitive imported files, including modules without node functions.
- **Medium, remaining:** graph_editor.py still coordinates documents, undo, docks and many commands.
  Navigation, material interface controls and the GPU session now have separate modules. Structural
  graph edits still rebuild scene items and most non-layout undo commands store whole snapshots;
  incremental scene synchronization and command-specific undo should precede very large graphs.
- **Medium, remaining:** validation, emission and layout still traverse dependency chains recursively.
  Extremely deep graphs can reach Python's recursion limit before the advertised 4096-node count.
  Iterative traversal and stress tests are the next scaling work; that node count is not a validated
  interactive performance guarantee.
- **Medium, tradeoff:** preview frames use raw RGBA readback/transfer at up to 30 Hz, with a 2048-pixel
  maximum axis. A persistent GPU process removes native-window waits from Qt during compilation
  and docking. Readback and image transfer cost more than direct window presentation.
- **Low, remaining:** the local content-addressed shader cache has no disk eviction policy yet.

`MaterialStudioTests.py` verifies roundtrip interfaces, texture and time inputs, full-width integer
packing, real GPU uniform updates, persistent camera sessions without compiler subprocesses,
accurate source maps, rejected-edit rollback, minimap dragging, zoom and layout-only undo/redo.
CTest includes MaterialStudio_OpenGL, MaterialStudio_Vulkan, MaterialStudio_D3D12 and MaterialStudioUI.
The previous headless image-transfer path measured approximately 30 ms per 256 x 256 request.
Core submission/profiling measurements exclude readback and image transfer; Qt frame cadence,
scene complexity, compilation and compositor load affect total interactive performance.

## Embedded Core viewport and shader testing

Build `IgnisEditor` or `IgnisViewport`; CMake links the shared bridge to the same IgnisCore target
as the runtime and deploys its SDL/toolchain runtime dependencies. `ShaderViewport` is a reusable
Core API, independent of Qt. It uses RenderDevice, persistent mesh buffers, AssetLibrary and
SceneRenderer. The C ABI in `src/App/Editor/ViewportBridge.cpp` exposes creation, configuration,
frames, statistics, raw RGBA readback and explicit capture.

Core retains a hidden SDL window in a dedicated process. Qt paints the returned pixels and handles
orbit/zoom/reset. A broker thread owns IPC; the GUI never waits for native configuration, readback,
or window messages while moving a dock. Backend changes create a new renderer. A crashed renderer
is restarted by refreshing; closing the editor can terminate its own unresponsive GPU child.

The Core viewport mode selector supports:

| Mode | Input | Rendering path |
| --- | --- | --- |
| Material graph | Current material graph | Portable material program on the selected preview mesh |
| Post-process shader | Current code buffer, such as `res/shaders/post.usl` | Core scene + shadows + HDR color + custom final post pass |
| Fullscreen shader | Current code buffer | Fullscreen pass over the reference image |
| Scene material shader | Current code buffer, such as `res/shaders/forward.usl` | Actual SceneRenderer forward-material layout on the test scene |
| Surface shader | Current code buffer, such as `res/shaders/textured.usl` | Portable Draw-layout shader on a preview mesh |

Open a shader in USL code and choose Preview or F5. Its unsaved text is cooked without replacing the
original file; relative imports resolve from its source directory. Imported files currently compile
from saved disk contents. Auto compile controls recompilation after edits, independently of the
continuous native frame timer. Animate time inputs advances material Time and the third component
of fullscreen post Settings.values. Exposure/vignette update Settings.values.x/y without cooking.

Post-process and fullscreen programs use Core's post resource contract: a 16-byte uniform at binding
0, image at 1, sampler at 2, and vec2 position/UV at vertex locations 0/1. Programs may omit unused post resources; binding and vertex setup follow reflection.
Scene material programs use the existing Core forward contract. Incompatible layouts produce an error and leave the last working
program running. Compute/storage and multiple-output shaders remain compilable through USL; their
resource/result inspection is outside these four graphics preview contracts.

`EmbeddedViewport_<backend>` checks isolated rendering, no compiler or process creation in the frame
loop, GPU timing, device reuse, pixel-sized resize, HDR scene post passes, exposure updates,
fullscreen/forward programs, failed reload rollback and explicit shutdown. `EmbeddedViewportUI`
checks previewing unsaved source, compile-error recovery, and floating/reattaching the dock. Captures
are under `build/<configuration>/artifacts/embedded/` and are requested explicitly by tests.

## Inline values and node output previews

Vector 2/3/4 constant nodes have a foldout row and editable X/Y/Z/W fields. Click a number to
edit it, then Enter or click elsewhere to commit. Scalar constants and numeric defaults are also
editable on the node. Unconnected vector inputs on USL function nodes have the same foldout.
Connected inputs show their wire; disconnecting restores the saved default. The inspector keeps
the full USL expression editor for values that are expressions rather than numeric constants.
Edits support undo/redo. Expansion state is saved with graph layout and does not cook shaders.

Numeric node outputs have collapsible 2D previews. These execute the actual USL dependency chain
on Core, including imported custom functions, texture sampling and procedural math. UVs span the
preview square. Scalars display as grayscale; vec2 uses RG, vec3 RGB and vec4 RGBA over a checker
background. The node library can describe its preview alongside its existing `# @node` metadata:

```python
# @node {"title":"My Pattern","category":"Procedural","preview":{"mode":"color","output":"value"},"defaults":{"uv":"input.uv"}}
def my_pattern(uv: vec2) -> vec4:
    return vec4(uv, 0.0, 1.0)
```

`preview` accepts `color`, `scalar` (the first channel for vectors), `normal` (map signed RGB to
0..1), or `off`/`false`. The object form selects `mode` and the exposed output port, normally
`value`. Preview options are validated when the library loads. `Checker Pattern` and `UV Gradient`
in `res/usl/nodes/material.usl` are small examples. Class returns can select a numeric field output.
Texture handles, aggregate values, source blocks and surface outputs do not have numeric 2D thumbnails. Their downstream numeric outputs
can be previewed. Surface lighting remains in the main 3D viewport.

`node_item.py` paints the node and creates a Qt numeric editor only while a field is being edited.
`node_previews.py` debounces edits, cooks on a worker, and packs up to 64 visible/selected outputs
into one atlas on the existing Core device. Panning brings new visible nodes into the preview set.
One atlas readback updates the thumbnails; camera orbit and node dragging do not compile them.
With Animate time inputs enabled, an already compiled atlas updates at most four times a second
using uniforms. Previews can be disabled through View > Node output previews. Invalid shader
edits retain the previous successful thumbnail and main viewport program.

Core's render textures use a top-left origin. `NodePresentation_OpenGL` reads the Qt-presented
preview with an asymmetric UV shader to check orientation after the renderer's RGBA transfer.
The NodePresentation tests also cover inline gestures, input layout/wires, undo/redo, material
roundtrip and real procedural output pixels on OpenGL, Vulkan and D3D12.

## Visual custom-node editor

**Graph > Create custom node** and **USL code > New > Custom node** open a form for node
appearance, inputs, internal node instances and outputs. **Edit node interface** in the
palette/header context menus, Inspector and code toolbar reopens it for an existing node.
Inputs have identifiers, types, display labels and optional defaults. Outputs choose typed
public inputs, original implementation results, internal node results or expressions.
Internal nodes can call custom or built-in functions, including other composed custom nodes.
They run in list order, so later instances can consume earlier results. Imports, arguments,
return classes and `@node` are generated and checked in the background before saving.

An existing handwritten body is retained as a private implementation. Stable socket identities
preserve compatible connections across renames/reordering, including saved materials reopened
after a definition changes. Removed or incompatible connections are disconnected. Generated
callers update when their contained nodes change. A material's undo/redo restores definitions,
generated caller files and graph connections together. `NodeDesigner_<backend>` exercises real
forms, source/body preservation, nested calls, migration and actual GPU output pixels.
