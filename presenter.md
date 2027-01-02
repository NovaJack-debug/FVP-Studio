# 从原创脚本直接画到 D3D9

[研究首页](README.md) · [构建说明](verification.md) · [显示实现](engine/d3d9_presenter.cpp) · [输出字段](db/present_trace.json) · [回读记录](db/presenter.json)

**独立模型可以把自制 HCB 和图片绘制到实际后缓冲。** 同一套命令行可输出绘制轨迹、显卡回读指标或指定帧的位图。这个模式只创建隐藏窗口，使用输入文件给出的时间、按键与指针位置。实验不改变系统显示模式、音量或玩家存档。

[一像素条纹与放射纹](plate.md)适合检查同一脚本的三种 4K 呈现方式。

## 先试一帧

在 Windows 上准备 D3D9 硬件设备，按[构建说明](verification.md#从源码生成)生成程序，或解压本地研究包。在项目目录运行下面的 PowerShell 命令。示例只使用仓库自己的测试资源。

```powershell
python tests/fixtures.py
Get-Content build/tiles.frames | build/fvp-model.exe sequence build/tiles.hcb 3840x2160 align-2x --bin art build/tiles.bin --d3d9
python tools/capture.py 6 build/frame06.bmp build/tiles.hcb 3840x2160 align-2x --bin art build/tiles.bin
```

第一组输出共 14 行。每行代表一次呈现。位图工具将第 6 次呈现的实际后缓冲写入新文件。画面大部分为黑色，请放大右下角 (3776, 2126) 附近，可以检查跨四块纹理的局部变化。另一个例子使用铺满画面的高频条纹。

```powershell
python tools/capture.py 14 build/transition.bmp build/masks.hcb 3840x2160 align-2x --bin art build/masks.bin
python tools/capture.py 4 build/text.bmp build/font-stage.hcb 3840x2160 align-2x
python tools/capture.py --scene 1 build/alpha.bmp build/alpha.hcb 640x480 --loose art/ramp build/alpha.nvsg
```

[导出工具](tools/capture.py)默认读取脚本旁的同名 `.frames`，可在序号之前传入 `--frames 文件` 或用 `--scene` 跑一次脚本。输出文件必须是新建的 `.bmp`。模型本身通过 `--d3d9 --bmp=N` 把二进制送到标准输出。使用管道接收，避免把二进制交给按文本处理的重定向。格式为自上而下的 32 位 BGRA，第四字节统一为 255。

## 怎样读取结果

| 结果 | 含义 |
| --- | --- |
| `sweep`、`frame` | 从 1 开始的脚本轮次与呈现序号。读档时一个轮次能多次呈现。导出按后者编号 |
| `scene`、`back` | 场景有效区与设备实际后缓冲的宽、高。4096² 的纹理可只使用 3840×2160 |
| `different` | 宽高相等时，逐个比较场景与后缓冲的 RGB，给出不同的像素数。尺寸不同时返回 null |
| `scene_rgb32`、`back_rgb32` | 按行对 B、G、R 三个字节做 FNV-1a 32 位校验，忽略行尾和第四通道。跨次运行可快速对照，校验值相同本身不能证明所有像素一致 |
| `previews`、`preview_rgb32` | 本次缩略图读取数和最近一次的 RGB 校验值。拍摄存档预览时，模型把实际读回的像素交给虚拟存档 |
| `edits`、`text` | 距上一次呈现的图像操作数、文字表面写入数。文字清空算一次，释放不计入写入。无过场读档在上一帧呈现之后写入的部分并到下一行 |
| `textures`、`texture_bytes`、`peak_bytes` | 回收临时目标后仍由模型跟踪的纹理数、估算字节数和累计峰值。每张按宽 × 高 × 4 计。交换链、额外回读表面、驱动缓存和显存对齐另计 |
| `resets` | 此次运行以来累计成功的窗口模式重置次数 |

`align-2x` 只用于 1920×1080 逻辑场景与 3840×2160 输出。图层顶点在投影后加倍，文字使用高分辨率掩模，转场只放大遮罩的灰度阈值。最后一次贴图校正像素中心。`fit-2x` 可作保留末次偏差的对照。4K 自制脚本使用 `studio` 读取扩展模式，每个样例的画布由脚本选择。仅传入显示器尺寸不能改变脚本的逻辑画布。

## 显示器上实际发生了什么

[脚本执行入口](engine/main.cpp)在调用 `Vm::finishFrame` 前交付本轮画面。在读档动画中，每一次呈现都立即读取当时的图像槽和可见文字，随后才推进下一步。省略动画时，读档产生的纹理变动仍会在主画面呈现后处理。

1. 按[命令流](engine/renderer.hpp)建立场景、历史纹理和辅助纹理。创建窗口时不激活、不显示。每次实际重置前解绑并释放默认池引用，托管的图片保留。
2. 在脚本指定的顺序应用[图片变动](engine/graph_updates.hpp)、遮罩和缩略图回读。文字按[脚本顺序](mixed.md)清空或上传改变的矩形，未变化的列可以直接沿用。
3. 由[固定功能管线](engine/d3d9_common.hpp)设置视口、过滤、混合与顶点格式。场景依照原版请求复制到后缓冲或画最后一块四边形。
4. 在 `EndScene` 后、`Present` 前回读。可在[表面实现](engine/surface_view.hpp)核对按行读像素和位图布局。成功呈现后，再按命令复制历史画面。

桌面分辨率为 2560×1600。此处的 4K 指驱动实际提供的 3840×2160 后缓冲。显示器没有显示这个隐藏窗口。物理 4K 全屏仍待验证。

## 连续换图与设备重置

[脚本](tests/cycle_cases.py)把一张 261×9 的底图放在右下角，它跨两块纹理。另一槽反复装入新图片、调色、换图、释放。每 32 帧切换一次 640×480 和 960×720 输出，最后释放底图。小画布使每次都能检查完整图像。

| 检查 | 数据 |
| --- | --- |
| 七个 EXE 各自的[原版指令对照](db/cycles.json) | 1,025 帧、32 次重置、513 次读图、64,964 条记录，341,852,160 字节纹理测试区 |
| 图像槽 | 分配和释放各 514 块，同时最多 3 块。仿真分配器有 511 次复用地址 |
| 两种架构各自的独立设备运行 | 场景校验值与独立公式逐帧吻合。常驻底图和当前图片同时使用时共 8 张纹理，释放后回到 5 张内部纹理 |
| 跟踪的纹理字节 | 峰值 9,240,576，结束 8,454,144。差值等于 3 × 256 × 256 × 4 |

另有 8 帧窗口实验，4 次重置。内部一直绘制 3840×2160。第 7、8 帧场景相同，输出分别为 2560×1440 和 3840×2160。窗口缩小时正常缩放，同尺寸输出时不同像素数为零。离线页的「4K 渲染实测」可以切换这些记录。

## 复核显卡和原版的边界

[独立模型测试](tests/presenter_diff.py)在 x86、x64 各回读 1,182 帧，其中 151 帧的后缓冲是 4K。另各导出 6 张位图，核对局部帧更新、透明度表、RGB24 影片样本的上下方向，以及三次读档预览的实际像素。位图摘要只覆盖 54 字节头之后的像素。单独的[固定探针](engine/d3d9_probe.cpp)提供图案和对照路径。两者共享底层绘制调用。原版 X86 对照在隔离环境执行 EXE 指令，设备接口只记录参数。

```powershell
python tests/presenter_diff.py --also-model build/fvp-model-x86.exe --system --strict
Get-Content build/cycle.frames | build/fvp-model.exe sequence build/cycle.hcb 960x720 --bin art build/cycle.bin --d3d9
```

`--system` 增加已测系统字体，省略可跳过这套输入。`--strict` 还会比对整套指标的摘要。显卡驱动和字体版本都可能改变结果。持有[固定样本](verification.md#持有相同样本时重新对照)时另跑 `python tests/cycle_diff.py @games --also-model build/fvp-model-x86.exe --jobs 4`。

独立模型支持挂载自制文件。缺图时仅用于命令预测的尺寸参数不可用于显卡绘制。影片支持 `movie-sample` 合成图案、[显式挂载 RGB24 帧](films.md)和[本地 WMV3 视频解码](wmv.md)。设备采用窗口模式，拒绝独占请求，计时和输入来自样例。当前未覆盖实机长时间失焦、运行中驱动丢失、跨设备误差和完整游戏流程。
