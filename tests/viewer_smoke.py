"""Optional smoke test for a local Chromium-family browser in headless mode."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
from browser_check import SIGNAL, verify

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
      for (const slug of ['home', 'progress', 'runtime', 'threads', 'threads/pairs', 'threads/rotate', 'threads/routes', 'sessions', 'films', 'films/wmv', 'signals', 'signals/voices', 'trace/43', 'api/TextSize', 'op/ge', 'fn/260304',
                          'fn/'+0x2c4b0, 'struct/Video', 'struct/Graph', 'struct/Thread',
                          'struct/globals', 'glyph', 'render', 'render/hcb_overlay',
                          'render/uhd_preview', 'render/portal', 'render/up', 'render/mask_test',
                          'render/history', 'render/panel_tiles', 'render/movie_native',
                          'render/movie_rounded', 'display']) page(slug);
      results.push(width);
    }
    page("films");
    const film=get("filmStrip").querySelectorAll("button");
    check(film.length===7 && get("filmCaption").innerText.includes("样本 A") &&
          get("filmKind").innerText.includes("重绘"),"film first visible");
    film[0].click();
    const pixel=()=>get("filmCorner").getContext("2d").getImageData(0,0,1,1).data[0];
    check(pixel()===0 && get("filmFacts").innerText.includes("清屏"),"film first pending");
    film[3].click();
    check(pixel()===245 && get("filmBack").innerText.includes("2560 × 1440") &&
          get("filmBack").innerText.includes("缩放帧未截图"),"film fit vs native");
    film[6].click();
    check(pixel()===11 && get("filmBack").innerText.includes("de4ceeea87") &&
          get("filmFacts").innerText.includes("1 次"),"film loop");
    page("films/wmv");
    const barStrip=get("wmvSamples");
    check(barStrip.querySelectorAll("button").length===12 &&
          barStrip.querySelectorAll(".replaced").length===4 &&
          get("wmvTitle").innerText.includes("820 毫秒") && get("wmvFields").innerText.includes("4 张"),
          "overwritten WMV samples");
    get("wmvModes").querySelectorAll("button")[1].click();
    check(get("wmvTitle").innerText.includes("1199") && get("wmvNote").innerText.includes("1,101"),
          "WMV last timestamp");
    get("wmvNext").click();
    get("wmvNext").click();
    check(get("wmvFields").innerText.includes("已结束"),"WMV completion");
    barStrip.querySelectorAll("button")[0].click();
    check(get("wmvTitle").innerText.includes("清屏"),"WMV pending");
    get("wmvNext").click();
    check(get("wmvTitle").innerText.includes("第 1 张"),"WMV first");
    page("signals/voices");
    const switches=get("voiceTabs").querySelectorAll("button");
    check(switches.length===9 && get("voiceState").innerText.includes("23,688") &&
          get("voiceState").innerText.includes("10,181"),"per-channel loop marks");
    switches[4].click();
    check(get("voiceState").innerText.includes("已卸载"),"unloaded voice");
    switches[6].click();
    check(get("voiceState").innerText.includes("26,260") && get("voiceNote").innerText.includes("短 Ogg"),"retained after WAV");
    switches[7].click();
    check(!get("voiceState").innerText.includes("58,000"),"reset loop points");
    get("voiceEnd").click();
    check(get("voiceTime").innerText.includes("40.0 / 40.0") && get("voiceRings").innerText.includes("47 块")
          && get("voiceRings").querySelectorAll(".voiceTrackBar").length===4,"four active voices");
    get("voicePrev").click();
    check(get("voiceTime").innerText.includes("39.5"),"worker clock step");
    get("voiceAt").value=0;
    get("voiceAt").oninput();
    check(get("voicePrev").disabled && get("voiceChanged").innerText.includes("2 → 36 → 39 → 255"),"initial order");
    page("signals");
    const pcmTabs = get("pcmTabs").querySelectorAll("button");
    const checkPcm = (s) => get("pcmValue").innerText.includes(s);
    check(pcmTabs.length===5 && checkPcm("35,342") && checkPcm("1,229"), "loop head");
    get("pcmPrev").click();
    check(checkPcm("35,341") && !checkPcm("1,229"), "loop tail");
    get("pcmReset").click();
    check(checkPcm("1,229"), "loop reset");
    pcmTabs[1].click();
    get("pcmPrev").click();
    check(checkPcm("705,596"), "ring last frame");
    get("pcmNext").click();
    check(!checkPcm("705,596") && checkPcm("1,400"), "ring head");
    pcmTabs[2].click();
    check(checkPcm("补零"), "PCM end");
    pcmTabs[3].click();
    check(checkPcm("32,767"), "saturation");
    pcmTabs[4].click();
    check(checkPcm("629") && get("pcmChart").querySelectorAll("polyline").length===1, "rounded sample");
    get("pcmAt").value=0;
    get("pcmAt").oninput();
    check(get("pcmPrev").disabled && checkPcm("3,140"), "waveform left edge");
    page("sessions");
    check(get("ssStatus").innerText.includes("只重绘") && get("ssCaption").innerText.includes("5、6"),"restored frame");
    const timeline = get("ssFrames").querySelectorAll("button");
    check(timeline.length===6,"session length");
    timeline[0].click();
    check(get("ssState").innerText.includes("#2AC484") && get("ssState").innerText.includes("216，132"),"saved tile");
    timeline[2].click();
    check(get("ssState").innerText.includes("#E05930") && get("ssState").innerText.includes("24，40"),"pending load");
    timeline[5].click();
    check(get("ssState").innerText.includes("216，132") && get("ssTitle").innerText.includes("继续执行"),"restored position");
    page("threads");
    const ordered = [...get("dispatchRows").querySelectorAll("button")].map(b=>b.dataset.task).join(",");
    check(ordered==="0,9,31,0,2,0", "thread dispatch order");
    get("dispatchRows").querySelector('[data-task="31"]').click();
    check(get("dispatchDetail").innerText.includes("31 号"), "selected thread");
    for(const [key,slot] of [["left","3"],["right","4"],["dynamic","7"],["replace","9"]]){
      get("dispatchCase").value=key;get("dispatchCase").onchange();
      check(get("dispatchRows").querySelector('[data-task="'+slot+'"]'), "dynamic "+key);
    }
    get("poolTabs").children[1].click();
    check(get("poolStage").innerText.includes("2 → 1 → 0"), "pool free list");
    get("poolTabs").children[2].click();
    check(get("poolStage").innerText.includes("2 → 1 → 0"), "pool reuse");
    get("profile").value="finale";get("profile").onchange();
    check(get("routeStats").innerText.includes("163") && get("routeNote").innerText.includes("172 步"),
          "thread graph for alternate script");
    page("threads/routes");
    check(get("originStats").innerText.includes("89 / 165"),"alternate thread entry count");
    get("originTabs").children[1].click();
    check(get("originSteps").innerText.includes("ThreadStart") &&
          get("originSteps").innerText.includes("启动 15 号"),"thread provenance");
    get("profile").value="hoshi"; get("profile").onchange();
    get("originTabs").children[1].click();
    check(get("originSteps").innerText.includes("9 号") &&
          get("originSteps").innerText.includes("启动 5 号"),"different shared launch");
    get("profile").value="iroseka"; get("profile").onchange();
    check(get("view").innerText.includes("0x7E653"),"skipped thread start");
    page("threads/pairs");
    check(!get("profile").getClientRects().length,"paired page should not show unrelated profile");
    check(get("pairCompare").innerText.includes("0x21ADF0") && get("pairAnswer").innerText.includes("已对齐"),"paired thread target");
    get("pairMethods").children[1].click();
    check(get("pairCompare").innerText.includes("nil"),"reference address in target");
    get("pairCases").children[2].click();
    check(get("pairCompare").innerText.includes("call + 3"),"second alternate site");
    get("pairMethods").children[0].click();
    check(get("pairCompare").innerText.includes("str + 29"),"old address in target");
    get("pairMethods").children[2].click();
    check(get("pairCompare").innerText.includes("0x17717E") && get("pairNodes").innerText.includes("ThreadNext") &&
          get("pairCounts").innerText.includes("新增 79 条"),"confirmed offset and rotation");
    page("threads/rotate");
    const rail=get("dialRail").children;
    check(rail.length===7 && get("dialAngle").innerText==="52.65°" &&
          get("dialResult").innerText.includes("第 5、10 帧") &&
          get("dialShot").src.startsWith("data:image/png;base64,"),"first restored frame");
    const restored=get("dialShot").src;
    rail[1].click();
    check(get("dialShot").src===restored,"same original frame");
    rail[2].click();
    check(get("dialAngle").innerText==="0°" && get("dialResult").innerText.includes("45°") &&
          get("dialState").innerText.includes("已停止"),"load boundary");
    rail[5].click();
    check(get("dialAngle").innerText==="-27.7°" && d.querySelectorAll(".dial-previews img").length===3,
          "reverse rotation and measured previews");
    get("profile").value="iroseka"; get("profile").onchange();
    page("progress");
    check(get("settingsResult").innerText.includes("777"), "initial system file");
    for(const source of ["cycle","fit","exclusive","profile","cycle_save"]) {
      get("settingsSource").value = source;
      get("settingsSource").onchange();
      const expect = {cycle:"999", fit:"模式都是 1", exclusive:"模式都是 1", profile:"字节", cycle_save:"13579"};
      check(get("settingsResult").innerText.includes(expect[source]), "settings "+source);
    }
    check(get("cellCount").innerText.includes("1,466") &&
          get("cellTable").innerText.includes("光标移动"), "original variable counts");
    for(const key of ["0","2","7","slot"]){
      get("cellCase").value = key; get("cellCase").onchange();
      check(get("cellSequence").innerText === (key==="slot" ? "21 → 47 → 62" :
            (21+Number(key))+" → 空 → "+(47+Number(key))),"system object "+key);
    }
    check(get("saveMap").querySelectorAll("rect").length === 31, "snapshot sections");
    check(get("saveFields").innerText.includes("212,992"), "saved primitives");
    get("saveSection").value = "4";
    get("saveSection").onchange();
    check(get("saveFields").innerText.includes("91,040"), "thread bytes");
    get("saveNext").click();
    get("savePrev").click();
    check(get("saveSection").value === "4", "snapshot controls");
    get("slotCase").value = "save_images:1:54";
    get("slotCase").onchange();
    get("saveSection").value = "12";
    get("saveSection").onchange();
    check(get("slotStats").innerText.includes("图像 2") && get("slotSize").innerText.includes("200×113"),
          "slot details");
    check(get("saveFields").innerText.includes("4,129"), "variable length graph table");
    check(get("slotData").innerText.includes("160×90") && get("slotNote").innerText.includes("上一帧"),
          "preview source");
    get("slotNext").click();
    check(get("slotStage").querySelectorAll("rect").length === 2, "mutated save scene");
    get("slotNext").click();
    check(get("slotData").innerText.includes("3260, 1880"), "restored motion");
    get("slotPrev").click();
    check(get("slotData").innerText.includes("已隐藏"), "slot frame controls");
    get("slotFade").click();
    check(get("slotNumber").max === "16", "expanded load");
    for(let i=0;i<4;++i) get("slotNext").click();
    check(get("slotData").innerText.includes("255 / 255") &&
          get("slotData").innerText.includes("31, 18"), "old scene fully covered");
    get("slotNext").click();
    check(get("slotData").innerText.includes("3200, 1850") &&
          get("slotData").innerText.includes("255 / 255"), "reloaded under curtain");
    for(let i=0;i<3;++i) get("slotNext").click();
    check(get("slotData").innerText.includes("不再绘制"), "load complete");
    get("slotNext").click();
    get("slotFade").click();
    check(get("slotNumber").value === "4" && get("slotData").innerText.includes("3260, 1880"),
          "stable frame after collapsing load");
    get("resumeFrames").children[2].click();
    check(get("resumeData").innerText.includes("无脚本指令"), "empty sweep");
    get("resumeFrames").children[3].click();
    check(get("resumeData").innerText.includes("普通变量 333"), "restored variables");
    check(get("milestones").children.length === 9, "module overview");
    get("milestones").querySelector("summary").click();
    check(get("milestones").innerText.includes("待完成"), "expand scope");
    page("runtime");
    check(get("pumpNote").innerText.includes("旧尺寸"), "window order");
    check(get("pumpData").innerText.includes("3840 × 2160"), "previous presentation");
    get("pumpNext").click();
    check(!get("pumpData").innerText.includes("3840 × 2160"), "new window size");
    get("pumpPrev").click();
    for (const [key, note] of Object.entries({native:"旧尺寸",focus:"单独重绘",loss:"100 毫秒",
                                             defer:"再查询",loading:"1250 毫秒"})) {
      get("pumpCase").value = key;
      get("pumpCase").onchange();
      check(get("pumpNote").innerText.includes(note), "window timeline "+key);
      get("pumpIndex").value = "1";
      get("pumpIndex").oninput();
      check(get("pumpPrev").disabled && get("pumpPlot").querySelectorAll("rect").length>10,
            "window range "+key);
    }
    check(get("streamNote").innerText.includes("仍有待播放") &&
          get("streamData").innerText.includes("播放中"), "stream read ahead");
    for (const [key, note] of Object.entries({edge:"分两段",tags:"回跳 2 次",mid_loss:"恢复暂未",wrapped:"缓冲已停"})) {
      get("streamCase").value = key;
      get("streamCase").onchange();
      check(get("streamNote").innerText.includes(note), "stream case "+key);
      if(key==="edge") check(get("streamPlot").querySelectorAll("rect").length===4, "split lock");
    }
    get("streamPrev").click();
    get("streamNext").click();
    check(get("streamTitle").innerText.includes("3 / 5"), "stream navigation");
    check(get("mediaTitle").innerText.includes("淡出停止"), "sound fade");
    get("mediaPrev").click();
    check(get("mediaTitle").innerText.includes("音量渐变"), "volume ramp");
    get("mediaTabs").children[1].click();
    check(get("mediaPlot").querySelectorAll("polyline").length === 2, "lip tracks");
    get("mediaTabs").children[2].click();
    get("mediaNext").click();
    get("mediaNumber").value = "9";
    get("mediaNumber").oninput();
    check(get("mediaData").innerText.includes("2 次"), "movie loop seek");
    check(get("printNote").innerText.includes("100 个时间单位"), "text timed wait");
    get("printNext").click();
    check(get("printNote").innerText.includes("10 个时间单位"), "text countdown");
    get("printNext").click();
    check(get("printData").innerText.includes("等待点击"), "text click wait");
    get("printNumber").value = "12";
    get("printNumber").oninput();
    check(get("printNote").innerText.includes("下一帧恢复"), "text resumed");
    get("printNext").click();
    check(get("printData").innerText.includes("已结束"), "text cleared");
    get("printPrev").click();
    check(get("printPlot").querySelectorAll("rect").length === 11, "text region count");
    check(get("stagePlot").querySelectorAll("rect").length === 4, "scene geometry");
    get("stagePrev").click();
    check(get("stageData").innerText.includes("1309, 765"), "cursor projection");
    get("stageNext").click();
    check(get("stageNote").innerText.includes("转场"), "stage navigation");
    check(get("curveValues").innerText.includes("-412"), "linear scale");
    get("timeNext").click();
    check(get("timeValue").textContent === "t = 6", "motion sample");
    get("timePrev").click();
    check(get("timeValue").textContent === "t = 5", "previous motion sample");
    check(get("executed").innerText.includes("0 → 3 → 31"), "first sweep");
    get("sweepControls").children[1].click();
    check(get("executed").innerText.includes("1 → 3"), "second sweep");
    page("display");
    get('only4k').click();
    check(get('displayResult').innerText.includes("无同尺寸模式"), '4K list');
    get('two').click();
    check(get('displayResult').innerText.includes("找到匹配模式"), 'shared list');
    get('mode').value = 16;
    get('mode').onchange();
    check(get('displayResult').innerText.includes("640 × 480"), 'fallback');
    page("render/movie_native");
    check(get("backCount").innerText === "8,294,400" &&
          get("tileDetail").innerText.includes("(0, 1)"), "bottom-up movie");
    page("render/movie_rounded");
    check(get("tileDetail").innerText.includes("4096 × 4096") &&
          get("tileDetail").innerText.includes("0.52734375"), "movie padding");
    page("render");
    check(get("tileCount").textContent === "135 / 135", "tile count");
    check(get("tileDetail").innerText.includes("256 × 112"), "last partial row");
    check(get("backCount").textContent === "8,294,400", "native pixels");
    check(get("windowFrame").innerText.includes("2560 × 1440"), "reset fit");
    get("windowFrames").lastElementChild.click();
    check(get("windowFrame").innerText.includes("累计 4 次") &&
          get("windowFrame").innerText.includes("0x03C21AC5"), "reset native");
    check(get("deviceSteps").innerText.includes("窗口 / 适配 / 适配") &&
          get("deviceSteps").innerText.includes("100 ms"), "failed reset");
    get("deviceCase").value = "allocation";
    get("deviceCase").onchange();
    check(get("deviceSteps").innerText.includes("0x8876017C"), "device error");
    check(get("cgProof").innerText.includes("781 / 781"), "CG inventory");
    check(get("alignment").innerText.includes("120"), "subpixel control");
    check(get("sampleResults").innerText.includes("0x8876086C") &&
          get("sampleResults").innerText.includes("0 / 255"), "changed pixel");
    get("sampleShift").value = "0";
    get("sampleShift").onchange();
    check(!get("sampleResults").innerText.includes("0 / 255") &&
          get("sampleResults").querySelectorAll(".pick").length === 2, "control pixel");
    get("alignmentSize").value = "qhd";
    get("alignmentSize").onchange();
    check(get("alignment").innerText.includes("3,686,400") &&
          get("alignment").innerText.includes("1440p"), "QHD alignment");
    get("tilePrev").click();
    check(get("tileCount").textContent === "134 / 135", "tile back");
    const rect = d.querySelector('[data-quad="0"]');
    rect.dispatchEvent(new w.MouseEvent("click", {bubbles:true}));
    check(get("tileCount").textContent === "1 / 135", "pick tile");
    get("tileNext").click();
    check(get("tileDetail").innerText.includes("(256, 0)"), "tile next");
    page("render/hcb_overlay");
    check(get("tileDetail").innerText.includes("(2977, 1743)"), "foreground origin");
    check(get("maskCompare").innerText.includes("3,629,618"), "mask baseline");
    get("maskHeight").value = "1440";
    get("maskHeight").onchange();
    check(get("maskCompare").innerText.includes("3,686,400 / 3,686,400"), "mask repair");
    check(get("graphIndex").innerText === "5 / 14" && !get("patchBox").hidden, "graph initial frame");
    const beforePatch = get("graphCrop").toDataURL();
    check(get("presentVerdict").innerText.includes("一致"), "aligned text renderer");
    get("presentCase").value = "gdi_fit-2x";
    get("presentCase").onchange();
    check(get("presentVerdict").innerText.includes("4,419"), "measured readback difference");
    get("presentCase").value = "window";
    get("presentCase").onchange();
    get("presentIndex").value = 7;
    get("presentIndex").oninput();
    check(get("presentStats").innerText.includes("2560 × 1440"), "smaller client");
    get("presentNext").click();
    check(get("presentVerdict").innerText.includes("一致") && get("presentNext").disabled, "reset to UHD");
    get("presentPrev").click();
    check(get("presentVerdict").innerText.includes("尺寸变化"), "separate target sizes");
    get("cycleStats").parentElement.open = true;
    check(get("cycleStats").innerText.includes("514 / 514"), "cycle resources");
    get("graphNext").click();
    check(get("graphCrop").toDataURL() !== beforePatch && get("graphCaption").innerText.includes("16 毫秒"),
          "graph interpolation");
    get("graphFrame").value = 11;
    get("graphFrame").oninput();
    check(get("patchBox").hidden && get("graphCaption").innerText.includes("连续换图"), "replaced graph");
    check(get("alphaReading").innerText.includes("87") && get("alphaReading").innerText.includes("88"), "alpha rule");
    get("graphLayer").value = "255";
    get("graphLayer").oninput();
    check(get("alphaReading").innerText.includes("一致") && get("graphLayerN").textContent === "255", "opaque");
    check(get("wipeTiming").innerText.includes("500 ms") && get("wipePanels").innerText.includes("8,292,776"),
          "soft mask frame");
    const crop = id => get(id).toDataURL();
    check(crop("wipe0") !== crop("wipe1"), "mask control lost its contrast");
    get("wipeRoute").value = "direct";
    get("wipeRoute").onchange();
    check(crop("wipe0") === crop("wipe1"), "corrected mask mismatch");
    get("wipeRange").value = 5;
    get("wipeRange").oninput();
    check(get("wipeTiming").innerText.includes("硬切"), "threshold mask");
    get("wipeNext").click();
    check(get("wipeTiming").innerText.includes("501 ms"), "mask time step");
    page("render/panel_tiles");
    check(get("view").innerText.includes("(0, 80)") && get("view").innerText.includes("2560 × 1440"), "fit");
    page("render/up");
    check(get("backCount").textContent === "2", "upscale control");
    page("fn/"+0x2c4b0);
    check(get("selected").innerText.includes("IDirect3DDevice9::Present"), "COM call name");
    get("search").value = "StretchRect";
    get("search").oninput();
    check(get("selected").innerText.includes("Video::PresentFrame"), "COM lookup");
    page("glyph");
    check(get("stock").innerText === "127", "left average");
    check(get("sharp").firstElementChild.innerText === "167", "left sample");
    d.querySelector('[data-preset="1"]').click();
    check(get("stock").innerText === "127", "right average");
    check(get("sharp").firstElementChild.innerText === "28", "right sample");
    d.querySelector('[data-cell="0"]').click();
    check(get("stock").innerText === "143", "mask editor");
    check(get("patchResult").innerText.includes("541 个像素") && get("patchA").width===48 &&
          get("patchB").height===20, "original final pass");
    for(const [key,delta] of Object.entries({linear:686,duplicate:524,aligned:0,sharp:0})){
      d.querySelector('[data-patch="'+key+'"]').click();
      check(get("patchResult").innerText.includes("，"+delta+" 个像素"), "GPU patch "+key);
    }
    check(get("patchA").toDataURL()===get("patchB").toDataURL(), "identical 4K patches");
    check(get("fontDeltas").innerText.includes("4,419") && get("fontStats").innerText.includes("1,109"),
          "GDI readback");
    get("fontFrames").children[5].click();
    check(get("fontRects").innerText.includes("清空") && !get("fontDeltas").innerText.includes("4,419"),
          "text clear");
    get("fontTest").value="fixture"; get("fontTest").onchange();
    get("fontFrames").children[3].click();
    check(get("fontDeltas").innerText.includes("12,493"), "synthetic layer");
    check(get("fontMeasurements").innerText.includes("6 / 17"), "proportional metrics");
    get("fontFace").value="0"; get("fontFace").onchange();
    check(get("fontMeasurements").innerText.includes("12 / 12"), "monospace metrics");
    check(get("byteWords").querySelectorAll(".byte-grid span").length === 19, "CP932 groups");
    for(const [cp,count] of [[936,12],[1361,18],[65001,24]]){
      get("bytePage").value=String(cp); get("bytePage").onchange();
      check(get("byteWords").querySelectorAll(".byte-grid span").length === count, "CP"+cp+" groups");
    }
    check(get("chosenFont").innerText.includes("内置 -2") && get("chosenFont").innerText.includes("列表 128"),
          "narrowed ruby");
    get("fontIndex").value="7"; get("fontIndex").onchange();
    check(get("chosenFont").innerText.includes("列表 5") && get("chosenFont").innerText.includes("列表 255"),
          "global ruby");
    page("home");
    get("profile").value = "finale";
    get("profile").onchange();
    check(get("view").innerText.includes("692,846"), 'sample switch');
    page("render");
    check(get("cgProof").innerText.includes("550 / 550"), "CG sample switch");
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
    with TemporaryDirectory(ignore_cleanup_errors=True, prefix="fvp-viewer-") as folder:
        test = Path(folder) / "test.html"
        test.write_text('<!doctype html><meta charset="utf-8"><body><iframe height="960"></iframe>'
                        '<script>' + SIGNAL + 'const VIEWER=' + payload + ';\n' + CHECKS + '</script>', encoding="utf-8")
        verify(args.browser, test, 10000, 45)


if __name__ == "__main__":
    main()
