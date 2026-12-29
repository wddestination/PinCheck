"""在同一个工作目录查看 PinCheck 进度，登记各窗口准备修改的文件。"""

import argparse
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "out" / "handoff.sqlite3"
GIT_PATH_VARS = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_SHALLOW_FILE", "GIT_PREFIX", "GIT_NAMESPACE",
}


def resource(raw: str) -> str:
    """按 Windows 文件名处理，同一文件的相对写法共用一项登记。"""
    if raw.lower() == "@eda":
        return "@eda"
    name = PureWindowsPath(raw)
    if (not name.parts or name.anchor or ".." in name.parts
            or any(c in raw for c in ':*?"<>|\n\r\t')
            or any(p.endswith((" ", ".")) for p in name.parts)):
        raise ValueError("请逐一填写仓库内相对文件名，或使用 @eda。")
    path = ROOT.joinpath(*name.parts).resolve()
    if not path.is_relative_to(ROOT) or path.is_dir():
        raise ValueError("范围必须是仓库内的具体文件。")
    rel = path.relative_to(ROOT)
    if rel.parts[0].casefold() in {".git", "private", "out"}:
        raise ValueError("不要登记 Git 内部文件或本机私有路径。编辑器练习用 @eda。")
    return rel.as_posix()


def describe(row: sqlite3.Row) -> str:
    files = "、".join(json.loads(row["files"]))
    note = f' · 恢复点 {row["note"]}' if row["note"] else ""
    return f'{row["id"]} {row["owner"]} [{row["updated"]}] {row["goal"]} | {files}{note}'


def show_claims() -> None:
    print("【本目录已登记的窗口】")
    rows = []
    if DB.exists():
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM claims ORDER BY updated, id").fetchall()
    for row in rows:
        print(describe(row))
    if not rows:
        print("暂无登记。仍需核对 Git 差异和未登记的窗口。")


def latest_progress(account: str) -> tuple[str, str]:
    """仅读取指定账户的最新一节，不把历史完成状态套在新任务上。"""
    path = ROOT / "docs" / "progress" / f"{account}.md"
    try:
        if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
            return "", "报告路径异常"
        data = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return "", "尚未收到进度"
    except (UnicodeError, OSError, RuntimeError):
        return "", "报告暂不可读"
    parts = re.split(r"(?m)^##[ \t]+", data, maxsplit=2)
    if len(parts) < 2:
        return "", "报告待补充批次与状态"
    lines = parts[1].strip().splitlines()
    fields = [s.strip() for s in lines[0].split("|")] if lines else []
    if len(fields) != 3 or not all(fields):
        return "", "报告标题格式待核对"
    summary = [" | ".join(fields)]
    for line in lines[1:]:
        if re.match(r"^- (任务|基线|结果|阻塞|下一步|已验收)[：:]", line):
            summary.append("  " + (line if len(line) <= 180 else line[:179] + "…"))
    return fields[0], "\n".join(summary)


def progress_text() -> str:
    reports = {a: latest_progress(a) for a in "ABC"}
    batch = reports["A"][0]
    receipt = re.search(r"(?m)^  - 已验收[：:]([BC、 ,，]+)$", reports["A"][1])
    lines = ["【账户进度 · 详见 docs/progress/】"]
    for account, (reported, message) in reports.items():
        if batch and reported and batch != reported:
            message = f"{batch} 尚无回执，上次报告为 {reported}"
        elif batch and batch == reported and receipt and account in receipt[1]:
            # 保留执行方交回的报告原文，仅在总览中反映协调窗口的验收。
            message = message.replace(" | 待验收 | ", " | A 已验收 | ", 1)
        lines.append(f"{account}  {message}")
    return "\n".join(lines)


def show_progress(watch: bool) -> None:
    previous = None
    try:
        while True:
            current = progress_text()
            if current != previous:
                print(current, flush=True)
                previous = current
            if not watch:
                return
            time.sleep(3)
    except KeyboardInterrupt:
        return


