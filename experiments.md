# 复现实验与证据范围

## 不用游戏文件即可完成的检查

在 Windows 上将 [1.00 源码](https://github.com/NovaJack-debug/FVP-Studio/tree/1.00) 和研究分支分别放在相邻目录 `studio`、`research`。按[构建说明](https://github.com/NovaJack-debug/FVP-Studio/blob/1.00/BUILD.md)准备好环境，从 `studio` 目录执行。每次实验使用新的输出位置。

```powershell
.\build.ps1 -Test
$cli = '.\build\FvpCli.exe'
& $cli asm .\tests\Dialogue.fvas .\build\test.cn.hcb
& $cli demo .\build\Story.json --size 2160
& $cli compile .\build\Story.json .\build\StoryOutput
& $cli pack .\build\StoryOutput\art .\build\studio-demo.bin
node ..\research\inspect.mjs .\build\test.cn.hcb
node ..\research\inspect.mjs .\build\StoryOutput\Story.hcb
node ..\research\inspect.mjs .\build\studio-demo.bin
```

| 输入 | 本次观察 | 可验证的内容 |
| --- | --- | --- |
| Dialogue.fvas 生成的 HCB | 模式 0x0E，20 项调用 | 1080p 逻辑坐标的原生文字测试脚本 |
| 4K 原创工程 HCB | 模式 0x11，13 项调用 | Studio 扩展的脚本模式 |
| 上述工程的 BIN | 9 个图像条目，9 帧 | 3 个 3840×2160 背景、3 个 3840×720 文字图层和 3 个前景 |

`inspect.mjs` 只读脚本头或包索引与单个资源头，按尺寸汇总，不导出原文、资源名或像素。不检查完整指令流、像素数据和资源校验和。识别到一个模式不能证明引擎会正确运行它。

## 需要本机原版引擎的试读

1. 从 Studio 添加对应目录，设为 4K 场景、高清文字和详细日志，选择适用的字体。选择“试读 7 秒”。
2. 记录 `logic`、`scene`、`Frame` 中的 `buffer` 和 `display`。检查同一帧末次呈现使用的源矩形，排除仅仅分配了大纹理的情况。
3. 记录 `TextHD` 中的字形、注音、纹理更新与回退。勾选插件时另看 `Plugin … ready`。对比图来自相同试读的两套字形缓冲，无法单独证明实际显示器输出尺寸。

### 两次试读的实际记录

| 作品与测试内容 | 逻辑坐标 | 场景有效区 | 窗口后缓冲 | 字形 / 含注音 | 回退 |
| --- | --- | --- | --- | --- | --- |
| 五彩斑斓的世界 HD，中文原创文本 | 1920×1080 | 3840×2160 | 1920×1080 | 223 / 8 | 0 |
| 星空的记忆 HD，日文原创文本 | 1920×1080 | 3840×2160 | 1920×1080 | 202 / 8 | 0 |

两次使用的显示模式均为 2560×1600。以中文试读为例，下面是同一帧的记录节选。连续两行 Copy 分别给出源和目标表面及其矩形。

```text
Copy 4096x4096 [0,0 3840,2160]
Copy 1920x1080 [0,0 1920,1080]
TextHD glyphs=223 ruby=8 detail=96304 binds=11718 uploads=12 fallback=0 budgetKiB=43904
Frame 1953 display=2560x1600 client=1920x1080 buffer=1920x1080 draws=6 glyphs=649
```

`TextHD glyphs` 是参与高清合成的字形数，`Frame glyphs` 统计底层字形查询调用，二者口径不同。`detail` 统计子像素存在差异的逻辑像素单元累计次数，不能换算成画质提升百分比。

## 脚本驱动的隐藏窗口

[独立渲染器](presenter.md)用 `--d3d9` 执行自备的原创脚本和测试图。`tools/capture.py` 可以导出任意一次呈现，`tests/presenter_diff.py` 对照图像、遮罩、文字和读档的完整测试序列。此路径不需要访问原引擎。

下面四组自制脚本分别测量同帧更新、[一像素条纹](plate.md)、[可交互窗口](player.md)和[启动与读档](sessions.md)。第一组回读 84 次 4K 呈现。`--strict` 要求与记录所用显卡和字体得到相同的结果。

```powershell
python tests/mixed_gpu.py --system --strict --also-model build/fvp-model-x86.exe
python tests/plate_gpu.py --strict --also-model build/fvp-model-x86.exe
python tests/player_gpu.py --strict --also-model build/fvp-model-x86.exe
python tests/session_gpu.py --strict --also-model build/fvp-model-x86.exe
```

## 显卡重放与原引擎副本

见[完整结果与适用范围](renderer.md)。从研究分支根目录运行以下命令，所有输出均用新的独立目录。`tests/pattern.py` 生成数学图案及无声小脚本，不需要商业图片。`fvp-d3d9-probe` 只建立隐藏窗口，使用 HAL。它优先使用系统目录里的 D3DX9_31，缺少时调用设备自己的纹理创建方法。在其他机器上请同时核对首行的 `desktop`、`uhd_mode`、`max_texture` 和 `d3dx31`。

```powershell
New-Item -ItemType Directory -Force build | Out-Null
x86_64-w64-mingw32-clang++ -std=c++17 -O2 -static -s engine/d3d9_probe.cpp engine/stream.cpp engine/system_font.cpp engine/wmv.cpp -lgdi32 -lstrmiids -lole32 -loleaut32 -luuid -o build/fvp-d3d9-probe.exe -ld3d9 -luser32
i686-w64-mingw32-clang++ -std=c++17 -O2 -static -s engine/d3d9_probe.cpp engine/stream.cpp engine/system_font.cpp engine/wmv.cpp -lgdi32 -lstrmiids -lole32 -loleaut32 -luuid -o build/fvp-d3d9-probe-x86.exe -ld3d9 -luser32
$lab = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory $lab | Out-Null
.\build\fvp-d3d9-probe.exe | Set-Content -Encoding utf8 "$lab\x64.jsonl"
.\build\fvp-d3d9-probe-x86.exe | Set-Content -Encoding utf8 "$lab\x86.jsonl"
```

`uhd-reset` 在同一隐藏窗口重置四次。`frames` 每行依次给出后缓冲宽、高、累计重置数、主场景匹配像素、后缓冲同坐标匹配像素和后缓冲 RGB 校验值的十进制表示。尺寸改变时用独立同尺寸重放的校验值作对照。[故障分支](renderer.md#切换窗口与设备恢复)由离线指令仿真覆盖。

### 换图和透明度

用 [14 帧脚本和透明度表](graphics.md#自行复查)跟踪重载、局部更新与两种混合。`--graph` 在两种画布上重放同一套操作，`--alpha` 读回 256×256 种组合。可通过两次回读区分纹理内容差异和合成取整差异。

### 遮罩显卡对照

用 [19 帧原创脚本](masks.md#自行复查)比较硬切与渐变、原尺寸和旧坐标双倍渲染。脚本可单独运行，显卡步骤另用 `--mask`。

### 文字显卡对照

[文字实测](text.md#旧坐标与高清输出)使用同一套探针，另加参数。以下 PowerShell 命令沿用上文的 `$lab`。本地指定[七作原文件目录](verification.md#持有相同样本时重新对照)到 `$games` 后才需要执行最后一行。系统字体路径受本机 GDI 字体替代和版本影响，`--text-fixture` 使用原创几何字形。

```powershell
.\build\fvp-d3d9-probe-x86.exe --text | Set-Content -Encoding ascii "$lab\font86.jsonl"
.\build\fvp-d3d9-probe.exe --text | Set-Content -Encoding ascii "$lab\font64.jsonl"
.\build\fvp-d3d9-probe-x86.exe --text-fixture | Set-Content -Encoding ascii "$lab\shape86.jsonl"
.\build\fvp-d3d9-probe.exe --text-fixture | Set-Content -Encoding ascii "$lab\shape64.jsonl"
python tests/text_stage_diff.py @games --also-model build/fvp-model-x86.exe --gpu "$lab\font86.jsonl" "$lab\font64.jsonl" --fixture-gpu "$lab\shape86.jsonl" "$lab\shape64.jsonl"
```

每个文件应包含五组各八行。按顺序为逻辑画面线性放大、复制文字像素、高清等尺寸直接呈现、高清保留原版末次绘制、高清校正末次绘制。`scene_exact` 对照各组应有的场景，`sharp_exact` 对照同一帧的高清参考。只有原创几何字形会输出第四帧的局部 RGB。两套架构的对应文件须一致。加 `--strict` 也会比较已记录的环境结果。

### 从 Studio 1.00 构建观察版

需要本地 [Studio 1.00 源码与 CLI](https://github.com/NovaJack-debug/FVP-Studio/tree/1.00)、Zig 0.14.1、Node.js、Python 3.10 以上和匹配的原版样本。以下命令在同一 PowerShell 会话执行。

```powershell
$studio = (Resolve-Path ..\studio).Path
$zig = (Get-Command zig.exe).Source
$cli = Join-Path $studio 'build\FvpCli.exe'
$game = Read-Host '包含匹配 EXE 与 HCB 的目录'
$probe = 'tests/studio_probe.py'
python $probe build $studio $zig "$lab\base"
python $probe build $studio $zig "$lab\fixed" --repair-mask --align-present
$base = "$lab\base\build\FvHD.dll"
$fixed = "$lab\fixed\build\FvHD.dll"
python $probe prepare $cli $base "$lab\direct" $game --height 2160 --run
python $probe prepare $cli $base "$lab\panel" $game --height 2160 --fit --run
python $probe prepare $cli $base "$lab\plain" $game --height 1080 --source-4k --depth --run
python $probe prepare $cli $base "$lab\large" $game --height 1080 --source-4k --depth --compose --run
python $probe prepare $cli $fixed "$lab\wipe" $game --height 1080 --source-4k --depth --compose --mask --run
python $probe verify "$lab\wipe"
```

`prepare` 调用 Studio 的原创工程准备功能。先检查支持的 EXE、HCB 和观察版摘要，再把所需文件独立复制到每个 `live` 目录，使用单独的保存目录。检查 EXE 的 RVA 半开区间 `[0x24090, 0x38DEC)`、`[0x39080, 0x42700)` 与原版相同，覆盖渲染器、图层、绘制接口和窗口控制。模式表扩展和 Studio 的适配逻辑另行处理。没有 `--run` 时仅准备，不启动。默认窗口，`--fit` 请求无边框全屏。`verify` 只检查已有结果。**副本含有本地游戏程序，请勿发布`live`、`prepared` 目录或原始日志。**

### 怎样重做关键对照

* 在 2560×1600 本屏用 `--height 1080 --source-qhd --compose --target 1440 --fit`。基线和修复版分别运行，使用两个新目录。检查第 2、15 帧 `scene_rgb32` 与 `back_rgb32`。加 `--mask` 可核对两项修复同时启用。
* 在 3840×2160 屏上用 `--height 1080 --source-4k --depth --compose --fit`。先核对 `display`、`scene`、`output` 三项。基线的末次绘制可能有半像素误差，修复版预期出现 `PixelAlign` 且后缓冲逐像素匹配。这是待复核的实屏步骤。
* `--height 2160` 分别配合 `--overlay`、`--history`、`--mask`，检查原生大画布的前景、上一帧和转场。`--height 1080 --compose --mask` 可与 `--target 1440` 组合，观察旧坐标遮罩缺角。相同场景在两个观察版分别运行。
* `--source-4k` 在 1080p 脚本里设置比例 500。加 `--depth` 后改为支点 (1920, 1080)、比例 1000 和深度 2000。两组的场景和输出应分别相同。`--source-qhd` 使用比例 750。
* 单独重放显卡测试时，可以用 `python tests/hardware_report.py x86.jsonl x64.jsonl --refresh-probe`。它要求设备和已存档的各对照项都一致，复用既有的独立副本记录。新增的两项影片重放详见[影片纹理](media.md#从-rgb24-到后缓冲)。
* [汇总脚本](tests/hardware_report.py)接受 x86、x64 两份 JSONL 和一个或多个测试根目录，逐组核对匹配字段。`--write` 要求完整的参考测试组合，含 2560×1600 本屏适配和 1440p 等尺寸对照。其他屏幕建议逐目录用 `verify`。逐通道完全相同的像素计数可复核，涉及缩放的结果可能因驱动不同而异。

不需要像素观测时，执行 `python $probe build $studio $zig "$lab\adapter" --repair-mask --align-present --adapter-only`。产物为新目录内的 x86 `build/FvHD.dll`。它不包含测试图读回代码。该选项只供本地实验，不能用作 `prepare` 的观察版。正式发行包保持原状。

## 下一步可以怎样证伪

- 物理 4K 全屏下检查 `display`、`buffer` 和最终取样区是否同时为 3840×2160。进一步检查呈现前是否存在一条把场景缩为 1080p 后再放大的绘制路径。
- 对每作分别复测实际剧情、历史、读档、快进和转场。验证像素变化时同时观察点击坐标和动作终点。
- 当历史页占用接近预算上限时，检查回退后下一页是否能重新进入高清路径。离线设备模拟只证明已覆盖的异常路径。

七作共 28 种副本准备组合和 14 份规范化脚本往返均已通过。以上两次窗口试读的范围只覆盖表中列举的场景。
