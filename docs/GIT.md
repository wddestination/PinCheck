# 本地 Git 工作流

本仓库以 `main` 保存稳定进度。日常小改动可以直接在当前适用的分支提交。跨文件的新功能可以从干净的主分支创建短分支，例如 `git switch -c feat/led-check`。已有用户改动时先识别归属，不要擅自切换、清理或暂存。

## 当前工作区的 Git 位置

初始工作区的根 `.git` 可以初始化，但执行环境无法创建其 `index.lock`。本地历史保存在 **`private/PinCheck.git`**，工作区仍是项目根目录。它包含实际提交，请勿当成临时文件清理。若根仓库无提交且此目录存在，请在根目录使用以下形式。

```powershell
git --git-dir=private/PinCheck.git --work-tree=. status --short --branch
git --git-dir=private/PinCheck.git --work-tree=. log -3 --oneline
```

本页其余示例中的 `git` 也按上面的形式替换。普通克隆里没有这个私有目录，直接用标准 Git 命令。若两个目录都有提交，先核对各自的 HEAD 和工作区，不要自动合并或初始化另一条历史。

## 备份和恢复为普通仓库

以下步骤适用于初始工作区，完全在本地执行。Git bundle 是包含提交历史的单文件备份，不包括尚未提交的文件、私有工程或生成报告。每次新建备份请改用未占用的文件名，防止覆盖旧备份。备份含 Git 作者信息，请勿公开分发。

```powershell
git --git-dir=private/PinCheck.git --work-tree=. bundle create private/PinCheck-snapshot.bundle --all
git --git-dir=private/PinCheck.git --work-tree=. bundle verify private/PinCheck-snapshot.bundle
```

恢复时在一个全新的同级目录中克隆，切勿覆盖当前工作区。将示例中的文件名换成所需的实际快照名。

```powershell
git clone --branch main private/PinCheck-snapshot.bundle ../PinCheck-restored
git -C ../PinCheck-restored fsck --full
git -C ../PinCheck-restored log -3 --oneline
git -C ../PinCheck-restored status --short --branch
```

核实提交号和文件后，选择一个工作区继续开发，避免两边各自提交。恢复出的普通仓库会把本地 bundle 设为 `origin`，该地址只供恢复使用。对外推送前务必检查实际目标。

## 每次改动

在项目根目录执行。以下以修改准备计划为例，实际操作时用本次涉及的路径替换它。

```powershell
git status --short --branch
git diff -- docs/PLAN.md
python tools/preflight.py
git add -- docs/PLAN.md
git diff --cached --check
git diff --cached
git commit -m "docs: 更新本地环境验证记录"
git status --short --branch
git log -3 --oneline
```

- 按改动类型使用 `docs:`、`chore:`、`feat:`、`fix:` 或 `test:`，写明实际完成的内容。每次提交应能解释为什么改动、怎样验证。无需为凑数量拆分提交。
- 暂存区已有他人内容时先核对。只提交自己的改动，同文件混有别的改动时用 `git add -p` 逐块确认。刚把文件加入暂存区又想撤回，可在有首个提交后用 `git restore --staged -- 路径`，它会保留工作区内容。
- 想查看某次改动，用 `git show 提交号`。需要撤销已共享的提交时先审查影响，优先新增反向提交。禁止用强制推送、修改提交时间或清空历史来修饰开发过程。
- 工作区干净只说明本地改动已记录，不能充当异机备份。验证某阶段后可以打带说明的标签，例如 `v0.1.0`，准备期无需发布版本号。

## 公开 GitHub 前

1. 在本机检查 `git log --format="%h %an <%ae> %s"`。Git 提交内有作者姓名和邮箱，确认可公开后再发布。不要把命令输出原样发到共享聊天或报告里。
2. 用 `git ls-files` 和 `git log --all --name-status` 检查当前内容和历史。重点检查密钥、授权文件、个人路径、未脱敏的工程、调试日志和生成报告。忽略规则不会删除已提交的内容。发现真实密钥泄露先停发并处理密钥。
3. 确认源码许可、示例的再分发权及仓库名称。经授权后在赛事期间新建 GitHub 仓库并关联现有本地记录，先检查 `git remote -v`，避免误推到其他地址。不要另起无历史的成品仓库。
4. 在正式提交前验证仓库可公开访问，并从新目录克隆复现。保留开发记录，不把访问令牌放入远程地址。公开、推送和参赛提交是不同操作，分别遵从用户授权。
