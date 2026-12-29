"""python -m pincheck --help"""
import argparse
import json
from pathlib import Path
import sys

from .check import check, DEFAULT_REFS, OK, UNKNOWN, WRONG
from .firmware import scan


def _unique(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("网表 JSON 存在重复字段，无法可靠定位元件与引脚")
        fields[key] = value
    return fields


def inspect(args):
    if args.netlist:
        if args.page or args.exe:
            raise ValueError("--page 和 --exe 仅适用于 --project")
        data = json.loads(args.netlist.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    else:
        from .eda import export_netlist
        data = export_netlist(args.project, page=args.page, exe=args.exe)
    return check(data, scan(args.keil, args.target), args.check, mcu=args.mcu, ref=args.ref)


def describe(report):
    yield f"{report['status']}  {report['ref']}  ·  目标 {report.get('target') or '未确认'}"
    for row in report["signals"]:
        yield f"  {row['role']}  {row['status']}  {row['gpio']}  {row['path']}"
        definitions = {}
        for evidence in row["initialization"] + row["actions"]:
            op = {"init": "初始化", "write": "写入", "read": "读取"}[evidence["operation"]]
            yield (f"    {op} {evidence['gpio']}  {evidence['file']}:{evidence['line']}  "
                   f"{evidence['expression']}")
            definitions.update(dict.fromkeys(evidence["definitions"]))
        for definition in definitions:
            yield f"    定义 {definition}"
        for message in row["issues"]:
            yield f"    提示 {message}"
    for message in report["issues"]:
        yield f"  提示 {message}"
    yield "仅核对引脚和静态代码，未验证实物功能。"


def main(argv=None):
    parser = argparse.ArgumentParser(description="PinCheck · 只读核对 STM32F103C8T6 原理图和 Keil 标准库引脚")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--netlist", type=Path, help="嘉立创 2.0.0 .enet 网表")
    source.add_argument("--project", type=Path, help="单图页 .eprj3 工程索引，自动复制后导出")
    parser.add_argument("--page", help="预期图页名或 UUID")
    parser.add_argument("--exe", type=Path, help="嘉立创专业版 lceda-pro.exe 的路径")
    parser.add_argument("--keil", required=True, type=Path, help="Keil .uvprojx 文件")
    parser.add_argument("--target", help="Keil 编译目标，多目标工程必须指定")
    parser.add_argument("--check", choices=DEFAULT_REFS, required=True, help="指示灯、按键或软件 I²C 接口")
    parser.add_argument("--mcu", default="U1", help="芯片位号，默认 U1")
    parser.add_argument("--ref", help="外设位号，默认 D1、SW1 或 J1")
    parser.add_argument("--json", action="store_true", help="输出带行号与证据的 JSON")
    args = parser.parse_args(argv)
    try:
        report = inspect(args)
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, OSError):
            reason = "无法读取工程文件，请检查文件路径与权限"
        elif isinstance(exc, (UnicodeError, json.JSONDecodeError, RecursionError)):
            reason = "网表编码或 JSON 结构不正确，请重新导出嘉立创格式"
        else:
            reason = str(exc)
        report = {"status": UNKNOWN, "ref": args.ref or DEFAULT_REFS[args.check], "mcu": args.mcu,
                  "check": args.check, "target": args.target, "signals": [], "issues": [reason]}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("\n".join(describe(report)))
    return {OK: 0, WRONG: 1, UNKNOWN: 2}[report["status"]]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
