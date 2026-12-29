# 本地 Git 工作流

本仓库以 `main` 保存稳定进度。日常小改动可以直接在当前适用的分支提交。跨文件的新功能可以从干净的主分支创建短分支，例如 `git switch -c feat/led-check`。已有用户改动时先识别归属，不要擅自切换、清理或暂存。

## 确认正在使用的仓库

目前直接在项目根目录使用普通 Git 命令，无需设置环境变量或手工指定目录。

```powershell
git status --short --branch
git log -3 --oneline
git remote
```

2026-12-28 初始工作区曾因根仓库锁文件写入失败，使用 `private/PinCheck.git` 保存历史。恢复前核对根仓库无引用、无索引，独立仓库的提交已备份。现已把原有的 `5b96e11` → `f7af07a` → `d215bd9` 完整接回根目录的 `main`，没有覆盖工作文件。独立目录保留为 `private/PinCheck-archive-d215bd9.git`，仅供追溯。

如果在**旧工作区**看到“没有提交”且存在 `private/PinCheck.git/HEAD`，先检查 `git for-each-ref`、`git ls-files`、`git status --short --branch`。仅当根仓库无提交、无其他引用和暂存内容时，使用 `git --git-dir=private/PinCheck.git --work-tree=. log -3 --oneline` 核实历史，后续命令同样指定该目录。任一仓库异常或两边都有历史时，先分别核对分支、提交、未提交文件，禁止自动合并或在空仓库重新提交。

## 多窗口协作

同一工作目录的所有窗口共用文件、分支和 Git 暂存区。用 `python tools/handoff.py` 查看进度，用 `python tools/handoff.py list` 只看进行中的任务。读文件无需登记。默认查看不会写登记、调用编辑器或联网。

### 多账户联合任务

指挥窗口 A 在[进度页](progress/README.md)写明批次、基线提交、每个窗口负责的文件与验收条件。B 主窗口、C 拓展窗口各自登记 `docs/progress/B.md`、`docs/progress/C.md` 和实际要改的具体文件。每个账户亲自更新自己的报告。下个批次把新节放在旧节上方，标题格式见进度页。角色表示分工，不是登录凭据。

1. 开始先读总进度、最新报告和登记。登记成功才写「进行中」。若运行环境找不到 Python，用 `Get-Command python,py` 和 `py -0p` 核实可用解释器，再在当前终端调用已确认的 Python 3.11 或更新版本，记录实际版本。不要为此变更全局环境。
2. 每个窗口完成、遇阻或交班时，先刷新进度再更新自己的最新一节。写明命令、结果、限制与下一步。建议在同目录先写临时文件，再用原子替换保存。任务被打断时用 `note` 保留恢复点。已交回的工作写「待验收」，释放自己的登记，告知 A 并停止改动。需要接续的未完成工作保留登记并按下文移交。
3. A 在确认各账户已停工交回后复核报告，按需登记要修订的文件。只有 A 维护总入口、写最终验收意见并统一提交。各账户的原始报告保留，A 在自己的报告中列出通过与退回项。受阻时说明依赖，不能把任务派出当作完成。

运行 `python tools/handoff.py progress` 直接看三份回执摘要。终端内运行 `python tools/handoff.py progress --watch` 可每三秒查看变动，只在内容变化时输出，Ctrl+C 停止。无驻留进程、无自动派单。每次需要实际执行时，由协调窗口向已授权的账户会话明确派发。不同工作目录不会自动同步未提交的报告。

### 文件登记与交回

**写入前**，先读相关差异，选一个能独立验收的目标。下面用 PowerShell 示范各阶段命令，窗口短名、文件和内容按实际任务替换。每步成功后再继续。

```powershell
# 记下返回的 8 位编号。模型相同的两个窗口也使用不同短名。
$ticket = python tools/handoff.py claim 资料窗A "P6 查三组案例来源，逐组标明许可" docs/PLAN.md
$ticket
# 需要更多文件时先追加
python tools/handoff.py add $ticket docs/ACCEPTANCE.md
# 仅在需要操作共享编辑器时执行。保留单引号，避免 PowerShell 把 @eda 当成变量展开
python tools/handoff.py add $ticket '@eda'
# 重要进展或中断前更新这一条，保留可执行的下一步
python tools/handoff.py note $ticket "已列来源，尚缺显示屏分发许可。下一步核对许可原文"
```

- 一次可登记多个具体相对路径。遇到占用会整批拒绝并显示对方任务，原登记保留。换独立任务或等对方交接。操作同一编辑器前也要协调 `@eda`，仍须另行核对目标会话与授权。
- 记录在本机 `out/handoff.sqlite3`，只在这个工作目录共享。不要写入凭据、个人路径或原始工程信息。它只能协调使用此命令的窗口，无法拦截直接编辑。其他克隆、其他电脑和未登记窗口需另行协调。工具不可用时，手动明确分工和唯一收尾窗口。
- 如果交接命令提示忽略了 Git 路径变量，当前终端的普通 Git 命令仍可能指向别处。用未继承这些变量的终端，在项目根目录核对 `git rev-parse --show-toplevel`、`git rev-parse --git-path index` 和暂存差异后再写入。

**换窗口接手**时先核对 `list`、`git status`、`git diff` 和 `git diff --cached`。同一窗口恢复且编号仍有效，可以继续使用原编号。换窗口继续未完任务，须确认原窗口已停工或明确移交。不能按时间、空列表或干净的 Git 状态推断其他窗口已经停工。

```powershell
# 先由原窗口用 note 写恢复点并停工，接手窗口将下方示例替换为实际编号和自己的短名
$ticket = python tools/handoff.py take 1234abcd 资料窗B
if ($LASTEXITCODE -ne 0) { throw "接手失败，先核对最新登记" }
python tools/handoff.py list
```

