"use strict";

function progressPage(){
  const p = db.progress, local = p.profiles[profile];
  const cells = db.system_cells, access = cells.accesses[profile];
  const labels = {0:"文字速度",5:"红",6:"绿",7:"蓝",8:"不透明度",15:"光标移动",18:"失焦更新"};
  const entries = Object.entries(db.slots.tests);
  const titles = {resume:"双线程", pending:"延迟写入", switch:"切换快照", scene:"场景与雪花",
    tracks:"六种动画", catalog:"菜单与复制", images:"立绘与分件", media:"影片与声音",
    words:"图像外字", voices:"声音重播", styled:"两种文字样式", threads:"跨线程引用",
    overwrite:"同槽覆盖", typing:"逐字显示中", stage:"4K 读档"};
  const title = key => {
    const [test,frame,slot] = key.split(":");
    return (titles[test.slice(5)]||test)+" · 第 "+frame+" 帧 · "+slot+" 号槽";
  };
  const meter = n => `<span class="gauge"><i style="width:${n}%"></i></span>`;
  const ratio = v => `${fmt(v.done)} / ${fmt(v.total)}`;
  const summary = (title, value, detail) => `<div class="metric progress-value"><small>${title}</small>
    <b>${value}%</b>${meter(value)}<span>${detail}</span></div>`;
  const pending = Object.entries(p.pending_sites).slice(0, 8).map(([name, n]) =>
    `<div class="gap-row">${pill("api/"+name, name)}<span>${fmt(n)} 处</span></div>`).join("");
  const groupRows = p.families.map(g => [escapeText(g.name),ratio(g.api),ratio(g.sites),
    g.pending.length ? `<details><summary>${g.pending.length} 项待查</summary><div class="gap-links">${
      g.pending.map(k=>pill("api/"+k,k)).join("")}</div></details>` : tag("都有样例","good")]);
  $("view").innerHTML = `<div class="stack">
    <div class="intro"><div class="line"><h2>离独立运行还有多远？</h2>${pill("runtime","看逐帧对照","action")}</div>
      <p>目标是脱离原 EXE 执行七作，画面、输入和存读档都能正常工作。工程进度采用模块加权估计。其余三项由七作测试和脚本扫描计算。</p></div>
    <div class="stats">
      ${summary("整体工程估计",p.estimated_completion,"尚余约 "+(100-p.estimated_completion)+"%")}
      ${summary("调用名有行为样例",p.api.percent,ratio(p.api)+" 个注册名")}
      ${summary("七作静态位置",p.sites.percent,ratio(p.sites)+" 处")}
      ${summary("当前样本静态位置",local.percent,ratio(local)+" 处")}
    </div>
    <div class="card"><div class="line"><h2>按模块拆分</h2>${tag("人工评估")}</div>
      <p class="hint space">展开模块查看已完成项和缺口。权重总计 100%，覆盖单个接口的部分行为仅计入对应阶段。</p>
      <div id="milestones">${p.scope.map(s=>`<details class="milestone">
        <summary><span>${escapeText(s.name)}</span>${meter(s.assessment)}<b>${s.assessment}%</b></summary>
        <div class="milestone-detail"><p><b>已做到</b>　${escapeText(s.done)}</p>
        <p><b>待完成</b>　${escapeText(s.todo)}</p><small>工程权重 ${s.weight}%</small></div>
      </details>`).join("")}</div>
    </div>
    <div class="card"><div class="line"><h2>接口与缺口</h2>${tag(fmt(p.steps)+" 步对照","good")}</div>
      <p class="note">名称有样例表示部分行为经过原版函数核对，也包含四个共享空实现的名称。调用位置的数量受脚本结构影响，不能等同于实际执行频次和游戏完成度。</p>
      ${table(["类别","名称","静态位置","待还原"],groupRows)}
      ${pending ? `<h3 class="panel-title">优先检查的高频调用</h3><div class="gap-list">${pending}</div>` :
        `<p class="hint space">所有注册名都已有行为样例。下一步重点检查存读档、设备恢复与长时间运行。</p>`}
    </div>
    <div class="card">
      <div class="line"><h2>读档与重启</h2>${pill("fn/234016","系统文件读取")}</div>
      <p class="note">存档后，脚本把普通变量从 111 改到 222，把系统变量从 777 改到 999。读回 25 号槽，普通变量恢复成 ${db.settings.rollback.ordinary}，系统变量仍是 ${db.settings.rollback.system}。重启会读取另一份文件。</p>
      <div class="tiles"><label for="settingsSource">系统文件</label>
      <select id="settingsSource">
        <option value="cycle_save">写入 25 号槽时</option>
        <option value="cycle">退出时</option>
        <option value="fit">适配模式对照</option>
        <option value="exclusive">独占模式对照</option>
        <option value="profile">按当前作品的变量数测试</option>
      </select></div>
      <div class="runtime-grid">
        <div id="settingsValues"></div>
        <div><p class="note" id="settingsResult"></p><div id="settingsFields"></div></div>
      </div>
      <p class="hint space">每个 EXE 在仿真环境里核对了 ${db.settings.boot_tests} 次启动和 ${db.settings.files_per_image} 份原创系统文件。窗口初始化会重设两项开关和光标。序号和坐标均来自测试环境。</p>
    </div>
    <div class="card">
      <div class="line"><h2>系统变量与脚本</h2>${pill("fn/225808","整数读取")}</div>
      <p class="note" id="cellCount">本作声明 ${fmt(access.count)} 个系统变量，其中 ${fmt(access.referenced)} 个有直接引用。脚本里有 ${fmt(access.totals.global)} 处读和 ${fmt(access.totals.setglobal)} 处写，同一处可能多次执行。</p>
      <div class="runtime-grid">
        <div id="cellTable">${table(["编号","用途","读","写"],access.cells.map(row=>
          [row.index,labels[row.index],row.global,row.setglobal]))}</div>
        <div>
          <div class="tiles"><label for="cellCase">表项取值</label>
            <select id="cellCase"><option value="slot">读回 83 号槽</option>
              ${[0,2,7].map(i=>`<option value="${i}">重启后复用编号 ${i}</option>`).join("")}
            </select></div>
          <h3 class="panel-title" id="cellSequence"></h3>
          <p class="note" id="cellNote"></p>
          <p class="hint">上表统计原作脚本的指令位置。取值过程来自七个原版 EXE 上的独立测试脚本。</p>
        </div>
      </div>
    </div>
    <div class="card">
      <div class="line"><h2>存档里的 31 段数据</h2>${pill("struct/SaveInfo","槽头结构")}</div>
      <p class="note">每作逐字节比较 ${entries.length} 份原创快照，共 ${fmt(db.slots.bytes_per_image)} 字节。切换样例可以看出，文字、标签与图片描述会改变后续字段的位置。</p>
      <div class="tiles"><label for="slotCase">快照</label>
      <select id="slotCase">${entries.map(([key])=>`<option value="${key}">${escapeText(title(key))}</option>`).join("")}</select>
      <span id="slotSize" class="hint"></span></div>
      <div class="runtime-grid">
        <div class="chart">
          <svg id="saveMap" viewBox="0 0 480 148" role="img" aria-label="原版存档各段占用的字节范围"></svg>
          <div class="tiles"><button id="savePrev" class="btn" aria-label="上一段">←</button>
          <select id="saveSection" aria-label="存档数据段">${db.save_layout.slice(0,-1).map((s,i)=>
            `<option value="${i}">${i+1} · ${escapeText(s.label)}</option>`).join("")}</select>
          <button id="saveNext" class="btn" aria-label="下一段">→</button></div>
        </div>
        <div><div id="saveFields"></div><div class="tiles space">
          ${pill("fn/"+0x3de90,"生成快照")} ${pill("fn/"+0x3ee90,"读回快照")}
          ${pill("fn/"+0x33fb0,"写入文件")} ${pill("fn/"+0x344c0,"读取文件")}
        </div></div>
      </div>
      <p class="hint space" id="slotStats"></p>
      <h3 class="panel-title">读回 7 号槽时，脚本如何继续？</h3>
      <p class="hint space">第 2 帧改写两个变量，结束时读档。点击帧号比较最后一条指令和帧末处理后的线程。没有指令的帧不会记录变量。</p>
      <div class="tiles" id="resumeFrames">${db.restore.map(r=>`<button class="btn" data-restore="${r.frame}">第 ${r.frame} 帧</button>`).join("")}</div>
      <div id="resumeData" class="space"></div>
      <p class="note">另一次对照把模型生成的快照交给原版读档，只将第一个普通变量从 111 改成 ${db.slots.checks.marker}。第 ${db.slots.checks.first_instruction_frame} 帧恢复执行时，原版读到 ${db.slots.checks.marker}。</p>
    </div>
    <div class="card">
      <div class="line"><h2>4K 画面与存档预览</h2>${tag("显卡逐像素核对","good")}</div>
      <p class="note">色块向右下移动。第 2 帧保存，第 3 帧把色块移到左上角并隐藏右缘的单像素竖线，随后读档。逐帧检查哪一帧进入缩略图，哪一帧决定角色位置。</p>
      <div class="runtime-grid">
        <div class="chart">
          <svg id="slotStage" viewBox="0 0 3840 2160" role="img" aria-label="移动色块和右侧竖线的实际绘制坐标"></svg>
          <div class="tiles space">
            <button class="btn" id="slotPrev" aria-label="前一帧">←</button>
            <input type="range" id="slotNumber" min="1" max="${db.slotStage.length}" value="2" aria-label="4K 存读档的帧号">
            <button class="btn" id="slotNext" aria-label="后一帧">→</button>
          </div>
          <label class="line space"><input type="checkbox" id="slotFade">展开读档的 8 次额外呈现</label>
        </div>
        <div><div id="slotData"></div><p class="hint space" id="slotNote"></p></div>
      </div>
      <p class="hint space">按顶点坐标绘制示意图。显卡用 3840×2160 窗口后缓冲测量，右缘线在缩小显示时可能不明显。实际桌面为 2560×1600。</p>
    </div></div>`;
  const select = $("saveSection"), example = $("slotCase");
  function showSettings(){
    const source = $("settingsSource").value;
    const key = source==="profile" ? profile : source;
    const prior = db.settings.files[key];
    const next = {cycle_save:"from_save", cycle:"from_close"}[key] || key+"_boot";
    const boot = db.settings.tests[next].boot;
    const mode = ["窗口","适配全屏"];
    $("settingsValues").innerHTML = table(["字段","文件","启动后"],[
      ["窗口模式",mode[prior.startup_mode],mode[boot.mode]],
      ["窗口选项",prior.window_option,boot.option],
      ["退出确认",prior.exit_prompt,boot.exit],
      ["光标序号",prior.cursor,boot.cursor],
      ["字体序号",prior.font_index,boot.font],
      ["预览尺寸",prior.thumbnail.join("×"),boot.thumbnail.join("×")]]);
    $("settingsResult").textContent = source==="profile" ?
      "按当前作品的头部计数生成原创剧本。系统变量区占 "+fmt(prior.sections.window)+" 字节。":
      next in db.settings.restarts ?
      "从这份文件重启，脚本读到系统变量 "+db.settings.restarts[next]+"。更换为模型单独生成的文件，原版读到 "+db.settings.restarts.from_model+"。" :
      "适配和独占请求写出的文件逐字节相同。重启时交给显示设备的模式都是 1。";
    $("settingsFields").innerHTML = table(["系统文件","实测值"],[
      ["变量数量",fmt(prior.system_globals)],["已读位置",fmt(prior.read_count)],
      ["已开标志",fmt(prior.flag_count)],["总字节数",fmt(prior.bytes)]]);
  }
  $("settingsSource").onchange = showSettings;
  showSettings();
  function showCells(){
    const key = $("cellCase").value, slot = key==="slot";
    const rows = slot ? cells.cases.slot.table :
      [...cells.cases["cold_"+key].table, ...cells.cases["warm_"+key].table.slice(1)];
    $("cellSequence").textContent = rows.map(([type,value])=> type===0 ? "空" : value).join(" → ");
    $("cellNote").textContent = slot ?
      "存档时系统变量指向表 0。随后它改指表 1，并把表项改成 47。读档保留编号 1，但恢复存档里的表 1，读到 62。" :
      "退出时保存的是表的编号。重启后对象池为空，读不到旧表项。新表拿到相同编号时，这个变量就能读到新值。";
  }
  $("cellCase").onchange = showCells;
  showCells();
  function saveMap(i){
    const key = example.value, row = db.slots.tests[key];
    const total = row.bytes, x = b => 12 + b * 456 / total;
    const parts = db.save_layout.slice(0,-1).map((s,j)=>{
      const start = row.positions[s.key], end = row.positions[db.save_layout[j+1].key];
      return {...s, sample_offset:start, sample_length:end-start};
    });
    $("slotSize").textContent = fmt(total)+" 字节 · 缩略图 "+row.thumb.join("×");
    $("slotStats").textContent = "活动线程 "+row.threads.map(t=>t[0]).join("、")+"　普通变量 "+row.globals+
      "　图像 "+row.graphs+"　分件 "+row.parts+"　文字槽 "+row.text+"　声音 "+row.sounds+
      "　影片 "+row.movie+"　字符串 "+row.strings+"　表 "+row.tables;
    const s = parts[i], end = s.sample_offset + s.sample_length;
    select.value = i;
    $("savePrev").disabled = !i;
    $("saveNext").disabled = i === parts.length-1;
    const center = x((s.sample_offset+end)/2);
    const label = Math.max(104,Math.min(center,376));
    $("saveMap").innerHTML = `<text x="12" y="20">0</text><text x="468" y="20" text-anchor="end">${fmt(total)} 字节</text>
      ${parts.map((q,j)=>`<rect x="${x(q.sample_offset)}" y="32" width="${456*q.sample_length/total}" height="40"
        fill="${i===j?"#bb531f":j%2?"#bfded5":"#569a8a"}"><title>${escapeText(q.label)}　${fmt(q.sample_length)} 字节</title></rect>`).join("")}
      <path d="M${center} 54V80L${label} 100" stroke="#ae471e" stroke-width="2" fill="none"/>
      <circle cx="${center}" cy="54" r="4" fill="#ad4515"/>
      <text x="${label}" y="122" text-anchor="middle" style="font-size:16px;font-weight:600;fill:#8e3a13">${escapeText(s.label)}</text>`;
    $("saveFields").innerHTML = table(["字段","观测值"],[
      ["段长",fmt(s.sample_length)+" 字节 "+tag(s.fixed?"固定":"可变")],
      ["偏移范围",fmt(s.sample_offset)+" 至 "+fmt(end-1)],
      ["写入 RVA",hex(s.write_rva)],["读回 RVA",hex(s.read_rva)]]);
  }
  select.onchange=()=>saveMap(+select.value);
  example.onchange=()=>saveMap(+select.value);
  $("savePrev").onclick=()=>saveMap(+select.value-1);
  $("saveNext").onclick=()=>saveMap(+select.value+1);
  saveMap(14);
  const controls = $("resumeFrames").querySelectorAll("button");
  const notes = ["保存普通变量和休眠的 1 号线程。","读档前的脚本已删除 1 号线程。帧末恢复时，1 号线程重新出现。",
    "从第 32 槽继续轮询，已到末尾。这一帧没有执行脚本。","普通变量回到 111，临时变量保留 2。被唤醒的 1 号线程再把普通变量改成 333。",
    "0 号线程退出。","所有线程已退出。"];
  function showResume(i){
    const r=db.restore[i];
    controls.forEach((btn,j)=>btn.classList.toggle("active",i===j));
    $("resumeData").innerHTML=table(["观测位置","第 "+r.frame+" 帧"],[
      ["调用",r.calls.map(name=>pill("api/"+name,name)).join(" ") || (r.steps?"无原生调用":"无脚本指令")],
      ["最后一条指令后",r.values.length?"普通变量 "+r.values[0]+"　临时变量 "+r.values[1]:"—"],
      ["帧末线程",r.slots.map(t=>t[0]+" 号 "+(t[1]&4?"休眠":"可执行")+" @ "+hex(t[3])).join("　")||"无"],
      ["累计写入 / 读回",r.status[21]+" / "+r.status[22]]])+`<p class="hint space">${notes[i]}</p>`;
  }
  controls.forEach((btn,i)=>btn.onclick=()=>showResume(i));
  showResume(1);
  const slotFrame = $("slotNumber"), showFades = $("slotFade");
  function updateSlot(){
    const n = +slotFrame.value, extra = showFades.checked ? db.loadFrames.length : 0;
    const during = n>3 && n<=3+extra, i = n>3+extra ? n-extra : n;
    const row = during ? db.loadFrames[n-4] : db.slotStage[i-1], [x,y] = row.tiles[0];
    $("slotPrev").disabled = i===1;
    $("slotNext").disabled = n===db.slotStage.length+extra;
    $("slotStage").innerHTML = '<rect width="3840" height="2160" fill="#000"/>'+
      row.tiles.map(([x,y,w,h,c])=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#${c.toString(16).padStart(6,"0")}"/>`).join("");
    if(during) {
      const outgoing = row.state===1 || row.state===3;
      if(row.alpha>=0) $("slotStage").insertAdjacentHTML("beforeend",
        `<rect width="3840" height="2160" fill="#000" opacity="${row.alpha/255}"/>`);
      $("slotData").innerHTML = table(["读档过场", (outgoing?"旧场景淡出":"已存场景淡入")],[
        ["阶段进度",row.elapsed+" / 600 毫秒"],["黑幕 Alpha",row.alpha<0?"不再绘制":row.alpha+" / 255"],
        ["色块左上角",x+", "+y],["画面时间增量",row.ticks+" 毫秒"],["声音时间增量",row.mixer+" 毫秒"],
        ["后缓冲 RGB 校验值","<code>"+row.rgb+"</code>"]]);
      $("slotNote").textContent = outgoing ?
        "读档前的红色色块停在原位。黑幕完全盖住它后，引擎才恢复存档中的数据。" :
        "色块已回到存档位置，右侧竖线也已恢复。这段时间没有执行剧情指令，也没有推进色块的运动。";
      return;
    }
    $("slotData").innerHTML = table(["观察点","第 "+i+" 帧"],[
      ["时间增量",row.ticks+" 毫秒"],["色块左上角",x+", "+y],["最右一列",row.tiles.length===2?"可见":"已隐藏"],
      ["预览读回",row.reads.length?row.views.slice(0,-1).map(v=>v.join("×")).join(" → "):"无"],
      ["后缓冲 RGB 校验值","<code>"+row.rgb+"</code>"]]);
    $("slotNote").textContent = [
      "第一帧绘制之后，色块从横坐标 3100 出发。",
      "预览在新一帧绘制之前读回。160×90 的缩略图对应上一帧，帧末存入的位置却已是 3200。",
      "演示脚本移走色块。当前画面提交后，读回第 2 帧的运动进度。",
      "脚本本轮没有执行指令，动画已继续 60 毫秒，横坐标从 3200 推进到 3260。",
      "恢复运行，脚本检查动画，运动继续。","色块继续移动。",
      "运动完成，色块停在目标点。","最后两帧的像素校验值相同。"][i-1];
  }
  slotFrame.oninput = updateSlot;
  showFades.onchange = ()=>{
    const n = +slotFrame.value, count = db.loadFrames.length;
    slotFrame.max = db.slotStage.length + (showFades.checked ? count : 0);
    slotFrame.value = n<=3 ? n : (showFades.checked ? n+count : Math.max(3,n-count));
    updateSlot();
  };
  $("slotPrev").onclick = ()=>{slotFrame.stepDown();updateSlot()};
  $("slotNext").onclick = ()=>{slotFrame.stepUp();updateSlot()};
  updateSlot();
}

