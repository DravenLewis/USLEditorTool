"""Browser smoke tests for the graph and optional real compiler worker."""
import argparse
import functools
import http.server
import pathlib
import threading
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser()
parser.add_argument("--wasm", action="store_true")
args = parser.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        base = f"http://127.0.0.1:{server.server_port}"
        page.goto(base + "/tests/graph-smoke.html")
        expect(page.locator("#result")).to_have_text("PASS")
        page.goto(base)
        expect(page.locator(".menu-bar")).to_be_visible()
        assert page.locator("#code-library").bounding_box()["x"] < page.locator("#code-editor-dock").bounding_box()["x"] < page.locator("#code-preview-dock").bounding_box()["x"]
        if args.wasm:
            expect(page.locator("#status")).to_have_text("Compiler ready", timeout=30000)
            page.locator("#compile").click()
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
            expect(page.locator("#output")).to_contain_text("SV_Target0")
            page.locator("#code-preview-run").click()
            expect(page.locator("#code-preview-status")).to_have_text("Compiled USL shader ready", timeout=30000)
            page.wait_for_function("""() => {const c=document.getElementById("code-preview"),gl=c.getContext("webgl2"),p=new Uint8Array(4);gl.readPixels(160,160,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);return p[2]>p[0]+20}""", timeout=30000)
        expect(page.locator("#highlight .tok-keyword").first).to_have_text("shader")
        expect(page.locator("#line-numbers")).to_contain_text("1")
        expect(page.locator("#outline")).to_contain_text("frag")
        original = page.locator("#source").input_value()
        page.locator("#source").fill(original + "\n# completion test\n")
        page.locator("#source").press("End")
        page.locator("#source").press("Control+End")
        page.locator("#source").press("v")
        page.locator("#source").press("e")
        expect(page.locator("#completions")).to_be_visible()
        expect(page.locator("#completions")).to_contain_text("vec4")
        page.locator("#source").press("Escape")
        page.locator("#source").fill(original)
        page.locator("#graph-tab").click()
        assert page.locator("#graph-library").bounding_box()["x"] < page.locator("#graph-editor-dock").bounding_box()["x"] < page.locator("#graph-inspector").bounding_box()["x"]
        assert page.locator("#graph-inspector").bounding_box()["y"] < page.locator("#graph-preview-dock").bounding_box()["y"]
        expect(page.locator("#graph-bottom")).not_to_be_visible()
        page.locator(".menu").filter(has=page.get_by_text("View", exact=True)).locator("summary").click()
        page.locator('[data-command="view-generated"]').click()
        expect(page.locator("#graph-source-text")).to_be_visible()
        page.locator("#graph-bottom-close").click()
        if args.wasm:
            expect(page.locator("#preview-status")).to_have_text("Compiled USL preview ready", timeout=30000)
            pixel = page.locator("#material-preview").evaluate("""canvas => {
            const gl = canvas.getContext("webgl2");
            const pixel = new Uint8Array(4);
            gl.readPixels(160,160,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
            return [...pixel];
        }""")
            assert pixel[2] > pixel[0] + 20, pixel
        else:
            expect(page.locator("#preview-status")).to_contain_text("Compiler unavailable")
        page.locator(".graph-node[data-node-id=color] .node-preview summary").click()
        if args.wasm:
            expect(page.locator("#node-preview-status")).to_have_text("Compiled USL preview ready", timeout=30000)
            assert page.locator(".node-thumbnail").first.evaluate("""c=>{const p=c.getContext("2d").getImageData(48,48,1,1).data;return p[2]>p[0]+20}""")
        page.locator("#graph-zoom-in").click()
        expect(page.locator("#graph-zoom-label")).to_have_text("120%")
        page.locator("#graph-zoom-out").click()
        page.locator("#custom-add").click()
        page.locator("#custom-save").click()
        expect(page.locator("#custom-palette")).to_contain_text("Tint Strength")
        expect(page.locator("#graph-nodes .graph-node")).to_have_count(2)
        page.get_by_role("button", name="Scale Color", exact=True).click()
        expect(page.locator("#graph-nodes .graph-node")).to_have_count(3)
        page.get_by_role("button", name="Output Color", exact=True).click()
        page.get_by_role("button", name="Scale Color input Color", exact=True).click()
        page.get_by_role("button", name="Output Scale Color", exact=True).click()
        page.get_by_role("button", name="Material Output input Color", exact=True).click()
        expect(page.locator("#graph-wires path")).to_have_count(2)
        page.locator("#graph-undo").click()
        page.locator("#graph-redo").click()
        expect(page.locator("#graph-wires path")).to_have_count(2)
        page.locator("#graph-compile" if args.wasm else "#graph-generate").click()
        expect(page.locator("#filename")).to_have_text("graph.usl")
        assert "node_0 * 1.0" in page.locator("#source").input_value()
        if args.wasm:
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
            expect(page.locator("#output")).to_contain_text("SV_Target0")
            page.locator("#target").select_option("glsl")
            page.locator("#compile").click()
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
            expect(page.locator("#output")).to_contain_text("#version 300 es")
            page.locator("#target").select_option("hlsl")
            page.locator("#source").fill(page.locator("#source").input_value().replace("(POSITION)", " @position"))
            page.locator("#compile").click()
            expect(page.locator("#diagnostics")).to_contain_text("USL-E-DEPRECATED", timeout=30000)
            page.locator("#legacy").check()
            page.locator("#compile").click()
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
        if args.wasm:
            page.locator("#legacy").uncheck()
        page.locator("#graph-tab").click()
        page.get_by_role("button", name="Tint Strength", exact=True).click()
        page.get_by_role("button", name="Output Tint Strength", exact=True).click()
        page.get_by_role("button", name="Material Output input Color", exact=True).click()
        if args.wasm:
            expect(page.locator("#preview-status")).to_have_text("Compiled USL preview ready", timeout=30000)
        else:
            expect(page.locator("#preview-status")).to_contain_text("Compiler unavailable")
        page.once("dialog", lambda dialog: dialog.accept())
        if args.wasm:
            page.locator("#graph-compile").click()
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
            expect(page.locator("#output")).to_contain_text("SV_Target0")
        else:
            page.locator("#graph-generate").click()
        assert 'import "custom/tint.usl" as Node_custom_tint_usl' in page.locator("#source").input_value()
        page.locator("#graph-tab").click()
        page.locator("#designer-add").click()
        page.locator("#designer-generate").click()
        expect(page.locator("#designer-source")).to_contain_text("def custom_color")
        if args.wasm:
            page.locator("#designer-save").click()
            expect(page.locator("#node-designer")).not_to_be_visible(timeout=30000)
            expect(page.locator("#custom-palette")).to_contain_text("Custom Color")
        else:
            page.locator("#node-designer").get_by_role("button", name="Cancel").click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#sample-material").select_option("Reference")
        expect(page.locator("#graph-nodes")).to_contain_text("Sample")
        if args.wasm:
            expect(page.locator("#preview-status")).to_have_text("Compiled USL preview ready", timeout=30000)
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#sample-material").select_option("Principled")
        expect(page.locator("#surface-kind")).to_have_value("principled_bsdf")
        if args.wasm:
            expect(page.locator("#preview-status")).to_have_text("Compiled USL preview ready", timeout=30000)
        page.locator("#library-inputs").click()
        expect(page.locator("#material-input-list").locator(".input-row").first).to_be_visible()
        assert not errors, errors
        mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        phone = mobile.new_page()
        phone_errors = []
        phone.on("pageerror", lambda error: phone_errors.append(str(error)))
        phone.goto(base)
        expect(phone.locator("#mobile-panes")).to_be_visible()
        expect(phone.locator("#source")).to_be_visible()
        expect(phone.locator("#code-library")).not_to_be_visible()
        phone.locator('#mobile-panes [data-pane="library"]').tap()
        expect(phone.locator("#code-library")).to_be_visible()
        phone.locator("#files").get_by_role("button", name="main.usl", exact=True).tap()
        expect(phone.locator("#source")).to_be_visible()
        if args.wasm:
            expect(phone.locator("#status")).to_have_text("Compiler ready", timeout=30000)
            phone.locator("#compile").tap()
            expect(phone.locator("#status")).to_have_text("Compilation successful", timeout=30000)
        phone.locator("#graph-tab").tap()
        expect(phone.locator("#graph-viewport")).to_be_visible()
        expect(phone.locator("#graph-library")).not_to_be_visible()
        phone.locator('#mobile-panes [data-pane="library"]').tap()
        phone.get_by_role("button", name="Scale Color", exact=True).tap()
        expect(phone.locator("#graph-viewport")).to_be_visible()
        expect(phone.locator("#graph-nodes .graph-node")).to_have_count(3)
        phone.locator("#graph-frame").tap()
        phone.get_by_role("button", name="Output Color", exact=True).tap()
        phone.get_by_role("button", name="Scale Color input Color", exact=True).tap()
        phone.get_by_role("button", name="Output Scale Color", exact=True).tap()
        phone.get_by_role("button", name="Material Output input Color", exact=True).tap()
        expect(phone.locator("#graph-wires path")).to_have_count(2)
        # Real Chromium multitouch: empty canvas pan and pinch, not simulated clicks.
        phone.locator("#graph-frame").tap()
        blank = phone.evaluate("""() => {
          const r=document.getElementById("graph-viewport").getBoundingClientRect();
          for(let y=r.top+80;y<r.bottom-85;y+=16)for(let x=r.left+55;x<r.right-75;x+=16){
            const points=[{x,y},{x:x+45,y}];
            if(points.every(p=>{const e=document.elementFromPoint(p.x,p.y);return e?.closest("#graph-viewport")&&!e.closest(".graph-node")&&!e.closest(".graph-wire")&&!e.closest(".canvas-navigation")}))return points;
          }
          return null;
        }""")
        assert blank, "no empty graph canvas for touch gesture"
        cdp = mobile.new_cdp_session(phone)
        before = int(phone.locator("#graph-zoom-label").inner_text().rstrip("%"))
        a, b = blank
        phone.evaluate("""() => {
          window.touchTrace=[];
          for(const type of ["touchstart","touchmove","touchend","touchcancel","pointerdown","pointercancel"])
            document.addEventListener(type,e=>window.touchTrace.push({type,target:e.target.id,cls:String(e.target.className),touches:[...(e.touches||[])].map(t=>[t.identifier,t.clientX,t.clientY]),zoom:document.getElementById("graph-zoom-label").textContent}),true);
        }""")
        cdp.send("Input.dispatchTouchEvent", {"type":"touchStart","touchPoints":[dict(a,id=1)]})
        cdp.send("Input.dispatchTouchEvent", {"type":"touchStart","touchPoints":[dict(a,id=1),dict(b,id=2)]})
        for delta in (8, 16, 24, 32):
            cdp.send("Input.dispatchTouchEvent", {"type":"touchMove","touchPoints":[{"x":a["x"]-delta,"y":a["y"],"id":1},{"x":b["x"]+delta,"y":b["y"],"id":2}]})
        cdp.send("Input.dispatchTouchEvent", {"type":"touchEnd","touchPoints":[]})
        try:
            phone.wait_for_function("(old) => parseInt(document.getElementById('graph-zoom-label').textContent) > old", arg=before, timeout=5000)
        finally:
            print("Touch trace", phone.evaluate("window.touchTrace"), "errors", phone_errors, "points", blank, "before", before, "after", phone.locator("#graph-zoom-label").inner_text())
        phone.locator("#graph-zoom-in").tap()
        phone.locator(".graph-node").filter(has=phone.get_by_text("Scale Color", exact=True)).locator(".node-title").tap()
        phone.locator('#mobile-panes [data-pane="inspector"]').tap()
        expect(phone.locator("#node-inspector")).to_contain_text("Scale Color")
        phone.locator('#mobile-panes [data-pane="preview"]').tap()
        expect(phone.locator("#material-preview")).to_be_visible()
        if args.wasm:
            expect(phone.locator("#preview-status")).to_have_text("Compiled USL preview ready", timeout=30000)
        phone.locator('#mobile-panes [data-pane="bottom"]').tap()
        expect(phone.locator("#graph-source-text")).to_be_visible()
        assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"
        phone.set_viewport_size({"width": 844, "height": 390})
        expect(phone.locator("#mobile-panes")).to_be_visible()
        phone.locator('#mobile-panes [data-pane="canvas"]').tap()
        assert phone.locator("#graph-viewport").bounding_box()["height"] > 100
        phone.locator("#code-tab").tap()
        expect(phone.locator("#source")).to_be_visible()
        assert phone.locator("#source").bounding_box()["height"] >= 70
        assert not phone_errors, phone_errors
        mobile.close()
        print("Browser smoke tests passed" + (" with real WASM compiler" if args.wasm else " (graph only)"))
        browser.close()
finally:
    server.shutdown()
