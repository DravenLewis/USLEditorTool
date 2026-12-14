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
git submodule update --init --recursive
emcmake cmake -S lib/usl -B build/usl-web -G Ninja -DCMAKE_BUILD_TYPE=Release -DUSL_BUILD_TESTS=OFF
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
