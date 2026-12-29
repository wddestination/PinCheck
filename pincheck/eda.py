"""用嘉立创 EDA 专业版 CLI 从单图页工程副本读取网表。"""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from tools import preflight


# 冷启动时 open 可能先于工程树就绪。仅重试读操作，绝不重复创建会话。
_PROBE = """
const p = await eda.dmt_Project.getCurrentProjectInfo();
if (!p?.uuid || !await eda.dmt_Project.waitForReady(p.uuid, 8000)) return null;
const q = await eda.dmt_Project.getCurrentProjectInfo();
if (p.uuid !== q?.uuid || !q.data?.some(b => b.schematic)) return null;
return {id: q.uuid, pages: q.data.flatMap(b => b.schematic?.page || [])
    .map(p => ({id: p.uuid, name: p.name}))};
"""

# 网表是原理图级输出，多图页工程不能仅凭当前页推断证据来源。
_EXPORT = """
const {projectId, pageId} = __CLI__.args;
const p = await eda.dmt_Project.getCurrentProjectInfo();
const pages = p?.data?.flatMap(b => b.schematic?.page || []);
if (!await eda.sys_Environment.isHalfOfflineMode() || p?.uuid !== projectId ||
    pages?.length !== 1 || pages[0].uuid !== pageId) throw Error("工程或图页已变化");
const tab = await eda.dmt_EditorControl.openDocument(pageId);
if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab, 30000))
    throw Error("图页未就绪");
if (!(await eda.sch_Document.waitForAllDocsConsistent())?.ok)
    throw Error("画布未同步");
const active = await eda.dmt_Schematic.getCurrentSchematicPageInfo();
if (active?.uuid !== pageId) throw Error("当前图页不符");
const file = await eda.sch_ManufactureData.getNetlistFile("pincheck", "JLCEDA");
if (!file?.size) throw Error("网表为空");
return await file.text();
"""


def _require(ok, message):
    if not ok:
        raise RuntimeError(message)


def _cli(exe, *args, code=None):
    try:
        proc = subprocess.run([str(exe), *args], capture_output=True,
                              input=code.encode("utf-8") if code else None,
                              timeout=135 if code else 60)
        data = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError(f"EDA {args[0]} 未返回有效结果，请检查客户端或超时。") from exc
    if (proc.returncode or not isinstance(data, dict) or data.get("ok") is not True
            or "value" not in data):
        error = data.get("error") if isinstance(data, dict) else None
        reason = error.get("code") if isinstance(error, dict) else None
        raise RuntimeError(f"EDA {args[0]} 失败，{reason or '返回值无效'}")
    return data["value"]


def _copy(project: Path) -> Path:
    # 仅复制工程索引与设计目录，避开同目录的源码、凭据、Git 历史及链接。
    def linked(path):
        return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0)
                                         & stat.FILE_ATTRIBUTE_REPARSE_POINT)

    def ignore(folder, names):
        for name in names:
            path = Path(folder) / name
            if linked(path) or not (path.is_file() or path.is_dir()):
                raise ValueError("设计目录含链接或特殊文件，已停止复制。")
        return []

    if (project.suffix.lower() != ".eprj3" or not project.is_file() or linked(project)
            or project.stem.rstrip(" .") == ""):
        raise ValueError("请指定实际的 .eprj3 工程索引文件。")
    project = project.resolve()
    if not (project.parent / "sch").is_dir():
        raise ValueError("缺少 sch 目录，请保留完整的原理图工程。")
    out = preflight.ROOT / "out"
    if out.is_symlink() or (out.exists() and linked(out)):
        raise ValueError("输出目录不可指向外部链接。")
    out.mkdir(exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix="eda-check-", dir=out)) / project.stem
    dest.mkdir()
    shutil.copyfile(project, dest / project.name)
    for name in ("sch", "pcb", "panel"):
        src = project.parent / name
        if src.is_dir():
            if linked(src) or dest.is_relative_to(src):
                raise ValueError("设计目录不能是链接或包含副本目录。")
            shutil.copytree(src, dest / name, ignore=ignore)
    return dest / project.name


