"use strict";
function rotationPage(){
  const report=db.rotation, gpu=db.rotation_gpu, previews=db.preview_gpu, timeline=report.timeline;
  const frames=[
    [4,"保存","保存时已转过 45°。缩略图沿用上一帧的 33.75°，存档里的运动计时为 100 ms。"],
    [5,"原进度","从存档点推进 17 ms。这个角度和 4K 画面可直接与第 10 帧核对。"],
    [9,"读档","这一帧先画向右移过的替换图，再读档。下方的恢复状态已经回到原来的图层和 9 号线程。"],
    [10,"恢复首帧","脚本轮询从已保存的末尾继续。9 号线程尚未再执行，运动计时仍推进了 17 ms。"],
    [13,"到达 90°","第一段旋转结束。9 号线程下一轮检查到轨迹结束，随后开始反转。"],
    [17,"反向旋转","第二段用曲线 4 从 90° 转向 −45°。角度字段可以为负。"],
    [21,"归零","第三段结束时指针朝右。9 号线程要到第 22 帧才退出。"]
  ];
  const angle = a => String(a/20)+"°";
  const png = data => "data:image/png;base64,"+data;
  $("view").innerHTML=`<div class="stack rotation-lab">
    <section class="card">
      <div class="line"><h2>9 号线程 · 读档的第一帧</h2>${pill("threads/pairs","回到线程地址","btn")}</div>
      <p class="note">用同一张原创图卡，在转过 45° 时存档。父线程随后停止旋转、换图并读档。点击下方帧号核对画面和运动计时。</p>
      <div class="dial-layout">
        <figure class="dial-stage"><img id="dialShot" width="192" height="128" alt=""><figcaption id="dialFrame"></figcaption></figure>
        <div class="dial-info" aria-live="polite">
          <div class="dial-number" id="dialAngle"></div>
          <div id="dialState"></div>
          <div id="dialResult" class="dial-note"></div>
        </div>
      </div>
      <div id="dialRail" class="dial-rail">${frames.map(([f,title])=>`<button class="btn" data-frame="${f}"><span>第 ${f} 帧</span>${title}</button>`).join("")}</div>
      <div class="dial-copy space" id="dialStory"></div>
      <p class="hint space">图中每隔 4 个像素从 4K 后缓冲读取一个点。每种构建另对照两套坐标的 ${gpu.full_images} 张完整位图，共 ${fmt(gpu.pixels)} 个像素。测试使用隐藏窗口。</p>
    </section>
    <section class="card">
      <div class="line"><h2>保存时为什么看到上一个角度</h2>${pill("api/SaveCreate","SaveCreate")}</div>
      <p class="note">第 4 帧还没开始绘制时，存档先从第 3 帧生成 96 × 72 缩略图。旧坐标用 480 × 270 的画面缩小，开启修正后与原生 4K 路径一样从 960 × 540 缩小。</p>
      <div class="dial-previews">${previews.samples.map((data,i)=>`<figure><img alt="${["原有缩略图","修正缩略图","差异像素"][i]}" src="${png(data)}" width="96" height="72"><figcaption>${["旧坐标","修正后 · 与 4K 一致",previews.series[0].logical_differences+" 个差异点"][i]}</figcaption></figure>`).join("")}</div>
      <div class="dial-copy space">${fmt(previews.compared_pixels)} 个缩略图像素中，原先有 ${fmt(previews.differences)} 个与原生 4K 路径不同。加上 <code>--uhd-preview</code> 后，8 次回读都相同。</div>
      <details class="space"><summary>查看 8 次回读和显存用量</summary>
        ${table(["大小","取样角度","修正前差异","修正后差异"],previews.series.map(r=>[r.size.join(" × "),angle(r.source_angle),fmt(r.logical_differences),r.corrected_differences]))}
        <p class="hint">如果设备正好在上一帧与存档之间重置，研究播放器会丢失旧画面，第一张缩略图为黑色。此处两条对照使用相同的帧历史。</p>
        <p class="hint">本次统计的纹理峰值增加 ${((previews.ways.corrected.peak_bytes-previews.ways.logical.peak_bytes)/1048576).toFixed(2)} MiB。原有主画面和存档尺寸不变。未统计驱动分配。</p>
      </details>
    </section>
    <section class="card">
      <div class="line"><h2>逐轮核对角度和线程</h2>${pill("api/MotionMoveR","MotionMoveR")}</div>
      <p class="note">每个原版 EXE 在隔离环境运行两种坐标的原创脚本。观察角度、线程栈、图像重载、矩阵和存档字节。商业脚本中的实际触发条件仍待确认。</p>
      <details><summary>展开全部 24 帧</summary>
        ${table(["帧号","增量","角度值","屏幕角度","运动进度","9 号线程位置"],timeline.map((r,i)=>[i+1,r.ticks+" ms",r.angle,angle(r.angle),r.duration?r.elapsed+" / "+r.duration:"结束",r.thread?hex(r.thread):"停止"]))}
      </details>
      ${source("engine/layer_watch.hpp · tests/rotation_diff.py · tests/rotation_gpu.py · tests/preview_gpu.py")}
    </section>
  </div>`;
  function pick(f){
    const row=timeline[f-1], shot=gpu.captures[f];
    const [,title,note]=frames.find(entry=>entry[0]===f);
    $("dialShot").src=png(shot.sample);
    $("dialShot").alt=`第 ${f} 帧，图卡朝向 ${angle(row.angle)}`;
    $("dialFrame").textContent=`第 ${f} 帧　${title}`;
    $("dialAngle").textContent=angle(row.angle);
    $("dialState").innerHTML=pairs([
      ["角度字段",row.angle],["旋转进度",row.duration?row.elapsed+" / "+row.duration+" ms":"当前无旋转"],
      ["9 号线程",row.thread?hex(row.thread)+" · 栈深 "+row.stack:"已停止"],
      ["位图 SHA-256",`<code title="${shot.sha256}">${shot.sha256.slice(0,12)}…</code>`]]);
    $("dialResult").textContent=row.restored?`读档后恢复到 ${angle(row.restored.angle)} · ${row.restored.elapsed} ms`:
      [5,10].includes(f)&&gpu.captures["5"].sha256===gpu.captures["10"].sha256?"第 5、10 帧的完整 4K 位图相同":"两套坐标的 4K 位图相同";
    $("dialStory").textContent=note;
    for(const b of $("dialRail").children){
      const active=+b.dataset.frame===f;
      b.classList.toggle("active",active);
      b.setAttribute("aria-pressed",String(active));
    }
  }
  for(const b of $("dialRail").children)b.onclick=()=>pick(+b.dataset.frame);
  pick(10);
}
