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
        passed = process.returncode == expected and actual["status"] == ("一致", "不一致", "待确认")[expected]
        if kind == "key":
            saved = ROOT / "docs" / "evidence" / "key" / f"{case}.json"
            passed = passed and actual == json.loads(saved.read_bytes())
        successes += int(passed)
        print(f"{case}  {'通过' if passed else '失败'}  {actual['status']}  "
              f"目标 {target or '未指定'}  退出码 {process.returncode}")
    if before != hashes():
        print("失败，样例文件发生变化")
        return 1
    print(f"{successes}/{len(CASES)} 符合预期，{len(before)} 个输入文件内容未变。")
    return int(successes != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
