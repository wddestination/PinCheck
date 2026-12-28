# 从原理图的 SW1 追到 Keil 的读键指令

2026-12-28 在独立教学工程 **STM32-IO-Lab** 上完成。嘉立创 EDA 专业版的官方 CLI（命令行工具）成功导出两种网表，即电路的连接清单。Keil 三个编译目标都没有报错，其中两个与接线不符。最值得保留的经验是 **先确认编译目标，再查真正读写的引脚**。

这次只做工具练习和人工对照。实验的接线、工程和验证结果不计入 [PinCheck 三组案例](CASES.md) 或 [产品验收](ACCEPTANCE.md#功能验收)。未实现产品检查器，未调用大模型，未做电路板布线、仿真、烧录或实物测试。

## 从哪里复现

本机完整包为 `out/STM32-IO-Lab.zip`，另有同名展开目录。解压后先读 `先读我.md`。保留整套子目录，单独复制工程索引会丢失图纸。包内有编辑器元数据、器件库内容和本机工具路径，仅作本地练习。Git 只保存脱敏记录。

| 要查什么 | 包内入口 | 能看到的证据 |
| --- | --- | --- |
| 电路怎么接 | `STM32-IO-Lab/STM32-IO-Lab.eprj3`、`Exports/STM32-IO-Lab.png` | Board1 下 Schematic1 的 P1 图页，含 19 个元件。空的电路板和拼板页由编辑器自动创建 |
| 哪个脚连到哪里 | `Exports/U1-48.csv`、`Exports/STM32-IO-Lab.enet`、同名 `.net` | 芯片 U1 的 48 行对照表、嘉立创 JSON 网表和 Protel2 文本网表 |
| 怎样复查原理图 | `repeat.py`、`export.js`、`Expected.json` | 仅针对本练习的导出脚本与画图前列出的预期接线。每轮在独立副本中执行，保留新结果 |
| 哪个分支在运行 | `Keil/GpioLab.uvprojx`、`Keil/README.md`、`Keil/Evidence/` | 三个目标的定义、重建命令、预处理输出、反汇编节选和一次移除目标宏的记录 |

## 一次完整的按键对照

1. 在图上沿按键 SW1 第 1 脚查到 `KEY_N`。同一网络还有 R2 第 1 脚和 U1 第 25 脚。R2 通过 10 kΩ 把信号拉到 3.3 V，按键闭合时接地，按下对应低电平。
2. U1 是 STM32F103C8T6，采用四边共 48 脚的 LQFP48 封装。按 [ST DS5319 图 8](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf#page=26) 和[表 5 的 LQFP48 列](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf#page=28) 查第 25 脚，对应 PB12，即 B 组第 12 号通用输入输出引脚（GPIO）。第 26 脚是 PB13，本练习明确标记为未连接。
3. 在 Keil 查看所选目标和实际编译参数。预处理会按生效的宏展开代码。三个目标在 `main.c` 第 25–27 行都初始化 PB12，而第 67 行使用另一个宏 `KEY_READ_PIN`。第 55 行也会读取输入，那里读的是时钟线。
4. 查看 `lab_pins.h` 第 5–15 行。WrongRead 选中第 11 行的 PB13，Match 与 SwapBus 选中第 13 行的 PB12。再把生成的机器指令转回汇编复查，GPIOB 的地址均为 `0x40010C00`，实际读键掩码分别是 `0x2000` 和 `0x1000`。掩码用某一位选中对应引脚，核对时需连同端口一起读。

| 目标 | 工程文件行号与生效宏 | 按键初始化 → 读取 | 时钟 SCL / 数据 SDA | 对图结论 |
| --- | --- | --- | --- | --- |
| Match | 161 · `LAB_MATCH` | PB12 → PB12 | PB11 / PB10 | 三项一致 |
| WrongRead | 384 · `LAB_BAD_READ` | PB12 → PB13 | PB11 / PB10 | 按键不一致，读到未接脚 |
| SwapBus | 607 · `LAB_SWAP_I2C` | PB12 → PB12 | PB10 / PB11 | 两根线角色互换 |
| 缺目标宏 | 在 Match 的预处理参数中移去 `LAB_MATCH` | PB12 → 无从确定 | 无完整构建结果 | 待确认。`lab_pins.h` 第 15 行主动报错，退出码 1 |

最后一项是一次独立的失败测试，工程只有三个目标。若只收到源文件，缺少实际选择的目标或编译参数，不能把多个互斥分支并成一次执行。

## 再核对灯和显示接口

| 功能 | 图纸证据 | 代码证据 |
| --- | --- | --- |
| 指示灯 | U1-15 是 PA5，经 `LED_EN` 到 R1-1。跨过 680 Ω 电阻后，R1-2 经 `LED_A` 到 D1-2，D1-1 接地 | `lab_pins.h` 第 5–6 行、`main.c` 第 19–23、68 行。三个目标都用 PA5，高电平点亮。跨过电阻要继续查下一段网络 |
| 时钟 SCL | U1-22 是 PB11，接 J1-3 和 R3-2 | `main.c` 第 49、53、55 行拉低、释放、回读时钟 |
| 数据 SDA | U1-21 是 PB10，接 J1-4 和 R4-2 | `main.c` 第 51、58 行拉低、释放数据 |

这里的软件 I²C 用程序控制两个普通引脚来产生时钟和数据。参见 [ST AN4655 第 2.5.3 节](https://www.st.com/resource/en/application_note/an4655-virtually-increasing-the-number-of-serial-communication-peripherals-in-stm32-applications-stmicroelectronics.pdf#page=16)。两根线各有 4.7 kΩ 上拉电阻。程序第 29–32 行把两脚一起配置为开漏输出，即可主动拉低，释放时由电阻拉高。三目标的初始化集合相同，必须再看 `lab_pins.h` 第 18–24 行和实际动作。SwapBus 首先拉低的掩码从 `0x0800` 变成 `0x0400`。这里只演示总线停止动作，未发送地址或显示数据。

## 如何重跑和判断成功

在 Windows 上启动嘉立创 EDA 专业版，在解压目录运行 `python .\repeat.py`。本机使用 Python 3.11.2、大陆版 4.1.140，`doctor` 返回桥接版本 `4.1.140.8cc86230`，连接与版本匹配均为真。全局模式始终为 ONLINE，练习单独使用 HALF_OFFLINE。用 [官方 CLI](https://prodocs.lceda.cn/cn/api/guide/cli.html) 的 `open --headless --mode half_offline --path` 打开副本，`invoke --session` 只调用新会话，最后用 `session close --session … --destroy` 关闭并复查。

- 建图使用 Source API 放置器件、布线和设置未连接标记。用 `waitForPersistReady` 确认没有待保存文档。复测等 `waitForReady`、`waitForDocumentReady` 和 `waitForAllDocsConsistent` 完成，再运行严格设计规则检查（DRC）与[网表导出](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_manufacturedata.getnetlistfile.html)。
- 嘉立创格式版本为 2.0.0。先按 `components` 中的 `props.Designator` 定位 U1，再读 `pinInfoMap` 的 `number`、`name`、`net`。用 Protel2 各网络段中的位号和脚号交叉核对。只有网名为空且另有明确的 `noConnected` 标记，才能把本图的脚判为有意留空。单看 Protel2 缺项无法区分未连接和数据不全。
- 最终原工程关闭后重开、ZIP 解压到带中文和空格的目录后重跑，严格检查均为 0 项，19 件无重叠。两种网表都与预先列出的 12 个网络、58 个端点相符。全图共 88 个器件引脚，U1 的 48 脚中接线 18 脚、明确留空 30 脚。物料清单共 10 行、19 件，原始 CSV 为 UTF-16 制表符分隔。复测的图片、物料清单、Protel2 文件和原工程重开后导出的文件逐字节相同，嘉立创 JSON 仅 `projectId` 不同。
- Keil µVision 5.43.1.0、Arm Compiler 6.24、STM32F1xx_DFP 2.4.1、标准外设库 3.6.2、CMSIS 6.3.0。依赖本机已安装的器件包，换电脑需按包内说明校正路径。用 `UV4.exe -r GpioLab.uvprojx -j0 -t Match` 重建，依次换成 WrongRead 和 SwapBus。原件与解压副本共六次目标重建均返回 0，0 错误、0 警告。每个目标的 HEX 固件与自身原始记录的 SHA-256 一致。用 `armclang -E` 和 `fromelf --text -c` 复查分支及机器指令。

## 这次遇到的问题

| 现场现象 | 处理与复核 |
| --- | --- |
| 画布可见连接点，首次网表却出现 11 个单端网络，另有 69 项偏离网格警告 | 将元件和端点对齐网格，给按键支路及电容供电端明确标网。再按每网的完整端点集合复核，同时拉开两段视觉上相接的不同网络 |
| 调整位置后有 16 个器件同时报告 `MISSDEVICE`、`MISSFOOTPRINT` | 通过官方接口重新关联同一库器件。再核对脚号、网表、物料清单与严格检查 |
| 首次重开图框丢失，出现 75 条 `OBJECTOUTSIDESHEET` | 在目标页单独恢复 A4 图框并保存，关闭重开、解压重跑均为 0 项 |
| 新副本首次导出提示“工程尚未就绪” | 给工程树就绪检查增加有限重试，固定本轮工程 ID 并核对图页，再导出。失败会话和后续成功会话都已关闭 |

获批后按 [计划](PLAN.md#立项通过后的执行顺序) 从新的 L1 案例开始。先留存实际图页、芯片型号与封装、端点清单和编译目标，再逐条给出源文件行号。未知网络、目标不明或证据缺失时保留「待确认」。
