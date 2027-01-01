function rendererPage(requested) {
  const hw = db.hardware, stats = db.renderer;
  const sizes = value => value.slice(0, 2).join(" × ");
  const cases = [
    ["hcb_card", "原生 4K", "uhd-tiles", "原版渲染器逐块绘制，再按有效矩形等尺寸复制到 4K 窗口后缓冲。窗口超出实测桌面，面板无法完整显示。"],
    ["panel_tiles", "全屏适配", "uhd-to-panel", "绘制完主场景，再用一个四边形缩放到渲染子窗口。实测桌面为 2560 × 1600，上下各留 80 像素。"],
    ["hcb_overlay", "透明叠图", "uhd-overlay", "背景上叠加 513 × 257 透明前景和纯色矩形。分组偏移后，前景左上角位于 (2977, 1743)。"],
    ["history", "上一帧", "uhd-history", "编号 −1 读取上一帧场景纹理。切换到历史画面后，只需绘制一块完整的 4K 四边形。"],
    ["movie_native", "影片原尺寸", "movie-uhd", "编号 −2 接收 RGB24 测试卡。上传时保留行序，绘制时反转 V 坐标。影片纹理为 3840 × 2160，另有一张承载主场景的纹理。"],
    ["movie_rounded", "影片补齐", "movie-padded", "模拟要求纹理边长为二次幂的设备。源帧仍为 3840 × 2160，采样区域只占纹理的 0.9375 × 0.52734375。对照用合成测试卡，不含影片解码。"],
    ["mask_test", "遮罩转场", "uhd-mask", "全尺寸读回后，CPU 把同尺寸遮罩写入透明度通道。辅助纹理携带原来的颜色，转场时用一次绘制提交。"],
    ["uhd_preview", "存档缩略图", "uhd-preview", "保存预览会使用较小视口。主画面提交前恢复 3840 × 2160，缩略图只用于读回。"],
    ["up", "1080p 放大", "hd-to-uhd", "这组反例从 1080p 场景放大到 4K 后缓冲。单像素条纹已经改变，可通过逐像素比较识别。"]
  ];
  const [key, title, record, note] = cases.find(c=>c[0]===requested) || cases[0];
  const player = hw.player[record], gpu = hw.probe[record], measured = player?.frame_15 || gpu;
  const plan = db.plans[key], [w,h] = plan.view, [ow,oh,ox,oy] = plan.output;
  const scaled = w!==ow || h!==oh, tied = player?.profiles.includes(profile);
  const quads = plan.quads, count = quads.length;
  const start = key==="hcb_overlay" ? 135 : count-1;
  const modelDraws = stats.tests[key].draws;
  const caseButton = cases.map(([name,label])=>`<button class="btn ${name===key?"active":""}" aria-pressed="${name===key}" data-go="render/${name}">${label}</button>`).join("");
  const rects = quads.map(([,tex,x,y,width,height],i)=>{
    const overlay = key==="hcb_overlay" && i>=135;
    return `<rect data-quad="${i}" x="${x}" y="${y}" width="${width}" height="${height}" class="${!tex?"flat":overlay?"front":"base"}"/>`;
  }).join("");
  const refText = player ? `${player.profiles.length} 作实测 · ${tied ? "含当前样本" : "不含当前样本"}` : "显卡重放 · 隐藏窗口";
  const panel = key==="panel_tiles";
  const explanation = panel ? "主场景保留完整 4K 细节。缩放后，实测后缓冲与同尺寸显卡重放的 RGB 校验值相同。" :
    scaled ? "按输出坐标与原生测试卡比较。放大无法复原原先缺失的细条纹。" : "逐像素核对颜色，边缘与分块交界均无差异。";
  const cg = db.cg_path[profile], archive = db.images[profile].archives.vis;
  const projected = hw.player["cg-depth-composed"];
  const sampleTitle = escapeText(db.profiles.find(p=>p.id===profile).title);
  const eventNames = {window:"渲染窗口", reset:"重置设备", begin:"开始场景", view:"设置视口", draw:"绘制纹理", solid:"绘制色块",
    movie_texture:"影片纹理", mask:"写入透明度", read:"回读表面", upload:"上传表面", copy:"复制矩形", end:"结束场景", present:"提交画面"};
  function args(op, a) {
    const id = n=>n?"纹理 "+n:"后缓冲";
    if (op==="view" || op==="reset") return sizes(a);
    if (op==="movie_texture") return sizes(a.slice(1))+" · X8R8G8B8";
    if (op==="window") return sizes(a.slice(2))+"　("+a.slice(0,2).join(", ")+")";
    if (op==="draw" || op==="solid") return id(a[0])+"　·　"+a[1]+" 次";
    if (op==="read" || op==="upload") return id(a[0])+" → "+id(a[1]);
    if (op==="mask") return sizes(a.slice(1));
    if (op==="copy") return `${id(a[0])} → ${id(a[2])}　·　${a[1].length ? sizes(a[1].slice(2)) : "完整表面"}`;
    if (op==="present") return "Present";
    return "—";
  }
  const rows = plan.events.map(([i,op,...a])=>[i+1,eventNames[op],args(op,a)]);
  const chain = [
    ["01　逻辑画布",sizes(plan.view),0x38eb0],
    ["02　场景纹理",sizes(plan.texture),0x2de20],
    ["03　有效视口",sizes(plan.view),0x2a6c0],
    ["04　后缓冲",sizes(plan.output),0x2c4b0]
  ];
  $("view").innerHTML=`<div class="stack renderlab">
    <div class="card">
      <div class="line"><h2>这一帧经过哪些尺寸？</h2>${tag(refText,player?"good":"")}</div>
      <div class="tiles space">${caseButton}</div>
      <div class="flow">${chain.map(([name,dim,at])=>`<button data-go="fn/${at}"><small>${name}</small><b class="mono">${dim}</b><code>${hex(at,5)}</code></button>`).join("")}</div>
      <p class="space" id="pathNote">${note}</p>
    </div>
    <div class="grid">
      <div class="card">
        <div class="line"><h2>主场景图块</h2>${tag(count+" 块")}</div>
        <svg viewBox="0 0 ${w} ${h}" class="tilemap" id="tilemap" aria-label="主场景几何示意，使用下方滑块选择图块">${rects}<rect id="selectedQuad" /></svg>
        <div class="tracebar"><button class="btn" id="tilePrev" aria-label="上一块">←</button><input id="tileIndex" aria-label="图块序号" type="range" min="0" max="${count-1}"><button class="btn" id="tileNext" aria-label="下一块">→</button><span id="tileCount" class="mono"></span></div>
        <div id="tileDetail" aria-live="polite"></div>
        <p class="hint space">图形显示主视口内的几何范围。坐标已还原半像素偏移，色彩区分图层。</p>
      </div>
      <div class="card">
        <div class="line"><h2>实机像素核对</h2>${tag(scaled?"发生缩放":"等尺寸",scaled?"warn":"good")}</div>
        <div class="pixel-result"><strong id="backCount">${fmt(panel?measured.scene_exact:measured.back_exact)}</strong> / ${fmt(panel?w*h:ow*oh)}<small>${panel?"缩放前主场景":"后缓冲"}中与同坐标参考图相同的 RGB 像素</small></div>
        ${pairs([panel?["缩放后实测校验值", measured.back_rgb32]:["场景匹配像素",`${fmt(measured.scene_exact)} / ${fmt(w*h)}`],
          ["该帧绘制次数",modelDraws],["渲染区偏移",`(${ox}, ${oy})`],
          ["提交路径",scaled?"DrawPrimitiveUP":"StretchRect"],
          ["显卡重放校验值",`${gpu.scene_rgb32} → ${gpu.back_rgb32}`]])}
        <p class="note">${explanation}</p>
        <div class="tiles">${pill("fn/"+0x38da0,"追踪整帧","btn")}${pill("fn/"+0x2c4b0,"查看 Present","btn")}${pill("struct/Video","Video 字段","btn")}</div>
      </div>
    </div>
    <div class="card">
      <div class="line"><h2>切换窗口后，下一帧有多大？</h2>${tag("显卡实测 · 八帧","good")}</div>
      <p class="space">选择一帧检查输出。主场景始终是 3840 × 2160。隐藏窗口在 4K 和适配尺寸之间来回切换，桌面分辨率不变。</p>
      <div class="tiles space" id="windowFrames"></div>
      <div class="space" id="windowFrame" aria-live="polite"></div>
      <p class="hint space">主纹理编号来自原版脚本测试。像素和校验值来自独立重放相同尺寸序列的 135 块测试卡，已核对 32 位和 64 位结果。</p>
    </div>
    <div class="card">
      <div class="line"><h2>设备中断时，脚本还会继续吗？</h2>
        <select id="deviceCase" aria-label="设备返回值序列">
          <option value="retry">切换失败再恢复</option><option value="lost">暂时丢失</option>
          <option value="exclusive">独占模式</option><option value="forced">同轮重置两次</option>
          <option value="driver_test">检查时驱动异常</option><option value="driver_reset">重置时驱动异常</option>
          <option value="allocation">显存不足</option>
        </select>
      </div>
      <div class="space" id="deviceSteps" aria-live="polite"></div>
      <p class="hint space">这些结果由原版 x86 代码配合模拟的设备返回值产生，未使显卡实际断开。窗口先改大小，设备重置成功后才会更新生效模式、重建三张目标纹理并取消转场。</p>
      <div class="tiles">${pill("fn/"+0x2f2f0,"设备检查","btn")}${pill("fn/"+0x2f050,"重置流程","btn")}${pill("fn/"+0x36f40,"取消转场","btn")}</div>
    </div>
    <div class="card" id="cgProof">
      <div class="line"><h2>1080p 剧本能保留 4K 细节吗？</h2>${tag(sampleTitle)}</div>
      <div class="grid space">
        <div>
          <h3>当前样本 · 文件和脚本</h3>
          ${pairs([["VIS 中的 4K 图头",`${fmt(archive.uhd)} / ${fmt(archive.entries)}`],
            ["投影函数 · HCB 偏移",hex(cg.hcb_offset,5)],["静态调用点",fmt(cg.direct_call_sites)],
            ["支点换算",`${sizes(cg.pivot_units)} → ${sizes(cg.pivot_pixels)}`],
            ["图层 / 缩放 / 深度",`${cg.layer} / 1000 / ${cg.depth_literal}`]])}
        </div>
        <div>
          <h3>原创测试卡 · 七作逐像素对照</h3>
          <div class="pixel-result"><strong>${fmt(projected.frame_2.scene_exact)}</strong> / ${fmt(projected.image[0]*projected.image[1])}<small>高清合成后的场景与 4K 原图相同</small></div>
          ${pairs([["普通场景校验值",hw.player["cg-depth-hd"].frame_2.scene_rgb32],
            ["高清场景校验值",projected.frame_2.scene_rgb32],["原生参考图校验值",hw.probe.uhd.scene_rgb32]])}
        </div>
      </div>
      <p class="hint space">相机归零时，投影倍率为 1000 ÷ 2000。4K 原图正好占满 1080p 画布，合成时再将顶点放大两倍。实际剧情可能使用其他分支。文件尺寸不能证明原画细节。</p>
    </div>
    <div class="card">
      <div class="line"><h2>启动校准读到了哪一个白点？</h2>
        <select id="sampleShift" aria-label="启动校准白点位置"><option value="1">向右移动一格</option><option value="0">原位绘制</option></select></div>
      <p class="space">输入图在 (1, 1) 放一个白点。右移一格后，正常读回应当只在 (2, 1) 见到白点。橙框标出 EXE 检查的像素。</p>
      <div class="grid space" id="sampleResults" aria-live="polite"></div>
      <p class="hint space">图中只用实测的两个蓝色字节标出白点。原版两次取同一张托管纹理的表面，读回调用在本机失败，仍能读到输入图。第二张系统内存纹理用于独立对照。移动白点只用于辨别这两条路径。</p>
      <div class="tiles">${pill("fn/"+0x2a230,"查看校准函数","btn")}</div>
    </div>
    <div class="card" id="presenterCard">
      <div class="line"><h2>独立模型能画出什么？</h2>${tag("双架构 · 每种 "+fmt(db.presenter.frames)+" 帧","good")}</div>
      <p class="space">选择一次实测，查看模型从脚本和图片生成的场景、最终后缓冲和逐像素差异。每种架构有 ${fmt(db.presenter.uhd_backs)} 帧在隐藏的 4K 窗口回读。</p>
      <div class="line space">
        <select id="presentCase" aria-label="独立渲染器实测">
          <option value="gdi_align-2x">文字 · 校正末次绘制</option>
          <option value="gdi_fit-2x">文字 · 原采样位置</option>
          <option value="tiles_aligned">局部表情 · 双倍合成</option>
          <option value="mask_aligned">硬切和渐变</option>
          <option value="reload_normal">换图和读档黑幕</option>
          <option value="window">窗口重置</option>
        </select>
        <span id="presentVerdict"></span>
      </div>
      <div class="tracebar">
        <button type="button" class="btn" id="presentPrev" aria-label="上一次呈现">←</button>
        <input id="presentIndex" type="range" min="1" max="8" value="4" aria-label="呈现序号">
        <button type="button" class="btn" id="presentNext" aria-label="下一次呈现">→</button>
        <span class="mono" id="presentN"></span>
      </div>
      <div class="grid" id="presentStats" aria-live="polite"></div>
      <p class="hint space" id="presentNote"></p>
      <details class="space"><summary>连续换图 ${fmt(db.progress.cycle_checks.frames)} 帧的资源占用</summary>
        <div id="cycleStats" class="space"></div>
        <p class="hint space">一张底图始终保留，另一槽依次装图、调色、换图和释放。每 32 帧切换一次输出尺寸。统计只含模型管理的纹理字节，不含交换链、回读表面和驱动开销。</p>
      </details>
    </div>
    <div class="card">
      <div class="line"><h2>最后半个像素的影响</h2><select id="alignmentSize" aria-label="像素对齐测试尺寸"><option value="uhd">3840 × 2160</option><option value="qhd">2560 × 1440</option></select></div>
      <p class="space">旧剧本把高清场景送往同尺寸后缓冲时，最后一块四边形的右边和下边各超出半个像素。下表使用单像素条纹，逐点核对 RGB。</p>
      <div id="alignment" class="space"></div>
      <p class="hint space">计数反映完全同色的像素数量，不能直接换算成肉眼清晰度。校正只用于旧剧本的等尺寸输出。</p>
    </div>
    <div class="card">
      <div class="line"><h2>旧剧本的遮罩修复</h2><select id="maskHeight" aria-label="旧剧本合成高度"><option value="2160">3840 × 2160</option><option value="1440">2560 × 1440</option></select></div>
      <p class="space">同一个 1080p 原创脚本，按四个象限统计转场后保留的非黑像素。数字越大，着色越深。参考图由转场前的高清场景和二值遮罩生成。</p>
      <div class="grid space" id="maskCompare"></div>
      <p class="hint space">实验适配保留高清颜色，仅放大透明度。此处单独测试 Studio 1.00 的合成路径，不影响上面的原生场景。</p>
    </div>
    <div class="card">
      <div class="line"><h2>两次转场的逐帧对照</h2>${tag("D3D9 后缓冲 · 4K","good")}</div>
      <p class="space">拖动进度查看硬切与渐变。左边可切换输出方式，右边始终显示沿用 1080p 坐标、校正末次绘制的结果。两边都是实测图块。</p>
      <div class="tracebar">
        <button class="btn" id="wipePrev" aria-label="上一帧">←</button>
        <input id="wipeRange" aria-label="遮罩帧号" type="range" min="1" max="19" value="14">
        <button class="btn" id="wipeNext" aria-label="下一帧">→</button>
        <span class="mono" id="wipeIndex"></span>
      </div>
      <div class="line"><strong id="wipeTiming" aria-live="polite"></strong>
        <select id="wipeRoute" aria-label="左侧转场画面来源">
          <option value="linear">1080p 合成后放大</option>
          <option value="legacy">4K 原采样位置</option>
          <option value="direct">4K 直接输出</option>
        </select>
      </div>
      <div class="grid space" id="wipePanels"></div>
      <p class="hint space">同一张原创单像素图卡。图块取自 (3394, 2002)，放大显示 48 × 20 个像素。差异按整帧 RGB 逐点计数，参考值由独立公式计算。数据来自研究程序的隐藏窗口。</p>
      <div class="tiles">${pill("fn/"+0x2cbd0,"读取遮罩","btn")}${pill("fn/"+0x2e080,"捕获上一帧","btn")}${pill("fn/"+0x24c10,"软遮罩","btn")}</div>
    </div>
    <div class="grid">
      <section class="card">
        <div class="line"><h2>纹理怎样随剧情更新？</h2>${tag("14 帧","good")}</div>
        <p class="space">同一张图片被两个图层引用。第 4 至 7 帧，只改动跨过四块纹理的 8 × 7 区域。</p>
        <div class="tracebar">
          <button class="btn" id="graphPrev" aria-label="上一帧纹理">←</button>
          <input type="range" id="graphFrame" min="1" max="14" value="5" aria-label="纹理帧号">
          <button class="btn" id="graphNext" aria-label="下一帧纹理">→</button>
          <span class="mono" id="graphIndex"></span>
        </div>
        <div class="graph-crop"><canvas class="wipe-crop" id="graphCrop" width="48" height="20" aria-label="画面右下角的显卡回读图块"></canvas><i id="patchBox"></i></div>
        <h3 id="graphCaption" aria-live="polite"></h3>
        <div id="graphTable"></div>
        <p class="hint space">图块取自 4K 后缓冲的 (3776, 2126)，共 48 × 20 个像素。统计包含两个图层对同一纹理的多次使用。</p>
      </section>
      <section class="card">
        <div class="line"><h2>透明度为什么差一级？</h2>${tag("本机 D3D9","good")}</div>
        <p class="space">改变两个输入，比较普通四舍五入与本机白色图案叠在黑底上的灰度值。下图橙点表示两种算法结果不同。</p>
        <div class="tracebar"><label for="graphTex">纹理</label><input id="graphTex" type="range" min="0" max="255" value="129"><output class="mono" id="graphTexN"></output></div>
        <div class="tracebar"><label for="graphLayer">图层</label><input id="graphLayer" type="range" min="0" max="255" value="173"><output class="mono" id="graphLayerN"></output></div>
        <div class="alpha-map">
          <canvas id="graphAlpha" width="256" height="256" aria-label="横向为纹理透明度，向下为图层透明度，可点选坐标"></canvas>
          <div id="alphaReading" aria-live="polite"></div>
        </div>
        <p class="hint space">横轴为纹理，纵轴为图层，均从 0 到 255。图示按已核对的公式重建。本次 ${fmt(db.graph_render.alpha.pairs)} 种组合里有 ${fmt(db.graph_render.alpha.nearest_diff)} 种相差一级。</p>
      </section>
    </div>
    <div class="card"><details><summary>展开「${title}」的关键命令 · C++ 模型</summary>
      <p class="hint space">序号从 1 开始。连续同目标绘制合并显示，省略状态参数。纹理编号只在本例有效。</p>
      ${table(["序号","操作","目标或尺寸"],rows)}
    </details></div>
    <p class="hint">七作共对照 ${fmt(stats.records_per_image*stats.verified_profiles.length)} 条规范化记录。实测桌面 ${sizes(hw.device.desktop)}，设备未枚举到 4K 独占模式。4K 后缓冲通过驱动读回，物理 4K 屏待复核。</p>
  </div>`;
  const range = $("tileIndex");
  range.disabled = count===1;
  function select(n) {
    const index = Math.max(0,Math.min(count-1,n));
    const [command,tex,x,y,width,height,u,v,u0,v0] = quads[index];
    for(const [key,val] of Object.entries({x,y,width,height})) $("selectedQuad").setAttribute(key,val);
    range.value=index;
    $("tilePrev").disabled = index===0;
    $("tileNext").disabled = index===count-1;
    $("tileCount").textContent=`${index+1} / ${count}`;
    $("tileDetail").innerHTML=pairs([["绘制命令",`#${command+1}　${tex?"纹理 "+tex:"纯色"}`],
      ["左上角",`(${x}, ${y})`],["绘制尺寸",`${width} × ${height}`],
      ...(gpu.movie_texture ? [["影片纹理",sizes(gpu.movie_texture)],["左上角 UV",`(${u0}, ${v0})`]]:[]),
      ["右下角 UV",tex?`(${u}, ${v})`:"—"]]);
  }
  $("tilemap").onclick=e=>{if(e.target.hasAttribute("data-quad")) select(+e.target.dataset.quad)};
  $("tilePrev").onclick=()=>select(+range.value-1);
  $("tileNext").onclick=()=>select(+range.value+1);
  range.oninput=()=>select(+range.value);
  select(start);
  const modes = ["窗口", "适配", "独占"];
  $("windowFrames").innerHTML = db.switching.map(({frame, mode}) =>
    `<button class="btn" data-frame="${frame}">${frame} · ${modes[mode]}</button>`).join("");
  function showFrame(n) {
    for (const button of $("windowFrames").children) {
      button.classList.toggle("active", +button.dataset.frame === n);
      button.setAttribute("aria-pressed", +button.dataset.frame === n);
    }
    const {output, target, reset, mode, measured} = db.switching[n-1];
    const [, , resets, scene, back, rgb] = measured;
    $("windowFrame").innerHTML = pairs([
      ["第 "+n+" 帧 · 后缓冲",sizes(output)],["帧前重置", (reset?"已重建":"无重置")+" · 累计 "+resets+" 次"],
      ["主纹理编号", "#"+target],["主场景匹配",fmt(scene)+" / "+fmt(3840*2160)],
      ["后缓冲 RGB 校验值", hex(rgb,8)],["输出核对",mode?"与单次适配重放相同":fmt(back)+" 像素全部匹配"]]);
  }
  $("windowFrames").onclick = e=>{if (e.target.dataset.frame) showFrame(+e.target.dataset.frame)};
  showFrame(3);
  function showSteps() {
    const names = {ok:"正常", lost:"设备丢失", recover:"可重置", invalid:"无效调用", driver:"驱动异常", memory:"显存不足"};
    const list = db.cycles[$("deviceCase").value].map((row,i)=>{
      const [test,,reply] = row.inputs;
      const count = row.calls.filter(c=>c[0]==="reset").length;
      const wait = row.calls.find(c=>c[0]==="delay");
      const result = row.fault ? hex(row.fault,8) : wait ? wait[1]+" ms" : row.targets[0]?"已就绪":"无目标";
      return [i+1, names[test], row.run?"执行":"跳过", row.modes.map(m=>modes[m]).join(" / "),
              count?names[reply]+(count>1?" × "+count:""):"—", result, row.transition||"无"];
    });
    $("deviceSteps").innerHTML = table(["轮次","设备检查","脚本","设备 / 请求 / 窗口","重置","结果或等待","转场"],list);
  }
  $("deviceCase").onchange = showSteps;
  showSteps();
  function showSamples() {
    const shifted = +$("sampleShift").value;
    $("sampleResults").innerHTML = hw.device.calibration.filter(a=>a[1]===shifted).map(row=>{
      const [dest,,hr,blue,right,offset] = row;
      const points = Array.from({length:16}, (_,i)=>{
        const b = i===5 ? blue : i===6 ? right : 0;
        return `<i class="${i===5?"pick":""}"${b?` style="background:rgb(${b} ${b} ${b})"`:""}></i>`;
      }).join("");
      return `<section class="maskcase"><div class="line"><h3>${dest===1?"原版目标":"系统内存对照"}</h3>${tag(hr?hex(hr,8):"读取成功",hr?"warn":"good")}</div>
        <div class="sampleline"><div class="samplegrid" aria-hidden="true">${points}</div>
        <div><small>蓝色通道 · 左 / 右</small><div class="mono">${blue} / ${right}</div>顶点偏移 ${offset} px</div></div></section>`;
    }).join("");
  }
  $("sampleShift").onchange = showSamples;
  showSamples();
  function alignment() {
    const size = $("alignmentSize").value;
    const rows = ["composed","aligned"].map((mode,i)=>{
      const row = hw.probe[mode+"-"+size];
      return [i?"校正后":"原坐标",fmt(row.scene_exact),fmt(row.back_exact),row.back_rgb32];
    });
    const note = size==="uhd" ? "4K 使用隐藏窗口显卡重放，两种架构结果一致。尚未验证实体 4K 显示器。" :
      "1440p 同时用《五彩斑斓的世界 HD》独立副本全屏复核，结果与显卡重放一致。";
    $("alignment").innerHTML = table(["最后一帧绘制","场景匹配","后缓冲匹配","输出校验值"],rows)
      + `<p class="note">${note}</p>`;
  }
  $("alignmentSize").onchange = alignment;
  alignment();
  function compare() {
    const height = $("maskHeight").value;
    $("maskCompare").innerHTML = ["baseline","repaired"].map((variant,i)=>{
      const item = hw.player[`compose-${height}-${variant}`], test = item.frame_15;
      const total = item.scene[0] * item.scene[1];
      const bins = test.scene_quadrants.map(n=>{
        const density=Math.max(0,Math.min(1,n*8/total));
        return `<div style="--fill:${density}">${fmt(n)}</div>`;
      }).join("");
      return `<section class="maskcase"><div class="line"><h3>${i?"实验修复":"Studio 1.00"}</h3>${tag(item.profiles.length+" 作",i?"good":"warn")}</div><div class="heatmap">${bins}</div>
        <small>与转场参考图一致的像素</small><div class="mono">${fmt(test.reference_exact)} / ${fmt(total)}</div></section>`;
    }).join("");
  }
  $("maskHeight").onchange = compare;
  compare();
  function drawCrop(canvas, pixels) {
    const {width,height} = canvas, ctx = canvas.getContext("2d");
    const patch = ctx.createImageData(width,height);
    for (let p = 0; p < width*height; ++p) {
      const rgb = parseInt(pixels.slice(6*p,6*p+6),16);
      patch.data.set([rgb>>>16,(rgb>>>8)&255,rgb&255,255],p*4);
    }
    ctx.putImageData(patch,0,0);
  }
  const present = db.presenter.tests;
  function presentFrame(n) {
    const name=$("presentCase").value, trial=present[name];
    const at=Math.max(0,Math.min(n-1,trial.frames-1));
    const difference=trial.differing[at];
    const screen=difference===null ? "2560 × 1440" : "3840 × 2160";
    $("presentIndex").max=trial.frames;
    $("presentIndex").value=at+1;
    $("presentPrev").disabled=at===0;
    $("presentNext").disabled=at+1===trial.frames;
    $("presentN").textContent=(at+1)+" / "+trial.frames;
    $("presentVerdict").innerHTML=difference===null ? tag("尺寸变化","warn") :
      difference ? tag(fmt(difference)+" 个像素不同","warn") : tag("逐像素一致","good");
    const code=n=>"0x"+n.toString(16).toUpperCase().padStart(8,"0");
    $("presentStats").innerHTML="<div>"+pairs([["内部场景","3840 × 2160"],["RGB 校验值",code(trial.scene[at])]])+
      "</div><div>"+pairs([["后缓冲",screen],["RGB 校验值",code(trial.back[at])]])+"</div>";
    $("presentNote").textContent=({
      "gdi_align-2x":"脚本维持原来的 1080p 坐标。文字按两倍尺寸生成，末次绘制对准像素中心。可切换到原采样位置比较同一帧。",
      "gdi_fit-2x":"保留原来的半像素偏差。两边都是 4K，第 4 帧和第 5 帧的文字边缘有 4,419 个像素不同。",
      tiles_aligned:"同一资源可被多个图层引用。下方 14 帧换图实验可查看具体像素和更新次数。",
      mask_aligned:"只放大原图的灰度阈值，已合成的颜色保留 4K，详见下方转场对照。",
      reload_normal:"主脚本有 10 轮。第 5 轮内追加 8 次呈现。第 9 次和第 10 次完全遮黑，两者之间重装图像。",
      window:"内部场景一直保持 4K。第 7 次呈现把它缩到 1440p，第 8 次恢复原尺寸。尺寸不同的两张图不直接逐点比较。"
    })[name];
  }
  $("presentCase").onchange=() => presentFrame(+$("presentIndex").value);
  $("presentIndex").oninput=() => presentFrame(+$("presentIndex").value);
  $("presentPrev").onclick=() => presentFrame(+$("presentIndex").value-1);
  $("presentNext").onclick=() => presentFrame(+$("presentIndex").value+1);
  presentFrame(4);
  const cycles=db.progress.cycle_checks;
  $("cycleStats").innerHTML=pairs([["原版每作记录",fmt(cycles.records)+" 条"],["窗口重置",cycles.resets+" 次"],
    ["图块分配和释放",cycles.events.clear+" / "+cycles.events.release],
    ["模型纹理峰值",fmt(present.cycle.peak_bytes)+" 字节"],["结束占用",fmt(present.cycle.final_bytes)+" 字节"]]);
  const graph = db.graph_render, frames = graph.gpu.timeline;
  function graphFrame(i) {
    const index = Math.max(1,Math.min(i,frames.length));
    const frame = frames[index-1], cpu = graph.cases.hd.frames[index-1];
    $("graphIndex").textContent = index+" / "+frames.length;
    $("graphFrame").value = index;
    $("graphPrev").disabled = index===1;
    $("graphNext").disabled = index===frames.length;
    drawCrop($("graphCrop"),graph.gpu.rgb24[frame.patch]);
    $("patchBox").hidden = index<4 || index>7;
    $("graphCaption").textContent = ["加载两张图","改用加法混合","原地调色","选择表情 · 1 毫秒",
      "表情插值 · 5 毫秒","表情插值 · 16 毫秒","表情到达目标 · 21 毫秒","重新载入原图",
      "换成 33 × 29 图片","卸下前景","同一帧连续换图","连续调色三次","隐藏两个图层","释放全部图片"][index-1];
    $("graphTable").innerHTML = pairs([["在用纹理",cpu.live+" 块"],["图像操作",cpu.edits+" 次"],
      ["4K 像素一致",fmt(frame.exact)],["普通取整时的差异",fmt(frame.nearest_diff)]]);
  }
  $("graphFrame").oninput = () => graphFrame(+$("graphFrame").value);
  $("graphPrev").onclick = () => graphFrame(+$("graphFrame").value-1);
  $("graphNext").onclick = () => graphFrame(+$("graphFrame").value+1);
  graphFrame(5);
  const map = $("graphAlpha"), context = map.getContext("2d"), dots = context.createImageData(256,256);
  const product = (x,y) => Math.floor((255*Math.floor(x*y*4096/65025)+2047)/4096);
  for (let i=0; i<65536; ++i) {
    const a=i%256, b=i>>8;
    dots.data.set(product(a,b)===Math.round(a*b/255) ? [28,59,66,255] : [255,163,65,255],4*i);
  }
  function alphaPoint() {
    const a=+$("graphTex").value, b=+$("graphLayer").value;
    $("graphTexN").textContent = a;
    $("graphLayerN").textContent = b;
    const exact=product(a,b), round=Math.round(a*b/255);
    $("alphaReading").innerHTML = `<small>四舍五入</small><b>${round}</b><small>本机结果</small><b>${exact}</b>${tag(exact===round?"一致":"差一级",exact===round?"good":"warn")}`;
    context.putImageData(dots,0,0);
    context.strokeStyle="#eafff4";
    context.beginPath();
    context.arc(a+.5,b+.5,7,0,2*Math.PI);
    context.stroke();
  }
  map.onclick = event => {
    const r=map.getBoundingClientRect();
    $("graphTex").value = Math.floor((event.clientX-r.left)*256/r.width);
    $("graphLayer").value = Math.floor((event.clientY-r.top)*256/r.height);
    alphaPoint();
  };
  $("graphTex").oninput = $("graphLayer").oninput = alphaPoint;
  alphaPoint();
  const slider = $("wipeRange"), routes = $("wipeRoute");
  const wipe = db.masks.gpu, [, , pw, ph] = wipe.region;
  function displayWipe(frame) {
    const index = Math.max(1, Math.min(frame,wipe.timeline.length));
    const row = wipe.timeline[index-1], key = routes.value;
    const label = index % 9 === 1 ? "原图" : index <= 9 ? "硬切" : "渐变";
    slider.value = index;
    $("wipePrev").disabled = index===1;
    $("wipeNext").disabled = index===wipe.timeline.length;
    $("wipeIndex").textContent = index+" / "+wipe.timeline.length;
    $("wipeTiming").textContent = label+" · "+row.elapsed+" ms";
    const totals = {direct:3840*2160-row.direct_exact, aligned:3840*2160-row.aligned_exact,
                    linear:row.linear_diff, legacy:row.legacy_diff};
    const layers = [key, "aligned"];
    const labels = [routes.selectedOptions[0].textContent, "4K 校正末次绘制"];
    $("wipePanels").innerHTML = layers.map((route,i) =>
      `<section class="maskcase"><h3>${labels[i]}</h3>
         <canvas class="wipe-crop" id="wipe${i}" width="${pw}" height="${ph}" aria-label="${labels[i]}的局部像素"></canvas>
         <small>整帧差异像素</small><div class="mono">${fmt(totals[route])}</div></section>`).join("");
    layers.forEach((route,i) => {
      drawCrop($("wipe"+i),wipe.rgb24[row.crops[route]]);
    });
  }
  slider.oninput = routes.onchange = () => displayWipe(Number(slider.value));
  $("wipeNext").onclick = () => displayWipe(Number(slider.value)+1);
  $("wipePrev").onclick = () => displayWipe(Number(slider.value)-1);
  displayWipe(Number(slider.value));
}
