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
        browser = p.chromium.launch()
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
            return 'WASM compiler smoke test passed';
        }""")
        print(result)
        browser.close()
finally:
    server.shutdown()