function streamView(){
  const slider = $("streamIndex");
  const descriptions = {once:"单次播放", tags:"区间循环", edge:"跨越缓冲尾部",
                        mid_loss:"缓冲丢失与恢复", wrapped:"跨圈停止"};
  const select = $("streamCase");
  select.innerHTML = Object.entries(descriptions).map(([k,v])=>`<option value="${k}">${v}</option>`).join("");
  function update(reset=false){
    const key = select.value;
    const rows = db.streams.timeline.filter(r=>r.case===key);
    slider.max = rows.length;
    if(reset) slider.value = {once:3, tags:2, edge:1, mid_loss:3, wrapped:3}[key];
    const i = +slider.value-1, row = rows[i];
    const [state,next,atEnd,,stop] = row.state;
    const find = k => row.calls.find(c=>c[0]===k);
    const cursor = find("cursor"), lock = find("lock");
    const seeks = row.calls.filter(c=>c[0]==="seek").map(c=>c[1]);
    const capacity = 705600, x = n => 20+420*n/capacity;
    // Split a locked byte range at the physical end of the ring. Padding
    // events are already recorded as separate non-wrapping byte ranges.
    const bar = (s,n,fill)=>`<rect x="${x(s)}" y="58" width="${420*n/capacity}" height="34" fill="${fill}"/>`;
    const label = (n,text,color,top)=>{
      const a = x(n), t = Math.min(388,Math.max(72,a));
      return `<path d="M${a},${top?42:108}V${top?68:82}" stroke="${color}" stroke-width="3"/>
        <text x="${t}" y="${top?32:129}" text-anchor="middle" font-size="15" fill="${color}">${text}</text>`;
    };
    let svg = bar(0,capacity,"#dbe6e4");
    if (find("unlock")) {
      const [,s,n] = lock, tail = Math.min(n,capacity-s);
      svg += bar(s,tail,"#146451");
      if(n>tail) svg += bar(0,n-tail,"#146451");
      for(const [name,p,b] of row.calls) if(name==="zero") svg += bar(p,b,"#e6af66");
    }
    for(let j=1;j<=3;j++){
      const a = x(j*176400);
      svg += `<path d="M${a},54V96" stroke="#fff" stroke-width="2"/>`;
    }
    if(cursor) svg += label(cursor[1],"播放 "+fmt(cursor[1]),"#2e6398",true);
    svg += label(next,"待写 "+fmt(next),"#7d391e",false);
    $("streamPlot").innerHTML = svg;
    const op = {start:"启动",tick:"请求补充",stop:"主动停止"}[row.step[0]];
    const reads = row.calls.filter(c=>c[0]==="read").map(c=>c[1]);
    $("streamTitle").textContent = "第 "+(i+1)+" / "+rows.length+" 步 · "+op;
    $("streamData").innerHTML = table(["观察项","结果"],[
      ["工作线程",row.handle?["等待退出","等待恢复","运行中"][state]:"已回收"],
      ["缓冲状态",row.status?"播放中":"停止"],
      ["本次解码字节",reads.length ? reads.map(n=>fmt(n)).join(" + ") : "0"],
      ["源采样帧位置",fmt(row.frame)],["短读停止位置",atEnd?fmt(stop):"尚未设置"]]);
    const note = !row.handle ? "主动停止会通知工作线程，等待结束并关闭句柄。" :
      state===0 ? "播放游标到达停止条件。缓冲已停，工作线程还在等待退出通知。" :
      state===1 ? (find("restore") ? "恢复暂未成功。本轮不读游标，也不再解码。" : "锁定失败，下次等待结束再尝试恢复。") :
      find("restore") ? "恢复成功，同一次唤醒便能继续补充数据。" :
      find("unlock")?.[2] ? "一次锁定横跨尾部，分两段写入。停止位置保留相加的原值。" :
      key==="tags" && seeks.length ? "本次解码回跳 "+seeks.length+" 次，每次都定位到第 "+fmt(seeks[0])+" 帧。" :
      atEnd ? "源数据已读完，缓冲里仍有待播放内容。后续写入的空白不会延长播放。" :
      "游标满足补充条件，这次写入一个完整块。";
    $("streamNote").textContent = note;
    $("streamPrev").disabled = !i;
    $("streamNext").disabled = i===rows.length-1;
  }
  slider.oninput = ()=>update();
  select.onchange = ()=>update(true);
  $("streamPrev").onclick = ()=>{slider.stepDown();update()};
  $("streamNext").onclick = ()=>{slider.stepUp();update()};
  update(true);
}

