"""PinCheck 的单用户本机工作台。只读取启动时指定的项目和内置案例。"""
import argparse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from threading import Lock
import webbrowser
from xml.etree import ElementTree as ET

from . import deepseek
from .__main__ import inspect
from .check import DEFAULT_REFS, OK, UNKNOWN, WRONG
from .firmware import _text


ROOT = Path(__file__).resolve().parents[1]
UI = Path(__file__).parent / "ui"
KINDS = ("key", "led", "oled")
LABEL = dict(key="按键", led="指示灯", oled="显示屏")
LOCAL = "本地规则"
EVIDENCE = r"哪(?:一|几)?行|位置|证据|宏|定义|文件|行号"


@dataclass
class Project:
    name: str
    source: str
    keil: Path
    netlist: Path | None
    project: Path | None = None
    page: str | None = None
    mcu: str = "U1"
    refs: dict = field(default_factory=lambda: DEFAULT_REFS.copy())
    kind: str = "key"
    target: str = ""
    variants: dict = field(default_factory=dict)

    def targets(self):
        try:
            xml = _text(self.keil)
            if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
                return []
            return [t.text.strip() for t in ET.fromstring(xml).findall("./Targets/Target/TargetName")
                    if t.text and t.text.strip()]
        except (OSError, ValueError, ET.ParseError):
            return []

    def meta(self):
        return {"name": self.name, "source": self.source, "keil": self.keil.name,
                "board": (self.project or self.netlist).name, "target": self.target,
                "targets": self.targets(), "variants": list(self.variants),
                "mcu": self.mcu, "refs": self.refs, "kind": self.kind}

    def run(self, kind, target, variant=""):
        args = argparse.Namespace(keil=self.keil, project=self.project, page=self.page, exe=None,
                                  netlist=self.variants.get(variant, self.netlist), target=target or None,
                                  mcu=self.mcu, ref=self.refs[kind], check=kind)
        try:
            return inspect(args)
        except (ValueError, OSError, RuntimeError) as exc:
            msg = "请检查网表、Keil 工程及其编码。" if isinstance(
                exc, (OSError, UnicodeError, json.JSONDecodeError, RecursionError)) else str(exc)
            return {"check": kind, "status": UNKNOWN, "target": target or None, "ref": args.ref,
                    "mcu": self.mcu, "signals": [], "issues": [msg]}


def projects(root=ROOT):
    result = {}
    for kind in KINDS:
        folder = root / "examples/pincheck" / kind
        variants = ({"无标注": folder / "unknown.enet", "交换接线": folder / "swapped.enet"}
                    if kind == "oled" else {})
        result[kind] = Project(LABEL[kind] + "示例", "内置案例", folder / "project.uvprojx",
                               folder / "board.enet", kind=kind, target="Wrong", variants=variants)
    folder = root / "out/STM32-IO-Lab"
    lab = Project("STM32-IO-Lab", "嘉立创 CLI 导出", folder / "Keil/GpioLab.uvprojx",
                  folder / "Exports/STM32-IO-Lab.enet", target="WrongRead")
    if lab.keil.is_file() and lab.netlist.is_file():
        result["lab"] = lab
    folder = root / "private/real-board"
    car = Project("双轮平衡车", "公开原理图手工摘录", folder / "standard-lib/1.uvprojx",
                  folder / "balance-manual.enet", mcu="MCU",
                  refs=dict(key="USR", led="LED", oled="U8"), target="Target 1")
    if car.keil.is_file() and car.netlist.is_file():
        result["car"] = car
    return result


def intent(text, kind):
    found = [k for k, pattern in (("key", r"按键|按钮|按下|按了|开关|button|\b(?:key|btn|sw)\d*\b"),
                                  ("led", r"灯|(?<![a-z0-9])led\d*(?![a-z0-9])|发光二极管"),
                                  ("oled", r"屏|oled|ssd1306|i[2²]c|scl|sda|时钟线|数据线"))
             if re.search(pattern, text, re.I)]
    if len(found) == 1:
        return found[0]
    if not found and re.search(EVIDENCE + r"|哪|下一步|怎么|为什么|确认|复查|建议|修改|再查|核对|修复|原因|查一下", text):
        return kind
    return None


