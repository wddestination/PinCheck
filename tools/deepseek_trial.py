"""从本机运行 DeepSeek 官方接口，验证三个公开按键样例。"""
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from pincheck import deepseek
from pincheck.check import check, OK, WRONG, UNKNOWN
from pincheck.firmware import scan


def trial(api_key, *, output=ROOT / "out", progress=None):
    folder = ROOT / "examples/pincheck/key"
    data = json.loads((folder / "board.enet").read_bytes())
    cases = []
    for name, target, expected in (("K1", "Match", OK), ("K2", "Wrong", WRONG), ("K3", None, UNKNOWN)):
        if progress:
            progress(f"{name} 正在请求模型…")
        result = deepseek.run("按键按下没有反应，能检查一下吗？",
                              lambda kind: check(data, scan(folder / "project.uvprojx", target), kind),
                              api_key=api_key)
        report = result["report"] or {}
        passed = (result.get("verified") is True and result["kind"] == "key"
                  and report.get("status") == expected
                  and (name != "K3" or "编译目标" in result["answer"]))
        cases.append({"case": name, "target": target, "status": report.get("status"),
                      "passed": passed, "answer": result["answer"], "trace": result["trace"]})
        if progress:
            progress(f"{name} {'通过' if passed else '未通过'}  {result['answer']}")
    now = datetime.now(timezone.utc)
    evidence = {"utc": now.isoformat(), "model": deepseek.DEFAULT_MODEL, "cases": cases,
                "passed": all(case["passed"] for case in cases)}
    output.mkdir(parents=True, exist_ok=True)
    name = f"deepseek-trial-{now:%Y%m%dT%H%M%S%fZ}.json"
    (output / name).write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dict(evidence, file=name)


def main():
    print("仅验证内置 K1–K3。最多 6 次 DeepSeek API 请求，平台按用量计费。")
    key = os.environ.get("DEEPSEEK_API_KEY")
    try:
        if not key:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                key = getpass.getpass("输入 DeepSeek API Key（隐藏，仅本次有效，直接回车取消） ")
        if not key:
            return 2
        result = trial(key, progress=lambda message: print(message, flush=True))
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print("已停止。请在本机交互终端运行。")
        return 2
    except deepseek.DeepSeekError as exc:
        print(str(exc))
        return 2
    except (ValueError, OSError):
        print("本地案例或输出目录异常，请检查路径和权限。")
        return 2
    print("脱敏结果已保存到 out/" + result["file"])
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
