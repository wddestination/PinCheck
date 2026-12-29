"""在嘉立创 2.0 网表中追踪信号，再与所选目标的标准库调用对照。"""
import re
from dataclasses import dataclass


OK, WRONG, UNKNOWN = "一致", "不一致", "待确认"
DEFAULT_REFS = {"led": "D1", "key": "SW1", "oled": "J1"}
ROLES = {"led": ("LED",), "key": ("KEY",), "oled": ("SCL", "SDA")}
ALIASES = {"LED": ("LED", "LAMP"), "KEY": ("KEY", "BTN", "BUTTON"),
           "SCL": ("SCL", "BUS_CLOCK"), "SDA": ("SDA", "BUS_DATA")}

# ST DS5319 表 5，LQFP48 列。保留电源等脚位的位置，避免错把脚号当端口号。
PINS = """- PC13 PC14 PC15 PD0 PD1 - - - PA0 PA1 PA2 PA3 PA4 PA5 PA6 PA7
PB0 PB1 PB2 PB10 PB11 - - PB12 PB13 PB14 PB15 PA8 PA9 PA10 PA11 PA12 PA13
- - PA14 PA15 PB3 PB4 PB5 PB6 PB7 - PB8 PB9 - -""".split()
PHYSICAL = {gpio: str(n) for n, gpio in enumerate(PINS, 1) if gpio != "-"}


@dataclass(frozen=True)
class Pin:
    ref: str
    number: str
    name: str
    net: str

    def label(self):
        return f"{self.ref}-{self.number}"


def _board(data, mcu):
    if not isinstance(data, dict) or data.get("version") != "2.0.0":
        raise ValueError("需要嘉立创 2.0.0 格式的 .enet 网表")
    parts = data.get("components")
    if not isinstance(parts, dict) or not parts:
        raise ValueError("网表缺少元件，请核对工程与图页")
    board = {}
    for comp in parts.values():
        props = comp.get("props") if isinstance(comp, dict) else None
        ref = props.get("Designator") if isinstance(props, dict) else None
        if not isinstance(ref, str) or not ref.strip() or ref in board:
            raise ValueError("网表中存在缺失或重复的位号")
        if ref == mcu and props.get("Manufacturer Part") != "STM32F103C8T6":
            raise ValueError(f"请确认 {mcu} 的型号为 STM32F103C8T6")
        raw = comp.get("pinInfoMap")
        if not isinstance(raw, dict):
            raise ValueError(f"{ref} 缺少引脚清单")
        pins = []
        for number, record in raw.items():
            if (not isinstance(record, dict) or not number or record.get("number") != number
                    or not all(isinstance(record.get(k), str) for k in ("name", "net"))):
                raise ValueError(f"{ref} 引脚字段缺失或脚号冲突")
            name = record["name"]
            if ref == mcu:
                name = name.partition("-")[0]
                if PHYSICAL.get(name) != number and (name in PHYSICAL or number in PHYSICAL.values()):
                    raise ValueError(f"{ref}-{number} 的脚名 {name} 与 LQFP48 封装不符")
            pins.append(Pin(ref, number, name, record["net"]))
        board[ref] = pins
    if not board.get(mcu):
        raise ValueError(f"未找到芯片 {mcu} 的引脚")
    return board


def _bus_role(name):
    return {word for word in re.split(r"[^A-Z0-9]+", name.upper()) if word in ("SCL", "SDA")}


