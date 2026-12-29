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

## 下一步可以怎样证伪

- 物理 4K 全屏下检查 `display`、`buffer` 和最终取样区是否同时为 3840×2160。进一步检查呈现前是否存在一条把场景缩为 1080p 后再放大的绘制路径。
- 对每作分别复测实际剧情、历史、读档、快进和转场。验证像素变化时同时观察点击坐标和动作终点。
- 当历史页占用接近预算上限时，检查回退后下一页是否能重新进入高清路径。离线设备模拟只证明已覆盖的异常路径。

七作共 28 种副本准备组合和 14 份规范化脚本往返均已通过。以上两次窗口试读的范围只覆盖表中列举的场景。