def change(args: argparse.Namespace) -> None:
    if args.action in ("claim", "take") and not args.owner.strip():
        raise ValueError("请填写可区分窗口的短名。")
    paths = (resource(s) for s in getattr(args, "files", []))
    wanted = {path.casefold(): path for path in paths}
    new = args.action == "claim"
    key = None if new else args.id
    if new:
        DB.parent.mkdir(exist_ok=True)
    mode = "rwc" if new else "rw"
    with closing(sqlite3.connect(DB.as_uri() + "?mode=" + mode, uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        # 先取得写权限再查冲突，整批成功或整批回滚。进程退出后登记仍保留。
        db.execute("BEGIN IMMEDIATE")
        if new:
            db.execute("""CREATE TABLE IF NOT EXISTS claims (
                id TEXT PRIMARY KEY, owner TEXT, goal TEXT, files TEXT, updated TEXT, note TEXT
            )""")
        rows = {r["id"]: r for r in db.execute("SELECT * FROM claims")}
        if not new and key not in rows:
            raise ValueError("编号不存在或已移交。请先运行 list 核对，勿继续操作旧任务。")
        if new or args.action == "take":
            # 在同一事务内换号，旧窗口恢复时不能用缓存的编号释放新窗口的任务。
            key = secrets.token_hex(4)
            while key in rows:
                key = secrets.token_hex(4)
        now = datetime.now().astimezone().isoformat(timespec="minutes")
        if args.action == "take":
            db.execute("UPDATE claims SET id = ?, owner = ?, updated = ? WHERE id = ?",
                       (key, args.owner, now, args.id))
        elif args.action == "release":
            db.execute("DELETE FROM claims WHERE id = ?", (key,))
        elif args.action == "note":
            db.execute("UPDATE claims SET note = ?, updated = ? WHERE id = ?", (args.text, now, key))
        else:
            for row in rows.values():
                held = {f.casefold(): f for f in json.loads(row["files"])}
                if not new and row["id"] == key:
                    wanted.update(held)
                elif held.keys() & wanted.keys():
                    raise ValueError("本次未登记，已有窗口占用 " + describe(row))
            files = json.dumps(list(wanted.values()), ensure_ascii=False)
            if new:
                db.execute("INSERT INTO claims VALUES (?, ?, ?, ?, ?, '')",
                           (key, args.owner, args.goal, files, now))
            else:
                db.execute("UPDATE claims SET files = ?, updated = ? WHERE id = ?", (files, now, key))
    print(key)


def status() -> None:
    print((ROOT / "read.md").read_text(encoding="utf-8").strip())
    print("\n【Git 现场】")
    if not (ROOT / ".git").exists() or (ROOT / "private/PinCheck.git/HEAD").is_file():
        raise ValueError("请先按 docs/GIT.md 核对仓库与历史。")
    # 只隔离只读查询的子进程，不改用户终端。尤其不能把外部索引当作共享暂存区。
    env = {k: v for k, v in os.environ.items() if k not in GIT_PATH_VARS}
    if len(env) != len(os.environ):
        print("已忽略终端中的 Git 路径变量。执行写入命令前请核实终端指向本工作区。")
    for command in (["status", "--short", "--branch"], ["log", "-3", "--oneline"]):
        result = subprocess.run(
            ["git", "--no-optional-locks", "--git-dir=.git", "--work-tree=.",
             "-c", "core.quotepath=false", *command],
            cwd=ROOT, env=env, capture_output=True, timeout=15, check=True,
        )
        print(result.stdout.decode("utf-8", errors="replace").rstrip())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("status", help="查看交接本、Git 和登记（默认，只读）")
    commands.add_parser("list", help="只看本地登记")
    progress = commands.add_parser("progress", help="只看各账户的最新回执")
    progress.add_argument("--watch", action="store_true", help="在当前终端显示变化，Ctrl+C 退出")
    claim = commands.add_parser("claim", help="认领文件，返回本次编号")
    claim.add_argument("owner", help="可区分窗口的短名")
    claim.add_argument("goal", help="任务编号、目标与验收方法")
    claim.add_argument("files", nargs="+", help="相对文件路径或 @eda")
    add = commands.add_parser("add", help="追加文件，收尾时追加 read.md")
    add.add_argument("id")
    add.add_argument("files", nargs="+")
    note = commands.add_parser("note", help="更新本次恢复点")
    note.add_argument("id")
    note.add_argument("text")
    take = commands.add_parser("take", help="确认原窗口停工或移交后接手，保留恢复点并换号")
    take.add_argument("id", help="原编号")
    take.add_argument("owner", help="接手窗口的短名")
    release = commands.add_parser("release", help="结束本次登记，不改工作文件")
    release.add_argument("id")
    args = parser.parse_args()
    try:
        if args.action == "progress":
            show_progress(args.watch)
        elif args.action in (None, "status", "list"):
            if args.action != "list":
                status()
                show_progress(False)
            show_claims()
        else:
            change(args)
    except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"交接检查未完成，不能据此判断空闲。{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
