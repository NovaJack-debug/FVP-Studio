# 构建与复核

[代码导读](engine.md) · [研究首页](README.md) · [数据摘要](db/verification.json)

## 直接看示例

本地试用包的 `build` 目录包含离线页面 `FVP-Engine-Research.html`、Windows x64 程序 `fvp-model.exe`、x86 程序 `fvp-model-x86.exe` 和原创示例 `demo.hcb`。解压后可以双击页面，不需要网络、游戏或服务器。从源码检出时，按下一节生成所需文件。模型是单独编译的主机程序。

* 在「逐步执行」里点「字号越界」。比较第 39 步和第 43 步，查看两次 TextSize 调用后的 size 和 rubySize。
* 在「画布与全屏」里选 0x0E 和「仅 4K」，再切换到「1080p 和 4K」。观察初始化请求的变化。
* 在「字形合成」里切换白色笔画的左右位置。每个逻辑像素只用一个平均值时，两种排列得到相同结果。
* 在「系统调用」中输入 `PrimSetXY` 或 `0x43BFA0`。点击处理入口进入函数索引。页面只含接口、结构、汇总数据和原创示例轨迹。

## 从源码生成

C++17 代码用标准库。Python 脚本需要 3.10 或更新版本。以下 PowerShell 命令在研究分支根目录执行。已用 Zig 0.14.1 的 C++ 编译器在 Windows x64 验证。

```powershell
New-Item -ItemType Directory -Force build | Out-Null
zig c++ -std=c++17 -O2 -mcpu=baseline -municode -s engine/main.cpp -o build/fvp-model.exe
python tests/fixtures.py
python tests/test_model.py
python tools/viewer.py
```

32 位版本使用 LLVM-MinGW 另行验证。两个程序读取同一份脚本，比较同一组预期结果。

```powershell
i686-w64-mingw32-clang++ -std=c++17 -O2 -municode -static -s engine/main.cpp -o build/fvp-model-x86.exe
python tests/test_model.py build/fvp-model-x86.exe
```

也提供了 CMake 配置。多配置生成器可能在 `build/Release` 下生成程序，此时可为查看器传入 `--model build/Release/fvp-model.exe`。单配置生成器的示例如下。

