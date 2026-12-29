# PinCheck 参赛演示

本机推荐使用 `out/PinCheck-参赛视频-R1.mp4`，时长 2 分 37.72 秒。1920 × 1080，25 帧/秒，H.264 视频、AAC 中文合成旁白。画面内含中文要点，附同名 SRT。未上传至公开平台。

| 时间 | 画面与复查方法 |
| --- | --- |
| 00:00 | 按键失灵的场景及适用对象 |
| 00:10 | 打开「模型实测」，查看 [OpenAI Codex 调用记录](AGENT-TRIAL.md)。此处回看已保存的结果 |
| 00:20 | 工作台使用本地规则提问、追问行号和展开定义。核对 PB0 与 PB1 |
| 00:43 | 选择未指定目标，确认收到追问，再选 Match 复查 |
| 01:01 | 显示屏时钟与数据交换。保持固件不变，对比两份接线 |
| 01:18 | 读取[实验板](STM32-LAB.md)事先由官方 CLI 导出的网表，定位第 67 行错读 |
| 01:29 | [平衡车标准库工程](COMPLEX.md)。以公开 PDF 的人工摘录复核按键、指示灯和缺少信号角色的 U8 |
| 02:00 | 导出报告，说明静态核对仍需实物验证 |
| 02:10 | 展示实际命令输出，10/10 符合预期。列出三类外设、支持的工程和已知限制 |
| 02:27 | 展示 Python 3.11 环境下启动工作台与复现案例的两条命令 |

## 实测与素材范围

2026-12-29 录制本机工作台真实交互，按字幕章节分段录制、配音和合成。录制使用 Playwright 1.66.1、Chromium Headless Shell 161、Microsoft Huihui Desktop 及 FFmpeg 7.1。[C 的独立复核](progress/C.md)针对原版 `PinCheck-正式参赛视频.mp4`，共 3485 帧。A 在 R1 版补充验收、限制与操作命令。验收页直接排版 `python tools/verify_cases.py` 的实际标准输出。新版完整解码 3943 帧，共 15 段字幕。使用 PinCheck 时无需安装录制工具。视频没有在线 DeepSeek 调用或实物测试。

完成基础复现只需 Python 3.11 和仓库自带文件。运行 `python tools/verify_cases.py`，再运行 `python -m pincheck.workbench --open --port 0`。实验板与平衡车为额外本地输入，源码包不分发第三方工程。成片附带必要的引脚、标准库调用与出处说明。

## 建议发布标题与简介

**按键没反应，代码到底读了哪一脚？｜PinCheck STM32软硬件协同检查AI助手**

按键接在 PB0，程序初始化也配了 PB0，最后读取的却是 PB1。跟着 PinCheck 从接线追到代码行，再切换编译目标、核对显示屏的时钟和数据。视频展示 OpenAI Codex 历史调用记录、本机操作、嘉立创 EDA 专业版导出网表的复查，以及[公开平衡车工程](https://github.com/uiuiiii1/balance-car/tree/11db9ebaa8a37869d591598c6b20aea2c82b915f)的静态检查。复杂宏和硬件运行状态仍需人工验证。安装 Python 3.11，进入项目目录运行 `python -m pincheck.workbench --open` 打开工作台，运行 `python tools/verify_cases.py` 复现三组十项案例。

#嘉立创EDA AI生态热身赛
