# 从源码构建 FVP 工坊

[主分支源码](https://github.com/NovaJack-debug/FVP-Studio/tree/main) · [1.00 源码](https://github.com/NovaJack-debug/FVP-Studio/tree/1.00) · [引擎研究](https://github.com/NovaJack-debug/FVP-Studio/tree/research)

## 环境与构建

使用 Windows x64、.NET Framework 4.8（含 WPF 和框架自带的 csc.exe）、PowerShell 7、Node.js 22 或 24 和 Zig 0.14.1。把 `node.exe`、`zig.exe` 放在 PATH 中。也可将 Zig 所在目录传给 `-ZigRoot`。不需要 npm 包或游戏文件。

```powershell
.\build.ps1 -Test
.\package.ps1
```

- `out/FVP-Studio.exe` 为单文件启动器。`build/FvpCli.exe` 为同源控制台前端。
- `native/generate.cjs` 从 Zig 的 MinGW 头生成 D3D9 转发方法，`native/verify-exports.cjs` 检查 x86 导出。渲染器、内置插件、许可、版本与 XAML 作为资源嵌入启动器。
- `-Test` 还会构建示例、x86 模拟宿主和测试程序。只运行托管构建时可用 `-ManagedOnly` 复用已经编译的原生组件。
- `package.ps1` 只读取列出的发行文件，执行 ZIP 回读校验，并写出独立 EXE、完整 ZIP 和 `SHA256SUMS.txt`。默认输出至 `dist/FVP-Studio-1.00`。已有目录会保留，重复测试可指定一个新的 `-OutputDirectory`。
- 请勿将整个 `out`、`build` 或运行副本放入发行包。它们可能包含个人配置、备份、存档和游戏素材硬链接。

## 可选的本机引擎检查

```powershell
$games = @('E:\Games\One', 'E:\Games\Two')
.\tests\Engines.ps1 -Games $games -Corpus
```

将示例目录替换为自己有权使用的游戏目录。该测试校验 EXE，比较四种功能组合的副本与测试脚本。`-Corpus` 额外验证本地 HCB / CHB 的汇编往返。测试不启动游戏，副本位于 `build/EngineTests`。

## 命令行示例

```powershell
$cli = '.\build\FvpCli.exe'
& $cli asm .\tests\Dialogue.fvas .\build\test.cn.hcb
& $cli inspect .\build\test.cn.hcb
& $cli disasm .\build\test.cn.hcb .\build\check.fvas
& $cli demo .\build\Story.json --size 2160
& $cli compile .\build\Story.json .\build\StoryOutput
& $cli run 'E:\Games\One' --sample --sharp --cp 936 --size 2160
```

导出命令要求新的文件或空目录。`--sample` 运行内置原创试读。`--cp` 可选 932、936、65001，试读取日文或中文两套文本。`--size` 接受 1080、1440、2160。选用 `--mod` 前请先阅读[插件信任说明](PLUGIN.md)。
