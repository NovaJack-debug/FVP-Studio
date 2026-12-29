# FVP 工坊 · 原版引擎研究

[工具与源码](https://github.com/NovaJack-debug/FVP-Studio/tree/main) · [1.00 正式版](https://github.com/NovaJack-debug/FVP-Studio/releases/tag/1.00) · [复现实验](experiments.md)

这里整理 FAVORITE 原版 FVP HD 引擎的逆向分析、格式笔记和实测结果。只讨论能够对照代码或实验的结论。主分支维护工具，这个分支单独维护研究资料，引用的工具实现固定在 `1.00` 标签。

## 可运行的原版引擎模型

从[代码导读](engine.md)或[构建与复核](verification.md)开始。第一版用 C++17 重写了 HCB 绑定、单线程虚拟机、部分图层和文字逻辑、字形合成及显示模式选择。它可以解释原创小剧本。完整游戏运行仍需要原引擎。

| 想做什么 | 入口 |
| --- | --- |
| 看脚本如何从调用进入原版处理函数 | [单步解释器](engine/vm.hpp) · [原创示例](tests/demo.fvas) · [执行轨迹格式](db/trace.json) |
| 查一个地址、结构字段或调用编号 | [查询工具](tools/read.py) · [函数](db/functions.json) · [指令](db/opcodes.json) · [系统调用](db/syscalls.json) |
| 接着写 C++ 或分析工具 | [32 位布局](engine/layout.hpp) · [结构库](db/structures.json) · [全局量](db/globals.json) · [行为说明](db/semantics.json) |
| 复查原版显示和文字处理 | [图层和文字](engine/display.hpp) · [字形计算](engine/glyph.hpp) · [字形对照测试](tests/glyphs.py) |
| 交互查看七作样本、执行示例和掩模实验 | 按[构建步骤](verification.md)生成并打开 `build/FVP-Engine-Research.html` |

七个[固定构建](db/profiles.json)的 EXE 共用一套已定位入口。静态扫描覆盖 6,018,404 条脚本指令。使用原创输入对照原版 x86 指令，共核对 54,418 步和 175 组字形。40 种指令均有测试，149 个原生注册名中有 46 个覆盖了选定行为，包含 4 个空实现。[测试记录](db/verification.json)列出每种指令和调用的样例次数。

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

欢迎通过 [Issues](https://github.com/NovaJack-debug/FVP-Studio/issues) 提供可复核的观察。建议附上游戏版本、EXE 摘要、系统缩放、目标场景尺寸、后缓冲尺寸和最小原创测试用例。请去除个人路径，不要上传游戏程序、商业脚本、图片、音频或存档。此分支中的原创说明与工具按 [MIT](LICENSE) 发布。
