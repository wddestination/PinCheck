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
- 暂存区已有他人内容时先核对。只提交自己的改动，同文件混有别的改动时用 `git add -p` 逐块确认。刚把文件加入暂存区又想撤回，可在有首个提交后用 `git restore --staged -- 路径`，它会保留工作区内容。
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
