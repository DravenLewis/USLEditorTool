# Universal Shader Language

USL is an independent C++20 shader compiler with Python-style authoring: indentation,
`def`, type hints, inferred local variables, value classes, and imports. One `.usl` shader
can define `vert`, `frag`, and `compute`. A `module` file supplies reusable classes and
functions and is checked to contain no render entry points.

The compiler builds a typed syntax tree, resolves and checks imports, then emits HLSL.
Ignis's Python shader cooker uses DXC for DXIL and SPIR-V, and SPIRV-Cross for GLSL 450.
Core's ShaderProgram loads the appropriate cooked output for its selected backend.
Compilation belongs to loading and asset preparation, before frame rendering.

## Authoring

Use spaces for indentation, `#` comments, and type hints on fields and function parameters.
Local variables infer their type on first assignment; explicit local type hints work too.
Return hints default to `None` for functions returning no value. Parenthesized expressions
can span lines. Conditions use `and`, `or`, `not`, `True`, and `False`.

```python
# common/color.usl
module ColorHelpers

class Tint:
    color: vec4

    def apply(self, value: vec4) -> vec4:
        return value * self.color
```

```python
shader Textured
import "common/color.usl"

uniform Draw(BINDING_0):
    transform: mat4
    tint: vec4

input<Texture2D> imageTexture(BINDING_1)
input<Sampler> imageSampler(BINDING_2)

class Vertex:
    position: vec3(LOCATION_0)
    uv: vec2(LOCATION_1)
    color: vec4(LOCATION_2)

class Pixel:
    position: vec4(POSITION)
    uv: vec2(LOCATION_0)
    color: vec4(LOCATION_1)

def vert(input: Vertex) -> Pixel:
    tint = Tint(Draw.tint)
    return Pixel(Draw.transform @ vec4(input.position, 1.0),
                 input.uv, tint.apply(input.color))

def frag(input: Pixel) -> vec4:
    return sample(imageTexture, imageSampler, input.uv) * input.color
```

`import common.color` also resolves `common/color.usl`. Resolution tries the importing
file's directory, then `-I` search directories. Nested imports are supported, shared
imports are loaded once, and cycles, missing files, duplicate names, and conflicting
bindings produce diagnostics. Imported symbols share a global namespace in this version.
The cooker fingerprints every transitive dependency to invalidate stale native outputs.

Classes are GPU value types. `Tint(color)` initializes fields in declaration order;
`Tint()` zero-initializes them. Methods have a read-only `self` and can return new values.
Fields on local values can be assigned directly. Methods lower to ordinary GPU functions.

| Feature | Syntax |
| --- | --- |
| Scalars | `float`, `int`, `uint`, `bool` |
| Vectors | `vec2/3/4`, `ivec2/3/4`, `uvec2/3/4` |
| Matrices | `mat2/3/4`; column-major, `matrix @ vector` |
| Constructors | `vec4(1.0)` splats; `mat4(1.0)` is a diagonal identity |
| Flow | `if / elif / else`, `while`, `break`, `continue`, `pass`, `return` |
| Counted loops | `for i in range(stop)`, `range(start, stop[, step])` |
| Uniforms | `uniform Draw(binding=0):` with typed fields and fixed arrays |
| Buffers | `storage<vec4> colors(binding=3)`, `rwstorage<vec4> values(binding=4)` |
| Sampling | `sample(texture, sampler, uv)`, `sampleLevel(texture, sampler, uv, lod)` |
| Interfaces | `@location(n)`, `@position`, `@target(n)`, vertex/instance IDs |
| Compute | `@workgroup(x, y, z)` followed by `def compute(id: uvec3 @global_id):` |

Arithmetic, comparisons, integer bit operations, swizzles, indexing, compound assignment,
and common math helpers (`dot`, `cross`, `normalize`, `mix`, `clamp`, trigonometry, etc.)
are checked before emission. See [language.usl](../examples/language.usl) for loops, storage,
multiple fragment targets, classes, imports, and three stages in one file.

## Build and use

The library and CLI build independently of Ignis, SDL, GrabRabbit, and graphics SDKs:

```bat
cmake -S . -B build/USL -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/USL
ctest --test-dir build/USL --output-on-failure
build\USL\uslc examples/textured.usl --stage vert -o build/vertex.hlsl
build\USL\uslc examples/common/color.usl --check --reflection build/helper.json
```

CLI options include `--stage vert|frag|compute`, `--reflection file.json`, `--check`,
`-I directory` / `--include directory`, and `--backend path/to/backend.dll` (or `.so` / `.dylib`).
The shipped `USLBackendHLSL` plugin uses the same parser and emitter as the built-in path.
The versioned C ABI in [plugin.h](../include/usl/plugin.h) uses callbacks for output,
diagnostics, and resolving imports from the caller's source snapshot.

From C++:

```cpp
usl::Compiler compiler;
auto program = compiler.load("res/shaders/textured.usl", {"res/shaders/includes"});
auto vertexHLSL = compiler.hlsl(program, usl::Stage::Vertex);
auto reflection = program.reflectionJSON();
```

`parse(text, identity, resolver)` supports virtual files and asset systems. Module data is
immutable after checking; source dependencies and declarations remain available for tooling.
Reflection describes language declarations. Native compiler reflection supplies actual byte
packing, offsets, and resources retained after optimization.

For an Ignis-compatible bundle:

```bat
python tools/cook_shaders.py --uslc build/Debug/lib/usl/uslc.exe --source res/shaders/textured.usl --output build/Debug/res/shaders/textured
```

Then load that prefix through `RenderDevice::createShaderProgram({"res/shaders/textured"})`.
The renderer uses `ignis.generic.v3` reflection for custom float vertex layouts, inline/buffer
uniforms, read-only storage buffers, multiple images and separate samplers. Slots 0..15 are
supported, subject to device limits. The standard transform/tint block remains a convenience.
Compute and writable-storage shaders compile in USL; engine compute dispatch and multiple color
attachments are future API work. The gold reference scene's material, procedural texture,
shadow and font/UI shaders are all authored in USL.

## Current scope

USL 0.1 implements a statically typed subset of Python-style syntax for GPU programs.
Variable types are fixed after inference; variables declared inside a block stay in that block.
`range` supports a nonzero constant integer step. Classes use explicit fields and value semantics.
Dynamic Python objects, standard Python packages, inheritance, function overloading, recursion,
geometry/tessellation stages, and node authoring remain future work. Graphics stages require
one interface parameter; `vert` returns a structure with `vec4 @position`, and `frag` returns
`vec4` or a structure of `vec4 @target(n)` fields. The original brace syntax remains accepted
by the shared parser; examples and user-facing documentation use Python-style syntax.


## Editor project

The visual editor is maintained separately in [USLEditorTool](https://github.com/DravenLewis/USLEditorTool).

## USL 2 development: resource syntax and target limits

The existing Python-style shader entry points and resource reflection ABI are preserved.
New declarations can use `input<Texture2D> albedo(BINDING_0)`,
`input<Sampler> linear(BINDING_1)`, `input<vec4[]> colors(2)`, and
`buffer<vec4[]> values(BINDING_3)`. The old resource declarations remain valid.
`BINDING_n` and decimal integers are equivalent in binding declarations;
`LOCATION_n` is accepted in interface annotations. Uniform blocks accept the same
binding notation, e.g. `uniform Draw(BINDING_0):`.

Hosts may construct a compiler with `usl::TargetLimits` populated from their target
backend's capabilities. Limits are exclusive counts, with the original 32-slot
validation as a compatibility default, not a claim about the actual GPU.
The HLSL emitter now removes functions and types unreachable from the selected
stage while preserving declared resources and their reflection. Full class lowering,
import aliases, writable-only resources and compile-time evaluation are subsequent work.

Quoted imports also accept aliases: `import "color.usl" as Color`.
Use `Color::function(...)` or `Color::Type` to access exported declarations.
Aliased modules have isolated generated names; unaliased imports retain the existing
transitive visibility rules. Repeated imports reuse one linked module. The first
import determines its generated symbol names. Nested alias re-export and class static
methods are not yet part of this implementation.

## Semantic names and deprecated syntax

Preferred interface declarations use `position: vec4(POSITION)`,
`uv: vec2(LOCATION_0)`, `color: vec4(TARGET_0)`, and
`id: uvec3(GLOBAL_ID)`. Other built-ins are `VERTEX_ID`, `INSTANCE_ID`,
`LOCAL_ID`, and `GROUP_ID`. Compute declarations use `workgroup(8, 1, 1)`
on the line before the function. These lower to the same internal semantic names
and HLSL bindings as before. Python's matrix multiplication operator `@` is not deprecated.

Legacy interface annotations, resource keywords, `binding=` and `@binding`
now report a hard `USL-E-DEPRECATED` diagnostic with a suggested replacement.
For existing assets, use `uslc --allow-deprecated` with the built-in backend or
construct `usl::Compiler(usl::TargetLimits{}, true)`. The v2 external plugin ABI
has no compatibility flag and continues to compile in strict mode.

## GLSL ES graphics target

Use `uslc --glsl --stage vert|frag -o shader.glsl source.usl` or
`Compiler::glsl(module, stage)` for the checked AST GLSL ES 3.00 backend.
Vertex attributes are named usl_attr_N, varyings usl_vary_N, and fragment
outputs usl_target_N. User identifiers are prefixed u_. Combined texture/sampler
uniform names usl_tex_TEXTUREBINDING_SAMPLERBINDING identify both bindings.
Uniform blocks lower to ordinary named GLSL structs, not binary HLSL layouts.
WebGL 2 lacks compute and storage buffers; reachable unsupported constructs
produce diagnostics rather than being silently replaced. GPU validation is
still required for the generated target, especially less common numeric overloads.
