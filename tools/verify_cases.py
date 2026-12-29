"""从独立进程运行三组离线案例，核对退出码、结论、证据和输入完整性。"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = Path("examples/pincheck")
CASES = (
    ("L1", "led", "board", "Match", 0),
    ("L2", "led", "board", "Wrong", 1),
    ("L3", "led", "board", "Missing", 2),
    ("K1", "key", "board", "Match", 0),
    ("K2", "key", "board", "Wrong", 1),
    ("K3", "key", "board", None, 2),
    ("O1", "oled", "board", "Match", 0),
    ("O2", "oled", "board", "Wrong", 1),
    ("O3", "oled", "unknown", "Match", 2),
    ("O4", "oled", "swapped", "Wrong", 0),
)


def hashes():
    return {p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / SAMPLES).rglob("*") if p.is_file()}


def locations(uses):
    return sorted((u["gpio"], u["file"], u["line"], u["operation"]) for u in uses)


def evidence_matches(case, actual):
    """核对公开样例的独立预期，防止状态正确但接线或代码位置错误。"""
    if case.startswith("K"):
        saved = ROOT / "docs" / "evidence" / "key" / f"{case}.json"
        return actual == json.loads(saved.read_bytes())
    try:
        rows = actual["signals"]
        issues = " ".join(actual["issues"])
        if case.startswith("L"):
            row, = rows
            if (row["role"] != "LED" or row["gpio"] != "PA0" or
                    row["path"] != "U1-10 — LED_EN — R1-1 / R1-2 — LED_A — D1-2"):
                return False
            if case == "L3":
                return (not row["initialization"] and not row["actions"]
                        and "LED_PIN" in issues and "main.c:15" in issues)
            pin = "PA0" if case == "L1" else "PA1"
            return (not issues and row["status"] == actual["status"]
                    and locations(row["initialization"]) == [(pin, "main.c", 14, "init")]
                    and locations(row["actions"]) == [(pin, "main.c", 15, "write")])
        if case == "O3":
            return not rows and all(term in issues for term in ("J1", "SCL", "信号标注"))
        if len(rows) != 2 or issues:
            return False
        board = ("PB7", "PB6") if case == "O4" else ("PB6", "PB7")
        code = ("PB6", "PB7") if case == "O1" else ("PB7", "PB6")
        for i, role in enumerate(("SCL", "SDA")):
            row = rows[i]
            physical = 42 if board[i] == "PB6" else 43
            if (row["role"] != role or row["gpio"] != board[i] or row["status"] != actual["status"]
                    or row["path"] != f"U1-{physical} — {role} — J1-{3+i}"
                    or locations(row["initialization"]) != sorted((p, "main.c", 16, "init") for p in code)
                    or locations(row["actions"]) != [(code[i], "main.c", n+i, "write") for n in (17, 19)]):
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def main():
    before = hashes()
    successes = 0
    for case, kind, board, target, expected in CASES:
        folder = SAMPLES / kind
        args = [sys.executable, "-m", "pincheck", "--check", kind,
                "--netlist", str(folder / (board + ".enet")),
                "--keil", str(folder / "project.uvprojx"), "--json"]
        if target:
            args += ["--target", target]
        process = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=30)
        try:
            actual = json.loads(process.stdout)
        except ValueError:
            print(case, "失败，未收到有效 JSON")
            continue
        passed = (process.returncode == expected and isinstance(actual, dict)
                  and actual.get("status") == ("一致", "不一致", "待确认")[expected]
                  and actual.get("target") == target and actual.get("check") == kind
                  and evidence_matches(case, actual))
        successes += int(passed)
        status = actual.get("status", "缺少结论") if isinstance(actual, dict) else "格式错误"
        print(f"{case}  {'通过' if passed else '失败'}  {status}  "
              f"目标 {target or '未指定'}  退出码 {process.returncode}")
    if before != hashes():
        print("失败，样例文件发生变化")
        return 1
    print(f"{successes}/{len(CASES)} 符合预期，{len(before)} 个输入文件内容未变。")
    return int(successes != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
