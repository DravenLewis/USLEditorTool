# Editable USL node library

These are the actual USL implementations compiled into material shaders. The standalone
editor discovers every `*.usl` file in this directory recursively. Only functions with
`# @node {...}` appear in its built-in palette; unannotated helpers stay private to the UI.
There are currently 56 annotated functions, including the two surface outputs.

Use **Nodes > Edit built-in USL library…**, or right-click a node card and choose
**Edit node in USL code**. Double-click the body of a library call on the canvas to jump
to its definition. Ctrl+S refreshes the catalog and linked materials. New modules and
annotated functions appear automatically. A material imports a module when you add one
of its nodes; unused modules are not added as dependencies.

| Module | Contents |
| --- | --- |
| `material.usl` | Basic math/color helpers, checker, UV gradient |
| `procedural.usl` | Signed Perlin, [0, 1] noise texture, tileable Perlin, fBM, turbulence, white noise, Voronoi distance, wave bands, radial gradient |
| `shading.usl` | Fresnel power/IOR, surface normal, camera direction, world position, normal unpack/blend |
| `math.usl` | Range mapping, inverse lerp, ping pong, posterize, comparison, safe division, angles, vector distance/reflection, combine/separate |
| `color.usl` | Luminance, saturation, contrast, exposure, inversion, two-stop ramp, multiply/screen blends |
| `coordinates.usl` | Rotation, tiling, polar coordinates, flipbook |
| `outputs.usl` | Principled BSDF and unlit surface |

Math intrinsics such as `sin`, `dot`, and `sample` are compiler operations implemented in
`lib/usl/src/Compiler.cpp`. Reusable higher-level nodes belong here and use those
operations. The standalone editor and VS Code share the language catalog in
`lib/usl/editors/vscode/src/catalog.js`.

## Add a function

Add this to a module, or create a new module in this directory. A module needs at least
one function. Module names and exported function/class names must be unique across imports.

```python
module MyProceduralExtensions
import "procedural.usl"

# A reusable variation of the built-in Perlin implementation.
# @node {"title":"Ridged Perlin","category":"Procedural/Noise","defaults":{"uv":"input.uv","scale":"8.0"},"preview":"scalar"}
def ridged_perlin(uv: vec2, scale: float) -> float:
    return 1.0 - abs(perlin_noise_2d(uv * scale))
```

Parameters define typed input sockets and the return type defines outputs. Returning a
class exposes its fields as separate sockets. Defaults are USL expression strings.
`geometry: true` in metadata requests surface normal, world position and the camera
uniform, so default expressions may use `input.normal`, `input.worldPosition` and
`MaterialScene.eye.xyz`. Directions/normals used together must share a coordinate space.
Unpacking a tangent-space normal texture does not perform a world-space transformation.

Header colors follow categories: math green, textures/procedurals yellow, coordinates
blue, color brown, shading teal, custom lavender. Override the category color with
`"style":{"color":"#RRGGBB"}` inside `@node`, or a separate adjacent comment:

```python
# @color #9581bd
# @node {"title":"My Node","category":"Procedural"}
def my_node(value: float) -> float:
    return value
```

Use **Edit node interface** on a node card/header to configure `@node`, typed inputs,
outputs and defaults visually. **Graph > Create custom node** opens the same editor for
a new personal extension in the persistent custom directory. Its Internal nodes tab
can include other custom or built-in nodes and bind their arguments without writing
call syntax. Saving generates and checks USL, preserves handwritten implementations,
and migrates compatible material connections by stable port identities. Removed or
incompatible connections are disconnected and reported. Direct text changes to public
signatures can still require repairing callers.

Source launches edit this directory. Portable builds seed an editable copy at
`%LOCALAPPDATA%\Ignis\USLEditor\builtins`. Existing files are preserved during upgrades;
newly shipped filenames are copied once. To adopt a newer bundled version of an existing
module, back up your edits and copy it from the package's `_internal\res\usl\nodes`.

## Noise provenance

The Perlin kernel and periodic variant are USL adaptations of Stefan Gustavson's
[classicnoise2D.glsl](https://github.com/stegu/webgl-noise/blob/master/src/classicnoise2D.glsl)
from [webgl-noise](https://github.com/stegu/webgl-noise), distributed under MIT.
The complete notice is in [LICENSE.webgl-noise.txt](LICENSE.webgl-noise.txt) and is also
included in portable application licenses. The USL version uses a shared periodic kernel,
matching gradient/normalization ordering, and floor-based wrapping for negative lattice
coordinates. It does not use a texture or a permutation table. Signed output is approximately
[-1, 1]; Noise Texture remaps/clamps to [0, 1]. Periods are positive integer cell counts.

The fBM/turbulence wrappers and other library functions are original USL implementations
of standard shader formulas. White Noise and Voronoi use a separate sine hash; its precise
random values can vary across GPU backends.

## Verification

```powershell
python tests/StandaloneImprovementsTests.py --build-dir build/Release
python tests/StandaloneImprovementsTests.py --build-dir build/Release --backend OpenGL
python tests/StandaloneImprovementsTests.py --build-dir build/Release --backend Vulkan
python tests/StandaloneImprovementsTests.py --build-dir build/Release --backend D3D12
```

GPU tests cook and render 53 numeric built-in outputs, check noise variation and periodic
seams at negative coordinates, and verify that Qt timers/spinner keep advancing while
GPU configuration executes on the render thread. Captures are in
`build/Release/artifacts/standalone-improvements/`.
