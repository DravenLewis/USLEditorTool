// Browser ESM adaptation of language/catalog.js.

// Keep aligned with lib/usl/src/Compiler.cpp. These are USL helpers, not Python's standard library.
const types = ['bool', 'int', 'uint', 'float', 'vec2', 'vec3', 'vec4', 'ivec2', 'ivec3', 'ivec4',
    'uvec2', 'uvec3', 'uvec4', 'mat2', 'mat3', 'mat4', 'Texture2D', 'Sampler'];
const keywords = ['shader', 'module', 'import', 'class', 'uniform', 'input', 'output', 'buffer', 'shared', 'var', 'const', 'as', 'workgroup', 'def', 'if', 'elif', 'else', 'while', 'for', 'in', 'range', 'and', 'or', 'not', 'return',
    'break', 'continue', 'pass', 'discard', 'True', 'False', 'None'];
const annotations = [
    ['location', ['0'], 'Vertex attributes and stage varyings. Locations must be below 32.'],
    ['position', [], 'Clip-space vertex output: vec4 @position.'],
    ['target', ['0'], 'Fragment color output: vec4 @target(n). Use one target annotation per fragment color output.'],
    ['vertex_id', [], 'Built-in vertex index.'], ['instance_id', [], 'Built-in instance index.'],
    ['global_id', [], 'Compute invocation index: uvec3 @global_id.'],
    ['local_id', [], 'Compute invocation index within a workgroup.'],
    ['group_id', [], 'Compute workgroup index.'],
    ['workgroup', ['8', '8', '1'], 'Decorator preceding def compute: @workgroup(x, y, z).']
];
const builtins = new Map();
function add(name, args, result, description) {
    builtins.set(name, { name, kind: 'function', params: args.map(([name, type]) => ({ name, type })),
        type: result, signature: `${name}(${args.map(([n, t]) => `${n}: ${t}`).join(', ')}) -> ${result}`,
        documentation: description });
}
for (const name of ['sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'sqrt', 'abs', 'floor', 'ceil', 'round',
    'fract', 'normalize', 'saturate', 'exp', 'exp2', 'log', 'log2', 'sign', 'dFdx', 'dFdy', 'transpose']) {
    add(name, [['value', 'T']], 'T', {
        normalize: 'Returns a unit floating-point vector.', saturate: 'Clamps to [0, 1].',
        fract: 'Returns the fractional part.', transpose: 'Transposes a matrix.',
        dFdx: 'Screen-space derivative in X; use in fragment shaders.',
        dFdy: 'Screen-space derivative in Y; use in fragment shaders.'
    }[name] || 'Component-wise numeric helper; T follows the operand type.');
}
for (const name of ['min', 'max', 'pow', 'atan2', 'mod', 'reflect', 'step', 'distance', 'dot', 'cross']) {
    const result = ['dot', 'distance'].includes(name) ? 'float' : name === 'cross' ? 'vec3' : 'T';
    add(name, [['a', 'T'], ['b', 'T']], result, {
        dot: 'Dot product of matching vectors.', cross: 'Cross product of two vec3 values.',
        reflect: 'Reflects an incident floating-point vector about a normal.',
        step: 'step(edge, value): 0 below edge, otherwise 1.'
    }[name] || 'Numeric helper; vector shapes must match (a scalar second argument may broadcast).');
}
add('length', [['value', 'T']], 'float', 'Returns vector length.');
add('clamp', [['value', 'T'], ['low', 'T'], ['high', 'T']], 'T', 'Clamps value between low and high.');
add('mix', [['a', 'T'], ['b', 'T'], ['amount', 'T']], 'T', 'Linear interpolation: a * (1 - amount) + b * amount.');
add('smoothstep', [['edge0', 'T'], ['edge1', 'T'], ['value', 'T']], 'T', 'Smooth Hermite interpolation between edges.');
add('sample', [['texture', 'texture2D'], ['sampler', 'sampler'], ['uv', 'vec2']], 'vec4', 'Samples a texture with implicit mip selection.');
add('sampleLevel', [['texture', 'texture2D'], ['sampler', 'sampler'], ['uv', 'vec2'], ['lod', 'float']], 'vec4', 'Samples an explicit mip level.');
add('range', [['stop', 'int']], 'range', 'Counted loops: range(stop), range(start, stop), range(start, stop, step). Step is a nonzero constant integer.');

export { types, keywords, annotations, builtins };
