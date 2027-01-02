# 构建与复核

[代码导读](engine.md) · [研究首页](README.md) · [数据摘要](db/verification.json)

## 直接看示例

本地研究包的 `build` 目录包含离线页面 `FVP-Engine-Research.html`、Windows x64 和 x86 模型、D3D9 显卡探针、D3DX 矩阵测试程序、无声测试片生成器与原创 HCB 示例。解压后可以双击页面，不需要网络、游戏或服务器。从源码检出时，按下一节生成所需文件。

* 在「还原进度」中展开模块查看已完成和剩余工作。切换[22 份存档的 31 段字段、双线程帧号和 4K 八帧场景和八次读档呈现](save.md)，观察读档时的变量与线程变化。从「动画与线程」切换连续帧，核对移动、暂停、输入和恢复的先后关系。参见[九帧实验和输入格式](runtime.md)。
* 在「线程与引用」打开「旋转与 4K 读档」。选择第 5、9、10 帧，核对原进度、读档的瞬间与恢复首帧。参见[运行命令与缩略图](rotation.md)。
* 在「逐步执行」里点「字号越界」。比较第 39 步和第 43 步，查看两次 TextSize 调用后的 size 和 rubySize。
* 在「画布与全屏」里选 0x0E 和「仅 4K」，再切换到「1080p 和 4K」。观察初始化请求的变化。
* 在「字形合成」里切换白色笔画的左右位置。每个逻辑像素只用一个平均值时，两种排列得到相同结果。
* 在「系统调用」中输入 `PrimSetXY` 或 `0x43BFA0`。点击处理入口进入函数索引。页面只含接口、结构、汇总数据和原创示例轨迹。
* 在「4K 渲染实测」的「独立模型能画出什么？」里切换文字采样方式。保持在第 4 帧可见差异从 0 变为 4,419。选择窗口重置，查看第 7、8 次的尺寸变化。详见[独立渲染器](presenter.md)。
* 在「4K 渲染实测」切换原生画布、透明前景、全屏适配、上一帧、影片原尺寸和补齐、遮罩、预览和放大对照。选择图块查看坐标与 UV。下方可切换 1440p 和 4K 对比两项实验修复。拖动[换图实验](graphics.md)的帧号，观察跨四块纹理的局部变动。将纹理、图层透明度分别设为 129、173，检查本机回读值与简单取整的差别。
* 在「影片与重绘」切换第 1、2、4、7 次提交，对照[影片的到达与呈现](films.md)、循环回零和两种坐标下的后缓冲尺寸。选择 [WMV 解码与跳帧](wmv.md)，观察 820 ms 时的五次上传。
* 在「动画与线程」里选择渐入与淡出、[流式缓冲](streams.md)、口型切换或影片事件。「解码与循环」可以逐样本查看[五个信号边界](signals.md)，选择「换音源与四路回放」对照[跨文件循环点](voices.md)。复现命令及注入的输入见[音视频实验](media.md)。

## 从源码生成

C++17 模型使用标准库、[stb_vorbis 1.22](third_party/stb_vorbis.c) 和 [Xiph.Org 逆变换适配](third_party/xiph-mdct/README.md)。再分发二进制时需一同附上 [Xiph.Org 许可全文](third_party/xiph-mdct/COPYING)和 stb 许可。Python 脚本需要 3.10 或更新版本。以下 PowerShell 命令在研究分支根目录执行。两种架构本轮都用 LLVM-MinGW 验证。

```powershell
New-Item -ItemType Directory -Force build | Out-Null
x86_64-w64-mingw32-clang++ -std=c++17 -O2 -static -municode -s engine/main.cpp engine/stream.cpp engine/system_font.cpp engine/d3d9_presenter.cpp engine/player.cpp engine/wmv.cpp -ld3d9 -lgdi32 -luser32 -lstrmiids -lole32 -loleaut32 -luuid -o build/fvp-model.exe
x86_64-w64-mingw32-clang++ -std=c++17 -O2 -static -s -municode tests/wmv_fixture.cpp -o build/fvp-wmv-fixture.exe -lmfplat -lmfreadwrite -lmfuuid -lole32
x86_64-w64-mingw32-clang++ -std=c++17 -O2 -static -s tests/matrix_reference.cpp -o build/fvp-matrix.exe -ld3d9 -luser32
i686-w64-mingw32-clang++ -std=c++17 -O2 -static -s tests/matrix_reference.cpp -o build/fvp-matrix-x86.exe -ld3d9 -luser32
python tests/fixtures.py
python tests/test_model.py
python tools/progress.py
python tools/viewer.py
```

