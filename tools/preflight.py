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


def run(*command: str, check: bool = True, env: dict[str, str] | None = None) -> bytes:
    return subprocess.run(
        command, cwd=ROOT, capture_output=True, timeout=15, check=check, env=env
    ).stdout


def git_command() -> list[str]:
    """空的根仓库与独立历史共存时使用独立历史，常规克隆仍使用标准 Git。"""
    git = ["git", "--no-optional-locks"]
    if (ROOT / LOCAL_GIT / "HEAD").is_file():
        if (ROOT / ".git").exists() and run(
            *git, "--git-dir=.git", "rev-parse", "--verify", "--quiet", "HEAD", check=False
        ):
            raise ValueError("检测到两份 Git 历史，请先按 docs/GIT.md 核对各自的 HEAD。")
        print("[Git] 使用独立历史 private/PinCheck.git")
        git += [f"--git-dir={LOCAL_GIT.as_posix()}", "--work-tree=."]
    else:
        if not (ROOT / ".git").exists():
            raise ValueError("项目目录没有 Git 元数据，请使用完整克隆。")
        git += ["--git-dir=.git", "--work-tree=."]
    return git


def check_repo() -> None:
    git = git_command()
    version = run(*git, "--version").decode().strip()
    head = run(*git, "rev-parse", "--short", "HEAD").decode().strip()
    branch = run(*git, "branch", "--show-current").decode().strip() or "detached HEAD"
    print(f"[Git] {version} | {branch} | {head}")
    # 仅按仓库自己的忽略规则检查，避免误用机器上的全局排除配置。
    if run(*git, "ls-files", "-ci", "--exclude-per-directory=.gitignore", "-z"):
        raise ValueError("索引中有命中忽略规则的文件，请检查 git ls-files -ci --exclude-per-directory=.gitignore。")
    private = {"private/board.eprj3", "out/report.md", ".env", "test.key"}
    public = {"examples/board.eprj3", "examples/page.esch2", "examples/main.c"}
    ignored = run(*git, "check-ignore", "--no-index", "--", *sorted(private | public))
    if set(ignored.decode().splitlines()) != private:
        raise ValueError("隐私目录、密钥或公开案例的 Git 忽略规则异常。")
    if "#嘉立创EDA AI生态热身赛" not in (ROOT / "README.md").read_text("utf-8"):
        raise ValueError("README 缺少统一参赛话题。")
    print("[通过] 仓库、忽略规则及参赛话题检查通过。")


def windows_version(exe: Path) -> str:
    # 用环境变量传递路径，避免把文件名拼进 PowerShell 代码。
    data = run(
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "(Get-Item -LiteralPath $env:PINCHECK_EDA_EXE -ErrorAction Stop).VersionInfo.ProductVersion",
        env={**os.environ, "PINCHECK_EDA_EXE": str(exe.resolve())},
    )
    match = re.search(rb"\b[vV]?(\d+\.\d+\.\d+(?:\.\d+)?)\b", data)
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