```powershell
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

也可以直接使用本地的 C++17 编译器。Windows 的入口为 `wmain`，MinGW 需要 `-municode`。其他平台的入口为 `main`，默认程序名为 `build/fvp-model`。下文的 `python` 指向本地解释器即可。

## 查接口、看伪代码和运行示例

```powershell
python tools/read.py lookup PrimSetXY
python tools/read.py lookup 0x445180
python tools/read.py lookup Thread.pc
python tools/read.py script build/demo.hcb --graph
python tools/read.py lift build/demo.hcb
python tools/read.py lift build/demo.hcb --at 0x7C --json
.\build\fvp-model.exe inspect build/demo.hcb
.\build\fvp-model.exe trace build/demo.hcb
.\build\fvp-model.exe display 0x0E 1920x1080 3840x2160
.\build\fvp-model.exe display 0x10 3840x2160
.\build\fvp-model.exe glyph 1100110011001100
```

* `lookup` 接受函数名、原生名称、结构名、结构字段、RVA 和首选 VA。`script --graph` 统计直接调用关系，尚未解析动态的线程入口。
* `lift` 默认读取入口函数，按下一个 init 划分线性范围。JSON 包含指令地址、操作数、基本块和直接后继。阅读版在基本块内合并压栈表达式，无法静态合并的部分保留 push、pop。文本只显示位置与字节长度。伪代码用于阅读，不能直接编译回原脚本。
* `inspect` 解析并静态校验普通 HCB，不执行剧情。商业样本的测试止于静态检查。带有外挂跳转区的翻译脚本可能需要先用 Studio 规范化。
* `trace` 在模型内解释脚本。每行输出一份 JSON 快照，字段见 [trace.json](db/trace.json)。示例走过 53 步，返回槽为 `[2,1500]`。遇到未支持的 API、缺失的参数、未知扩展或超过十万步时明确停止。建议用于小型自制程序。
* `display` 接收模式字节和模拟适配器列表。返回值中的 21、22 为 D3D9 格式编号。未调用本机显示驱动。
* `glyph` 接收按行排列的 16 个类别数字。0 透明，1 白色字面，2 蓝色描边，3 半透明黑色阴影。`glyph-batch` 为内部测试接口，按 [Probe.record](tests/glyphs.py) 接收数据。
* [demo.fvas](tests/demo.fvas) 是原创输入。本次本地 Studio 1.00 的 `FvpCli asm` 与 Python 夹具都生成 254 字节，SHA-256 为 `b91a3c6c37a1e8356866c995842ce264c41557df447dfcbe54342e8d1ca05aff`。Python 夹具只读取这个示例所用的 FVAS 子集。

## 验证层次

| 层次 | 检查内容 | 仍未证明的部分 |
| --- | --- | --- |
| [离线回归](tests/test_model.py) | 12 项检查。重跑原创脚本及字形用例，与已经比对过的规范化 JSON 摘要逐项核对。 | 离线运行不读取原版 EXE。 |
| [静态审计](tools/audit.py) | 先验证 EXE、HCB 和代码段 SHA-256，再提取注册、入口、模式表，扫描原脚本的指令边界和直接引用。 | 位置次数不代表实际执行次数。 |
| [函数索引](tools/flow.py) | 只追踪指定的 234 个入口，检查记录的证据地址为指令边界或直接目标。 | 未声称恢复全部函数、调用图或原符号。 |
| [原版对照](tests/differential.py) | 逐作运行选定的原版 x86 片段，比较 C++ 产生的快照、像素与控制分支。 | 测试桩与未覆盖路径仍有差异。 |
| [交互页面](tests/viewer_smoke.py) | 使用独立临时目录的无界面浏览器，检查 5 个视口宽度、检索、切换与示例。 | 不涉及游戏窗口。 |

七个样本的原始 HCB 均使用 0x0E。以文件中 `.text` 节的原始字节比较，五彩三作和星空两作为一组，星辰两作为另一组，组间差异仅在 RVA `0x44364`。这是字体枚举参数，分别为 `0x86` 和 `0x80`。其调用链到达 `EnumFontFamiliesExA`。该差异无法单独证明剧本的编码，其他节也有差异。

### 持有相同样本时重新对照

自备 [profiles.json](db/profiles.json) 中的对应文件。参数为一个或多个游戏目录，每个目录包含同一作品的原始 EXE 和普通 HCB。程序按明确文件名读取，不扫描子目录，不写入游戏目录。

```powershell
$games = @((Read-Host '选择一个包含匹配 EXE 与 HCB 的目录'))
python tools/audit.py @games
python -m pip install -r tools/requirements.txt
python tools/flow.py @games
python tests/differential.py @games
```

静态扫描和普通离线回归只需要 Python 标准库。Capstone 用于函数索引，Unicorn 用于原版片段对照。传入全部七组目录并加 `--write` 才会更新各自负责的数据库记录。修改结构、注册或指令清单后，用 `python tools/generate.py --write` 重建头文件，再重新编译和测试。不带 `--write` 的生成器仅核对差异。

[原版片段执行器](tools/oracle.py)使用隔离的 32 位内存。只将代码节映成可执行，未启动游戏进程或执行 PE 入口。登记阶段观察调用实参，代替实际分配。绑定阶段保留原版名称查找、参数比较和写表代码，用确定的 ASCII 顺序替代系统排序。文件载入从已经在内存中的原创 HCB 开始。字体目录、分配器、GPU 对象和适配器枚举由测试夹具提供。文字打印停在排版入口。两个独立的字形函数直接使用合成掩模、颜色和缓冲进行比对。

每个构建对照 256 个模式字节、8 组显示列表、8 组文字缓冲边界、6 种调用表输入、12 组脚本轨迹共 7,774 步，另有 25 组字形。逐步比较 PC、SP、BP、暂停位、结果寄存器、有效栈、前 8 个全局槽及选定的调用后字段。nil 和 true 的无意义负载按 0 表示。没有逐字节比较整个引擎内存。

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
