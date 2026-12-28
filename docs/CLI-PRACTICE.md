# 555 锂电池呼吸灯 · 官方 CLI 练习

**2026-12-28 已在嘉立创 EDA 专业版 4.1.140 跑通。** 按 [官方活动页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem) 的练习要求，使用 [官方 CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 与桌面客户端命令行创建独立工程。目标是让指示灯周期性渐亮渐暗，采用单节锂电池供电，带 Type-C 充电输入。完成了图纸设计、布线、导出、重开与解压复测。

## 在本机打开

1. 将本机的 `out/Breath555-CLI.zip` 整包解压到新目录。在专业版中打开 `Breath555-CLI/Breath555-CLI.eprj3`，保留同目录的 `sch` 和 `pcb`。工程、导出和本地日志均未纳入 Git。
2. 查看 `Schematic1_1` 下的 `P1` 原理图和 `PCB1` 印制电路板。只看图时，可直接打开包内 `导出` 目录的 `Schematic.png`、`PCB.png` 和 `Preview.png`。三维图由编辑器渲染。
3. `BOM.tsv` 为物料清单，`Breath555.net` 为 Protel 2 网表，即各元件引脚间的连接清单。`目标网表.json` 记录设计预期，`复核记录.json` 记录重开后的实测。

## 设计与检查

| 位置 | 设计意图 | 复核重点 |
| --- | --- | --- |
| J1、U1、D1 | USB-C 输入，MCP73831 管理充电，D1 指示充电状态 | CC1、CC2 各用一只 5.1 kΩ 电阻接地。R3 为 10 kΩ，设计充电电流约 100 mA |
| J2、J3 | J2 接外部带保护的单节电池。J3 跳线用于接通或断开灯电源 | J2 第 1 脚接 BAT，第 2 脚接 GND。设计要求充电时断开 J3，未设计边充边用的电源切换电路 |
| U2、Q1、D2 | TLC555 产生周期信号，经电阻和电容平滑后由三极管调节 D2 亮度 | R5 为 33 kΩ，R6 为 330 kΩ，C3 为 10 µF。按标称值估算一个周期约 4.8 秒 |

周期及充电电流均为设计估算。器件资料见 [TI TLC555](https://www.ti.com/product/TLC555) 和 [Microchip MCP73831](https://www.microchip.com/en-us/product/MCP73831)。

## 如何复查

在独立练习窗口打开时，从项目根目录运行以下命令。已有终端如果找不到程序，重开 PowerShell 或按 [环境步骤](SETUP.md#使-cli-可用) 指定程序路径。

```powershell
python tools/preflight.py --doctor
lceda-pro session list | Out-String
lceda-pro doc api --class-name SCH_Drc --method-name check | Out-String
lceda-pro doc api --class-name PCB_Drc --method-name checkDetailed | Out-String
```

命令只验证连接、列出会话和查阅接口。要重做下面的检查，先核对会话路径、当前工程、图页和电路板，再按 [官方 CLI 文档](https://prodocs.lceda.cn/cn/api/guide/cli.html) 对指定会话调用相应接口。多窗口环境不要默认选择第一项。

| 验证步骤 | 最终实测 |
| --- | --- |
| `doctor` 与工程识别 | 已连接，版本匹配。命令行与编辑器桥接版本为 `4.1.140.8cc86230`。只为练习会话指定半离线模式，全局模式保持在线 |
| 保存后用新会话重开，再把完整 ZIP 解压到带中文和空格的新路径复测 | 两次均能打开原理图和电路板。物料清单相同，18 种物料共 23 个元件 |
| 等待图页就绪并执行 `sch_Document.waitForAllDocsConsistent()`，再执行 `sch_Drc.check(true,false,true)` 及元件重叠检查 | 0 错误、0 警告。23 个元件全部检查，0 重叠 |
| 将网表按网络名与引脚集合逐项比较，再从电路板逐个核对焊盘（焊接元件的金属接点） | 16 个网络、61 个不同引脚完全匹配。USB-C 外壳的 4 个接地焊盘共用同一编号，因此共有 64 个焊盘 |
| `pcb_Drc.checkDetailed({includeGroups:true})` 与 `pcb_Document.getRatlines()` | 约 44 × 28 mm 双层板，8 个过孔（连通板层的孔）。设计规则检查通过，违规 0，未布线连接 0 |

**重开时遇到的问题**　第一次重开出现 78 条 `OBJECTOUTSIDESHEET` 警告。恢复 A4 外框并保留自定义标题，等待保存完成后重新打开，两次复测均清零。没有关闭检查规则。

**验证边界**　没有进行电路仿真、打样、上电、充放电或保护测试。规则检查无法证明实际亮度、充电安全或量产可行性。该练习仅计入准备期 P4，PinCheck 产品验收另见 [验收表](ACCEPTANCE.md)。
