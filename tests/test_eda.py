"""隔离的 EDA 协议测试。不启动客户端，不依赖任何本机工程。"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pincheck import eda


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "实验 板.eprj3"
        self.project.write_bytes(b"project")
        (self.root / "sch").mkdir()
        (self.root / "sch" / "P1.esch2").write_bytes(b"test")
        (self.root / "private.key").write_bytes(b"unrelated")
        self.exe = self.root / "lceda-pro.exe"
        self.enterContext(patch.object(eda.preflight, "ROOT", self.root))
        self.enterContext(patch.object(eda.preflight, "find_eda", return_value=(self.exe, "4.1.140")))
        self.cli = self.enterContext(patch.object(eda, "_cli", side_effect=self.reply))
        self.user = {"sessionId": "user", "origin": "user"}
        self.session = {"sessionId": "new", "origin": "cli", "headless": True,
                        "mode": "HALF_OFFLINE"}
        self.tree = {"id": "project", "pages": [{"id": "p1", "name": "P1"}]}
        self.data = {"projectId": "project", "components": {"u1": {}}}
        self.opened = self.closed = False

    def reply(self, exe, *args, code=None):
        self.assertEqual(exe, self.exe)
        if args == ("doctor",):
            return {"connected": True, "versionMatch": True}
        if args == ("session", "list"):
            return [self.user] + ([self.session] if self.opened and not self.closed else [])
        if args[0] == "open":
            self.assertFalse(self.opened)
            self.assertEqual(args[1:-1], ("--headless", "--mode", "half_offline", "--path"))
            self.opened = True
            self.session["path"] = args[-1]
            copied = Path(args[-1])
            self.assertFalse(copied.samefile(self.project))
            self.assertEqual(copied.read_bytes(), self.project.read_bytes())
            self.assertTrue((copied.parent / "sch/P1.esch2").is_file())
            self.assertFalse((copied.parent / "private.key").exists())
            return self.session
        if args[0] == "invoke":
            self.assertEqual(args[1:3], ("--session", "new"))
            if code == eda._PROBE:
                return self.tree
            self.assertEqual(code, eda._EXPORT)
            self.assertEqual(json.loads(args[args.index("--args") + 1]),
                             {"projectId": "project", "pageId": "p1"})
            return json.dumps(self.data)
        self.assertEqual(args, ("session", "close", "--session", "new", "--destroy"))
        self.closed = True
        return {"status": "closed"}

    def test_copy_and_close(self):
        self.assertEqual(eda.export_netlist(self.project, page="P1"), self.data)
        self.assertTrue(self.closed)

    def test_foreign_project(self):
        self.data["projectId"] = "unexpected"
        with self.assertRaisesRegex(RuntimeError, "工程不符"):
            eda.export_netlist(self.project)
        self.assertTrue(self.closed)

    def test_empty_components(self):
        self.data["components"] = {}
        with self.assertRaisesRegex(RuntimeError, "缺少器件"):
            eda.export_netlist(self.project)
        self.assertTrue(self.closed)

    def test_wrong_page(self):
        with self.assertRaisesRegex(ValueError, "图页"):
            eda.export_netlist(self.project, page='P2";throw Error()')
        self.assertTrue(self.closed)

    def test_ambiguous_pages(self):
        self.tree["pages"].append({"id": "p2", "name": "P2"})
        with self.assertRaisesRegex(RuntimeError, "仅有一张"):
            eda.export_netlist(self.project, page="P1")
        self.assertTrue(self.closed)

    def test_never_close_existing_session(self):
        self.session["sessionId"] = "user"
        with self.assertRaisesRegex(RuntimeError, "独立新会话"):
            eda.export_netlist(self.project)
        self.assertFalse(self.closed)

    def test_never_close_user_session(self):
        self.session["origin"] = "user"
        with self.assertRaisesRegex(RuntimeError, "未自动关闭"):
            eda.export_netlist(self.project)
        self.assertFalse(self.closed)
        self.assertFalse(any(c.args[1] == "invoke" for c in self.cli.call_args_list))

    def test_delayed_project(self):
        next_reply = self.reply
        seen = []

        def delayed(exe, *args, code=None):
            if code == eda._PROBE and not seen:
                seen.append(code)
                return None
            return next_reply(exe, *args, code=code)

        self.cli.side_effect = delayed
        with patch.object(eda.time, "sleep"):
            self.assertEqual(eda.export_netlist(self.project, page="p1"), self.data)
        self.assertTrue(self.closed)

    def test_old_client_not_executed(self):
        eda.preflight.find_eda.return_value = (self.exe, "2.2.43")
        with self.assertRaises(ValueError):
            eda.export_netlist(self.project)
        self.cli.assert_not_called()

    def test_bad_bridge_response(self):
        self.cli.side_effect = None
        self.cli.return_value = {"connected": True, "versionMatch": False}
        with self.assertRaisesRegex(RuntimeError, "版本匹配"):
            eda.export_netlist(self.project)
        self.cli.assert_called_once_with(self.exe, "doctor")


class ProtocolTests(unittest.TestCase):
    def test_failed_commands_are_not_results(self):
        for status, raw in [(1, b'{"ok":true,"value":1}'), (0, b"not JSON"),
                            (0, b'{"ok":false,"error":{"code":"FAILED"}}')]:
            result = subprocess.CompletedProcess([], status, stdout=raw)
            with patch.object(subprocess, "run", return_value=result):
                with self.assertRaises(RuntimeError):
                    eda._cli("lceda-pro.exe", "open")