def explain(report, text):
    kind, status = report["check"], report["status"]
    if status == UNKNOWN:
        if not report["target"] and any("编译目标" in i for i in report["issues"]):
            return "你在 Keil 中用了哪个编译目标？请点选目标，或直接回复它的名称，我会重新核对。"
        issues = report["issues"] + [i for s in report["signals"] for i in s["issues"]]
        return "暂时无法判断。" + (issues[0] if issues else "请补充接线或代码证据。")
    if re.search(EVIDENCE, text):
        locations = []
        for s in report["signals"]:
            for u in s["initialization"] + s["actions"]:
                locations += [f"{u['file']}:{u['line']} {u['function']} → {u['gpio']}", *u["definitions"]]
        return "可从以下位置复核。\n" + "\n".join(dict.fromkeys(locations))[:1100]
    if status == OK:
        return "图纸与当前目标的引脚一致。" + {
            "key": "请再测量按下、松开时的输入电平，并确认实际烧录版本。",
            "led": "请再检查指示灯的极性、点亮电平和实际供电。",
            "oled": "请再检查屏幕的供电、设备地址以及通信时序。"}[kind]
    rows = [s for s in report["signals"] if s["status"] == WRONG]
    if kind == "oled" and len(rows) == 2 and all(
            s["actions"][0]["gpio"] == other["gpio"] for s, other in zip(rows, reversed(rows))):
        return "时钟 SCL 和数据 SDA 的写入引脚正好互换。请按当前接线分别核对两处定义，保留正确的初始化。"
    parts = []
    for s in rows:
        expected = s["gpio"]
        verb = "读" if kind == "key" else "写"
        if expected not in {u["gpio"] for u in s["initialization"]}:
            parts.append(f"{s['role']} 应接 {expected}，请复核初始化。")
        action = s["actions"][0]
        if action["gpio"] != expected:
            parts.append(f"{action['file']} 第 {action['line']} 行{verb}了 {action['gpio']}，"
                         f"图上接的是 {expected}。请核对 {action['pin_expression']}。")
            if expected in {u["gpio"] for u in s["initialization"]}:
                parts.append("初始化已包含正确引脚，可先保留。")
    return "".join(parts)


def answer(catalog, body):
    if not isinstance(body, dict) or any(not isinstance(v, str) for v in body.values()):
        raise ValueError
    project, kind = body.get("project"), body.get("kind")
    target, variant = body.get("target", ""), body.get("variant", "")
    provider, question = body.get("provider", "local"), body.get("question", "").strip()
    if (project not in catalog or kind not in KINDS or provider not in ("local", "deepseek")
            or len(question) > 512 or len(target) > 256
            or variant and variant not in catalog[project].variants):
        raise ValueError

    def execute(selected):
        active = project
        selected_variant, selected_target = variant, target
        if project in KINDS and selected != project:
            active = selected
            selected_variant, selected_target = "", catalog[active].target
        report = catalog[active].run(selected, selected_target, selected_variant)
        state.update(project=active, variant=selected_variant,
                     target=report["target"] or selected_target, kind=selected)
        return report

    state = dict(project=project, variant=variant, target=target, kind=kind)
    if provider == "deepseek":
        prompt = question or f"请检查{LABEL[kind]}"
        if question and intent(question, kind) == kind and not intent(question, None):
            prompt = LABEL[kind] + " " + question
        result = deepseek.run(prompt, execute, api_key=body.get("key") or None)
        return dict(result, state=state)
    targets = catalog[project].targets() if question else []
    choices = [t for t in targets if re.search(
        r"(?<![a-z0-9_])" + re.escape(t) + r"(?![a-z0-9_])", question, re.I)]
    selected = intent(question, kind) if question else kind
    if len(choices) > 1:
        return dict(answer="请指定一个编译目标，或用上方的下拉框逐个复查。", state=state,
                    model=LOCAL, report=None, trace=[], verified=False)
    if choices and (question.casefold() == choices[0].casefold()
                    or re.search("用|目标|切换|选择|编译|复查|换到", question)):
        target = choices[0]
        selected = selected or kind
    if not selected:
        return dict(answer="想查按键、指示灯还是显示屏？请一次选择一项。", state=state,
                    model=LOCAL, report=None, trace=[], verified=False)
    report = execute(selected)
    return dict(answer=explain(report, question), state=state, model=LOCAL, report=report,
                trace=["定位" + LABEL[selected], "核对图纸与代码", report["status"]], verified=False)


