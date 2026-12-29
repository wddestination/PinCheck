"""本地准备检查。默认不启动 EDA，不读取用户工程，不发起网络请求。"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_GIT = Path("private/PinCheck.git")
MIN_EDA = (4, 1, 70)
TOPIC = "#嘉立创EDA AI生态热身赛"


def run(*command: str, env: dict[str, str] | None = None) -> bytes:
    return subprocess.run(
        command, cwd=ROOT, capture_output=True, timeout=15, check=True, env=env
    ).stdout


def git_command() -> list[str]:
    """空的根仓库与独立历史共存时使用独立历史，常规克隆仍使用标准 Git。"""
    git = ["git", "--no-optional-locks"]
    root = [*git, "--git-dir=.git", "--work-tree=."]
    if (ROOT / LOCAL_GIT / "HEAD").is_file():
        if (ROOT / ".git").exists():
            # 新分支可能尚无 HEAD 提交，其他分支和暂存区仍可能保存用户工作。
            try:
                run(*root, "symbolic-ref", "--quiet", "HEAD")
                if run(*root, "for-each-ref", "--count=1") or run(*root, "ls-files", "-z"):
                    raise ValueError("根仓库已有引用或暂存内容，请先按 docs/GIT.md 核对两份仓库。")
            except subprocess.CalledProcessError:
                raise ValueError("无法确认根仓库为空，请先按 docs/GIT.md 核对仓库状态。") from None
        print("[Git] 使用独立历史 private/PinCheck.git")
        return [*git, f"--git-dir={LOCAL_GIT.as_posix()}", "--work-tree=."]
    if not (ROOT / ".git").exists():
        raise ValueError("项目目录没有 Git 元数据，请使用完整克隆。")
    return root


def check_ignore_rules(git: list[str]) -> None:
    """用固定的 ASCII 路径探测规则，忽略个人配置，不能依赖本机 info/exclude 保护私有文件。"""
    private = {
        "private/board.eprj3", "private/notes.txt", "out/report.md", "out/data.json",
        ".env", ".env.local", "test.key", "backup.bundle",
    }
    public = {
        ".env.example", "examples/board.eprj3", "examples/page.esch2",
        "examples/main.c", "examples/main.h", "examples/Project.uvprojx",
    }
    paths = sorted(private | public)
    report = run(
        *git, "-c", "core.excludesFile=", "check-ignore", "--verbose", "--non-matching",
        "--no-index", "--", *paths,
    )
    # verbose 会列出反向规则（如 !.env.example），无匹配时来源、行号和模式均为空。
    for path, line in zip(paths, report.decode().splitlines(), strict=True):
        rule, _, actual = line.rpartition("\t")
        source, _, pattern = rule.split(":", 2)
        ignored = bool(pattern) and not pattern.startswith("!")
        if actual != path:
            raise ValueError("无法核对 Git 忽略规则的返回顺序。")
        if path in private and (not ignored or source != ".gitignore"):
            raise ValueError(f"根目录 .gitignore 未保护 {path}，请在提交前修复。")
        if path in public and ignored:
            raise ValueError(f"{path} 被意外忽略，请核对项目和本地忽略规则。")


def check_repo() -> None:
    git = git_command()
    version = run(*git, "--version").decode().strip()
    head = run(*git, "rev-parse", "--short", "HEAD").decode().strip()
    branch = run(*git, "branch", "--show-current").decode().strip() or "detached HEAD"
    print(f"[Git] {version} | {branch} | {head}")
    if run(*git, "ls-files", "-ci", "--exclude-per-directory=.gitignore", "-z"):
        raise ValueError("索引中有命中忽略规则的文件，请检查 git ls-files -ci --exclude-per-directory=.gitignore。")
    check_ignore_rules(git)
    for location, label in (("README.md", "README"), ("docs/VIDEO.md", "视频简介草稿")):
        path = ROOT / location
        if not path.is_file():
            raise ValueError(f"缺少 {location}，无法核对参赛话题。")
        text = path.read_text(encoding="utf-8-sig")
        if location == "docs/VIDEO.md":
            # 不能把验收说明中引用的话题当作可复制的发布简介。
            text = text.partition("## 建议发布标题与简介")[2].split("\n## ", 1)[0]
        if not re.search(r"(?<![\w#])" + re.escape(TOPIC) + r"(?![\w#])", text):
            raise ValueError(f"{label} 缺少完整参赛话题 {TOPIC}。")
    print("[通过] 本地仓库、忽略规则、README 与视频简介草稿话题。未验证线上可访问性。")


def windows_version(exe: Path) -> str:
    # 用环境变量传递路径，避免把文件名拼进 PowerShell 代码。
    data = run(
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "(Get-Item -LiteralPath $env:PINCHECK_EDA_EXE -ErrorAction Stop).VersionInfo.ProductVersion",
        env={**os.environ, "PINCHECK_EDA_EXE": str(exe.resolve())},
    )
    # 不从说明文字或多组版本号中猜测，防止误启动旧客户端。
    match = re.fullmatch(rb"[vV]?(\d+\.\d+\.\d+(?:\.\d+)?)", data.strip())
    return match[1].decode() if match else ""


def find_eda(explicit: Path | None) -> tuple[Path, str] | None:
    if explicit is not None:
        paths = [explicit.resolve()]
    else:
        folders = [Path(os.environ[k]) / "lceda-pro" for k in
                   ("ProgramFiles", "ProgramFiles(x86)") if k in os.environ]
        if "LOCALAPPDATA" in os.environ:
            folders.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "lceda-pro")
        folders.extend(Path(p) for p in os.get_exec_path() if Path(p).is_absolute())
        paths = [folder / "lceda-pro.exe" for folder in folders]
    versions = []
    for exe in dict.fromkeys(paths):
        if exe.is_file() and exe.name.lower() == "lceda-pro.exe":
            version = windows_version(exe)
            if version:
                versions.append((exe, version))
    return max(versions, key=lambda pair: version_tuple(pair[1]), default=None)


def version_tuple(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def check_doctor(raw: bytes) -> None:
    """只解释必要字段。原始 JSON 可能包含本地端点等敏感信息。"""
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError("doctor 未返回有效的 JSON。") from None
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise ValueError("doctor 调用失败。")
    value = data.get("value")
    if not isinstance(value, dict) or value.get("connected") is not True:
        raise ValueError("CLI 尚未连接编辑器，请打开练习窗口并重试。")
    if value.get("versionMatch") is not True:
        raise ValueError("未确认版本匹配，请核实 CLI 与编辑器版本。")


def check_eda(exe: Path | None, doctor: bool) -> None:
    if sys.platform != "win32":
        raise ValueError("自动检测仅适用于 Windows，其他系统请按官方文档手动验证。")
    found = find_eda(exe)
    if not found:
        raise ValueError("未检测到可识别版本的 lceda-pro.exe，可用 --eda 指定完整路径。")
    path, version = found
    print(f"[EDA] 嘉立创 EDA 专业版 {version}")
    if version_tuple(version) < MIN_EDA:
        raise ValueError("内置 CLI 需要 4.1.70 或更高版本，未启动旧版程序。")
    if not doctor:
        print("[待验证] 版本满足最低要求。加 --doctor 检查实际连接。")
        return
    check_doctor(run(str(path), "doctor"))
    print("[通过] CLI 已连接编辑器，版本匹配。尚未验证工程读取。")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eda", type=Path, help="指定可信的 lceda-pro.exe 完整路径")
    parser.add_argument("--doctor", action="store_true", help="调用符合版本要求的客户端检查连接")
    args = parser.parse_args()
    print(f"[Python] {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        print("[失败] 请使用 Python 3.11 或更新版本。")
        return 1
    try:
        check_repo()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print("[失败]", str(exc) if isinstance(exc, ValueError) else "无法检查本地 Git 仓库或文档。")
        return 1
    try:
        check_eda(args.eda, args.doctor)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print("[EDA 待处理]", str(exc) if isinstance(exc, ValueError) else "程序读取失败或命令超时。")
        print("参见 docs/SETUP.md。")
        if args.doctor or args.eda is not None:
            return 2
    return 0


if __name__ == "__main__":
    # Windows 终端直接显示时沿用控制台编码。管道和日志默认统一为 UTF-8。
    if sys.platform == "win32" and not sys.stdout.isatty() and not os.getenv("PYTHONIOENCODING"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
