"""准备工具的离线测试。CLI 响应为构造数据，不代表实际连接结果。"""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import preflight


class EditorChecks(unittest.TestCase):
    @patch.object(preflight, "run")
    def test_windows_metadata(self, run):
        for raw, expected in (
            (b"V4.1.70\r\n", "4.1.70"),
            (b"2.2.43.4\r\n", "2.2.43.4"),
            (b"  v4.1.105.1  \r\n", "4.1.105.1"),
            (b"4.1.70.1.5", ""),
            (b"build 9.0.1 (2.2.43.4)", ""),
            (b"no version", ""),
        ):
            with self.subTest(version=raw):
                run.return_value = raw
                self.assertEqual(preflight.windows_version(Path("lceda-pro.exe")), expected)

    def test_numeric_version_order(self):
        self.assertLess(preflight.version_tuple("4.1.69.99"), preflight.MIN_EDA)
        self.assertEqual(preflight.version_tuple("4.1.70"), preflight.MIN_EDA)
        self.assertGreater(preflight.version_tuple("4.1.105"), preflight.MIN_EDA)

    def test_connected_and_matched(self):
        result = {"ok": True, "value": {"connected": True, "versionMatch": True}}
        preflight.check_doctor(json.dumps(result).encode("utf-8-sig"))

    def test_disconnected_is_not_success(self):
        with self.assertRaisesRegex(ValueError, "尚未连接"):
            preflight.check_doctor(b'{"ok":true,"value":{"connected":false}}')

    def test_version_mismatch_or_unknown(self):
        for version in (False, None, "true"):
            value = {"connected": True, "versionMatch": version}
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "版本"):
                preflight.check_doctor(json.dumps({"ok": True, "value": value}).encode())

    def test_invalid_or_failed_response(self):
        for data in (b"", b"not json", b"[]", b'{"ok":false}', b'{"ok":true,"value":null}'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                preflight.check_doctor(data)

    @patch.object(preflight.sys, "platform", "win32")
    @patch.object(preflight, "run")
    @patch.object(preflight, "find_eda")
    def test_old_client_never_launched(self, find, run):
        find.return_value = (Path("lceda-pro.exe"), "2.2.43.4")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "4.1.70"):
            preflight.check_eda(None, True)
        run.assert_not_called()

    @patch.object(preflight.sys, "platform", "win32")
    @patch.object(preflight, "run", return_value=b"build 9.0.1 (2.2.43.4)")
    def test_ambiguous_metadata_does_not_launch_doctor(self, run):
        with TemporaryDirectory() as temp:
            exe = Path(temp) / "lceda-pro.exe"
            exe.touch()
            with self.assertRaisesRegex(ValueError, "可识别版本"):
                preflight.check_eda(exe, True)
        # 唯一允许的调用是读取文件版本。
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], "powershell.exe")

    @patch.object(preflight.sys, "platform", "win32")
    @patch.object(preflight, "run")
    @patch.object(preflight, "find_eda")
    def test_doctor_is_opt_in_and_uses_one_path_argument(self, find, run):
        exe = Path("测试 路径") / "lceda-pro.exe"
        find.return_value = (exe, "4.1.70")
        run.return_value = b'{"ok":true,"value":{"connected":true,"versionMatch":true}}'
        with contextlib.redirect_stdout(io.StringIO()):
            preflight.check_eda(None, False)
            run.assert_not_called()
            preflight.check_eda(None, True)
        run.assert_called_once_with(str(exe), "doctor")


class ExitCodes(unittest.TestCase):
    @patch.object(preflight, "check_repo")
    @patch.object(preflight, "check_eda", side_effect=ValueError("EDA unavailable"))
    def test_optional_and_required_eda(self, check_eda, check_repo):
        for args, expected in (([], 0), (["--doctor"], 2), (["--eda", "missing.exe"], 2)):
            with self.subTest(args=args), patch.object(sys, "argv", ["check", *args]):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(preflight.main(), expected)

    @patch.object(preflight, "check_repo", side_effect=subprocess.CalledProcessError(1, "git"))
    @patch.object(preflight, "check_eda")
    def test_broken_repo(self, check_eda, check_repo):
        with patch.object(sys, "argv", ["check"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(preflight.main(), 1)
        check_eda.assert_not_called()


if __name__ == "__main__":
    unittest.main()
