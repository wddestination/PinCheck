# PinCheck STM32软硬件协同检查AI助手

**按键接在 PB0，初始化也是 PB0，为什么按下没反应？** 在[示例固件](examples/pincheck/key/main.c)里，判断按键状态的第 15 行实际读的是 PB1。PinCheck 会把这次读取与原理图上的 SW1、芯片 U1 的第 18 脚和宏定义逐项对照。引脚是芯片连接外部电路的接点。核对一致仅说明静态代码与信号接线对应，不能证明实物正常。

**AI Agent 赛道** · [一分钟复现](#一分钟复现) · [目标验收表](docs/ACCEPTANCE.md) · [三组案例](docs/CASES.md) · [模型实测](docs/AGENT-TRIAL.md) · [演示说明](docs/VIDEO.md)

[PinCheck 技能](.agents/skills/pincheck/SKILL.md)根据提问选择检查对象，本地工具只读分析网表（电路连接清单）和 Keil 代码，给出「一致」「不一致」或「待确认」，并标明对应的接线和代码行。

![按键示例中接线和初始化均为 PB0，工作台定位到 main.c 第 15 行读取了 PB1](docs/images/workbench.png)

## 打开工作台

Windows 安装 Python 3.11 后，在解压目录中双击 [PinCheck.cmd](PinCheck.cmd) 进入本机工作台。也可运行 `python -m pincheck.workbench --open --port 0`。终端会显示本机地址，按 Ctrl+C 停止。工作台默认只使用本地规则，内置案例无需密钥。

1. 从按键示例开始，输入「按键按下去怎么没反应？」。依次查看图纸、初始化、实际读取，再追问「证据在哪一行？」。
2. 将编译目标改成「未指定」。此时仅保留有依据的接线。回复「我用的是 Match」或点击候选目标重新核对。
3. 切换到显示屏。先看时钟与数据互换，再选择「交换接线」或「无标注」，观察同一份固件随接线变化而得出的不同判断。
4. 「导出报告」将当前结果、依据及来源保存为 JSON。报告可能含工程相对路径和代码片段，请复查后再分享。

检查自己的工程时，双击 [PinCheck-Open.cmd](PinCheck-Open.cmd) 依次选择电路文件和 Keil 工程。文件选择需 Python 自带的 Tk。若位号不同或使用命令行，可按实际文件替换路径和位号。

~~~powershell
python -m pincheck.workbench --open --port 0 --netlist "private/板卡.enet" --keil "private/固件/应用.uvprojx" --mcu U1 --key SW1 --led D1 --oled J1
~~~

单页工程可把 `--netlist` 及文件名换成 `--project "private/板卡/板卡.eprj3" --page P1`。每次复查会在副本上调用嘉立创专业版。使用本地已导出的网表可以直接重复核对。演示中的平衡车和实验板需要另备本机输入，详见[复杂工程说明](docs/COMPLEX.md)和[演示索引](docs/VIDEO.md)。

## 一分钟复现

安装 [Python 3.11](https://www.python.org/downloads/) 和 [Git](https://git-scm.com/downloads)，打开终端运行以下命令。离线演示只用 Python 标准库，无需安装 EDA、Keil 或配置模型密钥。已下载源码压缩包的读者可在解压后的项目根目录直接运行最后一行。

~~~powershell
git clone https://github.com/wddestination/PinCheck.git
cd PinCheck
python tools/verify_cases.py
~~~

预期显示 10/10 符合预期。分别检查指示灯、按键和显示屏接口可使用下面三条命令。

~~~powershell
python -m pincheck --check led --netlist examples/pincheck/led/board.enet --keil examples/pincheck/led/project.uvprojx --target Match
python -m pincheck --check key --netlist examples/pincheck/key/board.enet --keil examples/pincheck/key/project.uvprojx --target Wrong
python -m pincheck --check oled --netlist examples/pincheck/oled/board.enet --keil examples/pincheck/oled/project.uvprojx --target Wrong
~~~

| 输入 | 预期输出 |
| --- | --- |
| 指示灯 Match | 一致。PA0 经 R1 接 D1，程序也写 PA0 |
| 按键 Wrong | 不一致。初始化 PB0，实际读 PB1。去掉 `--target Wrong` 则需确认目标 |
| 屏幕 Wrong | 不一致。时钟和数据线角色互换。把网表换成 `swapped.enet` 则两端同时交换，预期一致 |

单次检查的退出码为 0 一致、1 不一致、2 待确认或参数错误。可附加 `--json` 获取证据。三个目录包含自写的最小网表和 Keil 工程片段，供分析器运行，不能直接烧录。

## 用自然语言提问

在已打开本仓库的 Codex 中使用 `$pincheck`。若客户端未发现技能，可明确要求它读取 `.agents/skills/pincheck/SKILL.md` 并按说明运行。

> $pincheck 按键按下去怎么没反应？网表为 examples/pincheck/key/board.enet，固件为 examples/pincheck/key/project.uvprojx，目标 Wrong。请给出证据，保留原文件。

模型依据问题选择工具和检查对象，本地 Python 程序计算连接关系及代码行号。无需给脚本配置密钥。参见[模型试用与三份真实输出](docs/AGENT-TRIAL.md)。

工作台的「模型实测」展示上述 Codex 历史记录，可点选一行用当前版本在本机复查。另提供可选 DeepSeek 接口，在输入框下方选择「本地规则」打开设置。先验证 K1–K3，或在终端运行 `python tools/deepseek_trial.py`。模型服务按用量计费。当前只有模拟响应测试通过，DeepSeek 在线验收待可用密钥。

## 检查自己的工程

已有嘉立创 2.0.0 格式的 `.enet` 网表时，替换上面命令中的路径即可。也可在 Windows 上启动嘉立创 EDA 专业版，指定单页工程，由官方 CLI 在 `out/eda-check-*` 副本中导出。下列名称仅为示例，须替换为实际路径、图页及目标。

~~~powershell
python -m pincheck --check key --project "private/板卡/板卡.eprj3" --page P1 --keil "private/固件/应用.uvprojx" --target Debug --mcu U1 --ref SW1
~~~

- 实测环境为专业版 4.1.140。保留完整工程目录。工具仅关闭自己创建的会话，保留检查副本供复核。默认芯片位号 U1，外设分别为 D1、SW1、J1。
- 只支持 STM32F103C8T6、Keil 标准库的直接 GPIO 调用、工程内头文件和简单条件编译。源码按 UTF-8 或 GBK 读取。不运行构建脚本，不会替用户改图或改代码。
- 通过引脚宏中的 LED/LAMP、KEY/BTN/BUTTON、SCL/SDA 或 BUS_CLOCK/BUS_DATA 标注识别用途。另支持部分固定引脚函数和 OLED 写线宏。指示灯支持一只串联电阻，按键需直连，软件 I²C 接口用两根普通引脚分管时钟与数据，需提供可辨认的 SCL/SDA 脚名或网络名。复杂封装函数、动态切换、任意宏命名和多图页超出验证范围。未识别的代码仍需人工复核。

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

预检会检查本地仓库、忽略规则、README 和[视频简介草稿](docs/VIDEO.md)的完整参赛话题。默认只读取嘉立创 EDA（电子设计软件）的版本信息。要验证命令行工具与编辑器的连接，请打开支持 CLI 的专业版练习窗口后运行 `python tools/preflight.py --doctor`。

单元测试覆盖交接工具、检查器、工作台和模拟模型响应。仓库相关测试需要完整 Git 克隆，工作台测试需要允许本机回环连接。源码压缩包可直接运行 `python tools/verify_cases.py`，核对三组十项案例的退出码、结论、接线、代码位置或缺失依据。线上链接及真实模型调用需另行验证。

原始项目请放在本地 `private/`，临时报告放在 `out/`。这两个目录默认被 Git 忽略。公开案例需单独核实许可并移除私有信息。

[赛事主页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem) · [报名与开发 FAQ](https://oshwhub.com/article/article_lmhssouw)

#嘉立创EDA AI生态热身赛
