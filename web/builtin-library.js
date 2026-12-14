// Exact desktop USL node modules; shared source, not a JavaScript shader approximation.
export const builtinFiles={
  "builtin/material.usl": "module IgnisMaterialNodes\n\n# @node {\"title\":\"Tint Color\",\"category\":\"Color\",\"description\":\"Multiply an RGBA color by a tint.\",\"defaults\":{\"tint\":\"vec4(1.0)\"},\"preview\":{\"mode\":\"color\",\"output\":\"value\"}}\ndef tint_color_node(color: vec4, tint: vec4) -> vec4:\n    return color * tint\n\n# @node {\"title\":\"Blend Colors\",\"category\":\"Color\",\"defaults\":{\"amount\":\"0.5\"}}\ndef blend_colors(a: vec4, b: vec4, amount: float) -> vec4:\n    return mix(a, b, amount)\n\n# @node {\"title\":\"UV Transform\",\"category\":\"Coordinates\",\"defaults\":{\"scale\":\"vec2(1.0)\",\"offset\":\"vec2(0.0)\",\"uv\":\"input.uv\"}}\ndef transform_uv(uv: vec2, scale: vec2, offset: vec2) -> vec2:\n    return uv * scale + offset\n\n# @node {\"title\":\"One Minus\",\"category\":\"Math\"}\ndef one_minus(value: float) -> float:\n    return 1.0 - value\n\n# @node {\"title\":\"Remap\",\"category\":\"Math\"}\ndef remap_value(value: float, low: float, high: float) -> float:\n    return low + value * (high - low)\n# @node {\"title\":\"Add Scalars\",\"category\":\"Math / Scalar\"}\ndef add_scalar(a: float, b: float) -> float:\n    return a + b\n\n# @node {\"title\":\"Multiply Scalars\",\"category\":\"Math / Scalar\",\"defaults\":{\"b\":\"1.0\"}}\ndef multiply_scalar(a: float, b: float) -> float:\n    return a * b\n\n# @node {\"title\":\"Sine\",\"category\":\"Math / Scalar\"}\ndef sine_value(value: float) -> float:\n    return sin(value)\n\n# @node {\"title\":\"Scale Color\",\"category\":\"Color\",\"defaults\":{\"amount\":\"1.0\"}}\ndef scale_color(color: vec4, amount: float) -> vec4:\n    return color * amount\n\n# @node {\"title\":\"Compose RGBA\",\"category\":\"Color\",\"defaults\":{\"alpha\":\"1.0\"}}\ndef compose_rgba(red: float, green: float, blue: float, alpha: float) -> vec4:\n    return vec4(red, green, blue, alpha)\n\n# @node {\"title\":\"Color RGB\",\"category\":\"Color\"}\ndef color_rgb(color: vec4) -> vec3:\n    return color.rgb\n\n# @node {\"title\":\"Color Alpha\",\"category\":\"Color\"}\ndef color_alpha(color: vec4) -> float:\n    return color.a\n\n# @node {\"title\":\"Checker Pattern\",\"category\":\"Procedural\",\"defaults\":{\"uv\":\"input.uv\",\"scale\":\"8.0\"},\"preview\":\"scalar\"}\ndef checker_pattern(uv: vec2, scale: float) -> float:\n    cell = floor(uv * scale)\n    return fract((cell.x + cell.y) * 0.5) * 2.0\n\n# @node {\"title\":\"UV Gradient\",\"category\":\"Procedural\",\"defaults\":{\"uv\":\"input.uv\"},\"preview\":\"color\"}\ndef uv_gradient(uv: vec2) -> vec4:\n    return vec4(uv, 0.0, 1.0)\n",
  "builtin/outputs.usl": "module MaterialOutputs\n\n# @node {\"title\":\"Principled BSDF\",\"category\":\"Output\",\"output\":true,\"domain\":\"pbr\",\"description\":\"Metallic/roughness GGX surface with Schlick Fresnel. Normals are in world space.\",\"defaults\":{\"albedo\":\"vec3(0.7, 0.32, 0.12)\",\"normal\":\"input.normal\",\"metallic\":\"0.0\",\"roughness\":\"0.4\",\"specular\":\"0.5\",\"emission\":\"vec3(0.0)\",\"occlusion\":\"1.0\",\"alpha\":\"1.0\",\"view_direction\":\"normalize(MaterialScene.eye.xyz - input.worldPosition)\"}}\ndef principled_bsdf(albedo: vec3, normal: vec3, metallic: float, roughness: float, specular: float, emission: vec3, occlusion: float, alpha: float, view_direction: vec3) -> vec4:\n    n = normalize(normal)\n    v = normalize(view_direction)\n    l = normalize(vec3(-0.45, 0.7, 0.9))\n    h = normalize(v + l)\n    nv = max(dot(n, v), 0.001)\n    nl = max(dot(n, l), 0.0)\n    nh = max(dot(n, h), 0.0)\n    vh = max(dot(v, h), 0.0)\n    metal = clamp(metallic, 0.0, 1.0)\n    r = clamp(roughness, 0.045, 1.0)\n    a = r * r\n    a2 = a * a\n    denom = nh * nh * (a2 - 1.0) + 1.0\n    distribution = a2 / max(3.14159265 * denom * denom, 0.00001)\n    k = (r + 1.0) * (r + 1.0) / 8.0\n    geometry = nv / (nv * (1.0 - k) + k) * nl / (nl * (1.0 - k) + k)\n    f0 = mix(vec3(0.08 * clamp(specular, 0.0, 1.0)), albedo, metal)\n    fresnel = f0 + (vec3(1.0) - f0) * pow(1.0 - vh, 5.0)\n    reflection = fresnel * distribution * geometry / max(4.0 * nv * nl, 0.001)\n    diffuse = (vec3(1.0) - fresnel) * (1.0 - metal) * albedo / 3.14159265\n    ambient = albedo * (0.08 + 0.12 * max(n.y, 0.0)) * clamp(occlusion, 0.0, 1.0)\n    linear_color = ambient + (diffuse + reflection) * nl * 2.5 + emission\n    mapped = linear_color / (linear_color + vec3(1.0))\n    return vec4(pow(max(mapped, vec3(0.0)), vec3(1.0 / 2.2)), clamp(alpha, 0.0, 1.0))\n\n# @node {\"title\":\"Unlit Surface\",\"category\":\"Output\",\"output\":true,\"domain\":\"unlit\",\"defaults\":{\"color\":\"vec4(1.0)\",\"emission\":\"vec3(0.0)\"}}\ndef unlit_surface(color: vec4, emission: vec3) -> vec4:\n    return vec4(color.rgb + emission, color.a)\n"
};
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
