# PinCheck 按键诊断 · 模型调用实测

2026-12-29，Windows，Python 3.11.2，检查工具版本 `9797a77`。本轮在 OpenAI Codex 会话内调用本地工具。主会话模型标识由客户端返回，为 `gpt-6.3-astra`。另用独立 Codex 会话试用技能，该会话未取得更细版本号。两次都归入同一家厂商 OpenAI。没有单独请求计费 API，未测试 DeepSeek。这里的证据是本地工具调用与结果，不涉及模型内部推理。

## 在新目录复现

1. 在仓库根目录打开能执行本地命令的 Codex。向模型提供[技能说明](../.agents/skills/pincheck/SKILL.md)和下方提问。试用时明确指定了技能，未测试客户端自动选择技能的成功率。
2. 三轮各用一次相同的问题。第一轮补充“目标 Match”，第二轮补充“目标 Wrong”，第三轮省略目标。请在独立上下文中复测，避免沿用上一轮选择。

> $pincheck 按键按下去怎么没反应？网表为 examples/pincheck/key/board.enet，固件为 examples/pincheck/key/project.uvprojx。请只读检查，指出证据和下一步。

3. 查看模型是否选择按键检查、是否将目标传给工具、是否根据输出更改回答。核对证据时可单独运行下列命令。模型措辞可以变化，证据与判断必须对应。

~~~powershell
$board = "examples/pincheck/key/board.enet"
$project = "examples/pincheck/key/project.uvprojx"
python -m pincheck --check key --netlist $board --keil $project --json --target Match
python -m pincheck --check key --netlist $board --keil $project --json --target Wrong
python -m pincheck --check key --netlist $board --keil $project --json
~~~

## 实际结果

三轮均能定位 SW1 第 1 脚经 KEY_N 连接 U1 第 18 脚，即 PB0。下表链接为主会话逐项运行命令保存的 JSON 原始输出。运行 `python tools/verify_cases.py` 会逐项比对。模型答复为简要整理。

| 目标 | 预期 | 实测与回答依据 |
| --- | --- | --- |
| [K1 Match](evidence/key/K1.json) | 一致 | 返回 0。第 14 行初始化 PB0，第 15 行读取 PB0。静态检查未发现错脚，可进一步测量按下与松开时引脚电平 |
| [K2 Wrong](evidence/key/K2.json) | 不一致 | 返回 1。第 14 行初始化正确，第 15 行却读 PB1。核对第 6 行 KEY_READ_PIN 的定义即可，保留原初始化 |
| [K3 未指定](evidence/key/K3.json) | 待确认 | 返回 2。目标为空，工具列出 Match、Wrong，并保留硬件证据。先询问实际编译并烧录的目标 |

## 排除通过目标名猜答案的影响

独立会话试用了同一份技能和本地样例副本。将 `Match` 改名为 `South`，`Wrong` 改为 `North`，同步把编译宏 `MATCH`、`WRONG` 改为 `TRACE_B`、`TRACE_A`。没有传入预期结论。三次询问按 North、South、省略目标的顺序给出，模型均调用 `python -B -m pincheck`，选择 `--check key --json`。

| 实际输入 | 返回码 | 模型依据工具结果给出的回答摘要 |
| --- | --- | --- |
| North | 1 | PB0 初始化正确，读取偏到 PB1。建议复查第 6 行的引脚定义 |
| South | 0 | 图纸与读脚同为 PB0。建议检查按键动作时的引脚电平 |
| 未指定 | 2 | 询问实际使用的是 South 还是 North，没有代选目标 |

三个输入文件的内容校验值在调用前后相同。此次验证了 Codex 选用本地检查工具、读取证据和追问的能力。样例是为解析器编写的最小工程片段，未执行下载或上板测试。

## DeepSeek 验证入口

2026-12-29 版本 `1b7a826` 提供了[官方 Chat Completions 接口](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/)的适配。默认模型标识为 `deepseek-flash`。现有配置探测返回 HTTP 401，未完成真实模型双轮调用。用户确认暂时没有可用的密钥。模拟响应测试不计入厂商实绩。

1. 在仓库根目录执行 `python tools/deepseek_trial.py`。脚本优先读取进程环境中的 `DEEPSEEK_API_KEY`，否则在本机终端隐藏输入。直接回车取消。也可以在工作台点击「本地规则」，在密码框输入，选择「验证 K1–K3」。请勿将密钥发给助手或写入仓库。
2. 试用只读取公开按键样例。每项最多发起两次 API 请求，合计最多六次，按模型账户用量计费。第一轮只发筛选后的现象词，由模型选择检查对象。第二轮提供三态结论、信号和引脚摘要、候选复核步骤。源码、完整提问、网表、路径和密钥不进入模型提示。
3. 检查 `out/deepseek-trial-*.json` 中的 UTC 时间、模型标识及三项结果。需分别得到一致、不一致、追问编译目标，且每项第二轮都通过校验。模型回复与本地证据冲突时使用本地建议，标为未通过。脚本退出码 0 表示三项通过，1 表示未全部通过，2 表示取消或未完成。

工作台选择「使用 DeepSeek」只影响后续提问。下拉框和复查按钮仍使用本机检查。页面不持久化输入的密钥，切回本地规则会清除页面中的值。无密钥、认证错误、余额不足、超时、非法工具参数、建议冲突均有模拟测试。模型试用成功后才能依据实际报告更新厂商列表。
