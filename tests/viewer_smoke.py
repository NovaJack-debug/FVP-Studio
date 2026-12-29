"""Optional smoke test for a local Chromium-family browser in headless mode."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]

CHECKS = r"""
const results = [], frame = document.querySelector('iframe');
function check(ok, msg) { if (!ok) throw Error(msg); }
frame.onload = () => {
  try {
    const w = frame.contentWindow, d = w.document;
    const get = id => d.getElementById(id);
    function page(slug) {
      w.history.replaceState(null, "", "about:srcdoc#" + slug);
      w.render();
      check(get('view').innerText.length > 25, slug + ' did not render');
      check(d.documentElement.scrollWidth <= w.innerWidth + 1,
            slug + ' width ' + w.innerWidth + ' overflow ' + d.documentElement.scrollWidth);
    }
    for (const width of [360, 412, 768, 1024, 1440]) {
      frame.width = width;
      for (const slug of ['home', 'trace/43', 'api/TextSize', 'op/ge', 'fn/260304',
                          'struct/Thread', 'struct/globals', 'glyph', 'display']) page(slug);
      results.push(width);
    }
    get('only4k').click();
    check(get('displayResult').innerText.includes("无同尺寸模式"), '4K list');
    get('two').click();
    check(get('displayResult').innerText.includes("找到匹配模式"), 'shared list');
    get('mode').value = 16;
    get('mode').onchange();
    check(get('displayResult').innerText.includes("640 × 480"), 'fallback');
    page("glyph");
    check(get("stock").innerText === "127", "left average");
    check(get("sharp").firstElementChild.innerText === "167", "left sample");
    d.querySelector('[data-preset="1"]').click();
    check(get("stock").innerText === "127", "right average");
    check(get("sharp").firstElementChild.innerText === "28", "right sample");
    d.querySelector('[data-cell="0"]').click();
    check(get("stock").innerText === "143", "mask editor");
    page("home");
    get("profile").value = "finale";
    get("profile").onchange();
    check(get("view").innerText.includes("692,846"), 'sample switch');
    page("api/TextSize");
    get("search").value = "PrimSetXY";
    get("search").oninput();
    check(get('selected').innerText.includes("0x3BFA0"), 'name lookup');
    get("search").value = "";
    get("search").oninput();
    d.querySelector('[data-pick="TextSize"]').click();
    check(get('selected').innerText.includes('12 到 64'), 'api info');
    page("op/ge");
    check(get("selected").innerText.includes("0x25"), 'opcode detail');
    page("trace/43");
    check(get("snapshot").innerText.includes("84"), 'text limits');
    get("prev").click();
    check(get("step").textContent === "42 / 53", 'trace back');
    get("next").click();
    check(get("step").textContent === "43 / 53", 'trace forward');
    d.querySelector('[data-step="53"]').click();
    check(get("snapshot").innerText.includes("1500"), 'return result');
    document.body.textContent = 'PASS ' + results.join(', ');
  } catch (e) {
    document.body.textContent = 'FAIL ' + e.message;
  }
};
frame.srcdoc = VIEWER;
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", type=Path)
    args = parser.parse_args()
    html = (ROOT / "build/FVP-Engine-Research.html").read_text(encoding="utf-8")
    payload = json.dumps(html, ensure_ascii=True).replace("<", r"\u003c")
    with TemporaryDirectory(prefix="fvp-viewer-") as folder:
        test = Path(folder) / "test.html"
        test.write_text('<!doctype html><meta charset="utf-8"><body><iframe height="960"></iframe>'
                        '<script>const VIEWER=' + payload + ';\n' + CHECKS + '</script>', encoding="utf-8")
        proc = subprocess.run([str(args.browser.resolve()), "--headless=new", "--disable-gpu",
                               "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                               "--disable-background-networking", "--disable-sync", "--hide-scrollbars",
                               "--user-data-dir=" + str(Path(folder) / "profile"), "--dump-dom",
                               "--virtual-time-budget=3000", test.as_uri()],
                              capture_output=True, timeout=45)
        result = re.search(r"<body>((?:PASS|FAIL) [^<]+)", proc.stdout.decode("utf-8", "replace"))
        if not result or not result[1].startswith("PASS"):
            raise SystemExit(result[1] if result else "headless browser did not report a result")
        print(result[1])


if __name__ == "__main__":
    main()
