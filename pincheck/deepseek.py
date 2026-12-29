"""DeepSeek 只决定检查对象和复核步骤。路径、源码和最终判定留在本机。"""
from __future__ import annotations

from collections.abc import Callable
from http.client import HTTPException, HTTPSConnection
import json
import os
import re

from .check import OK, WRONG, UNKNOWN


DEFAULT_MODEL = "deepseek-flash"
_MODELS = (DEFAULT_MODEL, "deepseek-v4-flash", "deepseek-v4-pro")
_ROLE = {"key": ("KEY",), "led": ("LED",), "oled": ("SCL", "SDA")}
_LABEL = {"key": "按键", "led": "指示灯", "oled": "显示接口"}
_TOOL = {
    "type": "function",
    "function": {
        "name": "pincheck",
        "description": "选择一项只读静态检查。按键用 key，指示灯用 led，软件 I²C 屏幕用 oled，需求不清用 clarify。",
        "parameters": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": [*_ROLE, "clarify"]}},
            "required": ["kind"],
            "additionalProperties": False,
        },
    },
}
_SYSTEM = (
    "你是 PinCheck 助手。用户消息只含经本地筛选的现象词。只调用一次 pincheck。"
    "如果没有明确外设或涉及多项且无法判断重点，使用 clarify。"
    "收到工具结果后仅返回一个 JSON 对象，包含 status 和 next 两个字段。"
    "status 必须逐字保留工具判定，next 必须从 options 中选择一个最合适的复核步骤编号。"
    '例如 {"status":"待确认","next":"target"}。未验证实际硬件。'
)


