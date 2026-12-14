// Exact desktop USL node modules; shared source, not a JavaScript shader approximation.
export const builtinFiles={
  "builtin/material.usl": "module IgnisMaterialNodes\n\n# @node {\"title\":\"Tint Color\",\"category\":\"Color\",\"description\":\"Multiply an RGBA color by a tint.\",\"defaults\":{\"tint\":\"vec4(1.0)\"},\"preview\":{\"mode\":\"color\",\"output\":\"value\"}}\ndef tint_color_node(color: vec4, tint: vec4) -> vec4:\n    return color * tint\n\n# @node {\"title\":\"Blend Colors\",\"category\":\"Color\",\"defaults\":{\"amount\":\"0.5\"}}\ndef blend_colors(a: vec4, b: vec4, amount: float) -> vec4:\n    return mix(a, b, amount)\n\n# @node {\"title\":\"UV Transform\",\"category\":\"Coordinates\",\"defaults\":{\"scale\":\"vec2(1.0)\",\"offset\":\"vec2(0.0)\",\"uv\":\"input.uv\"}}\ndef transform_uv(uv: vec2, scale: vec2, offset: vec2) -> vec2:\n    return uv * scale + offset\n\n# @node {\"title\":\"One Minus\",\"category\":\"Math\"}\ndef one_minus(value: float) -> float:\n    return 1.0 - value\n\n# @node {\"title\":\"Remap\",\"category\":\"Math\"}\ndef remap_value(value: float, low: float, high: float) -> float:\n    return low + value * (high - low)\n# @node {\"title\":\"Add Scalars\",\"category\":\"Math / Scalar\"}\ndef add_scalar(a: float, b: float) -> float:\n    return a + b\n\n# @node {\"title\":\"Multiply Scalars\",\"category\":\"Math / Scalar\",\"defaults\":{\"b\":\"1.0\"}}\ndef multiply_scalar(a: float, b: float) -> float:\n    return a * b\n\n# @node {\"title\":\"Sine\",\"category\":\"Math / Scalar\"}\ndef sine_value(value: float) -> float:\n    return sin(value)\n\n# @node {\"title\":\"Scale Color\",\"category\":\"Color\",\"defaults\":{\"amount\":\"1.0\"}}\ndef scale_color(color: vec4, amount: float) -> vec4:\n    return color * amount\n\n# @node {\"title\":\"Compose RGBA\",\"category\":\"Color\",\"defaults\":{\"alpha\":\"1.0\"}}\ndef compose_rgba(red: float, green: float, blue: float, alpha: float) -> vec4:\n    return vec4(red, green, blue, alpha)\n\n# @node {\"title\":\"Color RGB\",\"category\":\"Color\"}\ndef color_rgb(color: vec4) -> vec3:\n    return color.rgb\n\n# @node {\"title\":\"Color Alpha\",\"category\":\"Color\"}\ndef color_alpha(color: vec4) -> float:\n    return color.a\n\n# @node {\"title\":\"Checker Pattern\",\"category\":\"Procedural\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"8.0\"},\"preview\":\"scalar\"}\ndef checker_pattern(uv: vec2, scale: float) -> float:\n    cell = floor(uv * scale)\n    return fract((cell.x + cell.y) * 0.5) * 2.0\n\n# @node {\"title\":\"UV Gradient\",\"category\":\"Procedural\",\"defaults\":{\"uv\":\"input.uv\"},\"preview\":\"color\"}\ndef uv_gradient(uv: vec2) -> vec4:\n    return vec4(uv, 0.0, 1.0)\n",
  "builtin/outputs.usl": "module MaterialOutputs\n\n# @node {\"title\":\"Principled BSDF\",\"category\":\"Output\",\"output\":true,\"domain\":\"pbr\",\"description\":\"Metallic/roughness GGX surface with Schlick Fresnel. Normals are in world space.\",\"defaults\":{\"albedo\":\"vec3(0.7, 0.32, 0.12)\",\"normal\":\"input.normal\",\"metallic\":\"0.0\",\"roughness\":\"0.4\",\"specular\":\"0.5\",\"emission\":\"vec3(0.0)\",\"occlusion\":\"1.0\",\"alpha\":\"1.0\",\"view_direction\":\"normalize(MaterialScene.eye.xyz - input.worldPosition)\"}}\ndef principled_bsdf(albedo: vec3, normal: vec3, metallic: float, roughness: float, specular: float, emission: vec3, occlusion: float, alpha: float, view_direction: vec3) -> vec4:\n    n = normalize(normal)\n    v = normalize(view_direction)\n    l = normalize(vec3(-0.45, 0.7, 0.9))\n    h = normalize(v + l)\n    nv = max(dot(n, v), 0.001)\n    nl = max(dot(n, l), 0.0)\n    nh = max(dot(n, h), 0.0)\n    vh = max(dot(v, h), 0.0)\n    metal = clamp(metallic, 0.0, 1.0)\n    r = clamp(roughness, 0.045, 1.0)\n    a = r * r\n    a2 = a * a\n    denom = nh * nh * (a2 - 1.0) + 1.0\n    distribution = a2 / max(3.14159265 * denom * denom, 0.00001)\n    k = (r + 1.0) * (r + 1.0) / 8.0\n    geometry = nv / (nv * (1.0 - k) + k) * nl / (nl * (1.0 - k) + k)\n    f0 = mix(vec3(0.08 * clamp(specular, 0.0, 1.0)), albedo, metal)\n    fresnel = f0 + (vec3(1.0) - f0) * pow(1.0 - vh, 5.0)\n    reflection = fresnel * distribution * geometry / max(4.0 * nv * nl, 0.001)\n    diffuse = (vec3(1.0) - fresnel) * (1.0 - metal) * albedo / 3.14159265\n    ambient = albedo * (0.08 + 0.12 * max(n.y, 0.0)) * clamp(occlusion, 0.0, 1.0)\n    linear_color = ambient + (diffuse + reflection) * nl * 2.5 + emission\n    mapped = linear_color / (linear_color + vec3(1.0))\n    return vec4(pow(max(mapped, vec3(0.0)), vec3(1.0 / 2.2)), clamp(alpha, 0.0, 1.0))\n\n# @node {\"title\":\"Unlit Surface\",\"category\":\"Output\",\"output\":true,\"domain\":\"unlit\",\"defaults\":{\"color\":\"vec4(1.0)\",\"emission\":\"vec3(0.0)\"}}\ndef unlit_surface(color: vec4, emission: vec3) -> vec4:\n    return vec4(color.rgb + emission, color.a)\n"
};
Object.assign(builtinFiles, {
  "builtin/color.usl": "module IgnisColorNodes\n\n# @node {\"title\":\"Luminance\",\"category\":\"Color/Adjust\",\"description\":\"Rec.709 luminance weights for linear RGB. Alpha is ignored.\",\"preview\":\"scalar\"}\ndef color_luminance(color: vec4) -> float:\n    return dot(color.rgb, vec3(0.2126, 0.7152, 0.0722))\n\n# @node {\"title\":\"Saturation\",\"category\":\"Color/Adjust\",\"description\":\"Interpolate from luminance to the input RGB. Zero is grayscale; one preserves color. Alpha is preserved.\",\"defaults\":{\"amount\":\"1.0\"}}\ndef adjust_saturation(color: vec4, amount: float) -> vec4:\n    gray = vec3(color_luminance(color))\n    return vec4(mix(gray, color.rgb, amount), color.a)\n\n# @node {\"title\":\"Contrast\",\"category\":\"Color/Adjust\",\"description\":\"Adjust RGB contrast about a pivot without clipping HDR values. Alpha is preserved.\",\"defaults\":{\"amount\":\"1.0\",\"pivot\":\"0.5\"}}\ndef adjust_contrast(color: vec4, amount: float, pivot: float) -> vec4:\n    return vec4((color.rgb - vec3(pivot)) * amount + vec3(pivot), color.a)\n\n# @node {\"title\":\"Exposure\",\"category\":\"Color/Adjust\",\"description\":\"Multiply linear RGB by 2^stops. Alpha is preserved.\",\"defaults\":{\"stops\":\"0.0\"}}\ndef adjust_exposure(color: vec4, stops: float) -> vec4:\n    return vec4(color.rgb * exp2(stops), color.a)\n\n# @node {\"title\":\"Invert Color\",\"category\":\"Color/Adjust\",\"description\":\"Invert RGB around one; preserve alpha.\"}\ndef invert_color(color: vec4) -> vec4:\n    return vec4(vec3(1.0) - color.rgb, color.a)\n\n# @node {\"title\":\"Color Ramp (2 stops)\",\"category\":\"Color\",\"description\":\"Interpolate between two colors using a clamped mask.\",\"defaults\":{\"factor\":\"0.5\",\"low\":\"vec4(0.0, 0.0, 0.0, 1.0)\",\"high\":\"vec4(1.0)\"}}\ndef two_color_ramp(factor: float, low: vec4, high: vec4) -> vec4:\n    return mix(low, high, clamp(factor, 0.0, 1.0))\n\n# @node {\"title\":\"Multiply Blend\",\"category\":\"Color/Blend\",\"description\":\"Blend base RGB toward base * blend. Factor is clamped; base alpha is preserved.\",\"defaults\":{\"factor\":\"1.0\"}}\ndef multiply_blend(base: vec4, blend: vec4, factor: float) -> vec4:\n    return vec4(mix(base.rgb, base.rgb * blend.rgb, clamp(factor, 0.0, 1.0)), base.a)\n\n# @node {\"title\":\"Screen Blend\",\"category\":\"Color/Blend\",\"description\":\"Screen RGB blend for colors in [0, 1]. Factor is clamped; base alpha is preserved.\",\"defaults\":{\"factor\":\"1.0\"}}\ndef screen_blend(base: vec4, blend: vec4, factor: float) -> vec4:\n    screened = vec3(1.0) - (vec3(1.0) - base.rgb) * (vec3(1.0) - blend.rgb)\n    return vec4(mix(base.rgb, screened, clamp(factor, 0.0, 1.0)), base.a)\n",
  "builtin/coordinates.usl": "module IgnisCoordinateNodes\n\n# @node {\"title\":\"Rotate UV\",\"category\":\"Coordinates\",\"description\":\"Rotate UVs about a center. Angle is in radians.\",\"defaults\":{\"uv\":\"input.uv\",\"angle\":\"0.0\",\"center\":\"vec2(0.5)\"}}\ndef rotate_uv(uv: vec2, angle: float, center: vec2) -> vec2:\n    position = uv - center\n    c = cos(angle)\n    s = sin(angle)\n    return vec2(position.x * c - position.y * s, position.x * s + position.y * c) + center\n\n# @node {\"title\":\"Tile UV\",\"category\":\"Coordinates\",\"description\":\"Scale, offset and repeat UV coordinates with fract.\",\"defaults\":{\"uv\":\"input.uv\",\"tiling\":\"vec2(1.0)\",\"offset\":\"vec2(0.0)\"}}\ndef tile_uv(uv: vec2, tiling: vec2, offset: vec2) -> vec2:\n    return fract(uv * tiling + offset)\n\n# @node {\"title\":\"Polar Coordinates\",\"category\":\"Coordinates\",\"description\":\"Convert UVs to (radius, angle in turns). Angle wraps from -0.5 to 0.5.\",\"defaults\":{\"uv\":\"input.uv\",\"center\":\"vec2(0.5)\"}}\ndef polar_coordinates(uv: vec2, center: vec2) -> vec2:\n    delta = uv - center\n    return vec2(length(delta), atan2(delta.y, delta.x) / 6.28318530718)\n\n# @node {\"title\":\"Flipbook UV\",\"category\":\"Coordinates\",\"description\":\"UVs for a frame in a left-to-right, top-to-bottom sprite grid. Columns, rows and frame are rounded down; negative frames wrap.\",\"defaults\":{\"uv\":\"input.uv\",\"columns\":\"4.0\",\"rows\":\"4.0\",\"frame\":\"0.0\"}}\ndef flipbook_uv(uv: vec2, columns: float, rows: float, frame: float) -> vec2:\n    grid = max(floor(vec2(columns, rows)), vec2(1.0))\n    count = grid.x * grid.y\n    index = floor(frame) - floor(floor(frame) / count) * count\n    cell = vec2(mod(index, grid.x), floor(index / grid.x))\n    return (uv + cell) / grid\n",
  "builtin/math.usl": "module IgnisMathNodes\n\n# @node {\"title\":\"Map Range\",\"category\":\"Math/Range\",\"description\":\"Map between arbitrary ranges; reversed input ranges work. Equal endpoints return out_min. Optionally clamp the interpolation factor.\",\"defaults\":{\"value\":\"0.5\",\"in_min\":\"0.0\",\"in_max\":\"1.0\",\"out_min\":\"0.0\",\"out_max\":\"1.0\",\"clamped\":\"True\"},\"preview\":\"scalar\"}\ndef map_range(value: float, in_min: float, in_max: float, out_min: float, out_max: float, clamped: bool) -> float:\n    span = in_max - in_min\n    if abs(span) < 0.000001:\n        return out_min\n    t = (value - in_min) / span\n    if clamped:\n        t = clamp(t, 0.0, 1.0)\n    return mix(out_min, out_max, t)\n\n# @node {\"title\":\"Inverse Lerp\",\"category\":\"Math/Range\",\"description\":\"Unclamped factor between two endpoints. Equal endpoints return zero.\",\"defaults\":{\"value\":\"0.5\",\"a\":\"0.0\",\"b\":\"1.0\"},\"preview\":\"scalar\"}\ndef inverse_lerp(value: float, a: float, b: float) -> float:\n    if abs(b - a) < 0.000001:\n        return 0.0\n    return (value - a) / (b - a)\n\n# @node {\"title\":\"Ping Pong\",\"category\":\"Math/Range\",\"description\":\"Triangle wave from zero to the absolute length and back.\",\"defaults\":{\"value\":\"0.5\",\"length\":\"1.0\"},\"preview\":\"scalar\"}\ndef ping_pong(value: float, length: float) -> float:\n    extent = max(abs(length), 0.000001)\n    wrapped = value - floor(value / (2.0 * extent)) * (2.0 * extent)\n    return extent - abs(wrapped - extent)\n\n# @node {\"title\":\"Posterize\",\"category\":\"Math/Range\",\"description\":\"Quantize a [0, 1] value into at least two equally spaced levels.\",\"defaults\":{\"value\":\"0.5\",\"levels\":\"4.0\"},\"preview\":\"scalar\"}\ndef posterize(value: float, levels: float) -> float:\n    steps = max(floor(levels) - 1.0, 1.0)\n    return floor(clamp(value, 0.0, 1.0) * steps + 0.5) / steps\n\n# @node {\"title\":\"Compare\",\"category\":\"Math/Scalar\",\"description\":\"One when A and B differ by no more than epsilon; otherwise zero.\",\"defaults\":{\"epsilon\":\"0.001\"},\"preview\":\"scalar\"}\ndef compare_values(a: float, b: float, epsilon: float) -> float:\n    if abs(a - b) <= abs(epsilon):\n        return 1.0\n    return 0.0\n\n# @node {\"title\":\"Safe Divide\",\"category\":\"Math/Scalar\",\"description\":\"Divide scalars; return zero when the denominator is near zero.\",\"defaults\":{\"numerator\":\"1.0\",\"denominator\":\"1.0\"},\"preview\":\"scalar\"}\ndef safe_divide(numerator: float, denominator: float) -> float:\n    if abs(denominator) < 0.000001:\n        return 0.0\n    return numerator / denominator\n\n# @node {\"title\":\"Degrees to Radians\",\"category\":\"Math/Angles\",\"preview\":\"scalar\"}\ndef degrees_to_radians(degrees: float) -> float:\n    return degrees * 0.01745329252\n\n# @node {\"title\":\"Radians to Degrees\",\"category\":\"Math/Angles\",\"preview\":\"scalar\"}\ndef radians_to_degrees(radians: float) -> float:\n    return radians * 57.2957795131\n\n# @node {\"title\":\"Vector Distance\",\"category\":\"Math/Vector\",\"description\":\"Euclidean distance between two 3D points.\",\"preview\":\"scalar\"}\ndef vector_distance(a: vec3, b: vec3) -> float:\n    return length(a - b)\n\n# @node {\"title\":\"Reflect Vector\",\"category\":\"Math/Vector\",\"description\":\"Reflect an incident vector about a normalized normal. Both vectors must share a coordinate space.\",\"defaults\":{\"incident\":\"vec3(0.0, -1.0, 0.0)\",\"normal\":\"vec3(0.0, 1.0, 0.0)\"},\"preview\":\"normal\"}\ndef reflect_vector(incident: vec3, normal: vec3) -> vec3:\n    return reflect(incident, normalize(normal))\n\n# @node {\"title\":\"Combine XYZ\",\"category\":\"Math/Vector\"}\ndef combine_xyz(x: float, y: float, z: float) -> vec3:\n    return vec3(x, y, z)\n\nclass IgnisVectorChannels:\n    x: float\n    y: float\n    z: float\n    w: float\n\n# @node {\"title\":\"Separate XYZW\",\"category\":\"Math/Vector\",\"description\":\"Expose the four scalar components of a vector.\",\"defaults\":{\"value\":\"vec4(0.0)\"},\"preview\":\"off\"}\ndef separate_xyzw(value: vec4) -> IgnisVectorChannels:\n    return IgnisVectorChannels(value.x, value.y, value.z, value.w)\n",
  "builtin/procedural.usl": "module IgnisProceduralNodes\n\n# Classic gradient noise adapted to USL from webgl-noise classicnoise2D.glsl.\n# Copyright (c) 2011-2016 Stefan Gustavson; MIT license.\n# See LICENSE.webgl-noise.txt and README.md for source and adaptation details.\n\ndef _ignis_noise_mod289(x: vec4) -> vec4:\n    return x - floor(x * (1.0 / 289.0)) * 289.0\n\ndef _ignis_noise_permute(x: vec4) -> vec4:\n    return _ignis_noise_mod289(((x * 34.0) + 10.0) * x)\n\n# Shared kernel: a positive period wraps the integer lattice before permutation.\ndef _ignis_perlin_kernel(position: vec2, period: vec2) -> float:\n    lattice = floor(position.xyxy) + vec4(0.0, 0.0, 1.0, 1.0)\n    offset = fract(position.xyxy) - vec4(0.0, 0.0, 1.0, 1.0)\n    if period.x > 0.0 and period.y > 0.0:\n        lattice = lattice - floor(lattice / period.xyxy) * period.xyxy\n    lattice = _ignis_noise_mod289(lattice)\n    indices = _ignis_noise_permute(_ignis_noise_permute(lattice.xzxz) + lattice.yyww)\n    gx = fract(indices * (1.0 / 41.0)) * 2.0 - 1.0\n    gy = abs(gx) - 0.5\n    gx = gx - floor(gx + 0.5)\n    g00 = vec2(gx.x, gy.x)\n    g10 = vec2(gx.y, gy.y)\n    g01 = vec2(gx.z, gy.z)\n    g11 = vec2(gx.w, gy.w)\n    norm = vec4(1.79284291400159) - 0.85373472095314 * vec4(dot(g00, g00), dot(g10, g10), dot(g01, g01), dot(g11, g11))\n    n00 = norm.x * dot(g00, vec2(offset.x, offset.y))\n    n10 = norm.y * dot(g10, vec2(offset.z, offset.y))\n    n01 = norm.z * dot(g01, vec2(offset.x, offset.w))\n    n11 = norm.w * dot(g11, vec2(offset.z, offset.w))\n    t = offset.xy\n    fade = t * t * t * (t * (t * 6.0 - 15.0) + 10.0)\n    nx = mix(vec2(n00, n01), vec2(n10, n11), fade.x)\n    return 2.3 * mix(nx.x, nx.y, fade.y)\n\n# Signed classic 2D gradient noise, approximately [-1, 1].\n# @node {\"title\":\"Perlin Noise 2D\",\"category\":\"Procedural/Noise\",\"description\":\"Texture-free classic Perlin gradient noise, approximately [-1, 1]. MIT adaptation of Stefan Gustavson's webgl-noise. Use Noise Texture for a [0, 1] mask.\",\"defaults\":{\"position\":\"input.uv * 8.0\"},\"preview\":\"scalar\"}\ndef perlin_noise_2d(position: vec2) -> float:\n    return _ignis_perlin_kernel(position, vec2(0.0))\n\n# @node {\"title\":\"Noise Texture\",\"category\":\"Procedural/Noise\",\"description\":\"Classic Perlin noise remapped and clamped to [0, 1]. Scale controls frequency; offset translates the pattern.\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"8.0\",\"offset\":\"vec2(0.0)\"},\"preview\":\"scalar\"}\ndef noise_texture(uv: vec2, scale: float, offset: vec2) -> float:\n    return clamp(perlin_noise_2d(uv * scale + offset) * 0.5 + 0.5, 0.0, 1.0)\n\n# @node {\"title\":\"Tileable Perlin 2D\",\"category\":\"Procedural/Noise\",\"description\":\"Signed gradient noise with a repeating integer lattice. Period is rounded down and clamped to at least one cell. Points separated by period have the same value.\",\"defaults\":{\"position\":\"input.uv * 8.0\",\"period\":\"vec2(8.0)\"},\"preview\":\"scalar\"}\ndef tileable_perlin_2d(position: vec2, period: vec2) -> float:\n    return _ignis_perlin_kernel(position, max(floor(period), vec2(1.0)))\n\n# @node {\"title\":\"Fractal Noise (fBM)\",\"category\":\"Procedural/Noise\",\"description\":\"Normalized sum of up to eight Perlin octaves, mapped to [0, 1]. Lacunarity increases frequency; gain reduces amplitude.\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"5.0\",\"octaves\":\"5\",\"lacunarity\":\"2.0\",\"gain\":\"0.5\"},\"preview\":\"scalar\"}\ndef fractal_noise(uv: vec2, scale: float, octaves: int, lacunarity: float, gain: float) -> float:\n    position = uv * scale\n    amplitude = 1.0\n    total = 0.0\n    weight = 0.0\n    for octave in range(8):\n        if octave < octaves:\n            total += perlin_noise_2d(position) * amplitude\n            weight += amplitude\n            position = position * max(lacunarity, 0.001) + vec2(17.1, 9.2)\n            amplitude *= clamp(gain, 0.0, 1.0)\n    return clamp(0.5 + 0.5 * total / max(weight, 0.00001), 0.0, 1.0)\n\n# @node {\"title\":\"Noise Turbulence\",\"category\":\"Procedural/Noise\",\"description\":\"Five octaves of absolute Perlin noise for clouds, fire and marble masks.\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"6.0\"},\"preview\":\"scalar\"}\ndef noise_turbulence(uv: vec2, scale: float) -> float:\n    position = uv * scale\n    total = 0.0\n    amplitude = 0.5\n    for octave in range(5):\n        total += abs(perlin_noise_2d(position)) * amplitude\n        position = position * 2.0 + vec2(13.2, 7.1)\n        amplitude *= 0.5\n    return clamp(total / 0.96875, 0.0, 1.0)\n\n# Original cell hash used by the following nodes. This is not a Perlin implementation.\ndef _ignis_cell_random(cell: vec2) -> vec2:\n    seed = vec2(dot(cell, vec2(127.1, 311.7)), dot(cell, vec2(269.5, 183.3)))\n    return fract(sin(seed) * 43758.5453)\n\n# @node {\"title\":\"White Noise 2D\",\"category\":\"Procedural/Noise\",\"description\":\"Deterministic [0, 1] random value per grid cell. Uses a sine hash; exact values can differ between GPU backends.\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"64.0\"},\"preview\":\"scalar\"}\ndef white_noise_2d(uv: vec2, scale: float) -> float:\n    return _ignis_cell_random(floor(uv * scale)).x\n\n# @node {\"title\":\"Voronoi Distance\",\"category\":\"Procedural/Noise\",\"description\":\"Distance to the nearest jittered cell position (F1), searching a 3x3 neighborhood. Jitter is clamped to [0, 1].\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"8.0\",\"jitter\":\"1.0\"},\"preview\":\"scalar\"}\ndef voronoi_distance(uv: vec2, scale: float, jitter: float) -> float:\n    position = uv * scale\n    cell = floor(position)\n    local = fract(position)\n    nearest = 8.0\n    for y in range(-1, 2):\n        for x in range(-1, 2):\n            neighbor = vec2(float(x), float(y))\n            feature = mix(vec2(0.5), _ignis_cell_random(cell + neighbor), clamp(jitter, 0.0, 1.0))\n            delta = neighbor + feature - local\n            nearest = min(nearest, dot(delta, delta))\n    return sqrt(nearest)\n\n# @node {\"title\":\"Wave Bands\",\"category\":\"Procedural/Patterns\",\"description\":\"Sine bands in the U direction, in [0, 1]. Rotate the UVs to change direction.\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"8.0\",\"phase\":\"0.0\"},\"preview\":\"scalar\"}\ndef wave_bands(uv: vec2, scale: float, phase: float) -> float:\n    return 0.5 + 0.5 * sin(uv.x * scale * 6.28318530718 + phase)\n\n# @node {\"title\":\"Radial Gradient\",\"category\":\"Procedural/Patterns\",\"description\":\"A circular [0, 1] falloff from center to radius.\",\"defaults\":{\"uv\":\"input.uv\",\"center\":\"vec2(0.5)\",\"radius\":\"0.5\"},\"preview\":\"scalar\"}\ndef radial_gradient(uv: vec2, center: vec2, radius: float) -> float:\n    return clamp(1.0 - length(uv - center) / max(abs(radius), 0.00001), 0.0, 1.0)\n",
  "builtin/shading.usl": "module IgnisShadingNodes\n\n# @node {\"title\":\"Fresnel\",\"category\":\"Shading\",\"geometry\":true,\"description\":\"Artist Fresnel rim: (1 - saturate(N dot V)) ^ power. Uses surface normal and camera direction by default. Supplied vectors must share a coordinate space.\",\"defaults\":{\"normal\":\"input.normal\",\"view_direction\":\"normalize(MaterialScene.eye.xyz - input.worldPosition)\",\"power\":\"5.0\"},\"preview\":\"scalar\"}\ndef fresnel_effect(normal: vec3, view_direction: vec3, power: float) -> float:\n    nv = clamp(dot(normalize(normal), normalize(view_direction)), 0.0, 1.0)\n    return pow(max(1.0 - nv, 0.0), max(power, 0.0001))\n\n# Schlick's approximation to dielectric reflectance. Original USL implementation.\n# @node {\"title\":\"Fresnel (IOR)\",\"category\":\"Shading\",\"geometry\":true,\"description\":\"Schlick dielectric reflectance against air. IOR 1.5 gives approximately 4% reflection at normal incidence. Uses the current surface and camera by default.\",\"defaults\":{\"normal\":\"input.normal\",\"view_direction\":\"normalize(MaterialScene.eye.xyz - input.worldPosition)\",\"ior\":\"1.5\"},\"preview\":\"scalar\"}\ndef fresnel_ior(normal: vec3, view_direction: vec3, ior: float) -> float:\n    eta = max(ior, 0.0001)\n    ratio = (1.0 - eta) / (1.0 + eta)\n    f0 = ratio * ratio\n    return f0 + (1.0 - f0) * fresnel_effect(normal, view_direction, 5.0)\n\n# @node {\"title\":\"Surface Normal\",\"category\":\"Inputs/Geometry\",\"geometry\":true,\"description\":\"World-space interpolated mesh normal, normalized before use.\",\"defaults\":{\"normal\":\"input.normal\"},\"preview\":\"normal\"}\ndef surface_normal(normal: vec3) -> vec3:\n    return normalize(normal)\n\n# @node {\"title\":\"View Direction\",\"category\":\"Inputs/Geometry\",\"geometry\":true,\"description\":\"World-space direction from the surface to the current camera.\",\"defaults\":{\"direction\":\"normalize(MaterialScene.eye.xyz - input.worldPosition)\"},\"preview\":\"normal\"}\ndef surface_view_direction(direction: vec3) -> vec3:\n    return normalize(direction)\n\n# @node {\"title\":\"World Position\",\"category\":\"Inputs/Geometry\",\"geometry\":true,\"description\":\"Current surface position in world space.\",\"defaults\":{\"position\":\"input.worldPosition\"}}\ndef surface_world_position(position: vec3) -> vec3:\n    return position\n\n# @node {\"title\":\"Unpack Normal\",\"category\":\"Shading/Normals\",\"description\":\"Decode an RGB normal texture from [0, 1] to [-1, 1], scale XY strength and normalize. Result remains in the texture's tangent space; transform it before world-space lighting.\",\"defaults\":{\"color\":\"vec3(0.5, 0.5, 1.0)\",\"strength\":\"1.0\"},\"preview\":\"normal\"}\ndef unpack_normal(color: vec3, strength: float) -> vec3:\n    n = color * 2.0 - vec3(1.0)\n    return normalize(vec3(n.xy * strength, n.z))\n\n# @node {\"title\":\"Blend Normals\",\"category\":\"Shading/Normals\",\"description\":\"Whiteout blending for two normalized normals in the same tangent space.\",\"defaults\":{\"a\":\"vec3(0.0, 0.0, 1.0)\",\"b\":\"vec3(0.0, 0.0, 1.0)\"},\"preview\":\"normal\"}\ndef blend_normals(a: vec3, b: vec3) -> vec3:\n    return normalize(vec3(a.xy + b.xy, a.z * b.z))\n"
});
export const sampleMaterials={
  "Reference": {
    "format": "ignis.material",
    "version": 1,
    "meta": {
      "name": "Reference Tint",
      "domain": "unlit",
      "description": "Image sample tinted with a reusable USL node.",
      "source_policy": "expressions-and-calls; preserve-control-flow-source",
      "schema": 1
    },
    "images": [
      {
        "id": "reference",
        "path": "../textures/reference.png",
        "color_space": "linear"
      }
    ],
    "usl": [
      {
        "path": "../usl/nodes/material.usl"
      }
    ],
    "graph": {
      "version": 2,
      "kind": "usl_graph",
      "functions": [
        {
          "name": "frag",
          "params": [
            {
              "name": "input",
              "type": "Pixel"
            }
          ],
          "return_type": "vec4",
          "signature": "def frag(input: Pixel) -> vec4:",
          "decorators": "",
          "nodes": [
            {
              "op": "reference",
              "title": "Texture Coordinates",
              "type": "vec2",
              "inputs": [],
              "input_ports": [],
              "id": "frag_new_0",
              "position": [
                0,
                20
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "vec2"
                }
              ],
              "expression": "input.uv"
            },
            {
              "op": "image",
              "title": "Sample / reference",
              "type": "vec4",
              "inputs": [
                [
                  "frag_new_0",
                  "value"
                ]
              ],
              "input_ports": [
                {
                  "name": "UV",
                  "type": "vec2",
                  "default": "input.uv"
                }
              ],
              "id": "frag_new_1",
              "position": [
                300,
                20
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "vec4"
                }
              ],
              "image": "reference"
            },
            {
              "op": "literal",
              "title": "Vec4",
              "type": "vec4",
              "value": "vec4(1.0, 0.65, 0.2, 1.0)",
              "inputs": [],
              "input_ports": [],
              "id": "frag_new_2",
              "position": [
                300,
                230
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "vec4"
                }
              ]
            },
            {
              "op": "call",
              "title": "Tint Color",
              "type": "vec4",
              "function": "tint_color_node",
              "input_ports": [
                {
                  "name": "color",
                  "type": "vec4",
                  "default": "vec4(0.0)"
                },
                {
                  "name": "tint",
                  "type": "vec4",
                  "default": "vec4(1.0)"
                }
              ],
              "inputs": [
                [
                  "frag_new_1",
                  "value"
                ],
                [
                  "frag_new_2",
                  "value"
                ]
              ],
              "id": "frag_new_3",
              "position": [
                600,
                20
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "vec4"
                }
              ]
            },
            {
              "id": "material_output",
              "op": "return",
              "title": "Material Output",
              "type": "void",
              "inputs": [
                [
                  "frag_new_3",
                  "value"
                ]
              ],
              "input_ports": [
                {
                  "name": "Color",
                  "type": "vec4",
                  "default": "vec4(0.0)"
                }
              ],
              "outputs": [],
              "position": [
                930,
                20
              ]
            }
          ],
          "sequence": [
            "material_output"
          ],
          "source_line": 21
        }
      ],
      "active": "frag",
      "comments": []
    }
  },
  "Principled": {
    "format": "ignis.material",
    "version": 1,
    "meta": {
      "name": "Principled Surface",
      "domain": "pbr",
      "description": "Named material inputs drive a USL-defined metallic / roughness surface.",
      "source_policy": "expressions-and-calls; preserve-control-flow-source",
      "schema": 1
    },
    "images": [],
    "inputs": [
      {
        "id": "Albedo",
        "name": "Albedo",
        "type": "vec3",
        "value": [
          0.7,
          0.22,
          0.08
        ],
        "semantic": "value"
      },
      {
        "id": "Metallic",
        "name": "Metallic",
        "type": "float",
        "value": 0.65,
        "semantic": "value"
      },
      {
        "id": "Roughness",
        "name": "Roughness",
        "type": "float",
        "value": 0.3,
        "semantic": "value"
      },
      {
        "id": "Time",
        "name": "Time",
        "type": "float",
        "value": 0,
        "semantic": "time"
      }
    ],
    "usl": [
      {
        "path": "../usl/nodes/material.usl"
      },
      {
        "path": "../usl/nodes/outputs.usl"
      }
    ],
    "graph": {
      "version": 2,
      "kind": "usl_graph",
      "functions": [
        {
          "name": "frag",
          "params": [
            {
              "name": "input",
              "type": "Pixel"
            }
          ],
          "return_type": "vec4",
          "signature": "def frag(input: Pixel) -> vec4:",
          "decorators": "",
          "nodes": [
            {
              "id": "material_output",
              "op": "return",
              "title": "Principled BSDF",
              "type": "void",
              "inputs": [
                [
                  "frag_new_0",
                  "value"
                ],
                null,
                [
                  "frag_new_1",
                  "value"
                ],
                [
                  "frag_new_2",
                  "value"
                ],
                null,
                null,
                null,
                null,
                null
              ],
              "input_ports": [
                {
                  "name": "albedo",
                  "type": "vec3",
                  "default": "vec3(0.7, 0.32, 0.12)"
                },
                {
                  "name": "normal",
                  "type": "vec3",
                  "default": "input.normal"
                },
                {
                  "name": "metallic",
                  "type": "float",
                  "default": "0.0"
                },
                {
                  "name": "roughness",
                  "type": "float",
                  "default": "0.4"
                },
                {
                  "name": "specular",
                  "type": "float",
                  "default": "0.5"
                },
                {
                  "name": "emission",
                  "type": "vec3",
                  "default": "vec3(0.0)"
                },
                {
                  "name": "occlusion",
                  "type": "float",
                  "default": "1.0"
                },
                {
                  "name": "alpha",
                  "type": "float",
                  "default": "1.0"
                },
                {
                  "name": "view_direction",
                  "type": "vec3",
                  "default": "normalize(MaterialScene.eye.xyz - input.worldPosition)"
                }
              ],
              "outputs": [],
              "position": [
                400,
                80
              ],
              "function": "principled_bsdf"
            },
            {
              "op": "material_input",
              "title": "Albedo",
              "type": "vec3",
              "inputs": [],
              "input_ports": [],
              "id": "frag_new_0",
              "position": [
                0,
                0
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "vec3"
                }
              ],
              "input": "Albedo"
            },
            {
              "op": "material_input",
              "title": "Metallic",
              "type": "float",
              "inputs": [],
              "input_ports": [],
              "id": "frag_new_1",
              "position": [
                0,
                180
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "float"
                }
              ],
              "input": "Metallic"
            },
            {
              "op": "material_input",
              "title": "Roughness",
              "type": "float",
              "inputs": [],
              "input_ports": [],
              "id": "frag_new_2",
              "position": [
                0,
                360
              ],
              "outputs": [
                {
                  "name": "value",
                  "type": "float"
                }
              ],
              "input": "Roughness"
            }
          ],
          "sequence": [
            "material_output"
          ],
          "source_line": 21
        }
      ],
      "active": "frag",
      "comments": []
    }
  }
};