def archive():
    return [json.loads((ROOT / f"docs/evidence/key/K{i}.json").read_bytes()) for i in (1, 2, 3)]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        return self.headers.get("Host") == self.server.host

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {})
        assets = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                  "/app.js": ("app.js", "text/javascript"), "/mark.svg": ("mark.svg", "image/svg+xml")}
        if self.path in assets:
            name, mime = assets[self.path]
            return self.send(200, (UI / name).read_bytes(), mime)
        if self.path == "/api/config":
            return self.send(200, dict(projects={k: p.meta() for k, p in self.server.catalog.items()},
                                       model=deepseek.DEFAULT_MODEL,
                                       configured=bool(os.environ.get("DEEPSEEK_API_KEY"))))
        if self.path == "/api/archive":
            return self.send(200, archive())
        self.send(404, {})

    def do_POST(self):
        # Windows 关闭仍有未读请求体的连接时可能丢弃响应。先限量接收，再检查来源与解析。
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 < size <= 65536:
                raise ValueError
            self.connection.settimeout(10)
            raw = self.rfile.read(size)
            if len(raw) != size or size > 8192:
                raise ValueError
        except (ValueError, OSError):
            return self.send(400, dict(error="请求不完整或超过长度限制。"))
        if not (self.allowed() and self.headers.get("Origin") == "http://" + self.server.host
                and self.headers.get_content_type() == "application/json"
                and self.headers.get("X-PinCheck") == "1"):
            return self.send(403, {})
        if self.path not in ("/api/check", "/api/trial"):
            return self.send(404, {})
        try:
            body = json.loads(raw.decode("utf-8"))
            if not self.server.lock.acquire(False):
                return self.send(409, dict(error="上一项检查还在运行，请稍后重试。"))
            try:
                if self.path == "/api/trial":
                    from tools.deepseek_trial import trial
                    if not isinstance(body, dict) or not isinstance(body.get("key", ""), str):
                        raise ValueError
                    data = trial(body.get("key") or None)
                else:
                    data = answer(self.server.catalog, body)
            finally:
                self.server.lock.release()
        except deepseek.DeepSeekError as exc:
            return self.send(422, dict(error=str(exc), code=exc.code))
        except (ValueError, TypeError, RecursionError):
            return self.send(400, dict(error="请检查项目、编译目标及问题。"))
        except Exception:
            return self.send(500, dict(error="检查未完成，请核对本地工程和输出权限。"))
        self.send(200, data)


def create_server(port, catalog):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.host = f"127.0.0.1:{server.server_port}"
    server.catalog = catalog
    server.lock = Lock()
    return server


def pick_inputs(ask):
    board = ask(title="选择电路连接清单或单页工程",
                filetypes=[("嘉立创元件连接清单或工程", "*.enet *.eprj3")])
    if not board:
        return None
    keil = ask(title="选择对应的 Keil 工程", initialdir=str(Path(board).parent),
               filetypes=[("Keil 工程", "*.uvprojx")])
    if not keil:
        return None
    if Path(board).suffix.lower() not in (".enet", ".eprj3") or Path(keil).suffix.lower() != ".uvprojx":
        raise ValueError("需要 .enet 或 .eprj3 文件和对应的 .uvprojx 文件。")
    return Path(board), Path(keil)


def main():
    parser = argparse.ArgumentParser(description="PinCheck 本机工作台，只读核对引脚。")
    parser.add_argument("--port", type=int, default=8716)
    parser.add_argument("--open", action="store_true", help="启动时打开默认浏览器")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--pick", action="store_true", help="通过本机文件对话框选择电路和固件")
    inputs.add_argument("--project", type=Path, help="单页 .eprj3 工程索引")
    inputs.add_argument("--netlist", type=Path, help=".enet 网表")
    parser.add_argument("--page")
    parser.add_argument("--keil", type=Path)
    parser.add_argument("--target", default="")
    parser.add_argument("--mcu", default="U1")
    parser.add_argument("--check", choices=KINDS, default="key")
    for kind, default in DEFAULT_REFS.items():
        parser.add_argument("--" + kind, default=default, help=LABEL[kind] + "位号")
    args = parser.parse_args()
    if args.pick:
        if args.keil:
            parser.error("--pick 已包含固件选择，请省略 --keil")
        try:
            from tkinter.filedialog import askopenfilename
        except ImportError:
            parser.error("本机没有安装 Tk，请使用 --netlist 和 --keil。")
        try:
            selection = pick_inputs(askopenfilename)
        except ValueError as err:
            parser.error(str(err))
        if not selection:
            return
        board, args.keil = selection
        if board.suffix.lower() == ".enet":
            args.netlist = board
        else:
            args.project = board
    if bool(args.keil) != bool(args.netlist or args.project) or (args.page and not args.project):
        parser.error("自定义工程需要 --keil 配合 --netlist 或 --project，--page 仅用于 --project")
    catalog = projects()
    if args.keil:
        custom = Project(args.keil.stem, "官方 CLI 副本导出" if args.project else "自选网表",
                         args.keil, args.netlist, args.project, args.page, args.mcu,
                         {k: getattr(args, k) for k in KINDS}, args.check, args.target)
        catalog = {"custom": custom, **catalog}
    try:
        httpd = create_server(args.port, catalog)
    except OSError:
        parser.error("端口无法使用，请用 --port 0 自动选择可用端口。")
    with httpd:
        url = "http://" + httpd.host
        print(f"PinCheck 已启动 {url}   按 Ctrl+C 停止", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