def _sessions(exe):
    items = _cli(exe, "session", "list")
    _require(isinstance(items, list) and all(isinstance(i, dict) and
             isinstance(i.get("sessionId"), str) for i in items), "会话列表无效。")
    sessions = {item["sessionId"]: item for item in items}
    _require(len(sessions) == len(items), "会话标识重复，停止操作。")
    return sessions


def _matches(info, path):
    return (info.get("headless") is True and info.get("mode") == "HALF_OFFLINE"
            and isinstance(info.get("path"), str) and Path(info["path"]).resolve() == path)


def _read(exe, sid, page):
    invoke = ("invoke", "--session", sid, "--code-file", "-")
    for _ in range(8):
        tree = _cli(exe, *invoke, "--timeout", "60000", code=_PROBE)
        if tree is not None:
            break
        time.sleep(0.75)
    _require(isinstance(tree, dict) and isinstance(tree.get("id"), str) and tree["id"],
             "工程树未就绪。")
    pages = tree.get("pages")
    _require(isinstance(pages, list) and len(pages) == 1, "仅支持有且仅有一张原理图页的工程。")
    active = pages[0]
    _require(isinstance(active, dict) and all(isinstance(active.get(k), str) and active[k]
             for k in ("id", "name")),
             "无法确认原理图页。")
    if page is not None and page not in (active["id"], active["name"]):
        raise ValueError("请求的图页与工程中的图页不符。")
    args = json.dumps({"projectId": tree["id"], "pageId": active["id"]})
    raw = _cli(exe, *invoke, "--args", args, "--timeout", "115000", code=_EXPORT)
    _require(isinstance(raw, str) and raw.strip(), "未导出有效网表。")
    netlist = json.loads(raw.lstrip("\ufeff"))
    _require(isinstance(netlist, dict) and netlist.get("projectId") == tree["id"],
             "导出网表与所选工程不符。")
    parts = netlist.get("components")
    _require(isinstance(parts, dict) and parts, "网表缺少器件。")
    return netlist


def export_netlist(project: Path, *, page: str | None = None, exe: Path | None = None) -> dict:
    """返回嘉立创 .enet 内容。页名或 UUID 必须匹配，副本保留在 out/eda-check-*。"""
    try:
        found = preflight.find_eda(exe)
        if not found or preflight.version_tuple(found[1]) < preflight.MIN_EDA:
            raise ValueError("未找到支持 CLI 的嘉立创 EDA 专业版。")
        exe = found[0]
        doctor = _cli(exe, "doctor")
        _require(isinstance(doctor, dict) and doctor.get("connected") is True
                 and doctor.get("versionMatch") is True, "请打开版本匹配的 EDA 专业版。")
        copy = _copy(project)
        before = _sessions(exe)
        opened = _cli(exe, "open", "--headless", "--mode", "half_offline", "--path", copy.as_posix())
        sid = opened.get("sessionId") if isinstance(opened, dict) else None
        _require(isinstance(sid, str) and sid and sid not in before and not sid.startswith("-"),
                 "未取得独立新会话，停止操作。")
        try:
            _require(_matches(opened, copy), "打开的工程与副本不符。")
            current = _sessions(exe).get(sid, {})
            _require(current.get("origin") == "cli" and _matches(current, copy),
                     "无法确认副本会话，已停止读取。")
            return _read(exe, sid, page)
        finally:
            own = _sessions(exe).get(sid, {})
            _require(own.get("origin") == "cli" and _matches(own, copy),
                     "会话身份无法确认，未自动关闭。")
            result = _cli(exe, "session", "close", "--session", sid, "--destroy")
            after = _sessions(exe)
            _require(isinstance(result, dict) and result.get("status") == "closed"
                     and (sid not in after or after[sid].get("status") == "closed"),
                     "未确认副本会话关闭。")
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("检查 EDA 或复制工程时失败，请核对客户端、文件和权限。") from exc
