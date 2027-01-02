"use strict";
function threadPage(){
  const scores = db.threads.static, local = scores.samples[profile], s = local.summary;
  const sampleName = db.profiles.find(v=>v.id===profile).title;
  const cases = {
    tree:["先启动，后执行","9 号先启动 2 号，再启动 31 号。调度器已越过 2 号，本轮继续运行 31 号。"],
    replace:["同轮替换","两次请求都交给 9 号。轮到它时，只有第二个入口实际执行。"],
    cancel:["同轮取消","0 号先启动 9 号，紧接着停止 9 号。这一轮 9 号没有执行。"],
    reset:["替换主线程","3 号重启 0 号，原来的任务全部停止。新的 0 号在下一轮执行。"],
    dynamic:["从局部变量读取","入口由一个局部变量提供。运行时从变量取到地址后，7 号开始执行。"],
    left:["分支 A","两个分支共用同一个调用点。条件为真时，调用点收到 3 号。"],
    right:["分支 B","这次只改变条件，调用点收到 4 号。"],
    widths:["整数与类型","三种整数宽度都可提供线程号。另四次传入的编号超出范围或类型不符，未启动线程。"]
  };
  const metric = (label,n,caption) => `<div class="metric"><small>${label}</small><b>${fmt(n)}</b><span>${caption}</span></div>`;
  const gaps = local.other.map(x=>[pointer(x.at),x.slot,pointer(x.target),
    x.container==="str"?"字符串指令内 +"+x.delta:"普通 "+escapeText(x.container)+" 指令",
    x.next_yield.status==="path" ? x.next_yield.steps+" 步" : "待查"]);
  $("view").innerHTML = `<div class="stack thread-lab">
    <section class="card">
      <div class="line"><h2>本轮谁先运行</h2>
        <select id="dispatchCase" aria-label="选择原创线程脚本">${Object.entries(cases).map(([k,v])=>`<option value="${k}">${v[0]}</option>`).join("")}</select>
      </div>
      <p class="note" id="dispatchNote"></p>
      <div id="dispatchRows" class="dispatch-list" aria-label="各轮实际执行顺序"></div>
      <div id="dispatchDetail" class="space" aria-live="polite"></div>
      <p class="hint space">点击线程号查看它执行过的指令。上方图示来自七个 EXE 都已核对的原创脚本，按轮从 0 到 31 轮询。</p>
    </section>
    <section class="card">
      <div class="line"><h2>${escapeText(sampleName)}</h2>${pill("api/ThreadStart","ThreadStart")}</div>
      <p class="note">下方是当前作品的原始静态统计。切换顶部作品可查看其他构建。</p>
      <div class="tiles thread-pair-link">${pill("threads/pairs","核对三处线程偏移","btn")}${pill("threads/rotate","旋转与 4K 读档","btn")}</div>
      <div class="stats" id="routeStats">
      ${metric("启动调用点",s.sites,(s.reach.direct||0)+" 处从主入口可达")}
      ${metric("指向函数入口",s.status.entry,"按调用位置计数")}
      ${metric("不同线程入口",s.unique_targets,"同一作品中去重")}
      ${metric("新增可达函数",s.with_threads.functions-s.direct.functions,"跟踪确认的线程入口后")}
      </div>
      <div id="routeNote" class="space">${gaps.length?
        table(["调用位置","槽号","目标值","位置类型","至 ThreadNext"],gaps)+
        '<p class="notice space">原始目标偏离函数头。比对同构脚本后可定位入口。步数是到让出执行权的静态路径，实际触发条件仍待验证。</p>':
        tag("每个启动目标均指向函数头","good")}</div>
      <div class="space">${table(["从主入口追踪","触及的函数","触及的指令"],[
        ["普通调用和跳转",fmt(s.direct.functions),fmt(s.direct.instructions)],
        ["再计入线程",fmt(s.with_threads.functions),fmt(s.with_threads.instructions)],
        ["整个脚本",fmt(local.functions),fmt(local.instructions)]])}</div>
      <p class="hint space">七作共 ${scores.totals.sites} 处启动调用，${scores.totals.entries} 处指向函数头。条件分支两边都追踪，运行时能否走到取决于实际状态。</p>
    </section>
    <section class="card">
      <div class="line"><h2>表号何时归还</h2>${pill("fn/"+0x39600,"查看原版函数")}</div>
      <p class="note">点击三个时刻，观察嵌套表释放后，下一批表拿到的编号。</p>
      <div id="poolTabs" class="tiles"></div>
      <div id="poolStage" aria-live="polite"></div>
      ${source("engine/entrypoints.hpp · engine/value.hpp · tests/thread_cases.py")}
    </section>
  </div>`;

  function dispatch(){
    const key = $("dispatchCase").value, data = db.threadReplay[key], meta = db.threads.synthetic.cases[key];
    $("dispatchNote").textContent = cases[key][1];
    const launches = meta.starts.map(([id])=>id).join(" → ");
    $("dispatchRows").innerHTML = `<div class="dispatch-row"><small>启动顺序</small><b class="mono">${launches}</b></div>`+
      data.map((rows,i)=>{
        const ids = [...new Set(rows.map(r=>r[0]))];
        const buttons = ids.map(id=>`<button class="btn" data-sweep="${i}" data-task="${id}">${id} 号</button>`);
        return `<div class="dispatch-row"><small>第 ${i+1} 轮</small><div class="tiles">${buttons.join('<span class="hint">→</span>')||'<span class="hint">本轮没有活动线程</span>'}</div></div>`;
      }).join("");
    const items = [...$("dispatchRows").querySelectorAll("button")];
    items.forEach(b=>b.onclick=()=>{
      items.forEach(t=>{t.classList.toggle("active",t===b);t.setAttribute("aria-pressed",String(t===b))});
      const rows = data[Number(b.dataset.sweep)].filter(r=>r[0]===Number(b.dataset.task));
      $("dispatchDetail").innerHTML=`<small>第 ${Number(b.dataset.sweep)+1} 轮 · ${b.dataset.task} 号 · ${rows.length} 步</small>
        <div class="dispatch-ops">${rows.map(([,pc,name])=>`<span><small>${hex(pc,4)}</small>${escapeText(name)}</span>`).join("")}</div>`;
    });
    items[0].click();
  }
  $("dispatchCase").onchange = dispatch;
  dispatch();

  const captions = ["只保留最外层的表 2。它通过表 1 持有表 0。","先后归还表 0、1、2。下一次分配从空闲区开头取出 2。","三个新表依次拿到 2、1、0。"];
  $("poolTabs").innerHTML = ["嵌套","释放","重新分配"].map((label,i)=>`<button class="btn" data-pool="${i}">${i+1}　${label}</button>`).join("");
  const tabs = [...$("poolTabs").querySelectorAll("button")];
  tabs.forEach(b=>b.onclick=()=>{
    const i = Number(b.dataset.pool), stage = db.poolReplay[i], t = stage.tables;
    tabs.forEach(el=>{el.classList.toggle("active",el===b);el.setAttribute("aria-pressed",String(el===b))});
    const free = [0,1,2].map(x=>new Map(t.order).get(x)??x).join(" → ");
    const order = stage.globals.filter(r=>r[1]===6).map(r=>r[2]).join(" → ");
    $("poolStage").innerHTML = `<p class="note">${captions[i]}</p>`+
      pairs([["已用表号",t.used], [i===1?"空闲区前三项":"全局变量持有的表",i===1?free:order],
             ["共享计数非零的表",t.refs.length],["线程里仍有记录的表",t.ledger.length]])+
      (i===1?'<p class="hint space">递归释放只改变共享计数。两张子表已经可复用，线程记录仍各有一笔。</p>':"");
  });
  tabs[0].click();
}

