# 原版 FVP HD 可执行模型

[研究首页](README.md) · [构建与复核](verification.md) · [原版显示](resolution.md) · [字形](text.md)

该模型给每个已确认的行为一个可读的名字、一段可执行代码和一份对照记录。原生类型名和大部分函数名由研究者命名。系统调用的字符串取自接口声明。没有恢复原开发者的变量名、注释和工程配置。

## 先读一条完整路径

以 `PrimSetXY(7, 960, 540)` 为例。可以在[原创示例](tests/demo.fvas)中找到这次调用。地址统一为相对 EXE 映像基址的 RVA，七个样本的首选映像基址均为 `0x00400000`。HCB 的入口、调用和跳转则是脚本自己的文件偏移。

1. `Engine::Initialize` 在 RVA `0x40E60` 建立资源池，依次调用原生注册、脚本载入、指令分发表初始化和线程初始化。引擎里有 32 个线程槽。模型为每个槽维护独立栈、状态和程序计数器。
2. `Engine::RegisterBuiltins` 从 `0x3F8D0` 开始，登记 149 个名称。第 91 项为 `PrimSetXY`，参数数为 3，处理入口是 `0x3BFA0`。本文全用从 0 开始的下标。
3. `Engine::LoadHcb` 从 `0x38EB0` 开始，先[枚举并读取脚本](threads.md#原版-exe-实测)，绑定循环在 `0x390A7`。按名称查找、比较参数个数、按读到的次序追加指针。七作原脚本给它的编号是 90，原创示例给它的编号是 1。两个编号最终都指向同一入口。见 [resolve](engine/program.hpp) 与 [Reference.bind](tools/oracle.py)。
4. 线程在 `0x454B0` 取出指令字节并递增 PC。`0x03` 进入 `0x45940`，从脚本读取两个字节的编号，取 `Engine.imports.items[id]`。实参从 `stack[sp - arity]` 开始，调用后弹出实参。
5. 处理函数将图层编号限制在 1 到 4095。第 7 项的起点为 `Engine + 0x61DD64 + 7 × 0x34`。整数 x、y 的低 16 位分别写到这项的 `+0x14`、`+0x16`，然后对 `+0x06` 按位或 `0x40`。传入 nil 可以保留对应分量。见 [Display::setPrimitive](engine/display.hpp)。
6. [图层树](engine/display.hpp)从根组按顺序走访，累计父组偏移。`PrimGroupIn`、`PrimGroupOut`、`PrimGroupMove` 改变父子关系或绘制顺序。`0x40` 表示状态有更新，投影单独使用 `0x04`。若启用 `PrimSetZ`，位置还取决于相机和深度。
7. [渲染器](engine/renderer.hpp)对可见的纹理逐块裁剪，计算四个顶点、颜色和 UV，再按目标窗口选择矩形复制或最后一次绘制。`scene` 运行到首次 `ThreadNext`，从命令行提供图像槽的尺寸或原始 NVSG 测试图。`sequence` 可用同一个设备状态逐帧绘制，参见[九帧实验](runtime.md)。详见[4K 渲染实测](renderer.md)。

### 为什么有 149 个名称、148 个脚本声明和 146 个地址

七个脚本都没有声明 `BREAKPOINT`。它与 `MenuMessSkip`、`SysAtSkipName`、`TitleMenu` 共享 `0x37950`，该入口直接返回。即使入口相同，参数个数仍取决于登记记录。脚本调用编号也不能用登记顺序推算。测试覆盖完整倒序、重复声明、零声明、未知名称和参数数不符。

## 虚拟机

[线程解释器](engine/context.hpp)按步运行，[调度器](engine/vm.hpp)逐帧处理输入与挂起。[值运算](engine/value.hpp)说明标记、负载、引用及表行为。[layout.hpp](engine/layout.hpp)由字段库生成，只用 32 位整数表示原版指针。带 `Prefix` 的类型只定义已经确认的前缀。模型运行时独立管理内存，允许在 64 位主机上验证这些布局。

| 字段 | 已观察的行为 |
| --- | --- |
| `Thread + 0x008` | 256 个 8 字节栈槽。帧头也占据一个槽。 |
| `Thread + 0x808 / 0x80C` | 运行和等待状态位，剩余时间或信号编号。 |
| `Thread + 0x810` | 当前轮执行结束标志。示例中的 ThreadNext 会触发它。 |
| `Thread + 0x814` | 结果寄存器。result 取走值后清空标签。 |
| `Thread + 0x81C / 0x820 / 0x824` | PC 为下一条脚本指令，SP 为下一个空槽，BP 为首个局部变量。 |
| `Thread + 0x828 / 0x928` | 本线程计入的字符串和表引用。字符串 128 项、表 256 项，每项 16 位。模型也在共享池维护总数，停止活动槽时按两组记录抵消计数。 |

[引用与栈的逐步对照](pools.md)记录了递归释放、表号复用、移动后保留的原始字和输入事件所用的返回槽偏移。`schedule --references` 可以输出这些数字。

`call` 先在下一个空槽写入原 BP 和返回 PC，SP 保持不动。被调用函数的 `init` 补上参数数和局部变量数，随后推进 SP、设置 BP、填入 nil。因而 `local -1` 是帧头，`local -2` 才是最后一个实参。直接作为线程入口启动时，原版会先为声明的参数补 nil。另见[跨两份脚本按指令序号定位线程函数](threads.md#对应脚本中的三个位置)。

值槽首字节为标签，后四字节为负载。标签 0 到 6 对应 nil、true、有符号整数、单精度浮点、脚本字面量偏移、动态字符串编号和表编号。标签为 nil 才触发 `jz`，整数 0、浮点 0 和空字串均不会触发。脚本表使用整数键。原版查找缺失时留下最后一次二分探测的下标，并在该处插入。按 4、−15、22 顺序写入后，实测内部顺序为 −15、22、4。模型保留了这个行为。

### 两个容易写反的比较符

| 字节 | 原版操作 | 以 0、1、2 为左值，右值固定为 1 | 本模型 | Studio 1.00 |
| --- | --- | --- | --- | --- |
| `0x24` | 大于 | 假、假、真 | gt | gt |
| `0x25` | 小于取反 | 假、真、真 | ge | le |
| `0x26` | 小于 | 真、假、假 | lt | lt |
| `0x27` | 大于取反 | 真、真、假 | le | ge |

这里的真、假分别为标签 1、0。原版使用三张 7 × 7 的类型分派表。不能把这组整数示例扩展成所有类型都遵循普通数学比较。比如 `1` 和 `1.0` 在等值测试中标签不同，结果为 nil。已有 FVAS 使用相同版本原样往返会保留字节。编辑旧版助记符时先看目标字节。[opcodes.json](db/opcodes.json) 同时保留两套名称。

## 文字和显示

* 原始 `GameMode` 是有符号字节。有效范围为 0 到 15，其他字节回到第 0 项。模拟显示枚举和全屏请求见[分辨率记录](resolution.md)。
* `TextSize` 两项分开检查。正文 12 到 64，注音 8 到 32。示例先写 42、18，再写 84、36，原版保留第一组。给超界值时不会自动改成 64、32。
* `TextBuff` 会给负值或非整数分量使用 8，内部缓冲建立函数对任一边大于 1024 的情况进入错误分支。零尺寸通过这处比较，能否成功创建纹理仍取决于后续设备逻辑。
* 部分已读判断以字面量的文件偏移为键。把同一偏移传给 `TextPrint` 两次，第一次返回 true，第二次为 nil。重复文字位于不同偏移时分别计数。生成新 HCB 时，这也影响既有已读记录的对应关系。
* [同帧更新](mixed.md)保留 `TextBuff` 当下的申请与两次清空。文字和普通图片的更新按脚本调用交错。输出的 `slot` 从 4096 到 4127 表示文字槽 0 到 31。
* [纹理更新](engine/graph_updates.hpp)与遮罩、缩略图共用一个按脚本调用顺序排列的队列。`sequence --graph-updates` 可查看槽位、代次与修改范围。[换图实验](graphics.md)也覆盖 `PrimSetTile` 编号 −1 从系统变量取色的路径。
* [mask.hpp](engine/mask.hpp)装载 NVSG 类型 3。脚本触发的遮罩和缩略图在同一个队列里按调用顺序读回。[转场验证](masks.md)包括双次捕获和两次转场之间拍摄存档缩略图。
* [glyph.hpp](engine/glyph.hpp)重写了掩模降采样和逻辑像素混色。两段函数分别独立对照。文字图层可以按已有纹理的几何信息提交。[文字排版](text.md)已覆盖注音、外字、换行及分帧显示，Windows 可选用 [GDI](engine/system_font.cpp)。[可见文字层](engine/text_layer.hpp)按实际上传的列更新，[双倍适配](engine/hd_scene.hpp)调整场景、文字纹理尺寸与更新矩形，保留逻辑坐标。

## 如何复用数据库

| 文件 | 稳定的连接字段 |
| --- | --- |
| [profiles](db/profiles.json) 与 [samples](db/samples.json) | 用 id 查样本。摘要对应所测文件，静态次数按脚本位置统计。 |
| [syscalls](db/syscalls.json) | `name` 是原生名称，`registration` 是登记下标，`script_id` 只适用于七个参考脚本。空值表示未声明。 |
| [opcodes](db/opcodes.json) | `opcode` 是原始字节。`width` 为空时按 2 加长度字节的值前进。 |
| [core](db/core.json) 与 [functions](db/functions.json) | 用 `rva` 或 `handler_rva` 关联入口。共享入口保留全部名字。 |
| [structures](db/structures.json) 与 [globals](db/globals.json) | 结构偏移相对于所属对象。全局量和证据地址按映像 RVA 记录。 |
| [semantics](db/semantics.json) 与 [verification](db/verification.json) | 指令名、注册名对应实现位置、说明、样例次数和轨迹摘要。 |
| [trace](db/trace.json) | 状态数组的列名。帧头用 7 作为导出标记，仅供轨迹阅读。 |
| [render_trace](db/render_trace.json) | `render` 与 `scene` 的输出约定。按 `calls` 每行首项查 `arguments`，使用 `vertices` 解释四边形的四个顶点。 |
| [presenter](db/presenter.json) | `tests` 按场景组织独立渲染器读回结果。每个 `digest` 覆盖完整的指标序列。位图摘要只计有效像素。 |
| [graph_render](db/graph_render.json) | `cases` 按三种画布给出图块操作和绘制次数，`gpu.timeline` 的 `patch` 是 `gpu.rgb24` 的零起始下标。`alpha` 单独统计透明度组合。 |
| [旋转线程](db/rotation.json) | 每帧的角度值与在途轨迹见 [layer_watch.hpp](engine/layer_watch.hpp)。[缩略图对照](db/preview_gpu.json)按脚本输入和取余后的实际角度分列。参见[读档时序](rotation.md)。 |
| [renderer](db/renderer.json) | `callsites[].rva` 对应函数索引间接调用的 `at`，`offset` 为 x86 COM 虚表字节偏移。`tests` 以场景名连接离线回归。 |
| [hardware](db/hardware.json) | `probe` 为显卡重放计数，`player` 为原引擎独立副本的分组结果，统计定义见[证据说明](renderer.md#怎样判断证据强度)。 |
| [images](db/images.json) 与 [cg_path](db/cg_path.json) | 用样本 id 连接图头计数与 HCB 投影参数。`hcb_offset` 可传给 `tools/read.py lift` 的 `--at`。 |

[进度表](progress.md)记录了已命名入口数。[函数索引](db/functions.json)列出每个位置的调用、跨段分支和间接跳转。地址用 JSON 十进制整数保存，查询工具和页面支持十六进制。原始符号缺失时使用描述性名称。静态遍历追踪选定入口和已核对的图层、转场和运动曲线分派表。间接目标、异常分支和函数边界仍可能不完整。

## 当前边界

* 指令覆盖指存在对照样例。已验证的注册名中包含 4 个空入口，其余实现也只承诺已测参数、返回值和字段。遇到未支持的系统调用会按名称报错。
* 原始脚本只用于结构扫描和接口核对。动态输入为自写程序和数学生成的掩模。基础回归使用简化的 ASCII 字符串比较、固定字体目录和预分配存储。另有[原版字体回调和代码页](text.md#字体列表与重绘)与实际 GDI 对照。多语言排序、浮点异常和资源耗尽路径未复现。
* [运行时模型](runtime.md)覆盖 32 槽轮询、文件查找、解压、像素处理和跨帧绘制。测试使用人工输入、固定的资源绑定和模拟时间。[声音与影片](media.md)覆盖声音槽、音量渐变、[Ogg 流与循环点](streams.md)、口型图层和播放事件。[连续影片](films.md)把独立上传和窗口重绘放到同一次执行内。[二进制存档](save.md)能恢复多线程、嵌套调用、表、计时器和移动中的图层。[影片解码](wmv.md)接入 Windows WMV3 视频流，复核原版接收格式、循环与定时上传。真实长流程互通、实际混音、音画同步、完整资源兼容性与独立运行七作仍待验证。显卡探针重放内置原创图案。另有[独立渲染器](presenter.md)直接消费模型按普通脚本生成的命令，可使用自备的原创输入。
