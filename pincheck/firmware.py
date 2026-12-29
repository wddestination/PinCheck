"""只读扫描 Keil C 工程中直接使用 STM32 标准库的 GPIO 语句。

仅分析目标选中的工程内源码，不调用编译器或工程脚本。支持对象宏和简单条件编译。
结果列出静态调用位置，不能据此断言运行时一定执行了某条路径。
"""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re
from xml.etree import ElementTree as ET


_IDENT = r"[A-Za-z_]\w*"
_OLED_WRITE = r"(?i:OLED_W_(?:SCL|SDA))"
_COMMENTS = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""", re.S)
_EVENTS = re.compile(
    rf"\b(?P<var>{_IDENT})\s*\.\s*GPIO_Pin\s*=(?!=)\s*(?P<value>[^;{{}}]+);"
    r"|\b(?P<func>GPIO_(?:Init|SetBits|ResetBits|WriteBit|ReadInputDataBit|ReadOutputDataBit))"
    rf"\s*\(|\b(?P<wrapper>{_OLED_WRITE})\s*\("
    r"|(?P<brace>[{}])"
)
_PORT = re.compile(r"GPIO([A-G])")
_PIN = re.compile(r"GPIO_Pin_([0-9]|1[0-5])")
_LIBRARY = re.compile(
    r"(?:core_cm3|system_stm32f10x|misc|stm32f10x(?:_(?:adc|bkp|can|cec|crc|dac|dbgmcu|"
    r"dma|exti|flash|fsmc|gpio|i2c|iwdg|pwr|rcc|rtc|sdio|spi|tim|usart|wwdg))?)\.[ch]", re.I)
_C_HEADER = re.compile(r"(?:stdbool|stdint|stdio|stdlib|string|math|stdarg|stddef|limits)\.h")


def _support_file(path):
    """识别 CMSIS 和标准库本身。用户文件不能只因同名就被忽略。"""
    if not _LIBRARY.fullmatch(path.name):
        return None
    text = _text(path)
    if not (re.search(r"@file\s+" + re.escape(path.name) + r"\b", text[:1024], re.I)
            and re.search(r"CMSIS|MCD Application Team", text[:1024])):
        return None
    # 修改过的库里也可能有板级调用。只跳过声明和函数定义。
    body = _COMMENTS.sub(_uncomment, text)
    for m in _EVENTS.finditer(body):
        if m["var"] or m["wrapper"] or (
                m["func"] and not re.match(r"\s*GPIO_TypeDef\s*\*", body[m.end():])):
            return None
    return set(re.findall(rf"^\s*#\s*define\s+({_IDENT})", body, re.M))


@dataclass(frozen=True)
class _Wrapper:
    parameter: str
    body: str


def _text(path):
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("gbk")
        except UnicodeDecodeError:
            raise ValueError("无法按 UTF-8 或 GBK 解码") from None


def _local(root, base, name):
    # 在任何文件读取之前拒绝盘符、UNC、父目录越界和指向工程外的链接。
    win = PureWindowsPath(name)
    if win.anchor or ":" in name or any(p.upper().partition(".")[0] in {"CON", "AUX", "NUL", "PRN"}
                                         for p in win.parts):
        return None
    candidate = base.joinpath(*win.parts).resolve()
    return candidate if candidate.is_relative_to(root) else None


def _condition(expr, macros):
    """只解释明确支持的条件。未知语法直接报缺证据，不执行表达式。"""
    def defined(m):
        return str(int((m[1] or m[2]) in macros))

    expr = re.sub(rf"\bdefined\s*(?:\(\s*({_IDENT})\s*\)|\s+({_IDENT}))", defined, expr)
    values = []
    for term in expr.split("||"):
        factors = []
        for part in term.split("&&"):
            match = re.fullmatch(rf"\s*(!?)\s*([01]|{_IDENT})\s*", part)
            if not match:
                raise ValueError("无法确定条件编译分支 " + expr)
            value = macros.get(match[2], (match[2], ""))[0]
            if value not in ("0", "1"):
                raise ValueError("缺少可判断的条件宏 " + match[2])
            factors.append((value == "1") != bool(match[1]))
        values.append(all(factors))
    return any(values)


def _uncomment(match):
    value = match[0]
    if value.startswith(('"', "'")):
        return value
    return " " + "\n" * value.count("\n")


def _source(path, root, dirs, macros, support, opaque, stack=()):
    """按预处理顺序产生带文件名、行号的活动语句。每个 .c 都有自己的宏表。"""
    if path in stack or len(stack) >= 32:
        raise ValueError("头文件循环引用或层级过深")
    name = path.relative_to(root).as_posix()
    symbols = support[name] if name in support else _support_file(path)
    if symbols is not None:
        support[name] = symbols
        opaque.update(symbols)
        return
    states = []
    active = True
    for line, raw in enumerate(_COMMENTS.sub(_uncomment, _text(path)).splitlines(), 1):
        loc = f"{name}:{line}"
        if raw.endswith("\\") and active:
            raise ValueError(f"{loc} 暂不支持续行，请提供预处理后源码")
        directive = re.match(r"^\s*#\s*(\w+)\b(.*)", raw)
        if not directive:
            if active:
                yield name, line, _COMMENTS.sub(lambda m: " " * len(m[0]), raw)
            continue
        key, arg = directive[1], directive[2].strip()
        conditional = ((key in ("if", "ifdef", "ifndef") and active) or
                       (key == "elif" and states and states[-1] == (True, False)))
        if conditional:
            # 未展开的支持库可能定义了这些符号，不能误认为它们一定未定义。
            unknown = opaque.intersection(re.findall(_IDENT, arg)).difference(macros)
            if unknown:
                raise ValueError(f"{loc} 依赖未展开的库条件宏 {min(unknown)}")
        if key in ("if", "ifdef", "ifndef"):
            parent = active
            if active:
                if key == "if":
                    active = _condition(arg, macros)
                elif re.fullmatch(_IDENT, arg):
                    active = (arg in macros) == (key == "ifdef")
                else:
                    raise ValueError(f"{loc} 无法确定条件编译分支")
            states.append((parent, active))
        elif key in ("elif", "else", "endif"):
            if not states:
                raise ValueError(f"{loc} 条件编译不配对")
            parent, taken = states.pop()
            active = parent
            if key != "endif":
                active = parent and not taken and (key == "else" or _condition(arg, macros))
                states.append((parent, taken or active))
        elif active and key == "define":
            m = re.fullmatch(rf"({_IDENT})(?:\s+(.*))?", arg)
            if m:
                macros[m[1]] = (m[2] or "", loc)
            else:
                # 只在调用处采证，不能把从未调用的函数式宏算作写入。
                wrapper = re.fullmatch(rf"({_OLED_WRITE})\(\s*({_IDENT})\s*\)\s*(.*)", arg)
                if wrapper:
                    macros[wrapper[1]] = (_Wrapper(wrapper[2], wrapper[3]), loc)
                elif re.match(rf"{_OLED_WRITE}\(", arg):
                    raise ValueError(f"{loc} 无法确定显示屏写入宏")
        elif active and key == "undef":
            macros.pop(arg, None)
            opaque.discard(arg)
        elif active and key == "error":
            raise ValueError(f"{loc} 触发 #error，请核对编译目标及宏定义")
        elif active and key == "include":
            m = re.fullmatch(r'["<]([^">]+)[">]', arg)
            if not m:
                raise ValueError(f"{loc} 无法确定头文件")
            search = [path.parent, *dirs] if arg.startswith('"') else dirs
            for directory in search:
                item = _local(root, directory, m[1])
                if item and item.is_file():
                    yield from _source(item, root, dirs, macros, support, opaque, stack + (path,))
                    break
            else:
                if (arg.startswith('"') and not _C_HEADER.fullmatch(m[1])
                        and not re.fullmatch(r"(?:stm32f10x(?:_\w+)?|core_cm3)\.h", m[1])):
                    raise ValueError(f"{loc} 头文件缺失或在工程目录外")
    if states:
        raise ValueError(f"{name} 缺少 #endif")


def _expand(expr, macros, refs, seen=()):
    if len(seen) >= 24 or len(refs) > 64:
        raise ValueError("宏展开超限")

    def sub(m):
        symbol = m[0]
        if symbol in seen:
            raise ValueError(f"宏循环引用 {symbol}")
        if symbol not in macros or _PIN.fullmatch(symbol) or _PORT.fullmatch(symbol):
            return symbol
        value, site = macros[symbol]
        if isinstance(value, _Wrapper):
            raise ValueError("引脚表达式不支持函数式宏")
        refs.append(f"{site} {symbol}={value}")
        return _expand(value, macros, refs, seen + (symbol,))
    return re.sub(_IDENT, sub, expr)


def _args(text):
    args = []
    start = depth = 0
    for i, c in enumerate(text):
        if depth == 0 and c in ",)":
            args.append(text[start:i].strip())
            start = i + 1
            if c == ")":
                return args, i + 1
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c in ";{}":
            break
    raise ValueError("GPIO 调用参数不完整")


def _unwrap(value):
    value = value.strip()
    while value.startswith("(") and value.endswith(")"):
        _, length = _args(value[1:])
        if length != len(value) - 1:
            break
        value = value[1:-1].strip()
    return value


def _wrapper_call(wrapper, args, macros, refs):
    definition, site = macros[wrapper]
    if not isinstance(definition, _Wrapper) or len(args) != 1 or not args[0]:
        raise ValueError(f"无法展开 {wrapper} 写入宏")
    match = re.match(r"GPIO_WriteBit\s*\(", definition.body)
    if match:
        parts, n = _args(definition.body[match.end():])
        if (len(parts) == 3 and not definition.body[match.end() + n:].strip()
                and not re.search(rf"\b{definition.parameter}\b", ",".join(parts[:2]))):
            refs.append(f"{site} {wrapper}({definition.parameter})={definition.body}")
            return parts
    raise ValueError(f"{site} {wrapper} 不是固定端口与引脚的单条写入")


def _context(caller, operation, value):
    """裸脚号只从明确的函数定义或包装宏获取用途，不能从文件名猜测。"""
    if not _PIN.fullmatch(_unwrap(value)):
        return {}
    name = caller.upper()
    if re.fullmatch(r"(KEY|BTN|BUTTON)\d*_(INIT|GETNUM|GETSTATE|READ|SCAN|TICK)", name):
        return {"caller": caller, "role_hint": "KEY"}
    if re.fullmatch(r"LED\d*_(INIT|ON|OFF|TURN|TOGGLE|WRITE)", name):
        return {"caller": caller, "role_hint": "LED"}
    if operation == "write" and re.fullmatch(_OLED_WRITE, name):
        return {"caller": caller, "role_hint": name[-3:]}
    if operation == "init" and re.fullmatch(r"OLED_(?:(?:GPIO|I2C)_)?INIT", name):
        return {"caller": caller}
    return {}


def _pair_oled(uses):
    """用同文件的两条独立写线给初始化分配角色，无完整一一对应则留空。"""
    for file in {u["file"] for u in uses if u.get("role_hint") in {"SCL", "SDA"}}:
        local = [u for u in uses if u["file"] == file]
        writes = {(u["gpio"], u["role_hint"]) for u in local if u.get("role_hint") in {"SCL", "SDA"}}
        pins = dict(writes)
        init = [u for u in local if u["operation"] == "init"
                and u.get("caller", "").upper().startswith("OLED_")]
        if (len(writes) == len(pins) == 2 and set(pins.values()) == {"SCL", "SDA"}
                and {u["gpio"] for u in init} == set(pins)):
            for u in init:
                u["role_hint"] = pins[u["gpio"]]


def _scan_file(source, macros, issues):
    # 在同一语句结束前缓存换行，保留每一行原始位置。
    pins, pending, rows = {}, "", []
    depth, caller = 0, ""
    for file, line, raw in source:
        if not raw.strip():
            continue
        rows.append((len(pending), file, line))
        pending += raw + "\n"
        if not any(c in raw for c in ";{}"):
            continue
        for match in _EVENTS.finditer(pending):
            _, filename, number = next(row for row in reversed(rows) if row[0] <= match.start())
            loc = f"{filename}:{number}"
            if match["brace"]:
                pins.clear()
                if match["brace"] == "{":
                    if not depth:
                        signature = re.search(rf"\b({_IDENT})\s*\([^;{{}}()]*\)\s*$",
                                              pending[:match.start()])
                        caller = signature[1] if signature else ""
                    depth += 1
                else:
                    depth = max(0, depth - 1)
                    if not depth:
                        caller = ""
                continue
            refs = []
            try:
                if match["var"]:
                    symbol = match["var"]
                    pins.pop(symbol, None)
                    value = match["value"].strip()
                    pins[symbol] = (value, _expand(value, macros, refs), refs, loc)
                    continue
                func = match["func"]
                wrapper = match["wrapper"]
                if wrapper and wrapper not in macros:
                    continue  # 普通 C 函数只在函数体内记录一次。
                args, length = _args(pending[match.end():])
                if wrapper:
                    args = _wrapper_call(wrapper, args, macros, refs)
                    func = "GPIO_WriteBit"
                if len(args) != (3 if func == "GPIO_WriteBit" else 2):
                    raise ValueError("参数数量不符")
                call = pending[match.start():match.end() + length]
                port = _PORT.fullmatch(_unwrap(_expand(args[0], macros, refs)))
                if not port:
                    raise ValueError("无法展开端口 " + args[0])
                if func == "GPIO_Init":
                    operation = "init"
                    addr = re.fullmatch(rf"&\s*({_IDENT})", args[1])
                    if not addr or addr[1] not in pins:
                        raise ValueError("缺少可确定的 GPIO_Pin 赋值")
                    value, mask, evidence, assigned = pins[addr[1]]
                    refs.extend(evidence)
                    refs.append(f"{assigned} {addr[1]}.GPIO_Pin={value}")
                    call = f"{addr[1]}.GPIO_Pin = {value}; {call}"
                else:
                    operation = "read" if func.startswith("GPIO_Read") else "write"
                    value = args[1]
                    mask = _expand(value, macros, refs)
                bits = [_PIN.fullmatch(_unwrap(v)) for v in _unwrap(mask).split("|")]
                if not all(bits) or (len(bits) > 1 and func not in ("GPIO_Init", "GPIO_SetBits", "GPIO_ResetBits")):
                    context = f"（赋值于 {assigned}）" if operation == "init" else ""
                    raise ValueError(f"无法确定引脚 {value}{context}")
                for bit in bits:
                    yield dict(operation=operation, gpio=f"P{port[1]}{bit[1]}", file=filename,
                               line=number, expression=" ".join(call.split()), function=func,
                               pin_expression=value, definitions=refs,
                               **_context(wrapper or caller, operation, value))
            except ValueError as err:
                issues.append(f"{loc} {err}")
        pending, rows = "", []


def scan(project: Path, target: str | None = None) -> dict:
    """从选定目标的工程内 C 文件提取引脚证据。无法确认的输入在 issues 中说明。"""
    result = {"target": None, "uses": [], "issues": []}
    issues = result["issues"]
    support = {}
    try:
        project = Path(project).resolve()
        root = project.parent
        xml = _text(project)
        if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
            raise ValueError("不支持包含 DTD 或实体定义的工程文件")
        targets = ET.fromstring(xml).findall("./Targets/Target")
        names = [(t.findtext("TargetName") or "").strip() for t in targets]
        if target is None and len(names) == 1:
            target = names[0]
        if not target or names.count(target) != 1:
            raise ValueError("请指定唯一的 Keil 编译目标，可选 " + "、".join(names))
        result["target"] = target
        selected = targets[names.index(target)]
        for group in selected.findall("./Groups/Group"):
            for entry in group.findall("./Files/File"):
                filepath = entry.findtext("FilePath", "").strip()
                if not filepath.lower().endswith(".c"):
                    continue
                if any(node.findtext(".//CommonProperty/IncludeInBuild") == "0"
                       for node in (group.find("GroupOption"), entry.find("FileOption")) if node is not None):
                    continue
                path = _local(root, root, filepath)
                if not path and re.fullmatch(r"stm32f10x_\w+\.c", PureWindowsPath(filepath).name):
                    continue
                if not path or not path.is_file():
                    issues.append("目标包含缺失或位于工程目录外的 C 文件")
                    continue
                macros, dirs = {}, []
                for node in (selected.find("TargetOption"), group.find("GroupOption"), entry.find("FileOption")):
                    if node is None:
                        continue
                    for opts in node.findall(".//Cads/VariousControls"):
                        for item in re.split(r"[,;\s]+", opts.findtext("Define", "")):
                            if item:
                                key, sep, val = item.partition("=")
                                macros[key] = (val if sep else "1", f"{project.name} [{target}]")
                        for item in re.split(r"[,;\s]+", opts.findtext("Undefine", "")):
                            macros.pop(item, None)
                        for item in opts.findtext("IncludePath", "").split(";"):
                            directory = _local(root, root, item.strip().strip('"'))
                            if item and directory:
                                dirs.append(directory)
                try:
                    source = _source(path, root, dirs, macros, support, set())
                    uses = list(_scan_file(source, macros, issues))
                    _pair_oled(uses)
                    result["uses"].extend(uses)
                except ValueError as err:
                    issues.append(f"{path.relative_to(root).as_posix()} {err}")
        if not result["uses"] and not issues:
            issues.append("未找到可确认的标准库 GPIO 调用")
        if support:
            result["support_files"] = sorted(support)
    except (ValueError, ET.ParseError) as err:
        issues.append(str(err))
    except (OSError, RuntimeError):
        issues.append("无法读取 Keil 工程或其本地源码，请检查路径与权限")
    return result