function threadPairPage(){
  const report=db.thread_pairs, totals=report.totals;
  const samples=Object.entries(report.samples).flatMap(([name,example])=>
    example.pair.fixes.map((row,i)=>({example,row,title:name==="astral"?"本篇":"Finale · "+(i+1)})));
  const methods=[["old","原记录"],["reference","照抄参考偏移"],["mapped","按指令序号对齐"]];
  $("view").innerHTML=`<div class="stack pair-lab">
    <section class="card">
      <div class="line"><h2>9 号线程从哪里开始？</h2>${pill("threads","线程调度","btn")}</div>
      <p class="note">《星辰恋曲的白色永恒》两部作品共三处目标偏离函数头。参考脚本使用相同的指令顺序，但字符串占用的字节数不同。</p>
      <div id="pairCases" class="tiles">${samples.map((item,i)=>`<button class="btn" data-pick="${i}">${item.title}　${hex(item.row.at)}</button>`).join("")}</div>
      <div class="pair-compare space" id="pairCompare" aria-live="polite"></div>
      <div id="pairMethods" class="tiles space">${methods.map(([key,label])=>`<button class="btn" data-way="${key}">${label}</button>`).join("")}</div>
      <div class="pair-answer space" id="pairAnswer" aria-live="polite"></div>
    </section>
    <section class="card">
      <div class="line"><h2>找到入口后，它调用了什么？</h2>${pill("api/MotionMoveR","角度动画")}</div>
      <div class="pair-nodes space" id="pairNodes"></div>
      <div class="tiles space">${pill("threads/rotate","跟踪 9 号线程与 4K 存读档","btn")}</div>
      <p class="hint space">记录来自静态分析。两部作品都调用了设置角度动画、查询动画状态和让出本轮执行权的函数。实际游玩能否走到这些分支仍待验证。</p>
    </section>
    <section class="card">
      <div class="line"><h2>两份脚本如何对应</h2>${pill("fn/"+0x38eb0,"查看 EXE 加载函数")}</div>
      <div id="pairCounts"></div>
      <p class="hint space">两组共逐一匹配 ${fmt(totals.paired)} 条指令与 ${fmt(totals.controls)} 处调用、跳转。原始七作 598 处线程启动中，595 处直接指向函数头。只在内存中使用参考脚本后，全部 ${totals.entries} 处可定位，静态可达 ${fmt(totals.functions)} 个函数。</p>
      <p class="hint space">原版查找 *.hcb 并以只读方式打开系统返回的首个匹配名。此处的 .chb 来自显式指定的参考文件。工具按结构核对，页面不含脚本文本。</p>
      ${source("engine/thread_pair.hpp · tools/thread_pair.py · tools/script_oracle.py")}
    </section>
  </div>`;
  let selected=0,method="mapped";
  const label=m=>m.op+(m.delta?" + "+m.delta:"");
  function activate(node,value,field){
    for(const button of $(node).children){
      const active=button.dataset[field]===String(value);
      button.classList.toggle("active",active);
      button.setAttribute("aria-pressed",String(active));
    }
  }
  function draw(){
    const {example,row}=samples[selected], {pair:p,evidence:e}=example;
    activate("pairCases",selected,"pick");
    activate("pairMethods",method,"way");
    const info=e.markers[method], ok=method==="mapped";
    const message=method==="old"?"启动参数指向"+(info.delta?"一条字符串指令内部。":"一条普通指令。"):
      method==="reference"?"相同偏移落在不同位置。两份脚本中，入口之前的内容相差 "+fmt(row.mapped-row.reference)+" 字节。":
      "两份脚本在同一序号都遇到 init。新线程有 "+row.args+" 个参数、"+row.locals+" 个局部变量。";
    $("pairCompare").innerHTML=`<div><small>参考脚本 · 函数头</small><b>${hex(row.reference)}</b><span>init　·　序号 ${fmt(row.ordinal)}</span></div>
      <div class="pair-align" aria-hidden="true">→</div>
      <div class="${ok?"pair-ok":"pair-warn"}"><small>当前脚本 · 选中偏移</small><b>${hex(row[method])}</b><span>${label(info)}${ok?"　·　序号 "+fmt(row.ordinal):""}</span></div>`;
    $("pairAnswer").innerHTML=`${tag(ok?"已对齐":"未对齐",ok?"good":"")}<span>${message}</span>`;
    $("pairNodes").innerHTML=e.nodes.map((node,i)=>`<div>
      <small>${["线程函数","旋转控制","让出执行权"][i]}</small><b>${hex(node.at)}</b>
      <div>${Object.entries(node.api).map(([api,n])=>pill("api/"+api,api+(n>1?" × "+n:""))).join("")}</div>
      <small>${node.instructions} 条指令</small>
    </div>`).join("");
    $("pairCounts").innerHTML=table(["当前作品","数量","其中发生变化"],[
      ["指令与操作码",fmt(p.instructions),"0"],
      ["字符串",fmt(p.strings),fmt(p.changed_strings)+" 条内容或长度变化"],
      ["普通调用和跳转",fmt(p.controls.call+p.controls.jz+p.controls.jmp),fmt(p.controls.moved)+" 个偏移变化"],
      ["线程启动",fmt(p.starts),p.fixes.length+" 处入口需要对齐"],
      ["可达指令",fmt(p.after.instructions),"新增 "+(p.after.instructions-p.before.instructions)+" 条"]]);
  }
  $("pairCases").onclick=e=>{if(e.target.dataset.pick!==undefined){selected=Number(e.target.dataset.pick);draw()}};
  $("pairMethods").onclick=e=>{if(e.target.dataset.way){method=e.target.dataset.way;draw()}};
  draw();
}
