#include <usl/usl.h>
#include <iostream>
#include <stdexcept>
void require(bool value, const char* message) {
    if (!value)
        throw std::runtime_error(message);
}
template <class F> void rejects(F action, const std::string& text) {
    try {
        action();
    } catch (const usl::CompileError& e) {
        require(e.what() != std::string(), "Empty diagnostic");
        require(e.diagnostic.message.find(text) != std::string::npos, e.what());
        require(e.diagnostic.location.line > 0, "Missing diagnostic location");
        return;
    }
    throw std::runtime_error("Expected a compile diagnostic: " + text);
}
int main() {
    try {
        const std::string valid = R"(
uniform Draw @binding(0) {mat4 transform;vec4 tint;};
texture2D image @binding(1);sampler imageSampler @binding(2);
struct Vertex {vec3 position @location(0);vec2 uv @location(1);};
struct Pixel {vec4 position @position;vec2 uv @location(0);};
float brightness(float value) {float result=0.0;for(int i=0;i<3;i++){result+=value;}if(result>1.0){return 1.0;}else{return result;}}
Pixel vert(Vertex input) {Pixel result;result.position=Draw.transform*vec4(input.position,1.0);result.uv=input.uv;return result;}
vec4 frag(Pixel input) {return sample(image,imageSampler,input.uv)*Draw.tint*brightness(0.25);}
)";
        usl::Compiler compiler(usl::TargetLimits{}, true);
        auto module = compiler.parse(valid, "example.usl");
        require(module.resources().size() == 3 && module.entries().size() == 2,
                "Module declarations missing");
        auto vertex = compiler.hlsl(module, usl::Stage::Vertex);
        auto fragment = compiler.hlsl(module, usl::Stage::Fragment);
        require(vertex.find("mul(") != std::string::npos && vertex.find("TEXCOORD0") != std::string::npos,
                "Matrix/interface lowering failed");
        require(fragment.find(".Sample(") != std::string::npos &&
                    fragment.find("SV_Target0") != std::string::npos,
                "Sampling/fragment lowering failed");
        auto glv = compiler.glsl(module, usl::Stage::Vertex);
        auto glf = compiler.glsl(module, usl::Stage::Fragment);
        require(glv.starts_with("#version 300 es") && glv.find("gl_Position") != std::string::npos &&
                glv.find("out vec2 usl_vary_0") != std::string::npos, "GLSL vertex interface");
        require(glf.find("uniform highp sampler2D usl_tex_1_2") != std::string::npos &&
                glf.find("texture(usl_tex_1_2") != std::string::npos &&
                glf.find("usl_target_0") != std::string::npos, "GLSL fragment sampling");
        require(module.reflectionJSON().find("\"binding\":2") != std::string::npos, "Reflection missing");
        rejects([&] { compiler.parse("/* unterminated", "bad.usl"); }, "Unterminated");
        auto unknown = valid;
        unknown.replace(unknown.find("brightness(0.25)"), 16, "missing(0.25)");
        rejects([&] { compiler.parse(unknown); }, "Unknown function");
        auto type = valid;
        type.replace(type.find("result.uv=input.uv"), 18, "result.uv=vec4(1.0)");
        rejects([&] { compiler.parse(type); }, "Assignment type");
        rejects([&] { compiler.parse("texture2D a @binding(1);sampler b @binding(1);"); },
                "Duplicate resource");
        rejects(
            [&] {
                compiler.parse("float loop(float x){return loop(x);} struct P{vec4 p @position;};vec4 frag(P "
                               "p){return vec4(loop(1.0));}");
            },
            "Recursive");
        auto compute = compiler.parse("rwstorage<vec4> data @binding(3);void compute(uvec3 id @global_id) "
                                      "@workgroup(8,8,1){data[id.x]=vec4(1.0);}");
        require(compiler.hlsl(compute, usl::Stage::Compute).find("numthreads(8, 8, 1)") != std::string::npos,
                "Compute wrapper missing");
        rejects([&] { compiler.hlsl(module, usl::Stage::Compute); }, "Missing compute");
        usl::Compiler strict;
        auto modern = strict.parse(R"(shader Modern
input<Texture2D> albedo(BINDING_0)
input<Sampler> linear(BINDING_1)
input<vec4[]> colors(BINDING_2)
buffer<vec4[]> values(3)

class Pixel:
    position: vec4(POSITION)
    uv: vec2(LOCATION_0)

class Unused:
    value: vec4

def unused(value: vec4) -> vec4:
    return value

def frag(p: Pixel) -> vec4:
    return sample(albedo, linear, p.uv) * colors[0]
)");
        require(modern.resources().size() == 4, "Generic resource declarations missing");
        require(modern.resources()[0].kind == usl::ResourceKind::Texture2D &&
                modern.resources()[1].kind == usl::ResourceKind::Sampler &&
                modern.resources()[2].kind == usl::ResourceKind::Storage &&
                modern.resources()[3].kind == usl::ResourceKind::ReadWriteStorage,
                "Generic resource kind mismatch");
        auto optimized = compiler.hlsl(modern, usl::Stage::Fragment);
        require(optimized.find("struct Unused") == std::string::npos &&
                optimized.find("unused(") == std::string::npos &&
                optimized.find(".Sample(") != std::string::npos,
                "Stage reachability failed");
        rejects([&] { strict.glsl(modern, usl::Stage::Fragment); }, "storage buffers");
        auto modernCompute = strict.parse(R"(shader Compute
buffer<vec4> values(BINDING_0)
workgroup(8, 1, 1)
def compute(id: uvec3(GLOBAL_ID)):
    values[id.x] = vec4(1.0)
)");
        require(strict.hlsl(modernCompute, usl::Stage::Compute).find("SV_DispatchThreadID") != std::string::npos,
                "Modern compute semantic failed");
        rejects([&] { strict.glsl(modernCompute, usl::Stage::Compute); }, "compute shaders");
        auto target = strict.parse(R"(shader Targets
class Pixel:
    position: vec4(POSITION)
class Result:
    color: vec4(TARGET_0)
def frag(p: Pixel) -> Result:
    return Result(vec4(1.0))
)");
        require(strict.hlsl(target, usl::Stage::Fragment).find("SV_Target0") != std::string::npos,
                "Modern target semantic failed");
        rejects([&] { strict.parse("struct P{vec4 p @position;};vec4 frag(P p){return vec4(1.0);}"); }, "USL-E-DEPRECATED");
        rejects([&] { strict.parse("rwstorage<vec4> data(0);"); }, "USL-E-DEPRECATED");
        rejects([&] { strict.parse("input<Texture2D> tex @binding(0);"); }, "USL-E-DEPRECATED");
        rejects([&] { strict.parse("module M\nclass P:\n    p: vec4(BOGUS)\n"); }, "Unknown interface semantic");
        usl::TargetLimits limits;
        limits.textureBindings = 2;
        usl::Compiler limited(limits);
        rejects([&] { limited.parse("input<Texture2D> tex(BINDING_2);"); }, "target limit");
        rejects([&] { compiler.parse("input<Texture2D> tex(BINDING_32);"); }, "target limit");
        std::cout << "USL language tests passed: lexer/parser, types, loops, stages, resources, diagnostics "
                     "and HLSL\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