def _trace(board, mcu, ref, role):
    """只沿同一非空网络走线。灯仅支持跨过一个明确的串联电阻。"""
    if not board.get(ref):
        raise ValueError(f"没有找到 {ref}，请核对外设位号")
    # 公共地和电源不能把任意下拉或上拉电阻当作灯的限流电阻。
    positive = {"VCC", "VDD", "3V3", "3.3V", "5V", "VCC3V3", "VCC_3V3"}
    rails = {"0", "GND", "AGND", "DGND", "VSS"} | positive
    rails.update(p.net.upper() for p in board[mcu] if p.name.startswith(("VSS", "VDD", "VBAT")))
    def signal(net):
        return bool(net.strip()) and net.strip().lstrip("+").upper() not in rails

    candidates = []
    for endpoint in board[ref]:
        if not signal(endpoint.net):
            continue
        if role in ("SCL", "SDA"):
            labels = _bus_role(endpoint.name) | _bus_role(endpoint.net)
            if len(labels) > 1:
                raise ValueError(f"{endpoint.label()} 的脚名与网络角色冲突")
            if role not in labels:
                continue
        if role == "LED":
            for part, pair in board.items():
                if not re.fullmatch(r"R\d+", part) or len(pair) != 2:
                    continue
                for near, far in (pair, pair[::-1]):
                    # 低电平点亮的灯可能由引脚直连阴极，限流电阻在阳极与电源之间。
                    if (len(board[ref]) == 2 and endpoint.name.upper() in ("C", "K")
                            and far.net.strip().lstrip("+").upper() in positive
                            and signal(near.net) and near.net != endpoint.net):
                        for anode in board[ref]:
                            if anode.name.upper() != "A" or anode.net != near.net:
                                continue
                            for pin in board[mcu]:
                                if pin.name in PHYSICAL and pin.net == endpoint.net:
                                    path = (f"{pin.label()} — {pin.net} — {endpoint.label()} / "
                                            f"{anode.label()} — {anode.net} — {near.label()} / "
                                            f"{far.label()} — {far.net}")
                                    candidates.append((pin, path))
                    if far.net != endpoint.net or not signal(near.net) or near.net == far.net:
                        continue
                    for pin in board[mcu]:
                        if pin.name in PHYSICAL and pin.net == near.net:
                            candidates.append((pin, f"{pin.label()} — {pin.net} — {near.label()} / "
                                                    f"{far.label()} — {far.net} — {endpoint.label()}"))
        else:
            for pin in board[mcu]:
                if pin.name in PHYSICAL and pin.net == endpoint.net:
                    candidates.append((pin, f"{pin.label()} — {pin.net} — {endpoint.label()}"))
    if len(candidates) != 1:
        detail = "、".join(p.label() for p, _ in candidates) or "无明确连接"
        raise ValueError(f"{ref} 的 {role} 路径无法唯一确定（{detail}），请核对接线和信号标注")
    return candidates[0]


def _roles(expr):
    return {role for role, aliases in ALIASES.items() for word in aliases
            if re.search(rf"(?<![A-Z0-9]){word}(?![A-Z0-9])", expr.upper())}


def _use_roles(use):
    explicit = _roles(use["pin_expression"])
    hint = use.get("role_hint")
    if hint in ALIASES and not explicit:
        return {hint}
    return explicit


def _compare(role, wire, fw, mcu):
    pin, path = wire
    operation = "read" if role == "KEY" else "write"
    uses = [(use, _use_roles(use)) for use in fw["uses"]]
    init = [u for u, names in uses if u["operation"] == "init" and role in names]
    # 同时释放 SCL 和 SDA 不能说明各自承担什么角色，必须有独立读写。
    actions = [u for u, names in uses if u["operation"] == operation and names == {role}]
    row = {"role": role, "gpio": pin.name, "path": path, "status": UNKNOWN,
           "initialization": init, "actions": actions, "issues": []}
    actual = {u["gpio"] for u in actions}
    configured = {u["gpio"] for u in init}
    if fw["issues"]:
        return row
    if role == "KEY" and any(u["function"] != "GPIO_ReadInputDataBit" for u in actions):
        row["issues"].append("发现了输出寄存器读取，请确认按键实际读取输入电平的位置")
        return row
    if len(actual) != 1 or not configured:
        row["issues"].append(f"请确认 {role} 的引脚宏及独立初始化、读写位置，存在缺项或多个候选")
        return row
    if len(configured) > 1 and not (len(configured) == 2 and all(
            _roles(u["pin_expression"]) == {"SCL", "SDA"} for u in init)):
        row["issues"].append(f"{role} 有多个初始化引脚，请明确要检查的信号")
        return row
    row["status"] = OK
    if pin.name not in configured:
        row["status"] = WRONG
        row["issues"].append(f"初始化未包含 {pin.name}，请复核初始化配置")
    if actual != {pin.name}:
        row["status"] = WRONG
        gpio = next(iter(actual))
        where = f"{mcu}-{PHYSICAL[gpio]}" if gpio in PHYSICAL else "该封装无此脚"
        action = "读取" if operation == "read" else "写入"
        row["issues"].append(f"实际{action} {gpio}（{where}），请核对{action}参数，图上为 {pin.name}")
    return row


def check(data, firmware, kind, *, mcu="U1", ref=None):
    """返回可序列化的证据。缺失、冲突和多个候选都不能当作一致。"""
    ref = ref or DEFAULT_REFS[kind]
    result = {"check": kind, "ref": ref, "mcu": mcu, "target": firmware["target"],
              "status": UNKNOWN, "signals": [], "issues": list(firmware["issues"])}
    try:
        board = _board(data, mcu)
        wires = {r: _trace(board, mcu, ref, r) for r in ROLES[kind]}
        if len({p.net for p, _ in wires.values()}) != len(wires):
            raise ValueError("时钟与数据无法区分，请核对接口接线")
        rows = [_compare(r, wire, firmware, mcu) for r, wire in wires.items()]
        result["signals"] = rows
        statuses = {row["status"] for row in rows}
        if UNKNOWN not in statuses:
            result["status"] = WRONG if WRONG in statuses else OK
    except ValueError as exc:
        result["issues"].append(str(exc))
    return result