class DeepSeekError(RuntimeError):
    """可以交给界面显示的固定错误，不包含请求、认证信息或响应正文。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _request(payload, key, timeout):
    # 固定 TLS 目标，不跟随跳转，避免将 Authorization 转发给其他主机。
    conn = HTTPSConnection("api.deepseek.com", timeout=timeout)
    try:
        conn.request("POST", "/chat/completions", body=json.dumps(payload).encode(),
                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            errors = {
                401: ("auth", "DeepSeek 认证失败，请在本机检查密钥。"),
                402: ("balance", "DeepSeek API 余额不足，请核对平台账户。"),
                429: ("rate_limit", "DeepSeek 请求过于频繁，请稍后重试。"),
            }
            raise DeepSeekError(*errors.get(response.status, (
                "provider", f"DeepSeek 返回 HTTP {response.status}，可先使用本地检查。")))
        data = response.read(65537)
        if len(data) > 65536:
            raise DeepSeekError("protocol", "DeepSeek 返回内容过长。")
        choice, = json.loads(data, object_pairs_hook=_unique)["choices"]
        msg = choice["message"]
        expected_finish = "tool_calls" if payload["tool_choice"] == "required" else "stop"
        if (not isinstance(msg, dict) or msg.get("role") != "assistant" or
                choice.get("finish_reason") != expected_finish):
            raise DeepSeekError("protocol", "DeepSeek 返回的消息不完整。")
        return msg
    except TimeoutError:
        raise DeepSeekError("timeout", "DeepSeek 请求超时，请稍后重试。") from None
    except (HTTPException, OSError):
        raise DeepSeekError("network", "无法连接 DeepSeek 官方接口，请检查网络。") from None
    except (KeyError, IndexError, ValueError, TypeError, RecursionError):
        raise DeepSeekError("protocol", "无法解析 DeepSeek 响应。") from None
    finally:
        conn.close()


def _intent(question):
    # 白名单输出固定词；不发送未经处理的问题、文件名、粘贴的日志或代码。
    terms = {
        "按键": r"按键|按钮|按下|按了|开关|button|(?<![a-z0-9])(?:key|btn|sw)\d*(?![a-z0-9])",
        "指示灯": r"指示灯|发光二极管|灯|(?<![a-z0-9])led\d*(?![a-z0-9])",
        "显示屏": r"屏|显示器|oled|ssd1306",
        "双线通信": r"i[²2]c|scl|sda|时钟线|数据线",
        "无法响应": r"没反应|无反应|不响应|没响应|读不到",
        "显示异常": r"黑屏|花屏|不显示",
        "不亮": r"不亮|点不亮",
        "不能闪烁": r"不闪|闪烁异常",
        "接反": r"接反|接错|反了|交换",
        "初始化": r"初始化|init",
    }
    matches = [(m.start(), term) for term, pattern in terms.items()
               if (m := re.search(pattern, question, re.I))]
    return "，".join(t for _, t in sorted(matches)) or "未识别到外设或症状"


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate")
        out[k] = v
    return out


def _selection(message):
    try:
        call, = message["tool_calls"]
        fn = call["function"]
        args = json.loads(fn["arguments"], object_pairs_hook=_unique)
        if (call["type"] == "function" and fn["name"] == "pincheck"
                and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", call["id"])
                and isinstance(args, dict) and set(args) == {"kind"}
                and args["kind"] in (*_ROLE, "clarify")):
            return call["id"], args["kind"]
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    raise DeepSeekError("protocol", "模型没有给出唯一、合法的 PinCheck 工具调用，未执行。")


def _pins(items):
    return sorted({i["gpio"] for i in items
                   if re.fullmatch(r"P[A-G](?:[0-9]|1[0-5])", i.get("gpio", ""))})


def _evidence(report, kind):
    if report.get("check", kind) != kind or report["status"] not in (OK, WRONG, UNKNOWN):
        raise ValueError
    rows = []
    for s in report.get("signals", []):
        if s["role"] not in _ROLE[kind] or len(rows) >= len(_ROLE[kind]):
            raise ValueError
        rows.append({"role": s["role"], "board": _pins([s]),
                     "init": _pins(s["initialization"]), "action": _pins(s["actions"])})
    return {"status": report["status"], "signals": rows}


def _options(report, kind):
    if report["status"] == UNKNOWN:
        if not report.get("target") and any("编译目标" in x for x in report.get("issues", [])):
            return {"target": "请确认正在使用的 Keil 编译目标，再按该目标重新检查。"}
        return {"missing": "请补齐本地报告所列的接线、引脚定义或编译条件，再复查。"}
    if report["status"] == WRONG:
        return {
            "params": "只复核报告标出的冲突位置，保留已经匹配的配置。",
            "branch": "先核对当前编译分支及其生效的引脚定义，再复查差异。",
        }
    return {
        "runtime": "静态引脚对应正常，还需确认实际烧录版本和运行状态。",
        "hardware": {"key": "下一步可检查按下与松开时输入电平是否变化。",
                     "led": "下一步可核对灯的极性与点亮电平。",
                     "oled": "下一步可核对屏幕地址及通信时序。"}[kind],
    }


def _answer(summary, kind, suggestion):
    details = []
    for row in summary["signals"]:
        if summary["status"] != UNKNOWN and row["board"] and row["action"]:
            verb = "读取" if kind == "key" else "写入"
            init = "，初始化 " + "/".join(row["init"]) if row["init"] else ""
            details.append(f"{row['role']} 图上为 {row['board'][0]}{init}，"
                           f"实际{verb} {'/'.join(row['action'])}。")
    return f"{_LABEL[kind]}引脚{summary['status']}。" + "".join(details) + suggestion


def run(question: str, execute: Callable[[str], dict], *, api_key: str | None = None,
        model: str = DEFAULT_MODEL, timeout: float = 45) -> dict:
    """最多两次 API 请求、一次本地调用。verified 表示第二轮建议通过校验，不代表上板验证。"""
    key = api_key if api_key is not None else os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise DeepSeekError("missing_key", "尚未在本机配置 DeepSeek API 密钥。")
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,512}", key):
        raise DeepSeekError("auth", "请检查密钥中是否有多余的空格或换行。")
    if (model not in _MODELS or not isinstance(question, str) or not question.strip()
            or len(question) > 4096 or not isinstance(timeout, (int, float)) or not 0 < timeout <= 180):
        raise DeepSeekError("invalid_input", "请检查问题、DeepSeek 模型名与请求时限。")
    messages = [{"role": "system", "content": _SYSTEM},
                {"role": "user", "content": _intent(question)}]
    base = {"model": model, "thinking": {"type": "disabled"}, "temperature": 0,
            "max_tokens": 256, "stream": False, "tools": [_TOOL]}
    first = _request(dict(base, messages=messages, tool_choice="required"), key, timeout)
    call_id, kind = _selection(first)
    if kind == "clarify":
        return {"kind": None, "report": None, "answer": "要检查的是按键、指示灯，还是软件 I²C 显示屏？",
                "model": model, "verified": False, "trace": ["DeepSeek 请求明确外设，未读取工程"]}
    trace = [f"DeepSeek 选择检查{_LABEL[kind]}"]
    try:
        report = execute(kind)
        summary = _evidence(report, kind)
        options = _options(report, kind)
    except Exception:
        raise DeepSeekError("local", "本地检查未能生成有效证据，请先核对本地输入。") from None
    trace.append(f"本地核对结果为{summary['status']}")

    # 不回传模型自由生成的文本或额外参数。仅提供白名单信号摘要和候选复核方法。
    tool = {"id": call_id, "type": "function", "function": {
        "name": "pincheck", "arguments": json.dumps({"kind": kind})}}
    messages = [*messages, {"role": "assistant", "content": None, "tool_calls": [tool]},
                {"role": "tool", "tool_call_id": call_id,
                 "content": json.dumps(dict(summary, options=options), ensure_ascii=False)}]
    second = _request(dict(base, messages=messages, tool_choice="none",
                           response_format={"type": "json_object"}), key, timeout)
    try:
        choice = json.loads(second["content"], object_pairs_hook=_unique)
        if (second.get("tool_calls") or not isinstance(choice, dict)
                or set(choice) != {"status", "next"} or choice["status"] != summary["status"]):
            raise ValueError
        suggestion = options[choice["next"]]
        verified = True
        trace.append("DeepSeek 复核结论，已核对建议与本地证据")
    except (KeyError, ValueError, TypeError, RecursionError):
        verified = False
        trace.append("模型回复未通过校验，使用本地结论和建议")
        suggestion = next(iter(options.values()))
    return {"kind": kind, "report": report, "model": model, "trace": trace, "verified": verified,
            "answer": _answer(summary, kind, suggestion)}
