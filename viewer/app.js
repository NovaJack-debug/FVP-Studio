"use strict";
const $ = id => document.getElementById(id);
const db = JSON.parse($("database").textContent);
const escapeText = v => String(v).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const hex = (n, digits = 2) => "0x" + n.toString(16).toUpperCase().padStart(digits, "0");
const fmt = n => n.toLocaleString("en-US");
const tag = (title, style = "") => `<span class="tag ${style}">${escapeText(title)}</span>`;
const pill = (dest, label, style = "link") => `<button class="${style}" data-go="${dest}">${escapeText(label)}</button>`;
const table = (headers, rows) => `<div class="wrap"><table><thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const pairs = rows => `<dl class="details">${rows.map(([key, val]) => `<div><dt>${key}</dt><dd>${val}</dd></div>`).join("")}</dl>`;
const chips = items => `<div class="chips">${items.map(x => `<span>${escapeText(x)}</span>`).join("")}</div>`;
const nav = [
  ["home","研究概览","Overview","M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v6H3zM14 15h7v6h-7z"],
  ["progress","还原进度","Progress","M4 20V9M12 20V4M20 20V12"],
  ["runtime","动画与线程","Frame updates","M3 18c9 0 7-12 18-12M3 22h18M3 2v20"],
  ["threads","线程与引用","Thread dispatch","M3 4h6v5H3zM15 4h6v5h-6zM9 15h6v5H9zM6 9v3h12V9M12 12v3"],
  ["trace","逐步执行","Trace","M5 4v16l11-8zM20 4v16"],
  ["sessions","启动与读档","Window startup","M3 4h18v16H3zM3 9h18M12 9v11M6 6.5h1M9 6.5h1"],
  ["display","画布与全屏","Display","M3 4h18v13H3zM8 21h8M12 17v4"],
  ["render","4K 渲染实测","D3D9 renderer","M3 3h18v18H3zM3 10h18M11 3v18M15 14l3 3M15 17l3-3"],
  ["glyph","字形合成","Glyph coverage","M4 20 11 4h2l7 16M7 14h10M2 20h5M17 20h5"],
  ["films","影片与重绘","Movie frames","M2 5h14v14H2zM16 10l6-4v12l-6-4M7 9l5 3-5 3z"],
  ["signals","解码与循环","PCM samples","M2 12h4l2-7 4 15 4-16 2 8h4"],
  ["api","系统调用","Native API","M8 6H4v12h4M16 6h4v12h-4M9 12h6"],
  ["op","虚拟机指令","Bytecode","M7 5 2 12l5 7M17 5l5 7-5 7M14 4l-4 16"],
  ["fn","函数关系","Functions","M3 4h7v5H3zM14 15h7v5h-7zM5 9v9h9M10 6h8v9"],
  ["struct","结构与全局量","Memory layout","M3 4h18v16H3zM3 10h18M3 15h18M10 10v10"]
];
let profile = db.profiles[0].id;
const sample = () => db.samples[profile];
const addressMap = new Map(db.functions.map(f => [f.rva, f]));
const graphics = new Map(db.renderer.callsites.map(c => [c.rva, c]));
const graphicsName = c => c.interface+"::"+c.method;
const verified = db.verification;
const totalSteps = verified.steps_per_image * verified.verified_profiles.length;
const nativeCount = Object.keys(verified.syscall_steps).length;
const getFn = n => addressMap.get(n)?.names[0] || hex(n, 5);
const fnLink = n => addressMap.has(n) ? pill(`fn/${n}`, getFn(n)) : `<code>RVA ${hex(n, 5)}</code>`;
const source = name => `<div class="space"><small>对应源码</small>　<code>${escapeText(name)}</code></div>`;
const slug = () => location.hash.slice(1) || "home";
const remember = fragment => history.replaceState(null, "", location.href.split("#")[0] + "#" + fragment);
const pointer = n => `<code>${hex(n, 5)}</code>`;
const pages = new Map(nav.map(page => [page[0], page]));
const metrics = (url, title, num, rest, caption) => `<button class="metric" data-go="${url}"><small>${title}</small><b>${num}<i>${rest}</i></b><span>${caption}</span></button>`;
function home(){
  const s = sample(), p = db.profiles.find(p => p.id === profile);
  const top = Object.entries(s.syscall_sites).filter(([name]) => name.startsWith("Text") || name.startsWith("Prim")).sort((a,b) => b[1]-a[1]).slice(0,6);
  const bars = top.map(([name,n]) => `<div class="bar">${pill("api/"+name,name)}<i><em style="width:${100*n/top[0][1]}%"></em></i><div class="mono">${fmt(n)}</div></div>`).join("");
  const total = Object.values(db.samples).reduce((t, row) => t + row.instructions,0);
  $("view").innerHTML = `<div class="stack">
    <div class="intro">
      <div class="line"><div><div class="eyebrow">FVP HD / x86</div><h2>从脚本到画面，跟着原版走一遍</h2></div>${pill("trace/20","查看原创示例　→","action")}</div>
      <p>七个构建都通过相同的原创测试。独立运行目标估计完成约 ${db.progress.estimated_completion}%。${pill("progress","查看已完成项和缺口")}</p>
      <div class="flow">
       <button data-go="fn/${0x38eb0}"><code>01 / HCB</code><b>载入脚本</b><span>入口与画布尺寸</span></button>
       <button data-go="api/PrimSetXY"><code>02 / BIND</code><b>按名称绑定</b><span>脚本编号与参数</span></button>
       <button data-go="op/jz"><code>03 / VM</code><b>执行指令</b><span>取指、分派、退栈</span></button>
       <button data-go="render"><code>04 / D3D9</code><b>检查 4K 渲染</b><span>图层、视口与后缓冲</span></button>
      </div>
    </div>
    <div class="stats">
      ${metrics("trace/1","原版对照步骤",fmt(totalSteps),"","7 个构建 · "+Object.keys(verified.tests).length+" 组执行轨迹")}
      ${metrics("op/ge","指令有测试覆盖",db.opcodes.length," / 40","含比较符与分支边界")}
      ${metrics("api/TextSize","注册名有行为样例",nativeCount," / "+db.syscalls.length,"含空函数和部分行为")}
      ${metrics("fn/"+0x40e60,"已定位函数入口",db.functions.length,"",db.structures.length+" 个结构 · "+db.structures.reduce((n,v)=>n+v.fields.length,0)+" 个字段")}
    </div>
    <div class="grid">
      <div class="card">
        <div class="line"><h2>当前脚本</h2>${tag(p.hcb)}</div>
        ${pairs([["指令总数",fmt(s.instructions)],["函数入口",fmt(s.functions)],["声明 / 有调用位置",`${s.declared} / ${s.referenced}`],["入口文件偏移",hex(s.entry,6)],["逻辑画布",`${hex(s.mode)}　${db.modes[s.mode].width} × ${db.modes[s.mode].height}`],["字体枚举字符集",hex(s.font_charset)]])}
        <details class="space"><summary>样本文件摘要</summary><p class="hint space">EXE　${escapeText(p.exe)}</p><code>${p.exe_sha256}</code><p class="hint space">HCB　${escapeText(p.hcb)}</p><code>${p.hcb_sha256}</code></details>
      </div>
      <div class="card"><div class="line"><h2>图层与文本调用</h2>${tag("静态计数")}</div>${bars}<p class="hint space">统计脚本中出现的位置数。循环和分支会影响实际执行次数。</p></div>
    </div>
    <p class="hint">七作共扫描 ${fmt(total)} 条指令。渲染研究包含原版 x86 指令对照、D3D9 显卡重放和 ${db.hardware.player_runs} 次独立副本测试。使用原创测试卡，未运行完整剧情。</p>
  </div>`;
}

function entryData(page){
  if(page==="api") return db.syscalls.map(x=>({id:x.name,title:x.name,
    sub:`${x.script_id===null?"—":"#"+x.script_id} · ${x.arity} args · ${hex(x.handler_rva,5)}`,
    label:verified.syscall_steps[x.name]?"有样例":"已定位",good:!!verified.syscall_steps[x.name],
    tags:`${x.registration} ${hex(x.handler_rva+0x400000)} ${db.semantics.syscalls[x.name]?.note||""}`,data:x}));
  if(page==="op")return db.opcodes.map(x=>({id:x.name,title:hex(x.opcode)+"  "+x.name,
    sub:`${hex(x.handler_rva,5)} · ${x.width||"var"} B`,label:fmt(sample().opcodes[x.name])+" 处",
    tags:`${hex(x.handler_rva+0x400000)} ${db.semantics.opcodes[x.name].note}`,data:x}));
  if(page==="fn")return db.functions.map(x=>({id:String(x.rva),title:x.names[0],
    sub:`${hex(x.rva,5)} · ${x.edges.length} edges`,label:{core:"核心",opcode:"指令",native:"原生"}[x.kind],
    tags:`${x.names.join(" ")} ${hex(x.rva+0x400000)} ${db.core.find(c=>c.rva===x.rva)?.note||""} ${x.edges.filter(e=>graphics.has(e.at)).map(e=>graphicsName(graphics.get(e.at))+" "+hex(e.at)+" "+hex(e.at+0x400000)).join(" ")}`,data:x}));
  return [...db.structures.map(x=>({id:x.name,title:x.name,sub:x.size?hex(x.size)+" bytes":"prefix",label:x.fields.length+" 字段",tags:x.description+" "+x.fields.map(f=>f.name+" "+f.note+" "+hex(f.offset)).join(" "),data:x})),
    {id:"globals",title:"Globals",sub:"image RVA",label:db.globals.length+" 项",tags:db.globals.map(v=>v.name+" "+hex(v.rva)).join(" ")}];
}

function findings(page, x){
  const isApi=page==="api", group=isApi?"syscalls":"opcodes";
  const info=db.semantics[group][x.name];
  const steps=(isApi?verified.syscall_steps:verified.opcode_steps)[x.name]||0;
  const counts=isApi?"syscall_sites":"opcodes";
  const aliases=addressMap.get(x.handler_rva)?.names||[];
  const items = isApi ? [["声明编号", x.script_id===null?"未声明":x.script_id],["注册顺序（从 0 起）",x.registration],["参数个数",x.arity],["注册点 RVA",hex(x.call_rva,5)]] :
    [["指令字节",hex(x.opcode)],["指令宽度",x.width?x.width+" 字节":"2 + 长度字节的值"],["操作数",x.operand],["栈槽变化",info.stack],["Studio 1.00 助记符",x.studio_100]];
  const sites=db.profiles.map(p=>[escapeText(p.title),fmt(db.samples[p.id][counts][x.name]||0)]);
  return `<div class="card detail">
     <div class="line"><h2 class="mono">${x.name}</h2>${info?tag("有样例","good"):tag("已定位")}</div>
     <p class="note">${escapeText(info?.note||"已从注册表验证名称、参数个数和入口地址。行为尚未纳入 C++ 模型。")}</p>
     ${!isApi&&x.name!==x.studio_100?'<div class="notice">旧版助记符与整数比较的实际含义相反。按字节核对后再编辑。</div>':""}
     ${pairs([["处理入口 RVA",pill("fn/"+x.handler_rva,hex(x.handler_rva,5))],...items,["每个构建的测试次数",fmt(steps)]])}
     ${aliases.length>1?`<p class="hint space">共享入口</p>${chips(aliases)}`:""}
     ${info?source(info.source):""}
     <h3 class="panel-title">各脚本中的出现位置</h3>${table(["样本","位置数"],sites)}
   </div>`;
}
function functions(x){
  const core=db.core.find(v=>v.rva===x.rva);
  const callers=db.functions.flatMap(f=>f.edges.filter(e=>e.to===x.rva).map(edge=>[pointer(edge.at),fnLink(f.rva)]));
  const keys=x.names.map(name=>name.split("::")[1]);
  const edges=x.edges.map(e=>{
    const c=graphics.get(e.at);
    if(c)return [pointer(e.at),"D3D9",`<code>${escapeText(graphicsName(c))}</code><br><small>虚表 +${hex(c.offset)}</small>`];
    if(e.cases)return [pointer(e.at),"分派表",e.cases.map((at,i)=>`#${i+1}　${pointer(at)}`).join("<br>")];
    return [pointer(e.at),({direct:"调用",branch:"分支",import:"导入",indirect_call:"间接调用",indirect_jump:"间接跳转"})[e.kind],e.to!==undefined?fnLink(e.to):(e.symbol?`<code>${escapeText(e.symbol)}</code>`:"待确认")];
  });
  return `<div class="card detail">
    <h2 class="mono">${escapeText(x.names[0])}</h2><div class="tiles space">${tag("RVA "+hex(x.rva,5))}${tag("VA "+hex(x.rva+0x400000,8))}${core?tag(core.evidence==="trace"?"执行过部分路径":"静态观察","good"):""}</div>
    ${core?`<p class="note">${escapeText(core.note)}</p>`:`<div class="tiles space">${keys.map(k=>pill((x.kind==="opcode"?"op/":"api/")+k,"查看 "+k,"btn")).join("")}</div>`}
    <h3 class="panel-title">来自已命名函数的直接引用</h3>
    ${callers.length?table(["位置 RVA","来源"],callers):'<p class="hint">当前索引没有直接引用。虚拟机按函数指针间接分派。</p>'}
    <h3 class="panel-title">调用与跨函数分支</h3>
    ${edges.length?table(["位置 RVA","类型","目标"],edges):'<p class="hint">所追踪路径上未记录其他调用。</p>'}
    <p class="hint space">D3D9 名称来自原版指令对照中观测到的接收对象和虚表偏移。其他间接目标只列出有证据的分派表。</p>
  </div>`;
}
function layout(record){
  if(!record)return `<div class="card detail"><h2>全局量</h2><div class="space">${table(["RVA","名称 / 类型","观察"],db.globals.map(v=>[pointer(v.rva),`<code>${escapeText(v.name)}</code><br><small>${escapeText(v.type)}</small>`,escapeText(v.note)]))}</div></div>`;
  return `<div class="card detail"><div class="line"><h2 class="mono">${record.name}</h2>${tag(record.size?hex(record.size)+" 字节":"已知字段")}</div>
    <p class="note">${escapeText(record.description)}</p>
    ${table(["偏移","字段 / 类型","观察与证据 RVA"],record.fields.map(f=>[pointer(f.offset),`<code>${escapeText(f.name)}</code><br><small>${escapeText(f.type)}</small>`,`${escapeText(f.note)}${f.evidence_rva?`<br><small class="mono">${hex(f.evidence_rva,5)}</small>`:""}`]))}
    ${source("engine/layout.hpp")}</div>`;
}
const searches={};
function browser(page,id){
  const entries=entryData(page);
  const init={api:"PrimSetXY",op:"ge",fn:String(0x40e60),struct:"Thread"};
  $("view").innerHTML=`<div class="split">
    <div class="pane"><div class="filters"><input type="search" id="search" aria-label="检索" placeholder="名称、十六进制地址或说明">
    <div class="line"><small id="count"></small><small>点击查看详情</small></div></div><div class="catalog" id="catalog"></div></div>
    <div id="selected" style="min-width:0"></div></div>`;
  $("search").value=searches[page]||"";
  function list(selectedId){
    const q=$("search").value.trim().toLowerCase();
    const address=/^0x[0-9a-f]+$/.test(q) ? Number(q) : null;
    const shown=entries.filter(x=>{
      if([x.title,x.sub,x.tags,x.label].join(" ").toLowerCase().includes(q))return true;
      if(address===null)return false;
      const rva=x.data?.rva??x.data?.handler_rva;
      return rva===address||rva+0x400000===address||x.data?.opcode===address;
    });
    const item=shown.find(x=>x.id===selectedId)||shown[0];
    $("count").textContent=`${shown.length} / ${entries.length} 项`;
    $("catalog").innerHTML=shown.map(x=>`<button data-pick="${x.id}" class="${x===item?"selected":""}" aria-pressed="${x===item}">
      <span><code>${escapeText(x.title)}</code><small>${escapeText(x.sub)}</small></span>${tag(x.label,x.good?"good":"")}</button>`).join("")||'<div class="empty">没有匹配项</div>';
    $("selected").innerHTML=item?(page==="struct"?layout(item.data):page==="fn"?functions(item.data):findings(page,item.data)):'<div class="card">尝试输入 PrimSetXY、TextSize 或地址的一部分。</div>';
    const selected=$("catalog").querySelector(".selected");
    if(selected)$("catalog").scrollTop=selected.offsetTop-$("catalog").firstElementChild.offsetTop-$("catalog").clientHeight/3;
  }
  $("search").oninput=()=>{searches[page]=$("search").value;list("")};
  $("catalog").onclick=event=>{
    const which=event.target.closest("[data-pick]")?.dataset.pick;
    if(!which)return;
    const previous=$("catalog").scrollTop;
    list(which);
    $("catalog").scrollTop=previous;
    $("catalog").querySelector(".selected").focus({preventScroll:true});
    remember(`${page}/${which}`);
  };
  list(id||init[page]);
}
function describe(slot){
  const [type,bits]=slot;
  if(type===7)return `帧头 · 参数 ${bits} · 局部 ${slot[2]} · 返回 ${hex(slot[4])}`;
  if(type<2)return db.trace.tags[type];
  if(type===2)return `int ${bits|0}`;
  if(type===3)return `float ${new Float32Array(new Uint32Array([bits]).buffer)[0]}`;
  return db.trace.tags[type]+" "+bits;
}
function trajectory(index){
  const rows=db.demo;
  const once=name=>rows.findIndex(r=>r.native===name)+1;
  $("view").innerHTML=`<div class="stack"><div class="card">
    <div class="line"><h2>原创示例 · 从调用到返回</h2>${tag("七个构建均匹配","good")}</div>
    <p class="space">每一行显示执行该指令之后的状态。先计算 960 + 540，再设置图片位置、文本颜色和字号。</p>
    <div class="tracebar"><button class="btn" id="prev">← 上一步</button><span class="mono" id="step"></span><input id="position" aria-label="执行步数" type="range" min="1" max="${rows.length}"><button class="btn" id="next">下一步 →</button></div>
    <div class="tiles">${[[4,"调用函数"],[rows.findIndex(r=>r.op===7)+1,"测试 0"],[once("PrimSetXY"),"图层定位"],[once("TextSize")+4,"字号越界"],[rows.length,"返回结果"]].map(([n,label])=>`<button data-step="${n}" class="btn">${label}</button>`).join("")}</div>
  </div><div class="tracecols">
    <div class="card" id="snapshot"></div>
    <div class="card"><h2>执行顺序</h2><div class="timeline space" id="timeline">${rows.map((r,i)=>`<button data-step="${i+1}"><span>${i+1}</span><span>${hex(r.at,4)}</span><span class="name">${r.native||db.opcodes[r.op].name}</span></button>`).join("")}</div></div>
  </div>
  <div class="card"><details><summary>展开伪代码与 FVAS 原文</summary><div class="grid"><pre>${escapeText(db.pseudocode)}</pre><pre>${escapeText(db.assembly)}</pre></div></details></div>
  <p class="hint">轨迹来自本地 C++ 模型，使用已核对摘要。示例的 GameMode 是 0x10，调用编号顺序故意不同于商业脚本。右上角选择不会改写示例。</p>
  </div>`;
  let pos=1;
  function step(value){
    pos=Math.max(1,Math.min(rows.length,Math.trunc(Number(value))||1));
    $("step").textContent=`${pos} / ${rows.length}`;
    $("position").value=pos;
    $("prev").disabled=pos===1;
    $("next").disabled=pos===rows.length;
    const r=rows[pos-1], op=db.opcodes[r.op], name=r.native||op.name;
    const note=r.native?db.semantics.syscalls[r.native].note:db.semantics.opcodes[op.name].note;
    const names=r.native?db.trace.effects[r.native]||db.trace.effects[r.native.slice(0,4)]||[]:[];
    const prior=rows.slice(0,pos-1).reverse().find(q=>q.index===r.index&&q.native&&r.native&&q.native.slice(0,4)===r.native.slice(0,4));
    const effects=r.effect?.length?`<h3 class="panel-title">调用后的字段 · ${r.index} 号</h3><div class="chips">${r.effect.map((v,i)=>`<span class="${prior?.effect?.[i]!==v?"changed":""}">${names[i]||i} ${v}</span>`).join("")}</div>`:"";
    let special="";
    if(pos===once("TextSize")+4)special="本次请求 84 和 36，均超出有效范围。字段 size 和 rubySize 仍为 42 和 18。";
    if(r.op===7&&pos===rows.findIndex(x=>x.op===7)+1)special="栈顶是整数 0。标签不是 nil，程序继续执行下一条。";
    if(pos===rows.length)special="最外层函数返回，栈已清空，整数结果为 1500。";
    $("snapshot").innerHTML=`<div class="line"><span class="ins">${pill((r.native?"api/":"op/")+name,name)}</span>${tag("HCB "+hex(r.at,4))}</div>
      <p class="note">${escapeText(note)}</p>
      ${special?`<div class="notice">${special}</div>`:""}
      ${chips(["PC "+hex(r.pc,4),"SP "+r.sp,"BP "+r.bp,"yield "+r.yield,"result "+describe(r.result)])}
      ${effects}
      <h3 class="panel-title">当前栈</h3>${r.stack.length?table(["下标","内容"],r.stack.map((slot,i)=>[i,escapeText(describe(slot))])):'<p class="hint">空栈</p>'}
      <h3 class="panel-title">全局值</h3>${chips(r.globals.map((slot,i)=>`g${i} · ${describe(slot)}`))}`;
    const active=$("timeline").children[pos-1];
    $("timeline").querySelector(".selected")?.classList.remove("selected");
    active.classList.add("selected");
    $("timeline").scrollTop=active.offsetTop-$("timeline").firstElementChild.offsetTop-$("timeline").clientHeight/2+18;
    remember(`trace/${pos}`);
  }
  $("prev").onclick=()=>step(pos-1);
  $("next").onclick=()=>step(pos+1);
  $("position").oninput=e=>step(e.target.value);
  $("view").onclick=e=>{const v=e.target.closest("[data-step]")?.dataset.step;if(v)step(v)};
  step(index||once("PrimSetXY"));
}
function display(){
  const choices=[...db.modes.map(x=>x.mode),16,17,127,128,255];
  const offered=[[640,480],[1280,720],[1920,1080],[1920,1200],[2560,1440],[3840,2160]];
  $("view").innerHTML=`<div class="stack">
    <div class="grid"><div class="card settings">
      <h2>模拟显卡枚举</h2>
      <p class="space">选择原版 HCB 的模式字节，再勾选显卡报告的可用分辨率。</p>
      <h3 class="panel-title">GameMode</h3><select id="mode" aria-label="模式字节">${choices.map(i=>`<option value="${i}" ${i===sample().mode?"selected":""}>${hex(i)}　${i<16?db.modes[i].width+" × "+db.modes[i].height:"超出原表"}</option>`).join("")}</select>
      <h3 class="panel-title">可用显示模式</h3>
      ${offered.map(([w,h],i)=>`<label><input type="checkbox" name="screen" value="${i}" ${[2,5].includes(i)?"checked":""}>${w} × ${h}</label>`).join("")}
      <div class="tiles space"><button id="only4k" class="btn">仅 4K</button><button id="two" class="btn">1080p 和 4K</button></div>
    </div><div id="displayResult" class="card"></div></div>
    <div class="card"><div class="line"><h2>原版尺寸表</h2>${pill("api/WindowMode","查看 WindowMode →")}</div>
    <div class="grid space">${[0,8].map(start=>table(["编号","宽 × 高"],db.modes.slice(start,start+8).map(m=>[pointer(m.mode),`${m.width} × ${m.height}`]))).join("")}</div></div>
    <p class="hint">交互页复述原版尺寸选择规则。只考虑枚举成功的 X8R8G8B8 模式，显示初始化阶段的请求。没有查询当前电脑或实际创建 D3D9 设备。</p></div>`;
  const boxes=[...document.querySelectorAll("[name=screen]")];
  function draw(){
    const byte=Number($("mode").value), n=byte<16?byte:0, m=db.modes[n];
    const matched=boxes.filter(c=>c.checked).map(c=>offered[+c.value]).some(([w,h])=>w===m.width&&h===m.height);
    const title=`${m.width} × ${m.height}`;
    $("displayResult").innerHTML=`<div class="screen"><div style="aspect-ratio:${m.width}/${m.height}"><strong>${title}</strong><small>逻辑画布 · ${hex(n)}</small></div></div>
       <div class="line space"><h2>准备全屏</h2>${matched?tag("找到匹配模式","good"):tag("无同尺寸模式","warn")}</div>
       ${pairs([["输入字节",hex(byte)],["实际索引",hex(n)],["全屏后缓冲请求",matched?title:"未填入"],["窗口初始宽高","0 × 0"]])}
       <p class="note">${n!==byte?"该字节回落到索引 0。":""}${matched?"枚举匹配后填入逻辑宽高。更大的可用分辨率不会自动覆盖它。":"本段初始化未匹配到宽高。后续窗口处理和实际呈现需要另行验证。"}</p>
       <div class="tiles">${pill("fn/"+0x2c910,"追踪显示对象初始化 →")}${pill("render/panel_tiles","检查实机全屏输出 →")}</div>`;
  }
  $("mode").onchange=draw;boxes.forEach(b=>b.onchange=draw);
  $("only4k").onclick=()=>{boxes.forEach((c,i)=>c.checked=i===5);draw()};
  $("two").onclick=()=>{boxes.forEach((c,i)=>c.checked=i===2||i===5);draw()};
  draw();
}
function fontLab(){
  const families = db.fonts.families, patch = db.textures.fixture.patch;
  const paths = [["linear","1080p 放大"],["duplicate","复制像素"],["legacy","旧坐标 · 原末次绘制"],
                 ["aligned","旧坐标 · 对齐末次绘制"],["sharp","4K 直接呈现"]];
  $("fontLab").innerHTML = `
    <section class="card">
      <div class="eyebrow">D3D9 · 3840 × 2160</div>
      <h2>最后一次绘制会改变笔画吗？</h2>
      <p class="note">两边都是显卡回读。左边切换输出方式，右边固定为 4K 直接呈现。注意大块笔画上边缘和中间的细缝。</p>
      <div class="tiles space" id="patchPaths">${paths.map(([key,label])=>`<button class="btn" data-patch="${key}">${label}</button>`).join("")}</div>
      <div class="grid space">
        <div><h3 id="patchTitle"></h3><canvas class="pixelPatch" id="patchA" aria-label="所选路径的显卡回读"></canvas></div>
        <div><h3>4K 直接呈现</h3><canvas class="pixelPatch" id="patchB" aria-label="直接输出参考"></canvas></div>
      </div>
      <div class="notice space" id="patchResult"></div>
      <p class="hint">原创几何字形 · 第 4 帧 · 后缓冲坐标 (${patch.rect[0]}, ${patch.rect[1]}) · 每格一个输出像素。仅显示这个窗口内的计数。未载入字体文件或游戏素材。</p>
    </section>
    <section class="card">
      <div class="line"><h2>八帧文字上传</h2>
        <select id="fontTest" aria-label="文字来源"><option value="gdi">MS PGothic</option><option value="fixture">原创几何字形</option></select>
      </div>
      <p class="note">241 × 87 的文本框贴在逻辑画布右下方。点击帧号，比较逐列显示、重绘、清空和负坐标裁剪。统计来自同一份脚本的五种输出。</p>
      <div class="tiles" id="fontFrames">${Array.from({length:8},(_,i)=>`<button class="btn" data-fidx="${i}">${i+1}</button>`).join("")}</div>
      <div class="runtime-grid">
        <div><h3 id="fontPhase"></h3><div id="fontRects"></div><div id="fontStats"></div></div>
        <div><h3>整帧与高清参考相差的 RGB 像素数</h3><div id="fontDeltas"></div>
        <p class="hint">3840 × 2160 窗口后缓冲，x86、x64 一致。实体 4K 全屏仍待复测。</p></div>
      </div>
      <div class="tiles space">${pill("fn/"+0x243d0,"上传函数","btn")}${pill("fn/"+0x24090,"清空纹理","btn")}${pill("struct/FontRaster","字形工作区","btn")}</div>
    </section>
    <section class="card">
      <div class="line"><h2>字体宽度和换行</h2><select id="fontFace" aria-label="选择测量字体">${families.map((f,i)=>`<option value="${i}">${escapeText(f.requested)}</option>`).join("")}</select></div>
      <p class="note">字号 24，测试行宽 54。字体由当时的 Windows GDI 选择。页面只读取汇总数据，换电脑不会重新测量。</p>
      <div id="fontMeasurements"></div>
      <div class="tiles space">${pill("fn/"+0x32770,"字宽测量","btn")}${pill("fn/"+0x328f0,"字形展开","btn")}</div>
    </section>
    <section class="card">
      <div class="line"><h2>同样的 24 字节会读成几项？</h2>
        <select id="bytePage" aria-label="选择原版运行库的代码页">
          ${[932,936,949,950,1361,1252,65001].map(n=>`<option value="${n}">CP ${n}</option>`).join("")}
        </select>
      </div>
      <p class="note">每格是原版文字历史中的一个 16 位值。绿色格合并两个字节，浅色格只取一个。比较 932 与 936，注意 A0 之后的变化。</p>
      <div id="byteWords" aria-live="polite"></div>
      <div class="hint">测试串包含边界值，只检查分组。即使后一字节并非有效编码，原版也会将其合并。</div>
      <div class="tiles space">${pill("fn/"+0x4844f,"判定前导字节","btn")}${pill("struct/MultibyteInfo","代码页表","btn")}${pill("fn/"+0x318c0,"打包字符","btn")}</div>
    </section>
    <section class="card">
      <div class="line"><h2>正文和注音能选同一款字体吗？</h2>
        <select id="fontIndex" aria-label="选择字体编号">
          ${[127,128,250,251,252,253,254,255,256,257].map((n,i)=>`<option value="${i}">编号 ${n}</option>`).join("")}
        </select>
      </div>
      <p class="note">给正文和注音传入相同的编号。测试列表共有 257 项，编号从 0 开始，全局字体为第 5 号。</p>
      <div id="chosenFont" aria-live="polite"></div>
      <p class="hint">正文存 16 位，注音存 8 位，均按有符号值读取。−1 跟随全局设置，−2 至 −5 是内置字体。编号 257 超出列表，保留上次有效设置 256。</p>
      <div class="tiles space">${pill("api/TextFont","脚本接口","btn")}${pill("fn/"+0x43b20,"枚举回调","btn")}${pill("struct/FontList","列表结构","btn")}</div>
    </section>`;
  function paintPatch(canvas, data){
    const [,,w,h] = patch.rect;
    canvas.width = w; canvas.height = h;
    const c = canvas.getContext("2d"), pixels = c.createImageData(w,h);
    for(let i=0;i<w*h;++i) {
      const n = parseInt(data.slice(i*6,i*6+6),16);
      pixels.data.set([n>>16,(n>>8)&255,n&255,255],i*4);
    }
    c.putImageData(pixels,0,0);
  }
  function pickPath(key){
    const data = key === "aligned" && patch.aligned_same ? patch.sharp : patch[key];
    $("patchTitle").textContent = paths.find(p=>p[0]===key)[1];
    paintPatch($("patchA"),data);
    let different=0;
    for(let i=0;i<data.length;i+=6) if(data.slice(i,i+6)!==patch.sharp.slice(i,i+6))++different;
    $("patchResult").textContent = `${patch.rect[2]} × ${patch.rect[3]} 区域内，${fmt(different)} 个像素不同。` +
      ({linear:"先压到逻辑分辨率再放大，无法还原每个像素内的笔画位置。",
        duplicate:"每格复制成四个相同的点，边缘呈现成对的色块。",
        legacy:"两边进入最后一次绘制之前已经相同。原版末次四边形在右边和下边各多出半个像素。",
        aligned:"只校正末次四边形的右边和下边。脚本位置、场景和源纹理均不变。",
        sharp:"两侧选中同一份直接呈现结果。"}[key]);
    for(const btn of $("patchPaths").children) {
      btn.classList.toggle("active",btn.dataset.patch===key);
      btn.setAttribute("aria-pressed",String(btn.dataset.patch===key));
    }
  }
  let active = 3;
  function showFrame(i){
    active = i;
    const trial = db.textures[$("fontTest").value], t=trial.timeline[i], g=trial.gpu[i];
    const labels = ["开始逐列上传","继续逐列上传","继续逐列上传","文字全部显示","重绘整块","清空","裁剪负坐标","保持上一帧"];
    $("fontPhase").textContent = `第 ${i+1} 帧 · ${labels[i]}`;
    const rectangles=t.uploads.map(([x,y,w,h])=>`(${x}, ${y})　${w} × ${h}`);
    $("fontRects").textContent = rectangles.join(" / ") || (i===5?"清空 256 × 128 纹理":"无新增上传");
    $("fontStats").innerHTML=pairs([["时间增量",t.ticks],["有内容的逻辑像素",fmt(t.visible)],["四个取样值有差异的格子",fmt(t.detail)]]);
    const delta = [g.linear_delta,t.duplicate_delta,g.legacy_delta,8294400-g.aligned_exact,8294400-g.sharp_exact];
    $("fontDeltas").innerHTML = table(["输出方式","差异数"],paths.map(([,label],j)=>[label,fmt(delta[j])]));
    for(const b of $("fontFrames").children){
      b.classList.toggle("active",+b.dataset.fidx===i);
      b.setAttribute("aria-pressed",String(+b.dataset.fidx===i));
    }
  }
  function showFace(){
    const f=families[+$("fontFace").value], a=f.samples, wrap=f.scripts.find(x=>x.case==="wrapping");
    $("fontMeasurements").innerHTML=pairs([["实际选择",escapeText(f.actual)],["GDI 字符集",hex(f.charset)],
      ["I / W 的逻辑宽度",a[0].measure+" / "+a[1].measure],["IIIIIII! 使用行数",wrap.states[0][2]]]);
  }
  function showBytes(){
    const t=db.codepages.cases[$("bytePage").value];
    const ranges=t.ranges.map(([a,b])=>hex(a)+" – "+hex(b)).join("、");
    const cells=t.words.map(n=>{
      const s=hex(n,n>255?4:2).slice(2);
      return `<span class="${n>255?"joined":""}">${s.slice(0,2)}${n>255?" "+s.slice(2):""}</span>`;
    });
    $("byteWords").innerHTML=`<div class="byte-grid">${cells.join("")}</div>`+
      pairs([["生效代码页",t.effective || "0 · UTF-8 初始化失败，保留初始表"],
             ["前导字节范围",ranges || "无"],["前导字节数",t.lead_count+" / 256"],
             ["历史记录",t.words.length+" 项"]]);
  }
  function showIndex(){
    const i=+$("fontIndex").value;
    const [body,ruby]=db.catalog.synthetic.cases.wide.faces[i];
    const names=["ＭＳ ゴシック","ＭＳ 明朝","ＭＳ Ｐゴシック","ＭＳ Ｐ明朝"];
    const label=n=>n<0?`内置 ${n} · ${names[-2-n]}`:`列表 ${n}`;
    $("chosenFont").innerHTML=pairs([["正文选择",label(body[2])],["注音选择",label(ruby[2])]]);
  }
  $("fontIndex").value="1";
  $("bytePage").onchange=showBytes;
  $("fontIndex").onchange=showIndex;
  showBytes(); showIndex();
  for(const b of $("patchPaths").children)b.onclick=()=>pickPath(b.dataset.patch);
  for(const b of $("fontFrames").children)b.onclick=()=>showFrame(+b.dataset.fidx);
  $("fontTest").onchange=()=>showFrame(active);
  $("fontFace").onchange=showFace;
  $("fontFace").value="1";
  paintPatch($("patchB"),patch.sharp);
  pickPath("legacy"); showFrame(3); showFace();
}
function glyph(){
  const presets = ["1100".repeat(4),"0011".repeat(4),"1000010000100001","0000".repeat(4)];
  let bits = [...presets[0]].map(Number);
  $("view").innerHTML=`<div class="stack">
    <div class="intro">
      <div class="eyebrow">4 × 4 / 1 × 1 / 2 × 2</div>
      <h2>相同的平均值，能否还原笔画的位置？</h2>
      <p>先在左半和右半之间切换，再点方格自定义白色笔画。数字为合成前的 Alpha 值，0 表示透明，255 表示不透明。</p>
      <div class="tiles space">${["左半","右半","对角线","清空"].map((label,i)=>`<button class="btn" data-preset="${i}">${label}</button>`).join("")}</div>
    </div>
    <div class="card">
      <div class="glyph-row">
        <div><h3>输入掩模 · 4 × 4</h3><div class="raster mask" id="mask">${bits.map((_,i)=>`<button data-cell="${i}" aria-label="第 ${Math.floor(i/4)+1} 行，第 ${i%4+1} 列"></button>`).join("")}</div><div class="hint" id="coverageCount"></div></div>
        <div><h3>原版 · 1 × 1</h3><div class="raster" id="stock"></div><div class="hint">16 个样本求平均，舍去小数</div></div>
        <div><h3>Studio 1.00 · 2 × 2</h3><div class="raster hd" id="sharp"></div><div class="hint">对四个子区域分别加权取样</div></div>
      </div>
      <div class="notice space" id="glyphText"></div>
    </div>
    <div class="grid">
      <div class="card"><h2>如何复查原版</h2><p class="note">两个字形函数分别负责缩小分类掩模、裁剪与混色。七个构建合计通过 ${db.verification.glyph_checks_per_image*db.profiles.length} 组独立字形对照。</p>
       <div class="tiles">${pill("fn/"+0x25b80,"掩模合成","btn")}${pill("fn/"+0x24550,"裁剪与混色","btn")}${pill("struct/Glyph","像素布局","btn")}</div>
       ${source("engine/glyph.hpp")}</div>
      <div class="card"><h2>如何理解右图</h2><p class="note">右侧演示 Studio 1.00 的 2 倍采样规则。水平、垂直权重均为 [1, 3, 3, 1]，相邻格子以透明处理。真实字形还会受到相邻笔画、描边、阴影、底色和最终画面缩放的影响。</p><p class="hint">这是单个逻辑像素的计算示例，未加载游戏字体或画面。</p></div>
    </div>
    <div class="stack" id="fontLab"></div>
  </div>`;
  fontLab();
  function paint(){
    const {stock, sharp}=coverage(bits);
    const tone=n=>`background:rgb(${n},${n},${n});color:${n>135?"#102d33":"#fff"}`;
    const box=n=>`<div style="${tone(n)}">${n}</div>`;
    $("stock").innerHTML=box(stock);
    $("sharp").innerHTML=sharp.map(box).join("");
    $("coverageCount").textContent=`已选 ${bits.reduce((x,y)=>x+y,0)} / 16 个白色样本`;
    $("glyphText").textContent=stock===127?"原版结果是 127。将左半换成右半，平均值保持不变，右侧四个子像素的亮暗位置则会对调。":
      `原版只留下一个值 ${stock}。Studio 的四个值按从左到右、从上到下排列为 ${sharp.join("、")}。`;
    document.querySelectorAll("[data-cell]").forEach((b,i)=>b.setAttribute("aria-pressed",String(!!bits[i])));
    document.querySelectorAll("[data-preset]").forEach((b,i)=>b.classList.toggle("active",bits.join("")===presets[i]));
  }
  $("view").onclick=e=>{
    const d=e.target.dataset;
    if(d.cell!==undefined)bits[Number(d.cell)]^=1;
    else if(d.preset!==undefined)bits=[...presets[Number(d.preset)]].map(Number);
    else return;
    paint();
  };
  paint();
}
function render(){
  let [page,id]=slug().split("/");
  if(!pages.has(page))page="home";
  const [,title,section]=pages.get(page);
  $("title").textContent=title;
  $("section").textContent="FVP  /  "+section.toUpperCase();
  $("nav").innerHTML=nav.map(([key,t,,path])=>`${key==="api"?"<h3>研究索引</h3>":""}<button data-go="${key}" ${key===page?'aria-current="page"':""}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>${t}</button>`).join("");
  $("view").onclick=null;
  $("profile").disabled=page==="trace"||page==="glyph"||page==="runtime"||page==="sessions"||page==="signals"||page==="films"||(page==="threads"&&["pairs","rotate"].includes(id));
  $("profile").parentElement.style.display=$("profile").disabled?"none":"";
  if(page==="home")home();
  else if(page==="progress")progressPage();
  else if(page==="sessions")sessionPage();
  else if(page==="films")id==="wmv"?wmvPage():filmPage();
  else if(page==="signals")id==="voices"?voicePage():signalPage();
  else if(page==="runtime")runtimePage();
  else if(page==="threads")id==="pairs"?threadPairPage():id==="rotate"?rotationPage():id==="routes"?threadRoutePage():threadPage();
  else if(page==="glyph")glyph();
  else if(page==="display")display();
  else if(page==="render")rendererPage(id);
  else if(page==="trace")trajectory(id);
  else browser(page,id);
}
$("profile").innerHTML=db.profiles.map(p=>`<option value="${p.id}">${escapeText(p.title)}</option>`).join("");
$("profile").onchange=()=>{profile=$("profile").value;render()};
document.addEventListener("click",e=>{
  const dest=e.target.closest("[data-go]")?.dataset.go;
  if(!dest)return;
  delete searches[dest.split("/")[0]];
  if(dest===slug())render();
  else location.hash=dest;
  window.scrollTo(0,0);
});
window.addEventListener("hashchange",render);
render();
