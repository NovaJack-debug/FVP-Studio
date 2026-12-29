# 为 FVP 工坊编写插件

Studio 1.00 支持 [FvpPlugin ABI 1](native/fvp_plugin.h)。启动器是 x64，插件随原引擎在 **x86** 进程内执行。宿主复用了 [FVP Text Jump](https://github.com/NovaJack-debug/fvp-text-jump) 的公共插件接口和两个示例，保留其 [MIT 声明](native/LICENSE-Text-Jump.txt)。

## 跑通第一个插件

1. 完整包已包含编译好的 Hello。在源码目录中，可用 Zig 0.14.1 执行 `.\examples\Build-Hello.ps1` 生成 `examples/Hello/Hello.plugin.dll` 和同目录下的 `plugin.json`。
2. 打开启动器，选一部已支持的游戏。展开“高级设置”，在“外部插件”旁选择 [Hello.fvpmod](examples/Hello.fvpmod)，点“校验插件”。
3. 点“试读 7 秒”，确认名称、来源和 SHA-256。以《星空的记忆 HD》为例，运行日志会出现 `Plugin Hello hoshimemo-hd` 和 `Plugin Hello ready`。示例只写入作品标识。
4. 取消勾选，下一次启动会跳过该插件。插件文件即使仍在副本内也不会自动加载。

## 实现约定

从 [Hello.c](examples/Hello.c) 开始。入口为 `int __cdecl FvpPlugin_Init(const FvpHost *host)`，DLL 需要导出未修饰的 `FvpPlugin_Init`。宿主在启动线程上、DllMain 之外初始化一次。请先核对 ABI、结构尺寸和标识，再启动功能。返回 0 表示就绪。返回非零值前由插件撤销未完成的操作。进程退出前不支持热更新。

| 字段 | 约定 |
| --- | --- |
| `game_id` | [支持列表](README.md#已识别的七个版本)中的稳定 ID |
| `engine_exe` | 所选原版 EXE 名称 |
| `game_root` | 当前副本的宽字符路径，可能随剧本与分组改变 |
| `plugin_id` | 清单 ID |
| `log` | 传插件 ID 与短 ASCII 消息，避免记录个人路径、台词及存档 |
| `reserved` | 保留字段，普通插件无需使用 |

## 清单与加载

[构建示例](examples/Build-Hello.ps1)会按实际 DLL 生成 UTF-8 JSON。每次编译后更新摘要。可单独选择清单，也可在格式 1 的 `.fvpmod` 中列出多个清单，路径相对于列表文件所在目录解析。

```json
{
  "format": 1,
  "plugins": [
    { "manifest": "Hello/plugin.json", "enabled": true }
  ]
}
```

- 清单字段为 `id`、`version`、`interface`（FvpPlugin）、`abi_version`（1）、`arch`（x86）、`games`（作品 ID 数组）和 `sha256`（64 位十六进制）。文件名为 `<id>.plugin.dll`，与清单同目录。
- ID 以英文字母开头，后续允许英文字母、数字、下划线和短横线，最长 32 字符。避开 Windows 保留名、HighDPI、WindowFix、Host 和 Text-Jump。
- 单个 DLL 最多 32 MiB，连同内置插件最多启用 16 个。HighDPI 优先，其余按 ID 排序。附加依赖请静态链接，系统依赖由系统目录解析。
- 界面首次使用或已确认的插件摘要、组合、作品变化时需要重新确认。命令行 `--mod` 表示已授权该清单。宿主按本次启动清单加载，在加载前再次核验文件摘要。校验不代表作者可信，插件有游戏进程的全部权限。
- 需要专用快照服务的 Text-Jump 和 Steam HoshiPlugin 暂不兼容。

| 日志 | 含义 |
| --- | --- |
| `E11-path` / `E12-missing` | 路径过长或缺少文件 |
| `E13-digest` | 文件状态或摘要检查失败 |
| `E14-library` / `E15-export` | DLL 加载失败或缺少入口 |
| `E16-init-N` | 插件初始化返回 N |
| `No active session` | 当前副本未从有插件配置的 Studio 会话启动 |
