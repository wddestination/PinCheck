# B

## R1 | 待验收 | 2026-12-29 16:40
- 任务：独立复核源码、中文 README、目标验收表、开发历史与公开仓库记录，按说明在全新本地副本复测。
- 基线：`main` 的 `59cf57cd7ab9416a2f7d976e8453f27c8ffb598c`。Windows，Git 2.53.0.windows.2，Python 3.12.16。
- 结果：19 次提交可追溯。三组十项符合预期，11 个输入内容未变。仓库预检通过。93 项单测通过 83 项，10 项工作台测试受阻。未找到 PinCheck 公开 GitHub 链接。
- 证据：本机 `out/B-R1-acd8956384/` 中的 `audit.json` 汇总版本、提交、命令与退出码，`cases.json`、`inputs.json`、`preflight.json`、`unittest.json` 与 `bench-recheck.json` 保留本轮结果。日志仅供本机核查。
- 阻塞：本机回环连接被拒绝，未读到 EDA 版本。缺原核准目标全文、分发许可确认及公开可访问性证据。
- 下一步：交 A 验收。建议在允许本机回环通信的 Python 3.11 环境复跑全套测试，修正表格与说明，补齐下列发布前证据。

### 独立复现

从主仓库根目录执行前两条命令，均返回 0。其余命令在副本根目录执行。初始终端找不到 `python`，已有的 3.11 解释器启动被拒绝，按 README 第 88 行临时选用本机 3.12.16。临时文件放在本轮目录内。

~~~powershell
git clone --no-hardlinks --no-checkout . out/B-R1-acd8956384/repo
git -C out/B-R1-acd8956384/repo checkout --detach 59cf57c
~~~

网表记录电路连接。引脚是芯片连接外部电路的接点，U1-18 表示芯片 U1 的第 18 脚，PB0 是这个接点的程序名称。显示屏的 SCL 和 SDA 分别传送时钟和数据。

| README 代表命令及补测 | 预期 / 实际退出码 | 实测依据 |
| --- | --- | --- |
| `python -m pincheck --check led --netlist examples/pincheck/led/board.enet --keil examples/pincheck/led/project.uvprojx --target Match` | 0 / 0 | 一致。U1-10 的 PA0 经 R1 接 D1，`led/main.c:14–15` 初始化并写入 PA0 |
| `python -m pincheck --check key --netlist examples/pincheck/key/board.enet --keil examples/pincheck/key/project.uvprojx --target Wrong` | 1 / 1 | 不一致。SW1 经 KEY_N 接 U1-18 的 PB0，`key/main.c:14` 初始化 PB0，第 6 行定义使第 15 行读 PB1 |
| `python -m pincheck --check oled --netlist examples/pincheck/oled/board.enet --keil examples/pincheck/oled/project.uvprojx --target Wrong` | 1 / 1 | 不一致。J1 第 3、4 脚接 PB6、PB7，`oled/main.c:17–20` 分别用 PB7、PB6 写时钟和数据 |
| 按键命令去掉 `--target Wrong` | 2 / 2 | 待确认。保留 SW1 到 PB0 的接线，提示选择 Match 或 Wrong |

以上源码位置相对 `examples/pincheck/`。逐项查看十次输出，并对照各目录的 `.enet`、`project.uvprojx` 与 `main.c`。

| 组别 | 一致（0） | 不一致（1） | 待确认（2） |
| --- | --- | --- | --- |
| 指示灯 | L1 写 PA0 | L2 写 PA1 | L3 缺 LED_PIN 定义，第 14、15 行无法解析 |
| 按键 | K1 读 PB0 | K2 读 PB1 | K3 缺目标 |
| 显示屏 | O1 两线相符，O4 保留 Wrong 改用 `swapped.enet` 后相符 | O2 两线互换 | O3 用 `unknown.enet`，缺信号角色标注 |

| 核验命令 | 退出码 | 结果 |
| --- | ---: | --- |
| `python tools/verify_cases.py` | 0 | 10/10，4 一致、3 不一致、3 待确认。K1–K3 与归档 JSON 逐项相同 |
| `python tools/preflight.py` | 0 | 仓库、忽略规则和 README 话题通过。EDA（电子设计软件）版本读取失败，单查 `preflight.find_eda(None)` 遇 WinError 5。未调用编辑器 |
| `python -m unittest discover -s tests -v` | 1 | 93 项中 83 项通过，10 项在连接本机工作台时出错。含子测试共 25 次 WinError 10013，均停在 `sock.connect` |
| `python -m unittest discover -s tests -p test_workbench_api.py -v` | 1 | 单独重跑 12 项，通过 2 项，同样 10 项受阻。无法由此判断请求处理结果 |
| `git status --porcelain` | 0 | 副本运行前后均无输出，另比对全部 11 份样例的 SHA-256 校验值，均相同 |

### 真实性与参赛缺口

- **开发记录**　`git rev-list --count 59cf57c` 得 19。`git log --reverse --stat 59cf57c` 可追至 12 月 28 日的单一根提交 `5b96e11`。12 月 29 日 `0cc0fc5` 加入检查器、测试和案例，`9f491b0` 补模型记录，`e57c754` 扩展解析，`4192f66` 增加模型适配，`94aadca` 增加工作台，`59cf57c` 更新说明。副本 `git fsck --full` 返回 0，提示 3 个未被引用的文件对象。历史非浅克隆，无合并，未见提交签名。可核对各次内容变化，无法仅凭本地记录独立证明作者身份、时间或审批先后。
- **源码与目标**　`pincheck/__main__.py:20` 选择输入，`pincheck/eda.py:144` 检查工程副本及会话，`pincheck/firmware.py:348` 选择目标并扫描，`pincheck/check.py:68、136、172` 追踪接线、比较和汇总结论。A2、A3、A5、A6 的离线部分得到复核。A1 真实单页导出及 A5 真实工程保护沿用历史记录，本轮未联调、未上板、未跨机。
- **证据边界**　A4 有 `docs/AGENT-TRIAL.md` 的 OpenAI Codex 试用说明和 `docs/evidence/key/` 的三份工具输出。此次只复算本地输出，未重做模型调用，DeepSeek 模拟不计实测厂商。`tools/verify_cases.py:46–49` 对灯和屏仅比对状态与退出码，建议增查接线、行号和缺失原因。O3 能停止推断，输出未保留 N1、N2 已接 PB6、PB7 的事实，建议补列。
- **中文材料**　README 有环境、命令、预期、限制及统一话题。README 和验收表的 16、17 处本地链接均可定位，验收表引用的 8 个提交号均可解析。原核准目标全文仍缺，A1–A6 仅按本地范围核验。建议修正基线 `docs/ACCEPTANCE.md:54–61` 六列表头下六条五列记录，分开命令、实测和证据。README 第 95 行「只覆盖准备工具」已过时，测试还覆盖检查器与工作台。`94aadca` 到基线无源码和测试改动，历史 93 项通过与本轮环境受阻应分开记。
- **对外交付**　主仓库 `git remote` 返回 0、无输出。基线 `git grep -in github 59cf57c --` 和历史差异只发现官方工具及第三方平衡车链接，副本 origin 指向本地。未访问外部仓库，无法判断线上是否另有公开项目。未见独立许可文件。建议 A 核对历史隐私、分发权、公开仓库及视频的匿名可访问性，结合 C 的视频复核与原目标补齐完成简述，厂商只列有实测依据者。公开与提交均待授权。