`take` 一次换掉窗口名和编号，保留任务、文件、共享资源和恢复点。接手后只使用返回的新编号。两人同时接同一旧编号只会有一人成功。不要先释放再重新登记，也不要拿其他窗口的新编号重试。工具无法判断窗口是否真的停工，换号只保护登记记录。

**独立窗口或联合任务的协调窗口收尾时**，运行 `python tools/handoff.py add $ticket read.md`。成功后才更新交接本、暂存和提交。若本次只改交接本，可直接认领它。减少独占时间，其他文件尽量先完成独立检查。

1. 重读最新 `read.md`，复查当前分支、变更和暂存区。保留其他窗口新写的内容。首屏更新阶段、下一步、阻塞和解除条件，「最近进展」只保留近期结果。可按以下格式写一行。

   > 日期 · 任务号 · 已完成或受阻的结果 · 验证命令和证据链接 · 未验证项 · 下一步及通过条件

2. 同步计划与验收表。按下节检查和提交，当前提交号由命令实时显示，引用以前的证据才写已有提交号。已有无关暂存时先协调，避免把别人的文件一并提交。禁止为方便收尾切分支、清空暂存区或还原别人的工作。
3. 确认提交和剩余差异后运行 `python tools/handoff.py release $ticket`，再查 `list`。只释放自己已完成的登记。未完成的任务保留登记并写明恢复点，由接手窗口换号。

## 每次改动

在项目根目录执行。下方以修改准备计划为例，替换为实际文件、工具和模型。测试失败先定位原因。显式检查 EDA 连接时，遇到客户端版本过低应记录受阻原因。

```powershell
git status --short --branch
git diff --cached
git diff -- docs/PLAN.md
python tools/preflight.py
python -m unittest discover -s tests -v
git add -- docs/PLAN.md
git diff --cached --check
git diff --cached
git commit -m "[Codex-GPT-6] docs: 更新本地环境验证记录"
git status --short --branch
git log -3 --oneline
```

- 助手用 `[工具-模型]` 标记来源，模型未知时只标工具。按改动类型使用 `docs:`、`chore:`、`feat:`、`fix:` 或 `test:`，写明实际完成的内容。每次提交应能解释为什么改动、怎样验证。无需为凑数量拆分提交。
- 暂存区已有他人内容时，普通 `git commit` 会带上这些改动。`git add -p` 只能筛选本次加入的内容。同文件有其他改动时先协调归属，隔离后再提交。仅撤回自己刚暂存的完整文件时，可用 `git restore --staged -- 路径`，它会保留工作区内容。
- 想查看某次改动，用 `git show 提交号`。需要撤销已共享的提交时先审查影响，优先新增反向提交。禁止用强制推送、修改提交时间或清空历史来修饰开发过程。

## 备份与恢复演练

Git bundle 是保存提交历史的单文件备份，含作者信息。请放在本机 `private/`，避免公开。未提交的文件、私有工程和生成报告要另外备份。同盘备份能帮助恢复误操作，无法防止整盘损坏。

在普通仓库的根目录使用 PowerShell 创建快照。每次使用新文件名，检查 `refs/heads/main` 对应的提交号与 `git rev-parse main` 完全一致。

```powershell
New-Item -ItemType Directory -Force -Path private | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$bundle = "private/PinCheck-$stamp.bundle"
if (Test-Path -LiteralPath $bundle) { throw "快照已存在" }
git bundle create $bundle --all
if ($LASTEXITCODE -ne 0) { throw "快照创建失败" }
git bundle verify $bundle
if ($LASTEXITCODE -ne 0) { throw "快照验证失败" }
git bundle list-heads $bundle refs/heads/main
git rev-parse main
```

同一终端内在新目录演练恢复。恢复旧快照时，先把 `$bundle` 改为目标文件，`$stamp` 改为新的时间戳。原目录丢失时，在保存快照的目录执行并使用可写的新路径。

```powershell
$copy = "private/restore-$stamp"
if (Test-Path -LiteralPath $copy) { throw "恢复目录已存在" }
git clone --branch main $bundle $copy
if ($LASTEXITCODE -ne 0) { throw "快照克隆失败" }
Push-Location -LiteralPath $copy -ErrorAction Stop
try {
    git fsck --full
    if ($LASTEXITCODE -ne 0) { throw "对象校验失败" }
    git rev-parse HEAD
    git status --short --branch
    python tools/preflight.py
    if ($LASTEXITCODE -ne 0) { throw "准备检查失败" }
    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw "测试失败" }
} finally {
    Pop-Location
}
```

确认 `fsck` 通过、恢复后的 HEAD 与快照的 main 相同，工作区没有意外改动。恢复出的仓库默认把本地快照设为 `origin`，只供恢复使用。日常开发只沿用一个工作区。

## 公开 GitHub 前

1. 在本机检查 `git log --format="%h %an <%ae> %s"`。Git 提交内有作者姓名和邮箱，确认可公开后再发布。不要把命令输出原样发到共享聊天或报告里。
2. 用 `git ls-files` 和 `git log --all --name-status` 检查当前内容和历史。重点检查密钥、授权文件、个人路径、未脱敏的工程、调试日志和生成报告。忽略规则不会删除已提交的内容。发现真实密钥泄露先停发并处理密钥。
3. 确认源码许可、示例的再分发权及仓库名称。经授权后在赛事期间新建 GitHub 仓库并关联现有本地记录，先检查 `git remote -v`，避免误推到其他地址。不要另起无历史的成品仓库。
4. 在正式提交前验证仓库可公开访问，并从新目录克隆复现。保留开发记录，不把访问令牌放入远程地址。公开、推送和参赛提交是不同操作，分别遵从用户授权。
