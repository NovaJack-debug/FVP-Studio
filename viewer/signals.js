"use strict";
function signalPage(){
  const records = db.signals, totals = records.per_image, plots = db.signalReplay;
  const notes = {
    jump:["循环回跳","循环终点不参与播放","解码到源帧 35,341 后，下一帧回到 1,229。两个声道一起跳转，写入缓冲的顺序保持连续。",0x7b40],
    split:["缓冲绕回","跨过缓冲末尾，源帧照常递增","从第 700,000 字节开始写。第一段剩 5,600 字节，正好容纳 1,400 个双声道帧。第二段从缓冲开头继续写入。",0x358c0],
    end:["尾部补零","解码完毕后用零填满本次写入","这段输入共有 110,250 帧，最后一帧的下标是 110,249。之后两个声道同时归零，工作线程还要等待播放游标到达终点。",0x358c0],
    clip:["峰值限幅","正负两端能容纳的整数不同","把输入增益提高，超出范围的正峰裁到 32,767，负峰裁到 −32,768。平台来自输出限幅。",0x7f30],
    round:["舍入边界","第 3,237 个样本为什么是 629？","默认解码路径在这里算出 628.5，按最近偶数得到 628。原版在转换前得到约 628.50012。还原中间运算精度后，独立模型也得到 629。",0x13bf0]
  };
  $("view").innerHTML = `<div class="stack pcmLab">
    <section class="card">
      <div class="line"><h2>声音循环时，下一帧从哪儿读？</h2>${tag("七作逐字节一致","good")}</div>
      <p class="note">这组实验把解码后的每个 16 位样本留在内存里。选择一个边界，拖动下方滑块，观察源帧和写入位置怎样变化。所有波形均来自自制测量信号，页面不会播放声音。</p>
      <div id="pcmTabs">${plots.map((p,i)=>`<button class="btn" data-pcm="${i}">${notes[p.key][0]}</button>`).join("")}</div>
      <div class="pcmGrid">
        <div>
          <div class="pcmChart" id="pcmChart"></div>
          <div class="pcmSlider">
            <button class="btn" id="pcmPrev" aria-label="上一帧">−</button>
            <input type="range" id="pcmAt" min="0" max="192" step="1" value="96" aria-label="逐帧查看波形">
            <button class="btn" id="pcmNext" aria-label="下一帧">＋</button>
          </div>
          <div class="line hint"><span id="pcmLegend"></span><button id="pcmReset" class="link">回到标记帧</button></div>
        </div>
        <div>
          <h3 id="pcmTitle"></h3>
          <p id="pcmNote" class="note"></p>
          <div id="pcmValue" aria-live="polite"></div>
          <div id="pcmRef" class="hint"></div>
        </div>
      </div>
    </section>
    <section class="card">
      <div class="line"><h2>每个原版 EXE 的核对结果</h2>${pill("struct/MdctLookup","查看变换表")}</div>
      ${chips([records.cases.length+" 组测量", fmt(totals.filled)+" 字节写入",fmt(totals.nonzero)+" 个非零样本",fmt(records.native.window_values)+" 个窗系数"])}
      <p class="note">输入覆盖单声道和双声道、长短块衔接、声道耦合及两种残差布局。下表按单声道的一次逆变换计数，双声道每块算两次。</p>
      ${table(["块长",...Object.keys(records.native.blocks)], [["次数",...Object.values(records.native.blocks).map(fmt)]])}
      <p class="hint">解码数据占 ${fmt(totals.decoded)} 字节，其余 ${fmt(totals.padded)} 字节为尾部补零。只核对内存写入，真实混音、扬声器输出和设备时序另待验证。</p>
      ${source("engine/stream.cpp · tools/signal_oracle.py · db/signals.json")}
    </section>
  </div>`;
  const at = $("pcmAt"), buttons = [...document.querySelectorAll("#pcmTabs [data-pcm]")];
  let plot, points;
  function move(value){
    const index = Math.max(0,Math.min(192,value));
    at.value = index;
    $("pcmPrev").disabled = index===0;
    $("pcmNext").disabled = index===192;
    const x = points[0][index][0], out = plot.center+index-96;
    $("pcmCursor").setAttribute("transform",`translate(${x} 0)`);
    points.forEach((track,i)=>$("pcmPoint"+i).setAttribute("cy",track[index][1]));
    const input = plot.key==="jump" && index>=96 ? 1229+index-96 : out;
    const silence = plot.key==="end" && index>=96;
    const ring = ((["jump","split"].includes(plot.key)?700000:0)+out*plot.tracks.length*2)%705600;
    $("pcmValue").innerHTML=pairs([["写入帧序号",fmt(out)],["源帧序号",silence?"补零":fmt(input)],["缓冲字节位置",fmt(ring)],
      ...plot.tracks.map((t,c)=>[plot.tracks.length===1?"单声道":(c===0?"左声道":"右声道"),fmt(t[index])])]);
  }
  function choose(i){
    plot=plots[i];
    buttons.forEach((b,j)=>b.setAttribute("aria-pressed",j===i));
    const [,title,note,rva]=notes[plot.key];
    $("pcmTitle").textContent=title;
    $("pcmNote").textContent=note;
    $("pcmRef").innerHTML=fnLink(rva);
    const amp=Math.max(...plot.tracks.flat().map(Math.abs),1), stereo=plot.tracks.length===2;
    const colors=["#70e1bb","#ffc477"];
    const base=c=>stereo ? 89+131*c : 152;
    points=plot.tracks.map((t,c)=>t.map((v,j)=>[22+j*3,+(base(c)-v/amp*(stereo?53:110)).toFixed(3)]));
    $("pcmChart").innerHTML=`<svg viewBox="0 0 620 310" role="img" aria-label="${title}，标记前后各 96 帧">
      <path d="M310 17V277" stroke="#cbe0de" stroke-dasharray="3 5" opacity=".7"/>
      ${points.map((track,c)=>`<path d="M22 ${base(c)}H598" stroke="#436269"/>
        <text x="22" y="${stereo?24+c*131:29}" fill="${colors[c]}">${stereo?(c?"R":"L"):"MONO"}</text>
        <polyline points="${track.map(p=>p.join(",")).join(" ")}" fill="none" stroke="${colors[c]}" stroke-width="1.8" stroke-linejoin="round"/>`).join("")}
      <g id="pcmCursor"><path d="M0 17V277" stroke="white" opacity=".75"/>
        ${points.map((_,c)=>`<circle id="pcmPoint${c}" r="5.5" stroke="#102d33" stroke-width="2" fill="${colors[c]}"/>`).join("")}</g>
      <g fill="#c7dbdd"><text x="22" y="295">−96</text><text x="310" y="295" text-anchor="middle">${fmt(plot.center)}</text><text x="598" y="295" text-anchor="end">+96</text></g>
    </svg>`;
    $("pcmLegend").textContent=(stereo?"上方为左声道，下方为右声道":"单声道")+" · 局部峰值 "+fmt(amp);
    move(96);
  }
  buttons.forEach((b,i)=>b.onclick=()=>choose(i));
  $("pcmChart").onclick=e=>{
    const box=$("pcmChart").querySelector("svg").getBoundingClientRect();
    move(Math.round(((e.clientX-box.left)*620/box.width-22)/3));
  };
  $("pcmPrev").onclick=()=>move(+at.value-1);
  $("pcmNext").onclick=()=>move(+at.value+1);
  $("pcmReset").onclick=()=>move(96);
  at.oninput=()=>move(+at.value);
  choose(0);
}
