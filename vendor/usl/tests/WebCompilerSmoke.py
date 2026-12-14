"""Exercise the actual browser WASM API, including virtual imports and diagnostics."""
import functools
import http.server
import pathlib
import sys
import threading
from playwright.sync_api import sync_playwright

root = pathlib.Path(sys.argv[1]).resolve()
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"])
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.add_script_tag(url=f"http://127.0.0.1:{server.server_port}/usl.js")
        result = page.evaluate("""async () => {
            const mod = await createUSL();
            const compile = mod.cwrap('usl_web_compile', 'string', ['string','number','number','number']);
            const error = mod.cwrap('usl_web_error','string',[]);
            mod.FS.writeFile('/color.usl', 'module Color\\ndef blue() -> vec4:\\n    return vec4(0.2, 0.6, 0.86, 1.0)\\n');
            const source = 'shader Test\\nimport "color.usl" as Color\\nclass Pixel:\\n    position: vec4(POSITION)\\ndef frag(p: Pixel) -> vec4:\\n    return Color::blue()\\n';
            mod.FS.writeFile('/main.usl', source);
            const hlsl = compile('/main.usl', 1, 32, 0);
            if (!hlsl.includes('SV_Target0') || error()) throw Error(error() || hlsl);
            mod.FS.writeFile('/main.usl', source.replace('(POSITION)', ' @position'));
            if (compile('/main.usl',1,32,0) || !error().includes('USL-E-DEPRECATED')) throw Error('missing deprecation error: '+error());
            if (!compile('/main.usl',1,32,1).includes('SV_Target0') || error()) throw Error(error());
            const glsl = mod.cwrap('usl_web_compile_glsl','string',['string','number','number','number']);
            mod.FS.writeFile('/main.usl', [
                'shader Test',
                'import "color.usl" as Color',
                'input<Texture2D> image(BINDING_0)',
                'input<Sampler> linear(BINDING_1)',
                'uniform Draw(BINDING_2):',
                '    tint: vec4',
                'class Vertex:',
                '    pos: vec3(LOCATION_0)',
                '    uv: vec2(LOCATION_1)',
                'class Pixel:',
                '    position: vec4(POSITION)',
                '    uv: vec2(LOCATION_0)',
                'def vert(v: Vertex) -> Pixel:',
                '    return Pixel(vec4(v.pos, 1.0), v.uv)',
                'def frag(p: Pixel) -> vec4:',
                '    return Color::blue() * Draw.tint * sample(image, linear, p.uv)'
            ].join('\\n')+'\\n');
            const v=glsl('/main.usl',0,32,0); if(error())throw Error(error());
            const f=glsl('/main.usl',1,32,0); if(error())throw Error(error());
            const canvas=document.createElement('canvas');canvas.width=32;canvas.height=32;
            const gl=canvas.getContext('webgl2');if(!gl)throw Error('WebGL2 unavailable');
            function shader(kind,src){const s=gl.createShader(kind);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s)+'\\n'+src);return s}
            const program=gl.createProgram();gl.attachShader(program,shader(gl.VERTEX_SHADER,v));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,f));gl.linkProgram(program);
            if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
            gl.useProgram(program);gl.uniform4f(gl.getUniformLocation(program,'u_Draw.u_tint'),1,1,1,1);
            const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,0,0,0, 3,-1,0,1,0, -1,3,0,0,1]),gl.STATIC_DRAW);
            gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,20,0);gl.enableVertexAttribArray(1);gl.vertexAttribPointer(1,2,gl.FLOAT,false,20,12);
            const texture=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,texture);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([255,255,255,255]));gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
            gl.uniform1i(gl.getUniformLocation(program,'usl_tex_0_1'),0);gl.viewport(0,0,32,32);gl.drawArrays(gl.TRIANGLES,0,3);
            const pixel=new Uint8Array(4);gl.readPixels(16,16,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
            if(pixel[2]<200||pixel[0]>70)throw Error('Unexpected GLSL pixel '+pixel);
            return 'WASM HLSL and GLSL WebGL smoke tests passed';
        }""")
        print(result)
        browser.close()
finally:
    server.shutdown()
