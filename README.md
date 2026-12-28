# PinCheck · STM32 原理图与代码引脚核对助手

**已申报 AI Agent 赛道，2026-12-28 查询时处于审核中。** 本仓库用于嘉立创 EDA AI 驱动硬件开发工具生态热身赛。已整理三组案例的验收条件，尚无可运行的引脚诊断功能。最新进度见 [立项记录](docs/PLAN.md#立项记录)。

按键接在 PB0，程序也初始化了 PB0，却在判断按键状态时读取了 PB1，编译依然可能成功。PB0 和 PB1 是芯片上两个不同的引脚，也就是连接外部电路的接点。PinCheck 计划对照原理图、初始化和实际读写语句，指出哪一行访问了哪个引脚，并说明修改前还需要确认什么。

## 从这里开始

**新窗口或换模型**时，在根目录运行 `python tools/handoff.py`。它会显示 [交接本](read.md)、Git 现场和同目录各窗口的任务与恢复点。无法运行 Python 时先读交接本，用 `git status --short --branch` 和 `git log -3 --oneline` 核实进度，另行确认窗口分工。

给没有自动读取仓库约定的模型，可直接发这句话。

> 先读根目录 read.md 和 AGENTS.md，运行 python tools/handoff.py。说清目前阶段、其他窗口在做什么、这次接哪一步以及如何验证。按项目约定登记后再改文件，结束前更新交接本。

| 你想做什么 | 入口 |
| --- | --- |
| 快速接手项目 | [交接本](read.md) |
| 了解下一步和时间安排 | [准备与开发计划](docs/PLAN.md) |
| 准备 Windows 环境，验证 EDA 版本 | [环境与 CLI 练习](docs/SETUP.md) |
| 看按键读错、屏幕接线等具体问题 | [三组案例、资料来源与演示安排](docs/CASES.md) |
| 查看每个目标如何判断通过 | [验收表与测试设计](docs/ACCEPTANCE.md) |
| 保存进度、检查提交、准备开源 | [Git 工作流](docs/GIT.md) |
| 让后续 AI 助手接续开发 | [项目协作约定](AGENTS.md) |

在项目根目录执行以下两条命令即可检查本地准备情况。使用 Python 3.11 或更新版本和 Git，无需安装第三方 Python 包。

```powershell
python tools/preflight.py
python -m unittest discover -s tests -v
```

默认只读取嘉立创 EDA（电子设计软件）的版本信息。即使版本过低，仓库检查仍可通过。要验证命令行工具与编辑器的连接，请打开支持 CLI 的专业版练习窗口后运行 `python tools/preflight.py --doctor`。这些测试只覆盖准备工具，不能代替参赛案例。

## 预期使用方式

1. 用户指定一份嘉立创 EDA 工程和一份配套的 STM32 固件，提出问题，例如“这个按键为什么没反应？”
2. AI 助手调用本地工具。工具读取原理图网表（元件引脚之间的连接清单）和固件中的引脚配置、读写位置。
3. 按外设列出硬件引脚、代码引脚、证据位置和建议。证据不够时标为「待确认」，不自动修改工程。

首版计划验证 STM32F103C8T6、标准外设库和 Keil C 工程。拟选用 LED（指示灯）、独立按键与 OLED 显示屏三组案例。显示屏采用软件 I²C，即用程序控制两根信号线，分别传送时钟和数据。上述内容均为设计目标，实际进展见验收表。

原始项目请放在本地 `private/`，临时报告放在 `out/`。这两个目录默认被 Git 忽略。公开案例需单独核实许可并移除私有信息。

[赛事主页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem) · [报名与开发 FAQ](https://oshwhub.com/article/article_lmhssouw)

#嘉立创EDA AI生态热身赛
