"use strict";
function sessionPage(){
  const frames = db.sessionReplay, tests = db.sessions.cases, gpu = db.session_gpu;
  const sample = gpu.cases.reload.pixels;
  const names = ["存入 84 号槽","改色并移动","提交后读档","窗口重绘","恢复调度","继续执行"];
  const detail = [
    "启动时从系统文件读取绿色。脚本在第一次绘制前就请求存档，尚无上一帧可供生成缩略图。独立播放器把新建纹理清为黑色。",
    "脚本把红、绿、蓝三个系统变量改成 224、89、48，并把色块移到左上方。之后的读档会保留这三个值。",
    "本帧先把左上方的色块送往后缓冲，随后才读回 84 号槽。屏幕上最后提交的还是移动后的画面。",
    "窗口收到重绘消息。图层已读回原来的坐标，颜色仍取自当前系统变量。此时没有运行下一轮脚本。",
    "调度器恢复存档里的状态，清除等待读档标记。这次提交与上次重绘的每一个像素相同。",
    "普通变量中的计数器从 1 变为 2，颜色和坐标没有再变。退出时保存的新系统文件能在下次启动时读回橙色。"
  ];
  const grid = (r) => `<svg viewBox="0 0 1920 1080" aria-hidden="true"><rect width="1920" height="1080" fill="#101a2d"/><rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="${r.rgb}"/></svg>`;
  const m = db.sessions.per_image, g = gpu.total;
  $("view").innerHTML = `<div class="stack session-lab">
    <section class="card">
      <div class="line"><h2>读档后，位置回去了，颜色为什么没变？</h2>${tag("七作结果一致","good")}</div>
      <p class="note">位置跟随编号存档。颜色由系统变量 5 至 8 指定，读档保留它们的当前值。点击下方任一帧，查看提交画面与脚本恢复的先后顺序。</p>
      <div id="ssFrames">${frames.map((r,i)=>`<button type="button" class="btn" data-frame="${i}" aria-label="第 ${i+1} 帧 ${names[i]}">${grid(r)}<span>${i+1}　${names[i]}</span></button>`).join("")}</div>
      <div class="ssGrid space">
        <div>
          <div id="ssScene"></div>
          <p class="hint" id="ssCaption"></p>
        </div>
        <div aria-live="polite">
          <div class="line"><h3 id="ssTitle"></h3><span id="ssStatus"></span></div>
          <p class="note" id="ssDetail"></p>
          <div id="ssState"></div>
        </div>
      </div>
      <p class="hint space">图形按绘制记录等比示意。显卡验证另行回读完整 3840 × 2160 后缓冲。窗口客户区为 2560 × 1440，未在物理 4K 屏上验收。</p>
    </section>
    <section class="card">
      <div class="line"><h2>失去焦点后，脚本有没有继续运行？</h2>${pill("fn/225808","系统整数读取")}</div>
      <p class="note">三次回放都从适配全屏启动。只有 18 号变量的整数 1 允许这组脚本在后台再运行一次。布尔值会被整数读取函数当作 0。</p>
      ${table(["系统变量 18","脚本轮数","画面提交","退出写入模式"],[["整数 0","fit"],["整数 1","allow"],["布尔真","typed"]].map(([type,name])=>{
        const t=tests["focus_"+name];return [type,t.sweeps,t.frames,t.last_mode?"适配":"窗口"];
      }))}
      <p class="hint space">每个原版 EXE 在内存中核对 ${m.boots} 次启动、${m.steps} 轮消息和 ${fmt(m.bytes)} 字节系统数据。独立播放器的 x86 和 x64 版本各回读 ${g.captures} 张 4K 截图，逐行核对 ${fmt(g.pixels)} 个像素。全部使用自制脚本。</p>
    </section>
  </div>`;
  const buttons = Array.from($("ssFrames").querySelectorAll("button"));
  function select(i){
    const r=frames[i];
    buttons.forEach((button,k)=>{button.classList.toggle("active",i===k);button.setAttribute("aria-pressed",String(i===k));});
    $("ssScene").innerHTML=grid(r);
    $("ssTitle").textContent="第 "+(i+1)+" 帧　"+names[i];
    $("ssStatus").innerHTML=tag(r.tick?"推进一轮":"只重绘",r.tick?"":"good");
    $("ssDetail").textContent=detail[i];
    $("ssState").innerHTML=table(["字段","当前值"],[
      ["左上角坐标",r.x+"，"+r.y],["色值",'<code>'+r.rgb.toUpperCase()+'</code>'],
      ["等待读档恢复",r.pending?"是":"否"],["脚本计数器",r.counter]
    ]);
    const same = Object.keys(sample).filter(n=>Number(n)!==i+1 && sample[n]===sample[i+1]);
    $("ssCaption").textContent=same.length?"整帧像素与第 "+same.join("、")+" 帧相同。":"本组中仅这一帧使用该画面。";
  }
  buttons.forEach((b,i)=>b.onclick=()=>select(i));
  select(3);
}
