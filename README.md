# FVP 工坊 · 原版引擎研究

[工具与源码](https://github.com/NovaJack-debug/FVP-Studio/tree/main) · [1.00 正式版](https://github.com/NovaJack-debug/FVP-Studio/releases/tag/1.00) · [复现实验](experiments.md)

这里整理 FAVORITE 原版 FVP HD 引擎的逆向分析、格式笔记和实测结果。只讨论能够对照代码或实验的结论。主分支维护工具，这个分支单独维护研究资料，引用的工具实现固定在 `1.00` 标签。

## 试用独立运行器

在 Windows 上[编译模型并生成自制脚本](verification.md)后，双击 [FVP-4K.cmd](FVP-4K.cmd)。拖动橙色分隔线，比较同一图案的两种素材精度。按空格切换整个画面，F5 和 F9 在内存中保存和恢复分隔位置。详见[交互测试与复现](player.md)。该示例不需要原版程序和游戏数据。

## 原版渲染器能输出 4K 吗

**可以。** 七个构建在 Studio 扩展的 4K 画布上，都把一张 3840×2160 原创测试卡逐像素送到了同尺寸窗口后缓冲。旧剧本保留 1080p 坐标也能在绘制阶段保留 4K 图的单像素细节。实测显示器为 2560×1600，无边框全屏实际输出区为 2560×1440，实体 4K 屏尚待验证。

[渲染器还原与实测](renderer.md)说明从脚本到 `Present` 的路径、旧坐标合成的半像素误差及遮罩回传问题。两项修复均为研究分支的可选实验。正式版 1.00 保持原样。

[五种输出方式的文字对照](text.md#旧坐标与高清输出)使用同一段原创脚本。保留 1080p 坐标时，双倍取样加末次绘制校正，在研究程序中与 4K 等尺寸呈现逐点一致。

[4K 影片实验](wmv.md)把无声 WMV3 色带解码成 RGB24。独立播放器在两种坐标下各回读九张 4K 图，逐像素相同。七作的原版接收器也分别核对了七次完整 4K 上传。

[遮罩转场的 19 帧对照](masks.md)用两种 1080p 灰度图检查上一帧的保存、透明度与显卡采样。校正后的 4K 场景在硬切、渐变和两次切换边界均与参考像素一致。

[旋转的单位与运算顺序](renderer.md#旋转的单位与运算顺序)解释为什么 `900` 对应 45°。七作各验证全部 65,536 个角度，两种架构的模型按原版 32 位运算顺序输出顶点。

[旋转与读档](rotation.md)展示为何在 45° 存档会在 52.65° 继续。恢复首帧与原进度同一时刻的 4K 位图相同。可选 `--uhd-preview` 让旧坐标下的存档缩略图沿用 4K 缩放步骤，8 次回读的像素差异由 1,818 降到 0。

[换图与透明度](graphics.md)追踪同一张图在两个图层上的变化。实测 14 帧局部更新与 65,536 组透明度，区分 EXE 计算的色块颜色和显卡混色。

[独立渲染器](presenter.md)可以直接读取原创 HCB 和挂载的图像，在 Windows 隐藏窗口绘制，导出选定的一帧。两种架构各回读 1,182 帧，其中 151 帧为 4K 后缓冲。

[读档后的第一轮](idle.md)解释为什么按键已经入队，脚本却还读不到新状态。可在内存里重放读档、切换窗口、重绘和计时，逐项核对文字与图像上传。

[文字、图片与读档同帧对照](mixed.md)记录七作 EXE 中的真实申请、写入和释放顺序。[一像素测试图](plate.md)用同一份脚本比较三种 4K 输出，附离线放大镜生成方法。

## 还原进度

[按模块查看完成度、剩余项目和高频缺口](progress.md) · [机器可读进度](db/progress.json) · [连续九帧实验](runtime.md)

工程目标是独立运行七作，并正确处理画面、输入和存读档。进度表分别给出模块估计、已验证的接口数、静态脚本覆盖和待做清单。接口有样例只说明选定路径通过对照。

[存读档实测](save.md)使用每作 22 份原创快照核对 31 段数据。连续八帧 [4K 读档实验](renderer.md#存档预览与主画面)区分上一帧的缩略图与帧末保存的运动进度。[读档后换图](save.md#读档时的纹理)对比旧档没记录的图像和局部表情分别如何处理。[读档过场](renderer.md#读档时的两段黑幕)另有八次呈现，可对照黑幕透明度与场景坐标。

## 可运行的原版引擎模型

从[代码导读](engine.md)或[构建与复核](verification.md)开始。C++17 模型包含 HCB 绑定、32 槽协作调度、输入和计时、BIN 查找与解压、图层树、运动曲线、局部帧、雪花、文字排版、外字、注音、显示等待、字形合成、Vorbis 流式补充、声音控制、口型、影片事件、WMV3 流式解码、RGB24 连续绘制与二进制存读档。可运行原创小剧本，连续导出渲染命令或通过 D3D9 绘制实际画面。完整游戏运行仍需要原引擎。

| 想做什么 | 入口 |
| --- | --- |
| 对照两份脚本的线程目标 | [三处偏移](threads.md#对应脚本中的三个位置) · [C++ 对照](engine/thread_pair.hpp) · [EXE 选文件实测](tools/script_oracle.py) · [结果](db/thread_pairs.json) |
| 查明启动点来自哪个线程 | [调用来源](routes.md) · [原版初始化循环](tools/route_oracle.py) · [598 处汇总](db/thread_routes.json) |
| 比较主入口、线程入口和实际运行顺序 | [线程调用图](threads.md) · [双读取器验证](tests/thread_diff.py) · [七作统计](db/threads.json) |
| 追踪表、字符串和函数返回后留在栈上的数据 | [引用与栈](pools.md) · [逐步核验](tests/pool_diff.py) · [七作记录](db/pools.json) |
| 检查 HCB 末尾的第二张表 | [格式与限制](declarations.md) · [原版对照](tools/declaration_oracle.py) · [核验统计](db/declarations.json) |
| 在真实窗口中操作 HCB | [运行说明](player.md) · [窗口宿主](engine/player.cpp) · [七作对照](db/slider.json) · [显卡回放](db/player.json) |
| 运行自己的原创场景、导出 BMP | [用法与限制](presenter.md) · [模型绘制](engine/d3d9_presenter.cpp) · [实际输出](db/presenter.json) · [长循环](db/cycles.json) |
| 跟踪重载、调色、局部表情和透明度 | [换图实验](graphics.md) · [纹理更新](engine/graph_updates.hpp) · [混色参考](engine/blend.hpp) · [逐帧数据](db/graph_render.json) |
| 跟踪遮罩读入、缩略图与转场 | [遮罩与颜色](masks.md) · [平面实现](engine/mask.hpp) · [逐帧回读](db/masks.json) |
| 从图层、投影和纹理追到后缓冲 | [渲染器](engine/renderer.hpp) · [渲染记录](db/renderer.json) · [显卡实测](db/hardware.json) |
| 看窗口切换、设备中断与重置重试 | [处理顺序](renderer.md#切换窗口与设备恢复) · [C++ 模型](engine/device.hpp) · [原版对照](tools/device_oracle.py) |
| 看全屏生效时机、后台暂停和重绘 | [消息循环](window.md) · [C++ 模型](engine/window_pump.hpp) · [原版对照](tools/window_oracle.py) · [逐轮记录](db/window.json) |
| 从资源名追到压缩图和纹理 | [读取顺序](formats.md#从脚本名到纹理) · [挂载及索引](engine/resources.hpp) · [解压](engine/inflate.hpp) · [原版对照](tools/resources_oracle.py) |
| 看原剧本如何安排 CG | [投影参数](db/cg_path.json) · [七作图头](db/images.json) · [原创测试卡](tests/pattern.py) |
| 看脚本如何从调用进入原版处理函数 | [单步解释器](engine/context.hpp) · [调度器](engine/vm.hpp) · [原创示例](tests/demo.fvas) · [执行轨迹格式](db/trace.json) |
| 从菜单追到读档后的线程恢复 | [存读档](save.md) · [31 段布局](db/save_layout.json) · [虚拟槽位](engine/save.hpp) · [原版对照](tools/save_oracle.py) |
| 逐帧比较存档、换色、读档和重绘 | [启动与读档](sessions.md) · [原版窗口对照](tests/session_diff.py) · [4K 全帧核验](tests/session_gpu.py) |
| 查询系统变量在 EXE 和 HCB 中的用途，比较重启前后的对象编号 | [位置和示例](cells.md) · [静态查询](tools/system_access.py) · [七作对照](db/system_cells.json) |
| 比较普通读档与重启后的变量、字体、窗口模式 | [系统文件与启动顺序](settings.md) · [C++ 模型](engine/settings.hpp) · [原版对照](tools/settings_oracle.py) · [七作数据](db/settings.json) |
| 比较模型与原版生成的存档 | [二进制字段](engine/slot_file.hpp) · [编码和解码](engine/slot_vm.hpp) · [资源恢复](engine/slot_state.hpp) · [对照结果](db/slots.json) |
| 查一个地址、结构字段或调用编号 | [查询工具](tools/read.py) · [函数](db/functions.json) · [指令](db/opcodes.json) · [系统调用](db/syscalls.json) |
| 接着写 C++ 或分析工具 | [32 位布局](engine/layout.hpp) · [结构库](db/structures.json) · [全局量](db/globals.json) · [行为说明](db/semantics.json) |
| 查看字体筛选、内置名和双字节编码 | [选字与重绘](text.md#字体列表与重绘) · [C++ 模型](engine/font_catalog.hpp) · [回调记录](db/catalog.json) · [代码页分组](db/codepages.json) |
| 复查原版显示和文字处理 | [文字流程](text.md) · [排版与等待](engine/typeset.hpp) · [外字](engine/gaiji.hpp) · [图层和文字](engine/display.hpp) · [字形计算](engine/glyph.hpp) · [字形对照测试](tests/glyphs.py) |
| 对比 GDI 字宽、换行、纹理上传和 4K 输出 | [文字实测](text.md#系统字体与纹理上传) · [五种字体](db/fonts.json) · [八帧回读](db/textures.json) · [旧坐标适配](engine/hd_scene.hpp) |
| 查看解码样本、长短块和舍入 | [逐样本对照](signals.md) · [原版观测](tools/signal_oracle.py) · [32 组记录](db/signals.json) |
| 查看 4K 解码帧和跳帧 | [复现步骤](wmv.md) · [原版格式与计时](db/wmv.json) · [七作 4K 帧](db/wmv_uhd.json) · [显卡与内存](db/wmv_stream_gpu.json) |
| 对照第一张影片样本、重绘和 4K 后缓冲 | [影片与窗口](films.md) · [原版实测](db/films.json) · [显卡回读](db/film_gpu.json) |
| 查看同槽换源和四路声音 | [多路声音](voices.md) · [共享原版实例](tools/voices_oracle.py) · [脚本与输出](db/voices.json) |
| 看 Ogg 循环与自然停止 | [游标实验](streams.md) · [C++ 模型](engine/stream.cpp) · [原版对照](tools/stream_oracle.py) · [逐步记录](db/streams.json) |
| 查看声音别名、口型、渐变和影片查询 | [音视频实验](media.md) · [声音](engine/sound.hpp) · [口型](engine/lips.hpp) · [影片](engine/movie.hpp) |
| 追踪输入、动画、局部纹理与雪花 | [输入与计时](engine/controls.hpp) · [运动](engine/motion.hpp) · [图像](engine/graph.hpp) · [局部帧](engine/parts.hpp) · [雪花](engine/snow.hpp) |
| 交互查看还原进度、九帧轨迹、逐列文字显示、媒体状态、掩模、换图和透明度实验 | 按[构建步骤](verification.md)生成并打开 `build/FVP-Engine-Research.html` |

七个[固定构建](db/profiles.json)的 EXE 共用一套已定位入口。静态扫描覆盖 6,018,404 条脚本指令。使用原创输入对照原版 x86 指令，40 种指令与 149 个注册名都有行为样例，其中 4 个名称共用一个空实现。具体步数和调用名覆盖见[动态对照](progress.md)，另有 175 组字形、221,347 条规范化渲染记录、161 轮设备状态对照及 1,673 轮窗口循环。实验记录还包括 22 组双架构显卡重放、[启动校准的白点实验](renderer.md#启动时如何校准半像素)和 129 次独立副本运行。

**兼容提示**　七作整数实测 `0x25` 为 ≥，`0x27` 为 ≤。Studio 1.00 的助记符依次为 `le`、`ge`。[对照表](engine.md#两个容易写反的比较符)区分了两套名称。

## 从一个问题开始

| 问题 | 笔记 |
| --- | --- |
| 原作的 `0x0E` 到底多大？扩展 `0x10` 能否直接让原剧本变成 4K？ | [分辨率表、坐标与 D3D9 合成](resolution.md) |
| 字形在哪一步失去细节？历史区为什么容易超预算？ | [掩模、注音与按需纹理](text.md) |
| HCB 改长一句话以后，要重新计算哪些位置？如何只读检查 BIN 内图片尺寸？ | [脚本、BIN 与 NVSG](formats.md) |
| 如何区分逻辑画布、内部合成和实际输出？哪些结论还需要复测？ | [复现步骤和证据范围](experiments.md) |

## 适用范围

当前结论对应 [1.00 中列明摘要的七个 x86 构建](https://github.com/NovaJack-debug/FVP-Studio/blob/1.00/src/Engine.cs)。同名游戏的其他发行版本可能采用不同布局。文中的“原版”指所测 FVP HD 可执行程序，“扩展”指 Studio 在独立副本内增加的行为。RFVP 属于另一套实现。

欢迎通过 [Issues](https://github.com/NovaJack-debug/FVP-Studio/issues) 提供可复核的观察。建议附上游戏版本、EXE 摘要、系统缩放、目标场景尺寸、后缓冲尺寸和最小原创测试用例。请去除个人路径，不要上传游戏程序、商业脚本、图片、音频或存档。此分支中的原创说明与工具按 [MIT](LICENSE) 发布。第三方 [stb_vorbis](third_party/stb_vorbis.c) 保留原文件所附的许可条款。[Xiph.Org 逆变换适配](third_party/xiph-mdct/README.md)遵循 [BSD 许可](third_party/xiph-mdct/COPYING)，分发二进制时请一并保留许可全文。
