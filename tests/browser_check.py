"""Wait for a result from Chromium, including launchers that detach on Windows."""
import re
import subprocess
import time
import zlib

WIDTHS = "PASS 360, 412, 768, 1024, 1440"
# Some launchers exit with an empty stdout before the real browser loads the page.
# In that case the same completed success message sets a unique background color.
SIGNAL = """new MutationObserver(()=>{
    if(document.body.textContent.startsWith('PASS 360, 412, 768, 1024, 1440') &&
       document.body.childElementCount===0) document.documentElement.style.background='#139b75';
  }).observe(document.body,{childList:true});"""


def color(path):
    data = path.read_bytes()
    if not (data.startswith(b"\x89PNG\r\n\x1a\n") and data[24:26] in (b"\x08\x02",b"\x08\x06")):
        return None
    first = data.find(b"IDAT")
    if first < 8:
        return None
    # First pixel, first row. All PNG scanline predictors start at zero.
    size = int.from_bytes(data[first-4:first],"big")
    return zlib.decompressobj().decompress(data[first+4:first+4+size],4)[1:]


def verify(browser, test, budget, timeout):
    profile = test.parent/"profile"
    profile.mkdir()
    shot = test.parent/"result.png"
    args = [str(browser.resolve()),"--headless=new","--disable-gpu","--no-first-run",
            "--no-default-browser-check","--disable-extensions","--disable-background-networking",
            "--disable-sync","--hide-scrollbars","--user-data-dir="+str(profile),
            "--virtual-time-budget="+str(budget)]
    start = time.monotonic()
    proc = subprocess.run([*args,"--dump-dom","--screenshot="+str(shot),test.as_uri()],
                          capture_output=True,timeout=timeout)
    if proc.returncode:
        raise SystemExit(f"headless browser exited with {proc.returncode}")
    match = re.search(r"<body[^>]*>((?:PASS|FAIL) [^<]+)",proc.stdout.decode("utf-8","replace"))
    if match:
        if not match[1].startswith(WIDTHS):
            raise SystemExit(match[1])
        print(match[1])
        return
    # Preserve the temporary page until a detached browser has finished.
    while time.monotonic()-start < timeout:
        try:
            if shot.exists() and shot.read_bytes().endswith(b"IEND\xaeB\x60\x82"):
                if color(shot)!=b"\x13\x9b\x75":
                    raise SystemExit("headless page did not signal successful completion at all widths")
                print(WIDTHS+" (rendered status)")
                return
        except PermissionError:
            pass
        time.sleep(0.15)
    raise SystemExit("headless browser did not report a result")
