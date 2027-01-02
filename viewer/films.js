"use strict";
function filmPage(){
  const {images,frames}=db.filmReplay, gpu=db.film_gpu, exe=db.films.per_image;
  const words=["等待首帧","首帧可见","换到 B","窗口适配","循环定位","回到窗口","重放 A"];
  const notes=[
    "A 已经写进纹理。图层在事件轮询前检查就绪位，这次还没有画影片。提交前轮询把就绪位置为 1。",
    "窗口收到重绘消息，脚本没有运行。没有新样本覆盖 A，图层第一次画出它。脚本变量仍保留上轮的值。",
    "脚本重新运行，读到就绪标志。B 在绘制前覆盖同一张纹理。这一帧画完后，窗口才应用适配请求。",
    "适配生效。两个实验都保留 4K 场景，直接使用 4K 坐标的路径把场景缩到客户区。旧坐标双倍绘制可保留 4K 后缓冲。",
    "绘制 B 之后，影片控制器收到完成通知，要求从头播放。新样本还没有到，纹理里依然是 B。",
    "本次重绘已经回到窗口尺寸。上一张纹理仍然可用，画面和第三次提交完全相同。",
    "循环后再次上传 A。就绪位仍为 1，无需重新等待，画面与第二次提交的每个像素相同。"
  ];
  const ids=["清屏","样本 A","样本 B"];
  const path=[["align","1080p 坐标 × 2"],["native","4K 坐标"]];
  $("view").innerHTML=`<div class="stack session-lab">
    <section class="card">
      <div class="line"><h2>收到首帧后，哪一次绘制才看得见？</h2>${pill("films/wmv","看 WMV 解码与循环","btn")}</div>
      <p class="note">两张自制的 4K 测试图，在七次提交间经过重绘、窗口切换和一次循环。点击任一帧，对照输入、脚本与显卡回读。</p>
      <div id="filmStrip">${frames.map((r,i)=>`<button class="btn" type="button" aria-label="第 ${i+1} 帧 ${words[i]}"><canvas width="160" height="90"></canvas><span>${i+1}　${words[i]}</span></button>`).join("")}</div>
      <div class="ssGrid space">
        <div>
          <div class="filmStage"><canvas width="160" height="90" id="filmView" aria-label="双倍绘制路径的画面缩图"></canvas><span id="filmCaption"></span></div>
          <div class="filmCrop"><canvas width="24" height="12" id="filmCorner"></canvas><small>左上角 24 × 12 像素<br>相邻像素交替变色，可用来检查细节是否被缩小。</small></div>
        </div>
        <div aria-live="polite">
          <div class="line"><h3 id="filmName"></h3><span id="filmKind"></span></div>
          <p id="filmReason" class="note"></p>
          <div id="filmFacts"></div>
        </div>
      </div>
      <div id="filmBack" class="space"></div>
      <p class="hint space">缩图取自输入样本。上方只给出双倍绘制路径的画面，表内摘要来自独立播放器的完整后缓冲。4K 以外的帧只记录尺寸。实际桌面 2560 × 1600，未验收物理 4K 全屏。</p>
    </section>
    <section class="card">
      <div class="line"><h2>验证到了哪一步？</h2>${pill("fn/139872","查看影片轮询")}</div>
      <p class="note">每个原版 EXE 用自制脚本跑 ${exe.steps} 轮，核对 ${exe.samples} 次帧上传、${exe.presents} 次画面提交和 ${exe.seeks} 次循环定位。DirectShow 样本和事件由测试程序提供。</p>
      <p class="note">独立播放器的 32 位和 64 位版本各读回 ${gpu.total.captures} 张截图，其中 ${gpu.total.uhd} 张为 4K。每种架构检查 ${fmt(gpu.total.pixels)} 个像素。WMV 解码可在本页上方单独查看，音画同步和物理显示仍待验证。</p>
    </section></div>`;
  function draw(canvas,encoded){
    const ctx=canvas.getContext("2d"), data=ctx.createImageData(canvas.width,canvas.height);
    for(let j=0;j<data.data.length;j+=4){
      const t=j/4*6;
      for(let k=0;k<3;k++) data.data[j+k]=parseInt(encoded.slice(t+2*k,t+2*k+2),16);
      data.data[j+3]=255;
    }
    ctx.putImageData(data,0,0);
  }
  const buttons=Array.from($("filmStrip").querySelectorAll("button"));
  function show(i){
    const row=frames[i], n=i+1, shot=images[row.visible];
    buttons.forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)));
    draw($("filmView"),shot.preview);
    draw($("filmCorner"),shot.corner);
    $("filmName").textContent="第 "+n+" 次提交　"+words[i];
    $("filmKind").innerHTML=tag(row.tick?"运行脚本":"窗口重绘",row.tick?"":"good");
    $("filmCaption").textContent=ids[row.visible]+"  ·  3840 × 2160";
    $("filmReason").textContent=notes[i];
    $("filmFacts").innerHTML=pairs([
      ["本次上传",row.upload?ids[row.upload]:"无"],
      ["本次画面",ids[row.visible]],["提交前就绪位",String(row.film[0])],
      ["脚本上次查询",row.cursor?"真":"空值"],["累计循环定位",String(row.film[8])+" 次"]]);
    $("filmBack").innerHTML=table(["绘制路径","场景","后缓冲","回读 SHA-256 前缀"],path.map(([key,label])=>{
      const g=gpu.cases[key], h=g.captures[n];
      return [label,"3840 × 2160",g.back[i].join(" × "),h?`<code>${h.slice(0,12)}</code>`:"缩放帧未截图"];
    }));
  }
  buttons.forEach((b,i)=>{draw(b.querySelector("canvas"),images[frames[i].visible].preview);b.onclick=()=>show(i);});
  show(1);
}

