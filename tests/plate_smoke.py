"""Check the self-contained plate viewer in a new temporary browser profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]

CHECKS = r"""
function smoke(){
  function check(ok, msg){ if(!ok)throw Error(msg); }
  check(document.body.dataset.ready==="yes","not ready");
  const host=window.frameElement;
  const output=window.parent.document.body;
  try{
    const widths=[360,412,768,1024,1440];
    for(const n of widths){
      host.width=n;
      check(document.documentElement.scrollWidth<=innerWidth+1,"overflow at "+n);
      check(get("grid").getBoundingClientRect().width>240,"unreadable grid");
    }
    check(shown.aligned.button.getAttribute("aria-pressed")==="true","default");
    for(const key of keys){
      shown[key].button.click();
      check(active===key && get("download").download.includes(key) &&
        get("download").href===sources[key].url && screenBox.firstElementChild.src===sources[key].url,"selection");
    }
    for(const option of [2,4,8,16]){
      get("zoom").value=option;get("zoom").onchange();
      for(const key of ["aligned","scaled","fit"]){
        const pixels=shown[key].canvas.getContext("2d").getImageData(0,0,384,1).data;
        const green=new Set(Array.from(pixels).filter((v,i)=>i%4===1));
        if(key==="scaled")check(green.size===1 && green.has(122),"scaled line");
        if(key==="aligned")check(green.size===2 && green.has(20) && green.has(225),"aligned line");
      }
    }
    get("preset").children[2].click();
    check(cx===2816 && cy===1080,"radial shortcut");
    screenBox.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowRight",shiftKey:true}));
    check(cx===2832,"keyboard");
    move(-1,7000);check(cx===0 && cy===2159,"corner");
    output.textContent="PASS "+widths.join(", ")+" magnification and color checks";
  }catch(e){output.textContent="FAIL "+e.message;}
}
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser",type=Path)
    args = parser.parse_args()
    html = (ROOT/"build"/"FVP-4K.html").read_text(encoding="utf-8")
    html = html.replace("start().catch",CHECKS+"\nstart().then(smoke).catch")
    html = html.replace('document.body.dataset.ready="error"','parent.document.body.textContent="FAIL "+e.message')
    payload = json.dumps(html,ensure_ascii=True).replace("<",r"\u003c")
    with TemporaryDirectory(prefix="fvp-plate-") as tmp:
        test = Path(tmp)/"test.html"
        # Keep virtual time advancing in small increments until the decoder
        # and image workers have had wall-clock time to deliver all bitmaps.
        test.write_text('<!doctype html><body><iframe height="1060"></iframe><script>'
                        'const win=document.querySelector("iframe");'
                        'document.currentScript.remove();window.setInterval(()=>void 0,1);win.srcdoc='+payload+
                        ';</script>', encoding="utf-8")
        proc = subprocess.run([str(args.browser.resolve()),"--headless=new","--disable-gpu",
                               "--no-first-run","--no-default-browser-check","--disable-extensions",
                               "--disable-background-networking","--disable-sync","--hide-scrollbars",
                               "--user-data-dir="+str(Path(tmp)/"profile"),"--dump-dom",
                               "--virtual-time-budget=220000",test.as_uri()],
                              capture_output=True,timeout=75)
        match = re.search(r"<body[^>]*>((?:PASS|FAIL) [^<]+)",proc.stdout.decode("utf-8","replace"))
        if not match or not match[1].startswith("PASS"):
            raise SystemExit(match[1] if match else "browser did not finish the bitmap check")
        print(match[1])


if __name__=="__main__":
    main()