32 位版本使用 LLVM-MinGW 另行验证。两个程序读取同一份脚本，比较同一组预期结果。

```powershell
i686-w64-mingw32-clang++ "-Wl,--large-address-aware" -std=c++17 -O2 -municode -static -s engine/main.cpp engine/stream.cpp engine/system_font.cpp engine/d3d9_presenter.cpp engine/player.cpp engine/wmv.cpp -ld3d9 -lgdi32 -luser32 -lstrmiids -lole32 -loleaut32 -luuid -o build/fvp-model-x86.exe
python tests/test_model.py build/fvp-model-x86.exe
```

也提供了 CMake 配置。多配置生成器可能在 `build/Release` 下生成程序，此时可为查看器传入 `--model build/Release/fvp-model.exe`。单配置生成器的示例如下。

```powershell
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

也可以直接使用本地的 C++17 编译器。Windows 构建还需要编译 `engine/system_font.cpp`、`engine/d3d9_presenter.cpp`、`engine/player.cpp` 和 `engine/wmv.cpp`，链接 `gdi32`、`user32`、`d3d9`、`strmiids`、`ole32`、`oleaut32` 与 `uuid`。其他平台保留 `engine/system_font.cpp`，采用无 GDI 的实现，省略 `engine/d3d9_presenter.cpp`、`engine/player.cpp` 和 `engine/wmv.cpp`。Windows 的入口为 `wmain`，MinGW 需要 `-municode`。其他平台的入口为 `main`，默认程序名为 `build/fvp-model`。下文的 `python` 指向本地解释器即可。

## 查接口、看伪代码和运行示例

```powershell
python tools/read.py lookup PrimSetXY
python tools/read.py lookup 0x445180
python tools/read.py lookup Thread.pc
python tools/read.py lookup Video.sceneViewport
python tools/read.py lookup StretchRect
python tools/read.py script build/demo.hcb --graph
python tools/read.py lift build/demo.hcb
python tools/read.py lift build/demo.hcb --at 0x7C --json
.\build\fvp-model.exe inspect build/demo.hcb
.\build\fvp-model.exe trace build/demo.hcb
.\build\fvp-model.exe display 0x0E 1920x1080 3840x2160
.\build\fvp-model.exe display 0x10 3840x2160
.\build\fvp-model.exe glyph 1100110011001100
.\build\fvp-model.exe render 3840x2160 2560x1600 image=3840x2160 tiles preview
.\build\fvp-model.exe scene build/layers.hcb 2560x1600 studio 21=3840x2160
.\build\fvp-model.exe scene build/projected.hcb 2560x1600 21=3840x2160
.\build\fvp-model.exe scene build/overlay.hcb 2560x1600 studio 21=3840x2160 22=513x257
.\build\fvp-model.exe scene build/wipe.hcb 2560x1600 studio ticks=500 mask=3840x2160
```

* `lookup` 接受函数名、原生名称、结构名、结构字段、RVA 和首选 VA。`script --graph` 同时列出直接调用和可确认的线程入口。`threads` 单独输出[线程关系](threads.md)，动态目标保留标记。
* `lift` 默认读取入口函数，按下一个 init 划分线性范围。JSON 包含指令地址、操作数、基本块和直接后继。阅读版在基本块内合并压栈表达式，无法静态合并的部分保留 push、pop。文本只显示位置与字节长度。伪代码用于阅读，不能直接编译回原脚本。
* `inspect` 解析并静态校验普通 HCB，不执行剧情。商业样本的测试止于静态检查。带有外挂跳转区的翻译脚本可能需要先用 Studio 规范化。
* `trace` 在模型内解释脚本。每行输出一份 JSON 快照，字段见 [trace.json](db/trace.json)。示例走过 53 步，返回槽为 `[2,1500]`。遇到未支持的 API、缺失的参数、未知扩展或超过十万步时明确停止。建议用于小型自制程序。
* `display` 接收模式字节和模拟适配器列表。返回值中的 21、22 为 D3D9 格式编号。未调用本机显示驱动。
* `render` 接收已选定的画布、模拟显示器尺寸。默认适配全屏，可指定 `window` 或 `exclusive`。`image` 指定测试图片尺寸，`tiles` 选择分块，`preview` 生成缩略图流程，`square` 模拟方形纹理限制。模型不打开窗口。
* `scene` 解释原创小脚本，用 `槽号=宽x高` 提供图片几何信息。`studio` 只启用 `0x10`、`0x11` 两个扩展模式。旧坐标的后续高清合成由单独的 Studio 适配层完成。`mask` 指定遮罩尺寸，`ticks` 指定转场推进量。`output` 的四项依次为宽、高、左偏移、上偏移。`views` 是预设视口列表，`calls` 才表示实际执行顺序。序列化代码在 [render_io.hpp](engine/render_io.hpp)。
* `glyph` 接收按行排列的 16 个类别数字。0 透明，1 白色字面，2 蓝色描边，3 半透明黑色阴影。`glyph-batch` 为内部测试接口，按 [Probe.record](tests/glyphs.py) 接收数据。
* [demo.fvas](tests/demo.fvas) 是原创输入。本次本地 Studio 1.00 的 `FvpCli asm` 与 Python 夹具都生成 254 字节，SHA-256 为 `b91a3c6c37a1e8356866c995842ce264c41557df447dfcbe54342e8d1ca05aff`。Python 夹具只读取这个示例所用的 FVAS 子集。

## 验证层次

| 层次 | 检查内容 | 仍未证明的部分 |
| --- | --- | --- |
| [文字纹理尺寸](tests/text_extent.cpp) | CTest 单独核对仅有绑定、显式申请、同帧替换和沿用旧纹理四种情况。 | 不需要显卡或字体。 |
| [离线回归](tests/test_model.py) | 246 项检查。重跑原创脚本、字形与渲染模型，核对规范化 JSON 和已保存的显卡计数。 | 离线运行不读取原版 EXE，不代替实机复测。 |
| [静态审计](tools/audit.py) | 先验证 EXE、HCB 和代码段 SHA-256，再提取注册、入口、模式表，扫描原脚本的指令边界和直接引用。 | 位置次数不代表实际执行次数。 |
| [旋转读档](tests/rotation_diff.py) | 每作两组各 24 帧，对照线程、图层、矩阵、存档和纹理。另核对 16 次不同尺寸的预览写入。 | 需要 32 位系统 D3DX 和矩阵测试程序。另用[4K 位图](tests/rotation_gpu.py)和[缩略图](tests/preview_gpu.py)分别比较像素。 |
| [线程来源](tests/route_diff.py) | 七作共核对 598 处。每个 EXE 运行 11 次完整线程初始化、26 轮、472 步。 | 两种读取器静态跟踪，另用原创脚本实测。可按下一条的方式提供两份参考文件。 |
| [脚本对齐](tests/thread_pair_diff.py) | 两组合计逐条匹配 2,165,098 条指令和 386,047 处控制流。每个 EXE 另测文件选择和三份原创脚本。 | [双读取器](threads.md#对应脚本中的三个位置)核对三个目标。实际触发条件待查。 |
| [线程入口](tests/thread_diff.py) | 两个读取器核对七作全部 598 个启动调用点。每作另在原版执行 8 份自制脚本，验证 15 次线程启动。 | 商业脚本只做静态路径分析。 |
| [引用与栈](tests/pool_diff.py) | 每作 27 组、8,194 步、65 轮、9 份存档。比较所有栈槽、全局变量和两类引用。 | 复用部分指令测试，单独统计。 |
| [追加名称表](tests/declaration_diff.py) | 每作 8 组、142 条记录，对照名称查重、32 项扩容、释放顺序和实际脚本执行。 | 自制非空表，原作七份表均为空。 |
| [函数索引](tools/flow.py) | 追踪指定的 595 个入口与 2,624 条关系，检查记录的证据地址为指令边界或直接目标。 | 未声称恢复全部函数、调用图或原符号。 |
| [字体列表](tests/catalog_diff.py) | 每作重放 289 条回调，比较 116 次选字和 732,608 个文字像素。另有 4 次跨启动检查。 | 模拟回调可重复验证。真实枚举在本机调用，列表不入库。 |
| [前导字节](tests/codepage_diff.py) | 每作实跑初始化与判定，七种代码页下核对 1,792 个标志及 354 次脚本判定。 | 系统代码页为测试输入，大小写转换走 ASCII 回退。 |
| [系统字体](tests/font_diff.py) | 每作 90 组字形、15 段原创 HCB。先比较尺寸和分类掩模，再比较字形及完整文本框。 | 两个实现从本机 GDI 取得原始数据，可能因系统和字体版本而异。 |
| [文字上传与高清输出](tests/text_stage_diff.py) | 原版逐行上传、重绘和清空。另对照双倍采样及 [80 帧窗口回读](experiments.md#文字显卡对照)。 | 原版与研究扩展分开计算。显卡使用固定脚本，未重放商业剧情。 |
| [WMV 计时](tests/wmv_diff.py)和 [4K 回调](tests/wmv_uhd_diff.py) | 七作各核对 57 组格式、27 个定时样本和 7 次完整 4K 上传。 | [窗口实测](tests/wmv_gpu.py)与[流式回读](tests/wmv_stream_gpu.py)分别检查跳帧和缓存。只连接视频。 |
| [影片与窗口](tests/film_diff.py) | 每作 88 轮、69 次提交，逐行核对 34 次 RGB24 上传，其中 6 次为完整 4K。 | [显卡回读](tests/film_gpu.py)每种架构 46 张截图、109,977,600 个像素。 |
| [多路声音](tests/voice_diff.py) | 每作 5 段 HCB、121 轮调度、362 次指定唤醒、27,871,200 字节解锁数据。 | 单一实例内共享原版混音管理器，四个独立工作线程按指定次序执行。 |
| [Vorbis 非静音](tests/signal_diff.py) | 每作 32 组测量，6,414 次逆变换，逐字节核对 9,172,800 字节 PCM 写入，复算 8,160 个窗系数。 | 只用自制信号和内存端点，含循环、分段锁定和恢复。 |
| [Vorbis 流](tests/stream_diff.py) | 每作 13 组游标实验、3 段 HCB。核对解码、定位、补零、停止点及脚本可见状态。 | 原版执行自身的解码代码。设备、线程调度与游标由内存测试台提供。 |
| [分隔线实验](tests/slider_diff.py) | 同一份交互 HCB 在七个 EXE 各 45 轮、15,749 条记录，检查图块和文字表面。 | 大图用 120 秒的单轮时限，并核对原始返回点。 |
| [窗口启动与退出](tests/session_diff.py) | 原版每作 14 次启动、69 轮，比较窗口重置、色块、首帧存档、退出后的系统数据。 | [显卡回放](tests/session_gpu.py)每个架构另外回读 11 张 4K 截图。 |
| [Win32 播放](tests/player_gpu.py) | 双架构各 110 帧回放、26 帧实时时钟，六次 4K 截图。 | 消息只发给本进程的隐藏窗口，不改变桌面模式。 |
| [读档和窗口联动](tests/idle_diff.py) | 每作 13 组、158 轮，交错消息、图片重载、文字上传、存读档与设备重置。 | 使用自制脚本和内存存档，过场和写入系统文件单独复核。 |
| [消息循环](tests/window_diff.py) | 每作 28 组、239 轮，逐轮核对父子窗口、输入队列、脚本变量、声音渐变、计时、设备与绘制顺序。 | 消息与时钟由夹具提供。另在两个隐藏窗口里重放[4K 窗口样例](window.md#验证范围)。 |
| [矩阵对照](tests/matrix_diff.py) | 七作各 65,536 个角度，276 次 D3DX 调用，另测 50,000 个坐标。 | 两种架构的辅助程序都需要本机系统目录中的 `D3DX9_31.dll` 和 D3D9 HAL。离线测试无此要求。 |
| [渲染对照](tests/render_diff.py) | 每作 103 个独立场景，连续 9 帧、影片 8 帧、窗口切换 8 帧、两种输出的存读档各 8 帧，再用 6 组输入检查读档过场，共 31,621 条记录，另检查 3 个错误遮罩输入。 | 仿真 COM 和窗口环境，实际显卡检查另做。 |
| [独立渲染器](presenter.md) | 模型执行自制 HCB，直接读取 BIN 与 NVSG。每种架构实测 1,182 帧，另核对 6 次位图导出。 | 隐藏窗口，仅显式启用时访问 D3D9。4K 指后缓冲。 |
| [同帧图片和文字](mixed.md) | 每作 91 轮、11,634 条记录和 248 次文字纹理操作。每种架构另实测 84 帧 4K 和 6 张完整位图。 | 两种原版字形输入分开记录，4K 后缓冲在独立程序测量。 |
| [一像素测试图](plate.md) | 每条路径比对 2,571,264 个测试像素，另查条纹中心绿色通道。 | 仅对原创图案逐点比对原图，文字另测。 |
| [反复换图和重置](presenter.md#连续换图与设备重置) | 每作 1,025 帧，32 次设备重置和 64,964 条记录。 | 原版设备接口在隔离仿真中记录。独立模型在硬件上重跑，分开计数。 |
| [读档时的纹理](save.md#读档时的纹理) | 每作 30 轮和 40 次呈现，逐字节核对 9 份测试存档和 39,669,760 字节的纹理测试区。 | 在内存中传递合成缩略图和原版同构的自制存档。 |
| [图像到显卡](graphics.md) | 每作 55 帧，核对 9,396 条记录和 58,040,320 字节的图块。 | 双架构另各回读 28 帧和 65,536 组透明度。混色表达式只对本机及所测状态验证。 |
| [遮罩与缩略图](masks.md) | 每作 65 帧，10 次捕获，核对 13,271 条记录和 90,565,640 字节的含填充表面。 | 4K 画布在模式读取后提供。双架构研究程序另各回读 76 帧。 |
| [像素中心](tools/calibration_oracle.py) | 每作独立覆盖 256 种蓝色值、16 / 28 / 64 字节行距、读回失败、连续两次校准与目标恢复。 | 校准命令单独统计。显卡重放四个白点对照，用另一张纹理和位置变化辨别读回成败。 |
| [设备状态](tests/device_cases.py) | 每作 7 组、23 轮。检查是否执行脚本、设备和窗口模式、目标释放重建、睡眠请求、转场与异常入口。 | 设备返回值由测试提供。只运行脚本轮询前的检查与轮询后的模式切换，异常止于建立错误对象之前。 |
| [原版对照](tests/differential.py) | 逐作运行选定的原版 x86 片段，比较 C++ 产生的快照、像素与控制分支。 | 测试桩与未覆盖路径仍有差异。 |
| [系统变量](tests/cell_diff.py) | 每作 12 次启动、21 次系统变量复制、84 次整数读取。另核验七作脚本的直接读写位置。 | 运行自制脚本，商业脚本仅静态统计。见[取值变化](cells.md)。 |
| [系统文件](tests/settings_diff.py) | 每作 24 次启动，比较 25 份系统文件、变量、标志、窗口和字体选择。 | Win32 调用由内存环境应答，未访问玩家设置。 |
| [二进制存档](tests/slot_diff.py) | 每作逐字节比较 22 份原创快照。原版读回模型生成的数据，并以普通变量替换验证控制流。 | 系统文件句柄、时间、读回像素和设备由夹具提供，未载入玩家存档。 |
| [交互页面](tests/viewer_smoke.py) | 使用独立临时目录的无界面浏览器，检查 5 个视口宽度、检索、切换与示例。 | 不涉及游戏窗口。 |

七个样本的原始 HCB 均使用 0x0E。以文件中 `.text` 节的原始字节比较，五彩三作和星空两作为一组，星辰两作为另一组，组间差异仅在 RVA `0x44364`。这是字体枚举参数，分别为 `0x86` 和 `0x80`。其调用链到达 `EnumFontFamiliesExA`。该差异无法单独证明剧本的编码，其他节也有差异。

### 持有相同样本时重新对照

自备 [profiles.json](db/profiles.json) 中的对应文件。参数为一个或多个游戏目录，每个目录包含同一作品的原始 EXE 和普通 HCB。程序按明确文件名读取，不扫描子目录，不写入游戏目录。

```powershell
$games = @((Read-Host '选择一个包含匹配 EXE 与 HCB 的目录'))
python tools/audit.py @games
python tools/cg_path.py @games
python tools/images.py @games
python -m pip install -r tools/requirements.txt
python tools/flow.py @games
python tests/differential.py @games
python tests/render_diff.py --also-model build/fvp-model-x86.exe --jobs 3 @games
python tests/matrix_diff.py --jobs 3 @games
python tests/mixed_diff.py @games --also-model build/fvp-model-x86.exe --system --strict
python tests/cycle_diff.py @games --also-model build/fvp-model-x86.exe --jobs 4
python tests/graph_diff.py @games --also-model build/fvp-model-x86.exe
python tests/mask_diff.py @games --also-model build/fvp-model-x86.exe
python tests/slot_diff.py @games
python tests/reload_diff.py @games --also-model build/fvp-model-x86.exe
python tests/settings_diff.py @games
python tests/cell_diff.py @games --also-model build/fvp-model-x86.exe
python tests/session_diff.py @games --also-model build/fvp-model-x86.exe
python tests/declaration_diff.py @games --also-model build/fvp-model-x86.exe
python tests/pool_diff.py @games --also-model build/fvp-model-x86.exe
python tests/thread_diff.py @games --also-model build/fvp-model-x86.exe
python tests/thread_pair_diff.py @games --also-model build/fvp-model-x86.exe
python tests/route_diff.py @games --also-model build/fvp-model-x86.exe --jobs 2
python tests/rotation_diff.py @games --also-model build/fvp-model-x86.exe --jobs 3
python tests/rotation_gpu.py --also-model build/fvp-model-x86.exe --strict
python tests/preview_gpu.py --also-model build/fvp-model-x86.exe --strict
python tests/window_diff.py @games
python tests/idle_diff.py @games --also-model build/fvp-model-x86.exe --jobs 2
python tests/slider_diff.py @games --also-model build/fvp-model-x86.exe
python tests/stream_diff.py @games --also-model build/fvp-model-x86.exe
python tests/signal_diff.py @games --jobs 2 --also-model build/fvp-model-x86.exe
python tests/film_diff.py @games --jobs 2 --also-model build/fvp-model-x86.exe
python tests/wmv_diff.py @games --jobs 2 --also-model build/fvp-model-x86.exe
python tests/wmv_uhd_diff.py @games --jobs 2 --also-model build/fvp-model-x86.exe
python tests/wmv_gpu.py --also-model build/fvp-model-x86.exe
python tests/wmv_stream_gpu.py --also-model build/fvp-model-x86.exe
python tests/voice_diff.py @games --jobs 2 --also-model build/fvp-model-x86.exe
python tests/codepage_diff.py @games --also-model build/fvp-model-x86.exe --system
python tests/catalog_diff.py @games --also-model build/fvp-model-x86.exe --system
python tests/font_diff.py @games --also-model build/fvp-model-x86.exe
python tests/text_stage_diff.py @games --also-model build/fvp-model-x86.exe
```

最后三项使用 Windows GDI。代码页对照的 `--system` 选项另外调用 Windows 的前导字节函数。默认核对同机的原版与模型，另加 `--strict` 会比较库中记录的字体和数值。要重建文字上传记录还需提供[两组显卡日志](experiments.md#文字显卡对照)。

在 `tests/thread_pair_diff.py` 或 `tests/route_diff.py` 后加 `--references 本篇参考.chb Finale参考.chb` 可额外比对两份已登记摘要的本地文件。省略该参数仍可逐作复核 EXE 的脚本选择和三份自制脚本。成对对照写入记录时需要两种架构和两份引用文件。

静态扫描和普通离线回归只需要 Python 标准库。Capstone 用于函数索引，Unicorn 用于原版片段对照。传入全部七组目录并加 `--write` 才会更新各自负责的数据库记录。修改结构、注册或指令清单后，用 `python tools/generate.py --write` 重建头文件，再重新编译和测试。不带 `--write` 的生成器仅核对差异。确认七个样本的行为和语义表一致后，运行 `python tools/progress.py --write` 同步进度表与离线页面数据，再生成查看器。模块估计来自 [scope.json](db/scope.json)，需人工复核。

[原版片段执行器](tools/oracle.py)使用隔离的 32 位内存。只将代码节映成可执行，未启动游戏进程或执行 PE 入口。登记阶段观察调用实参，代替实际分配。绑定阶段保留原版名称查找、参数比较和写表代码，用确定的 ASCII 顺序替代系统排序。常规脚本测试从已在内存中的原创 HCB 开始。另有[选文件测试](tools/script_oracle.py)从文件枚举开始，操作内存中的文件名和内容。[资源对照](tools/resources_oracle.py)提供原创 BIN 和散文件的只读内存句柄，保留原版索引查找、解压和图像上传代码。字体目录、分配器、GPU 对象和适配器枚举由测试夹具提供。常规文字对照在 GDI 接口提供合成度量与黑白位图，原版完整执行所测文字流的排版、图像外字和分帧更新。两个独立的字形函数直接使用合成掩模、颜色和缓冲进行比对。

[声音](tools/sound_oracle.py)和[影片](tools/movie_oracle.py)使用内存端点。声音输入是原创静音 PCM 以及测试代码生成的 Vorbis 静音流和测量信号，影片输入是测试程序生成的 RGB24 样本及到达和结束事件。另有[无声 WMV3 测试片](tests/wmv_fixture.cpp)，Windows 上用 Media Foundation 编码并用 DirectShow 解码。显卡实验可加 `--strict` 对照本机记录，不同系统滤镜可能影响解码像素。

每个构建对照 256 个模式字节、8 组显示列表、8 组文字缓冲边界、6 种调用表输入、101 组脚本轨迹共 22,469 步，另有 25 组字形。逐步比较 PC、SP、BP、暂停位、结果寄存器、有效栈、前 8 个全局槽及选定的调用后字段。nil 和 true 的无意义负载按 0 表示。调度样例另外检查线程号、状态位、等待值和 208 份帧末摘要，摘要不计入步数。没有逐字节比较整个引擎内存。

[原版存档测试](tools/save_oracle.py)在内存里模拟菜单和槽文件。实际执行原版快照写入和恢复时，另对照[31 段](db/save_layout.json)的边界及定长段大小。不访问用户存档或调用真实系统写入。

`tools/images.py` 还需要原始图包。`tools/cg_path.py` 只做静态解析。渲染对照使用[原创输入](tests/render_cases.py)，模拟 Direct3D 接口并记录原版请求。[逐条比较](tests/render_diff.py)按 float32 位模式核对 XY 和 UV，包含[旋转、投影和雪花](renderer.md#旋转的单位与运算顺序)。离线摘要另将 XY 量化到 1/64 像素，便于跨编译器回归。完整复核见[显卡和副本测试](experiments.md#显卡重放与原引擎副本)。

### 可选的页面和 Studio 交叉检查

用本机 Chromium 系浏览器的路径运行页面检查。测试会新建临时用户配置。

```powershell
$browser = Read-Host '浏览器程序路径'
python tests/viewer_smoke.py $browser
```

对照 [Studio 1.00 的 coverage.h](https://github.com/NovaJack-debug/FVP-Studio/blob/1.00/native/coverage.h) 时，把头文件所在目录传给编译器。需要 Node.js。该实验只计算黑白二值、相邻格透明时的 Alpha 采样，穷举全部 65,536 种排列。

```powershell
$include = Read-Host 'Studio 1.00 的 native 目录'
zig c++ -std=c++17 -O2 -I $include tests/coverage_ref.cpp -o build/coverage-ref.exe
node tests/coverage.mjs .\build\coverage-ref.exe
```