function runtimePage(){
  const curves = ["匀速","加速","减速","先加后减","先减后加"];
  const colors = ["#146451","#934521","#2e6398","#754192","#906704"];
  const px = n => 48 + n * 39;
  const py = x => 178 - (x + 15) * 0.3;
  const paths = curves.map((_, i) => `<polyline stroke="${colors[i]}" stroke-width="2.5"
    stroke-linejoin="round" fill="none" points="${db.curves.map(f=>px(f.t)+","+py(f.layers[i][2])).join(" ")}"/>`).join("");
  const sweeps = db.sweeps.map((f,i)=>`<button data-sweep="${i}" class="btn">第 ${f.frame} 帧</button>`).join("");
  $("view").innerHTML = `<div class="stack">
    <div class="intro"><h2>从脚本指令观察一帧</h2><p>数据取自 C++ 模型的原创测试轨迹，已和七个 EXE 逐条核对。折线连接实测采样点，拖动滑块可以读到中间值和终点。</p></div>
    <div class="card"><div class="line"><h2>哪一轮真正提交了画面？</h2>${pill("fn/"+0x42640,"消息循环")}</div>
      <p class="note">每列是一轮窗口消息循环。青色表示脚本轮询，蓝色表示画面提交，橙色表示设备重置尝试。用滑块查看各轮的顺序与输出尺寸。</p>
      <div class="tiles"><label for="pumpCase">窗口实验</label><select id="pumpCase">
        <option value="fit">切换适配全屏</option><option value="native">模拟 4K 桌面</option>
        <option value="focus">移入、切出与重绘</option><option value="loss">设备丢失与重试</option>
        <option value="defer">脚本接收关闭请求</option><option value="loading">加载耗时与声音渐变</option>
      </select></div>
      <div class="runtime-grid">
        <div class="chart"><svg id="pumpPlot" viewBox="0 0 460 154" role="img" aria-label="脚本、提交和重置逐轮对照"></svg>
          <div class="tiles"><button class="btn" id="pumpPrev" aria-label="上一轮消息">←</button>
          <input id="pumpIndex" type="range" aria-label="消息循环轮数" min="1" value="4">
          <button class="btn" id="pumpNext" aria-label="下一轮消息">→</button></div>
          <p class="note" id="pumpNote" aria-live="polite"></p>
        </div>
        <div><h3 id="pumpTitle"></h3><div id="pumpData"></div></div>
      </div>
      <p class="hint space">七作各有 ${db.window.cases.length} 组实验。原版 x86 指令接收合成消息和设备应答，图中尺寸取自视口和窗口设置。实体 4K 屏待测。</p>
    </div>
    <div class="card"><div class="line"><h2>同一台设备上的九帧</h2>${pill("fn/"+0x38d20,"绘制图层")}</div>
      <p class="note">青色表示两块相邻纹理，橙色标记光标，黑色表示渐隐遮罩。图中用色块标出绘制区域，坐标与透明度来自逐帧记录。</p>
      <div class="runtime-grid"><div class="chart"><svg id="stagePlot" viewBox="0 0 3840 2160" role="img" aria-label="连续九帧的图层和光标位置"></svg>
        <div class="tiles"><button class="btn" id="stagePrev" aria-label="上一帧">←</button>
        <input type="range" aria-label="连续绘制帧号" id="stageNumber" min="1" max="${db.stage.length}" value="5">
        <button class="btn" id="stageNext" aria-label="下一帧">→</button></div></div>
        <div><div class="line"><h3 id="stageTitle"></h3><output id="stageClock"></output></div>
        <div id="stageData"></div><p id="stageNote" class="hint space"></p></div>
      </div>
    </div>
    <div class="card"><div class="line"><h2>文字按像素列显示</h2>${pill("api/TextPrint","TextPrint")}</div>
      <p class="note">原创脚本 ${tag("AB{1}C{}EF~G")} 把 7 号文字槽分成四个更新区域。浅色是已排版区域，青色是先前上传的部分，橙色是这一帧上传的部分。框线仅表示范围。</p>
      <div class="runtime-grid"><div class="chart">
        <svg id="printPlot" viewBox="0 0 360 166" role="img" aria-label="按帧查看文字纹理的上传区域"></svg>
        <div class="tiles"><button class="btn" id="printPrev" aria-label="上一文字帧">←</button>
        <input type="range" aria-label="文字帧号" id="printNumber" min="1" max="${db.printing.frames.length}" value="4">
        <button class="btn" id="printNext" aria-label="下一文字帧">→</button></div></div>
        <div><div class="line"><h3 id="printTitle"></h3><output id="printClock"></output></div>
        <div id="printData"></div><p id="printNote" class="hint space"></p></div>
      </div>
    </div>
    <div class="card"><div class="line"><h2>音量、口型和影片状态</h2><span id="mediaApi"></span></div>
      <p class="note">三段独立的脚本使用静音样本和模拟影片事件。横轴为帧号，橙色竖线标出选中的一帧。口型按剧本定时切换，音量曲线来自缓冲请求。</p>
      <div class="tiles" id="mediaTabs"><button class="btn" data-series="AudioState">渐入与淡出</button>
        <button class="btn" data-series="LipSync">口型切换</button>
        <button class="btn" data-series="MovieState">影片事件</button></div>
      <div class="runtime-grid"><div class="chart">
        <svg id="mediaPlot" viewBox="0 0 482 166" role="img" aria-label="逐帧播放状态对照"></svg>
        <div class="tiles"><button class="btn" id="mediaPrev" aria-label="上一媒体帧">←</button>
        <input type="range" aria-label="媒体帧号" id="mediaNumber" min="1" value="1">
        <button class="btn" id="mediaNext" aria-label="下一媒体帧">→</button></div></div>
        <div><div class="line"><h3 id="mediaTitle"></h3><output id="mediaFrame"></output></div>
        <div id="mediaData"></div><p id="mediaNote" class="hint space"></p></div>
      </div>
    </div>
    <div class="card"><div class="line"><h2>同一段位移的五种曲线</h2>${pill("api/MotionMove","MotionMove")}</div>
      <p class="note">起点为 (−15, 117)，终点为 (502, −1390)，持续 11 个时间单位。第 12 个单位用来检查停止后的位置。</p>
      <div class="runtime-grid"><div class="chart">
        <svg viewBox="0 0 555 218" role="img" aria-label="五种曲线在各采样时刻的横坐标">
        ${[-15,250,502].map(x=>`<path d="M48 ${py(x)}H516" stroke="#d2dedc"/><text x="38" y="${py(x)+4}" text-anchor="end">${x}</text>`).join("")}
        ${db.curves.map(f=>`<text x="${px(f.t)}" y="201" text-anchor="middle">${f.t}</text>`).join("")}
        ${paths}<g id="curveCursor"></g></svg>
        <div class="tiles"><button id="timePrev" class="btn" aria-label="前一采样点">←</button>
        <input aria-label="动画采样时间" type="range" id="timeSample" min="0" max="${db.curves.length-1}" value="3">
        <button id="timeNext" class="btn" aria-label="后一采样点">→</button></div></div>
        <div><div class="line"><h3>图层状态</h3><output id="timeValue"></output></div>
        <div id="curveValues"></div></div></div>
      <p class="hint space">各层还同时控制透明度、角度、缩放和深度。匀速缩放的 Y 中间值使用 X 起点，完成时直接写入 Y 终点。</p>
    </div>
    <div class="card"><div class="line"><h2>读完文件后，为什么还在播放？</h2>${pill("fn/"+0x359d0,"补充缓冲")}</div>
      <p class="note">把环形缓冲从零点展开，四格共 705,600 字节。绿色是本次解码写入的范围，橙色是补零，灰色是本轮未写区域。输入全部为合成静音。</p>
      <div class="tiles"><label for="streamCase">流式播放</label><select id="streamCase"></select></div>
      <div class="runtime-grid"><div class="chart">
        <svg id="streamPlot" viewBox="0 0 460 148" role="img" aria-label="环形缓冲的播放位置和本轮写入范围"></svg>
        <div class="tiles"><button class="btn" id="streamPrev" aria-label="上一步音频事件">←</button>
        <input id="streamIndex" type="range" min="1" value="3" aria-label="流式播放步骤">
        <button class="btn" id="streamNext" aria-label="下一步音频事件">→</button></div>
        <p class="note" id="streamNote" aria-live="polite"></p>
      </div><div><h3 id="streamTitle"></h3><div id="streamData"></div></div></div>
      <p class="hint space">工作线程按给定游标推进，脚本在另一条时间线上读取播放状态。没有连接声音设备。</p>
    </div>
    <div class="card"><div class="line"><h2>32 个线程槽如何轮询</h2>${pill("fn/"+0x3f570,"主循环")}</div>
      <p class="note">0 号启动 3 号，3 号再启动 1 和 31 号。轮询从小到大，当帧会先执行新建的 31 号，1 号要等下一帧。</p>
      <div id="sweepControls" class="tiles">${sweeps}</div><div id="sweepData"></div>
    </div></div>`;
  streamView();
  const control = $("pumpIndex");
  function pumpView(reset){
    const key = $("pumpCase").value;
    const rows = db.window.timeline.filter(r=>r.case===key);
    control.max = rows.length;
    if(reset) control.value = {fit:4, native:3, focus:12, loss:7, defer:5, loading:2}[key];
    const index = +control.value-1, row = rows[index], current = row.state;
    const has = (r,kind)=>r.events.some(e=>e[0]===kind);
    const names = ["脚本","提交","重置"], ink = ["#146451","#2e6398","#a34e22"];
    const dx = 386/rows.length;
    $("pumpPlot").innerHTML =
      `<rect x="${60+dx*index}" y="7" width="${dx}" height="139" rx="4" fill="#ffe1a8"/>`+
      names.map((s,k)=>`<text x="7" y="${40+35*k}" fill="${ink[k]}" font-size="16">${s}</text>`).join("")+
      rows.map((r,i)=>{
        const x = 60+dx*i;
        return [r.state[4],has(r,"present"),has(r,"reset")].map((flag,k)=>
          `<rect x="${x+1.5}" y="${21+35*k}" width="${dx-3}" height="25" rx="3" fill="${flag?ink[k]:"#e2eae8"}"/>`).join("")+
          `<text x="${x+dx/2}" y="138" text-anchor="middle" fill="#243e39" font-size="13">${i+1}</text>`;
      }).join("");
    const [source,code,w] = row.step;
    const types = {6:"窗口激活通知",15:"重绘",16:"关闭",28:w?"回到前台":"切到后台",256:"按键按下",
      257:"按键松开",260:"Alt + Enter",274:"最大化",512:"鼠标移入或移动",522:"滚轮",675:"鼠标离开"};
    const label = source==="idle" ? "空闲" : source==="quit" ? "退出" :
      (source==="child"?"子窗口":"父窗口")+" · "+(types[code]||"消息 "+code);
    $("pumpTitle").textContent = "第 "+row.index+" / "+rows.length+" 轮 · "+label;
    const size = pair => pair.slice(0,2).join(" × ");
    const data = [["脚本计数", row.frame],["本轮提交",row.view.length?size(row.view):"无"],
                  ["轮末窗口",size(row.output)],["下一帧时间差",current[5]+" 毫秒"]];
    if(key==="loading") data.push(["资源查找",row.sound[0]+" 次"],
      ["通道 1",row.sound[1]?(row.sound[2]/100).toFixed(2)+" dB":"未播放"]);
    else if(key==="defer") data.push(["待处理关闭",row.modes[6]?"有":"无"],["上次查询",row.close?"收到请求":"无请求"]);
    else data.push(["应用状态",current[0]?"前台":"后台"],["鼠标进入标志",current[3]?"已进入":"未进入"]);
    $("pumpData").innerHTML = table(["观察项","数值"],data);
    const note = current[6] ? "消息循环已退出。" :
      has(row,"delay") ? "设备暂不可用，本轮请求等待 "+row.events.find(e=>e[0]==="delay")[1]+" 毫秒。" :
      has(row,"Sleep") ? "空闲且暂停，本轮休眠 10 毫秒。" :
      source==="child" && code===15 ? "单独重绘并更新声音，脚本计数保持不变。" :
      key==="loading" && row.sound[0]>(rows[index-1]?.sound[0]||0) ?
        "这一轮查找资源，模拟的 "+code+" 毫秒未计入，沿用前一帧的时间差。" :
      key==="defer" && row.close && current[4] ? "脚本读取一次关闭请求，紧接着再查询已经清零。" :
      has(row,"reset") && has(row,"present") ?
        (row.events.findIndex(e=>e[0]==="present")<row.events.findIndex(e=>e[0]==="reset") ?
          "先按旧尺寸提交，再切换窗口并重置设备。" : "先恢复设备，再轮询脚本并提交。") :
      has(row,"reset") ? "窗口过程立即尝试重置设备。" :
      row.modes[1]!==row.modes[0] ? "模式请求尚未在设备上生效。" :
      current[4] ? "设备可用，完成一轮脚本、动画和绘制。" : "本轮只处理消息。";
    $("pumpNote").textContent = note;
    $("pumpPrev").disabled = index===0;
    $("pumpNext").disabled = index===rows.length-1;
  }
  $("pumpCase").onchange = ()=>pumpView(true);
  control.oninput = ()=>pumpView(false);
  $("pumpPrev").onclick = ()=>{control.stepDown();pumpView(false)};
  $("pumpNext").onclick = ()=>{control.stepUp();pumpView(false)};
  pumpView(true);
  let series = "AudioState";
  const mediaRange = $("mediaNumber");
  function media(){
    const data = db.media[series], n = Number(mediaRange.value), row = data[n-1];
    const px = k => 58 + k*401/(data.length-1);
    const yes = flag => flag ? "是" : "否";
    let ticks, lines, facts, title, note;
    if (series === "AudioState"){
      ticks = ["0 dB","−50 dB","−100 dB"];
      lines = [r=>-r[20]/10000];
      facts = [["脚本请求播放",yes(row[2])],["缓冲播放位",yes(row[19]&1)],
        ["设定音量",row[3]+"%"],["提交的衰减值",(row[20]/100).toFixed(2)+" dB"]];
      title = ["无渐变","音量渐变","淡出停止"][row[13]];
      note = "Audio 2 与 Sound 38 共用一个缓冲。第 7 帧开始淡出，请求位已清零，缓冲仍处于播放状态。";
    } else if (series === "LipSync"){
      ticks = ["图 12","图 11","图 10"];
      lines = [r=>(12-r[1][15])/2,r=>(12-r[2][15])/2];
      facts = [["图层 1 · 青",row[1][15]],["图层 2 · 蓝",row[2][15]],
        ["第一组剩余时间",row[1][5]],["使用的口型槽",row[0][0]+" / 4"]];
      title = "三张与两张嘴型图";
      note = "第 6 至 8 帧，图层 1 的剩余时间停在 3。停声后两层都回到图 10，重新播放后切到图 11。";
    } else {
      ticks = ["置位","", "清零"];
      lines = [r=>1-r[0],r=>1-r[1]];
      facts = [["首帧到达 · 青",yes(row[0])],["正在播放 · 蓝",yes(row[1])],
        ["循环",yes(row[2])],["累计回到片头",row[9]+" 次"]];
      title = "首帧与结束事件";
      note = "第 5 帧播放结束，首帧标志仍保留。第 6 帧切到循环片段，此后的结束事件会请求回到片头。";
    }
    const paths = lines.map((line,k)=>{
      const points = data.map((r,i)=>[px(i),19+line(r)*109]);
      const color = colors[k*2];
      return `<polyline fill="none" stroke="${color}" stroke-width="2.8" stroke-linejoin="round"
         ${k?'stroke-dasharray="6 4"':""} points="${points.map(p=>p.join(",")).join(" ")}"/>
         <circle cx="${px(n-1)}" cy="${points[n-1][1]}" r="${k?3:5}" fill="${color}" stroke="white"/>`;
    });
    $("mediaPlot").innerHTML = ticks.map((s,i)=>`<path d="M58 ${19+i*54.5}H459" stroke="#d2dedc"/>
        <text x="52" y="${23+i*54.5}" text-anchor="end">${s}</text>`).join("")+
      data.map((_,i)=>`<text x="${px(i)}" y="152" text-anchor="middle">${i+1}</text>`).join("")+
      `<path d="M${px(n-1)} 10V136" stroke="#cb6928" stroke-width="2"/>` + paths.join("");
    $("mediaApi").innerHTML = pill("api/"+series,series);
    $("mediaTitle").textContent = title;
    $("mediaFrame").textContent = "第 "+n+" / "+data.length+" 帧";
    $("mediaData").innerHTML = table(["观察项","值"],facts);
    $("mediaNote").textContent = note;
    $("mediaPrev").disabled = n===1;
    $("mediaNext").disabled = n===data.length;
  }
  function selectMedia(name){
    series = name;
    for (const b of $("mediaTabs").children) b.classList.toggle("active",b.dataset.series===series);
    mediaRange.max = db.media[series].length;
    mediaRange.value = series==="MovieState"?5:7;
    media();
  }
  $("mediaTabs").onclick = e=>{if(e.target.dataset.series) selectMedia(e.target.dataset.series)};
  mediaRange.oninput = media;
  $("mediaPrev").onclick = ()=>{mediaRange.stepDown();media()};
  $("mediaNext").onclick = ()=>{mediaRange.stepUp();media()};
  selectMedia(series);
  const printNumber = $("printNumber");
  function printing(){
    const i = Number(printNumber.value), {frames,regions} = db.printing, f = frames[i-1];
    $("printPrev").disabled = i === 1;
    $("printNext").disabled = i === frames.length;
    const mark = ([x,y,w,h],fill)=>`<rect x="${24+x*10}" y="${16+y*5}" width="${w*10}" height="${h*5}" fill="${fill}" stroke="#fff" stroke-width="1.5"/>`;
    $("printPlot").innerHTML = regions.map(r=>mark(r,"#d8e6e4")).join("") +
      (f.thread ? frames.slice(0,i).map(v=>v.uploads.map(r=>mark(r.slice(1),v===f?"#bb551c":"#146451")).join("")).join("") : "") +
      regions.map(([x,y,w,h],k)=>`<text x="${24+(x+w/2)*10}" y="${21+(y+h/2)*5}" font-size="13"
        text-anchor="middle" stroke="white" stroke-width="3" paint-order="stroke" fill="#183138">${["AB","C","EF","G"][k]}</text>`).join("");
    $("printTitle").textContent = "第 "+i+" / "+frames.length+" 帧";
    $("printClock").textContent = "时间增量 "+f.ticks;
    const phase = !f.thread ? "已结束" : f.wait===1 ? "定时等待" : f.wait===2 ? "等待点击" : f.thread&8 ? "显示中" : "可继续执行";
    $("printData").innerHTML = table(["字段","实测状态"],[["线程 0",phase],["剩余区域",f.regions],
      ["本帧上传列数",f.uploads.reduce((n,r)=>n+r[3],0)],["本帧按键位",f.keys]]);
    $("printNote").textContent = !f.thread ? "主线程已重绘并清空缓冲，浅色轮廓保留原来的区域位置。" :
      f.wait===1 ? "定时等待还剩 "+f.remaining+" 个时间单位。" :
      f.wait===2 ? "等待左键或回车。第 11 帧收到左键按下。" :
      f.thread&8 ? "待更新区域保存在队列里，主线程让出执行权。" : "状态位 8 已解除，主线程下一帧恢复。";
  }
  printNumber.oninput = printing;
  $("printPrev").onclick = ()=>{printNumber.stepDown();printing()};
  $("printNext").onclick = ()=>{printNumber.stepUp();printing()};
  printing();
  const slider = $("timeSample");
  const frame = $("stageNumber");
  function stage(){
    const i = Number(frame.value), s = db.stage[i-1];
    $("stagePrev").disabled = i===1;
    $("stageNext").disabled = i===db.stage.length;
    $("stageTitle").textContent = `第 ${i} 帧 · ${s.records} 条记录`;
    $("stageClock").textContent = "t = "+s.t;
    const image = s.quads.find(q=>q[0]==="draw");
    const cursor = s.quads.find(q=>q[3]===12);
    const fade = s.quads.find(q=>q[3]===3840);
    let svg = '<rect width="3840" height="2160" fill="#f0f5f3"/>';
    for (let x=480;x<3840;x+=480) svg += `<path d="M${x} 0v2160" stroke="#d3e2dd" stroke-width="5"/>`;
    for (let y=270;y<2160;y+=270) svg += `<path d="M0 ${y}h3840" stroke="#d3e2dd" stroke-width="5"/>`;
    for (const [op,x,y,w,h,a] of s.quads){
      const ink = op==="draw" ? (w===256?"#097c61":"#2ea886") : w===12?"#a44918":w===3840?"#000":"#4766a8";
      svg += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${ink}" opacity="${a/255}"/>`;
      if (w===12) svg += `<circle cx="${x+6}" cy="${y+6}" r="46" fill="none" stroke="${ink}" stroke-width="13"/>`;
    }
    $("stagePlot").innerHTML = svg;
    const pos = q => q ? q.slice(1,3).join(", ") : "未绘制";
    $("stageData").innerHTML = table(["检查点","记录值"],[
      ["输入坐标",s.point.join(", ")],["画布光标",pos(cursor)],["纹理左上角",pos(image)],
      ["纹理 / 遮罩 Alpha",(image?.[5]??0)+" / "+(fade?.[5]??0)],["新建纹理",s.allocations],
      ["适配输出",s.output.slice(0,2).join(" × ")]]);
    $("stageNote").textContent = ["初始化设备和纹理。遮罩完全不透明。","纹理分成 256 和 144 像素两块，开始移动。",
      "下一帧将暂停图层。","图层位置与第 3 帧相同，光标继续移动。","这一帧完成转场，等待线程还没恢复。",
      "主线程恢复，蓝色横条首次出现。","一次快进使纹理直接进入终点。","纹理保持终点，光标继续移动。",
      "主线程停止光标线程，隐藏光标。"][i-1];
  }
  frame.oninput = stage;
  $("stagePrev").onclick = ()=>{frame.stepDown();stage()};
  $("stageNext").onclick = ()=>{frame.stepUp();stage()};
  stage();
  function refresh(){
    const i = Number(slider.value), s = db.curves[i];
    $("timePrev").disabled = i === 0;
    $("timeNext").disabled = i === db.curves.length-1;
    $("timeValue").textContent = "t = " + s.t;
    $("curveCursor").innerHTML = `<path d="M${px(s.t)} 12V182" stroke="#345355" stroke-dasharray="3 4"/>`+
       s.layers.map((layer,k)=>`<circle cx="${px(s.t)}" cy="${py(layer[2])}" r="4.5" stroke="#fff" fill="${colors[k]}"/>`).join("");
    $("curveValues").innerHTML = table(["曲线","X","Y","纵向缩放"],s.layers.map((row,k)=>[
       `<span style="color:${colors[k]}">● ${curves[k]}</span>`,row[2],row[3],row[7]]));
  }
  slider.oninput = refresh;
  $("timePrev").onclick = ()=>{slider.stepDown();refresh()};
  $("timeNext").onclick = ()=>{slider.stepUp();refresh()};
  refresh();
  function sweep(i){
    const f = db.sweeps[i];
    for (const b of $("sweepControls").children) b.classList.toggle("active", Number(b.dataset.sweep)===i);
    $("sweepData").innerHTML = `<div class="line space"><strong id="executed">${f.order.length ? "执行顺序　"+f.order.join(" → ") : "无可运行线程"}</strong>
      ${tag("时间增量 "+f.ticks)}</div>
      <div class="runtime-grid"><div><h3 class="panel-title">本帧调用</h3>${f.calls.length?
      table(["槽号","名称","首个整数参数"], f.calls.map(([n,k,a])=>[n,pill("api/"+k,k),a===-1?"—":a])):"<p>此帧没有系统调用。</p>"}</div>
      <div><h3 class="panel-title">帧末仍保留的线程</h3>${f.threads.length?
      table(["槽号","状态","等待值","下一条"],f.threads.map(([n,state,wait,pc])=>[n,state&2?"计时等待":state&4?"睡眠":"可运行",state&6?wait:"—",hex(pc,4)])):"<p>所有线程都已结束。</p>"}</div></div>`;
  }
  $("sweepControls").onclick = e=>{if (e.target.dataset.sweep!==undefined) sweep(Number(e.target.dataset.sweep))};
  sweep(0);
}
