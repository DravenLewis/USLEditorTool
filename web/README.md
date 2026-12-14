# USL Studio (web development preview)

A static HTML/CSS/JavaScript editor using the native USL compiler in a worker.
There is no Node, React, or compilation server. This preview supports project
files, local storage, import/export, HLSL output, diagnostics and a user-supplied
binding slot limit. It does not yet have GLSL output, GPU preview, highlighting,
or the desktop material graph.

The desktop editor remains unchanged. This branch pins the existing compiler
submodule to the USL 2 development revision.

## Build

With Emscripten SDK activated, CMake and Ninja available, from the repository root:

```sh
emcmake cmake -S vendor/usl -B build/usl-web -G Ninja -DCMAKE_BUILD_TYPE=Release -DUSL_BUILD_TESTS=OFF
cmake --build build/usl-web --target usl_web
mkdir -p web/compiler
cp build/usl-web/usl.js build/usl-web/usl.wasm web/compiler/
python -m http.server 8000 --directory web
```

Visit http://localhost:8000. A local HTTP server is required for testing the
worker and WASM; no server-side application is required.

## GitHub Pages

Deploy the contents of web/ including the generated compiler files as a static
Pages artifact. The compiler and editor are currently private repositories.
Check the visibility of the published site and obtain the owner's approval
before publishing compiler binaries or source-derived artifacts. This branch
does not enable Pages or publish anything. The generated binaries are ignored
in Git; a future CI build can package them as an artifact.

Binding limits are manually configured. The editor does not yet infer target
GPU capabilities; WebGL limits cannot validate arbitrary HLSL targets.

## Syntax migration

The default compiler rejects deprecated syntax with USL-E-DEPRECATED. Enable
"Allow deprecated syntax" explicitly for older projects. The desktop editor is
retained and its existing generated shaders use compatibility mode during migration.
Rebuild both generated compiler files after updating the pinned submodule.

## Material graph workspace

The web edition includes Code and Material Graph tabs, a node palette, draggable
nodes, typed socket connections, cycle validation, literal/default inspection,
undo/redo, graph persistence, and a generator that sends graph.usl to the same
WASM compiler. The browser uses the desktop graph version-2 shape for its limited
unlit fragment subset. It can import/export compatible standalone .material files;
materials with image/module dependencies, multiple functions or unsupported node
operations are explicitly rejected. The desktop editor's full material graph,
custom node designer, PBR materials, image resources and native viewport are not
ported yet. Live GPU previews need a browser-compatible GLSL backend.

## CI and deployment

The USL Studio Web workflow runs graph browser smoke tests, then builds the
versioned compiler snapshot in vendor/usl with Emscripten and runs end-to-end
browser compilation checks. No cross-repository token is required.
The original compiler submodule remains for desktop workflows. Both are pinned
to the same revision, and CI checks the snapshot revision against the gitlink.
Refresh the snapshot and gitlink together whenever the upstream compiler changes.
Select GitHub Actions as the publishing source in Settings > Pages. The workflow
publishes only successful main builds (or a manual deploy on main), not the draft
branch. GitHub Pages availability and site visibility depend on the repository
and account settings; no deployment occurs until those are configured and the
changes are merged. The workflow never includes the token or native source in
the site artifact. The browser receives the generated compiler WASM binary.