function wmvPage(){
  const w=db.wmv, streams=db.wmv_stream_gpu, tests=db.wmvReplay;
  const system=[["long","720p · 48 帧"],["uhd","4K · 6 帧"]];
  const bytes=n=>(n/1048576).toFixed(2)+" MiB";
  const frameNumber=i=>i===null?"清屏":"第 "+(i+1)+" 张";
  const bar=(index)=>{
    const colors=w.centers[index];
    const rects=colors?colors.map((rgb,k)=>`<rect x="${(k%10)*16}" y="${k>=10?48:0}" width="16" height="48" fill="#${rgb}"/>`).join(""):'<rect width="160" height="96" fill="black"/>';
    return `<svg viewBox="0 0 160 96" role="img" aria-label="${frameNumber(index)}">${rects}</svg>`;
  };
  $("view").innerHTML=`<div class="stack session-lab">
    <section class="card">
      <div class="line"><h2>两次绘制之间到了五张图，屏幕上是哪一张？</h2>${pill("films","RGB24 与重绘","btn")}</div>
      <p class="note">自制 WMV 每秒 10 帧，共 1.2 秒。亮条从左向右移动。点选任一次提交，查看时间戳、到达的样本和最终画面。</p>
      <div id="wmvModes"><button class="btn" type="button">跳帧和循环</button><button class="btn" type="button">逐帧到片尾</button></div>
      <div class="wmvSamples" id="wmvSamples"></div>
      <div class="ssGrid space">
        <div>
          <div id="wmvStage"></div>
          <div class="wmvControl"><button id="wmvBack" class="btn" type="button" aria-label="上一次提交">−</button>
            <input type="range" id="wmvAt" min="1" step="1" aria-label="提交序号">
            <button id="wmvNext" class="btn" type="button" aria-label="下一次提交">＋</button>
            <span id="wmvCount"></span></div>
          <p class="hint">每条色带取解码样本上、下半区的实测色值。示意图只显示影片区域。显卡对照检查整个 640 × 480 后缓冲。</p>
        </div>
        <div aria-live="polite">
          <div class="line"><h3 id="wmvTitle"></h3><span id="wmvKind"></span></div>
          <div id="wmvFields"></div>
          <p class="note" id="wmvNote"></p>
        </div>
      </div>
    </section>
    <section class="card">
      <div class="line"><h2>整段视频需要同时留在内存里吗？</h2>${pill("fn/138976","原版格式检查")}</div>
      <p class="note">独立播放器按时间戳取帧，最多复用三块 RGB24 缓冲。前一张还在绘制时，下一张可以在解码线程准备。停片先唤醒等待中的回调，再关闭播放图。</p>
      ${table(["自制输入","整片解码量","帧缓存峰值","提交","循环回零"],system.map(([k,label])=>{
        const row=streams[k];
        return [label,bytes(row.source.bytes),bytes(row.native.cache),row.native.frames+" 次",row.native.video.seeks+" 次"];
      }))}
      <p class="hint space">只统计播放器自己持有的 RGB 帧，不含系统滤镜和显卡资源。原版每作核对 ${fmt(db.wmv_uhd.native.pixels)} 个解码像素。独立播放器每种架构两条 4K 路径共核对 ${fmt(streams.uhd.native.pixels+streams.uhd.align.pixels)} 个后缓冲像素。测试片无声，未验证音画同步。</p>
    </section></div>`;
  const modes=Array.from($("wmvModes").querySelectorAll("button")),at=$("wmvAt");
  let key;
  function select(i){
    const scenes=tests[key],f=scenes[i],shown=f.shown;
    const inputs=f.arrive.map(j=>String(j+1));
    const shots=db.wmv_gpu.cases[key].captures;
    at.value=String(i+1);
    $("wmvBack").disabled=i===0;
    $("wmvNext").disabled=i===scenes.length-1;
    $("wmvCount").textContent=(i+1)+" / "+scenes.length;
    $("wmvStage").innerHTML=bar(shown);
    $("wmvTitle").textContent=f.ms+" 毫秒 · "+frameNumber(shown);
    $("wmvKind").innerHTML=tag(f.tick?"脚本轮询":"窗口重绘",f.tick?"":"good");
    $("wmvFields").innerHTML=pairs([
      ["新到样本",inputs.length?inputs.join("、"):"无"],
      ["被覆盖",Math.max(0,inputs.length-1)+" 张"],["播放状态",f.playing?(f.seek?"循环播放":"播放中"):"已结束"],
      ["回读摘要","<code>"+shots[i].slice(0,12)+"</code>"]]);
    let note;
    if(f.done) note=f.seek?"结束通知到达，原版请求回到片头。此时屏幕仍显示最后一帧。":"播放图到达 1,200 毫秒，播放标志清零。最后一张图继续显示。";
    else if(shown===null) note="第一张样本已上传，绘制结束后才置就绪位。再画一次才会看到亮条。";
    else if(f.arrive.length>1) note="同一张纹理被连续改写 "+inputs.length+" 次。中间没有发生绘制，所以最终只看见"+frameNumber(shown)+"。";
    else if(f.seek && shown===0) note="循环定位后保留就绪位，收到第一张样本即可显示。";
    else if(f.ms===1199) note="末帧的样本结束时间是 1,101 毫秒，播放图时长是 1,200 毫秒。此刻还没有结束。";
    else note=inputs.length?"样本时间已经到达，这次绘制采用最新的样本。":"没有新样本，本次仍使用保留的纹理。";
    $("wmvNote").textContent=note;
    $("wmvSamples").innerHTML=w.centers.map((_,j)=>{
      const seen=j===shown, received=f.arrive.includes(j);
      return `<button type="button" class="btn${seen?" active":received?" replaced":""}" data-sample="${j}" title="跳到第 ${j+1} 张的到达时刻" aria-pressed="${seen}">${bar(j)}<span>${j+1}</span></button>`;
    }).join("");
    for (const b of $("wmvSamples").querySelectorAll("button")) {
      b.onclick=()=>select(scenes.findIndex(d=>d.arrive.includes(Number(b.dataset.sample))));
    }
  }
  function use(k){
    key=k?"pace":"skip";
    modes.forEach((b,n)=>b.setAttribute("aria-pressed",String(k===n)));
    at.max=String(tests[key].length);
    select(k?27:4);
  }
  modes.forEach((b,i)=>b.onclick=()=>use(i));
  at.oninput=()=>select(Number(at.value)-1);
  $("wmvNext").onclick=()=>select(Number(at.value));
  $("wmvBack").onclick=()=>select(Number(at.value)-2);
  use(0);
}
