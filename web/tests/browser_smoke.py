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
        browser = p.chromium.launch()
        page = browser.new_page()
        base = f"http://127.0.0.1:{server.server_port}"
        page.goto(base + "/tests/graph-smoke.html")
        expect(page.locator("#result")).to_have_text("PASS")
        page.goto(base)
        if args.wasm:
            expect(page.locator("#status")).to_have_text("Compiler ready", timeout=30000)
            page.locator("#compile").click()
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
            expect(page.locator("#output")).to_contain_text("SV_Target0")
        page.locator("#graph-tab").click()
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
            page.locator("#source").fill(page.locator("#source").input_value().replace("(POSITION)", " @position"))
            page.locator("#compile").click()
            expect(page.locator("#diagnostics")).to_contain_text("USL-E-DEPRECATED", timeout=30000)
            page.locator("#legacy").check()
            page.locator("#compile").click()
            expect(page.locator("#status")).to_have_text("Compilation successful", timeout=30000)
        print("Browser smoke tests passed" + (" with real WASM compiler" if args.wasm else " (graph only)"))
        browser.close()
finally:
    server.shutdown()
