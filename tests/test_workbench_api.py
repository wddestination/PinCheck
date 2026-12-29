"""用真实的回环 HTTP 服务和公开样例验证工作台，隔离模型传输与试用输出。"""
from contextlib import closing, redirect_stdout
from functools import partial
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from pincheck import deepseek, workbench
from tools import deepseek_trial


KEY = {"project": "key", "kind": "key", "target": "Wrong"}
MARKER = "test-only-do-not-persist"


def responses(status, step):
    """仅替换模型的两次响应，保留本地检查、复核和写报告的代码。"""
    call = {"type": "function", "id": "sample", "function": {
        "name": "pincheck", "arguments": '{"kind":"key"}'}}
    return [{"tool_calls": [call]}, {"content": json.dumps({"status": status, "next": step})}]


class WorkbenchApiTests(unittest.TestCase):
    def test_picker_handles_cancel_and_non_ascii_filenames(self):
        board = "电路 版本甲/控制器.ENET"
        keil = "程序 乙/示例.uvprojx"
        for replies, expected in (([""], None), ([board, ""], None),
                                  ([board, keil], (Path(board), Path(keil)))):
            self.assertEqual(workbench.pick_inputs(lambda **kwargs: replies.pop(0)), expected)
        with self.assertRaises(ValueError):
            workbench.pick_inputs(lambda **kwargs: "unexpected.ini")

    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory())) / "只读 演示"
        shutil.copytree(workbench.ROOT / "examples/pincheck", root / "examples/pincheck")
        cls.server = workbench.create_server(0, workbench.projects(root))
        cls.addClassCleanup(cls.server.server_close)
        thread = Thread(target=cls.server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 3)
        cls.addClassCleanup(cls.server.shutdown)
        cls.origin = "http://" + cls.server.host

    def setUp(self):
        for module in (workbench, deepseek, deepseek_trial):
            self.enterContext(patch.object(module, "os", environ={}))
        self.enterContext(patch.object(deepseek, "HTTPSConnection", side_effect=AssertionError))
        self.request = self.enterContext(patch.object(deepseek, "_request", side_effect=[]))
        self.output = Path(self.enterContext(TemporaryDirectory()))
        isolated_trial = partial(deepseek_trial.trial, output=self.output)
        self.enterContext(patch.object(deepseek_trial, "trial", isolated_trial))

    def http(self, path="/api/check", data=None, *, status=200, headers=None):
        method = "GET" if data is None else "POST"
        defaults = {}
        if method == "POST":
            defaults = {"Origin": self.origin, "Content-Type": "application/json", "X-PinCheck": "1"}
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
        with closing(HTTPConnection(*self.server.server_address, timeout=5)) as connection:
            connection.request(method, path, data, defaults | (headers or {}))
            response = connection.getresponse()
            self.assertEqual(response.status, status, path)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            raw = response.read().decode("utf-8")
            self.assertNotIn(MARKER, raw)
            return json.loads(raw)

    def test_catalog_is_local_and_does_not_expose_paths_or_credentials(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertFalse(self.http("/api/config")["configured"])
        workbench.os.environ["DEEPSEEK_API_KEY"] = MARKER
        meta = self.http("/api/config")
        self.assertTrue(meta["configured"])
        self.assertEqual(set(meta["projects"]), {"key", "led", "oled"})
        self.assertNotIn("只读 演示", str(meta))
        self.assertCountEqual(meta["projects"]["key"]["targets"], ["Match", "Wrong"])
        self.assertEqual(meta["projects"]["key"]["board"], "board.enet")
        self.http("/../read.md", status=404)
        self.http("/api/config", headers={"Host": "outside.invalid"}, status=403)

    def test_archived_reports_equal_fresh_local_checks(self):
        archive = self.http("/api/archive")
        self.assertEqual(len(archive), 3)
        for target, status, saved in zip(("Match", "Wrong", ""), ("一致", "不一致", "待确认"), archive):
            with self.subTest(target=target):
                result = self.http(data=dict(KEY, target=target, question="按键按下没反应"))
                self.assertEqual(result["report"], saved)
                self.assertEqual(result["report"]["status"], status)
                self.assertFalse(result["verified"])
                self.assertEqual(result["model"], workbench.LOCAL)
        self.assertIn("编译目标", result["answer"])
        self.assertIsNone(result["report"]["target"])
        self.request.assert_not_called()

    def test_follow_up_and_ambiguous_request(self):
        evidence = self.http(data=dict(KEY, question="证据在哪行？"))
        self.assertIn("main.c:15", evidence["answer"])
        self.assertIn("KEY_READ_PIN", evidence["answer"])
        self.assertIn("PB1", evidence["answer"])
        unclear = self.http(data=dict(KEY, question="按键和 LED 同时坏了"))
        self.assertIsNone(unclear["report"])
        self.assertIn("按键", unclear["answer"])
        self.assertEqual(unclear["state"]["project"], "key")

    def test_follow_up_selects_named_target_or_asks_for_one(self):
        for text in ("Match", "我用的是 match"):
            result = self.http(data=dict(KEY, target="", question=text))
            self.assertEqual(result["state"]["target"], "Match")
            self.assertEqual(result["report"]["status"], "一致")
        for text in ("用 Match 还是 Wrong", "failed", "enabled"):
            self.assertIsNone(self.http(data=dict(KEY, question=text))["report"])
        for text in ("哪一行", "宏定义", "位置"):
            self.assertIn("main.c:15", self.http(data=dict(KEY, question=text))["answer"])

    def test_oled_switch_and_same_program_different_boards(self):
        swapped = self.http(data=dict(KEY, question="OLED 黑屏"))
        state = swapped["state"]
        self.assertEqual((state["project"], state["kind"]), ("oled", "oled"))
        self.assertEqual(swapped["report"]["status"], "不一致")
        self.assertIn("SCL", swapped["answer"])
        self.assertIn("SDA", swapped["answer"])
        for variant, expected in (("交换接线", "一致"), ("无标注", "待确认")):
            result = self.http(data=dict(state, variant=variant))
            self.assertEqual(result["report"]["status"], expected)
            self.assertEqual(result["state"]["target"], "Wrong")
        led = self.http(data=dict(state, variant="无标注", question="指示灯不亮"))
        self.assertEqual(led["state"]["variant"], "")
        self.assertEqual(led["report"]["check"], "led")
        missing = self.http(data=dict(led["state"], target="Missing"))
        self.assertEqual(missing["report"]["status"], "待确认")
        self.assertIn("LED_PIN", missing["answer"])

    def test_reject_cross_origin_and_wrong_content_type_before_model(self):
        for headers in ({"Origin": "https://outside.invalid"}, {"Origin": "null"},
                        {"Host": "outside.invalid"}, {"Content-Type": "text/plain"},
                        {"X-PinCheck": ""}):
            with self.subTest(headers=headers):
                self.http("/api/trial", {"key": MARKER}, headers=headers, status=403)
        self.request.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_reject_invalid_input_and_parallel_work(self):
        for bad in ([], {}, b"{", b"x" * 8193, dict(KEY, target=12), dict(KEY, question="问" * 513),
                    dict(KEY, project="../examples"), dict(KEY, variant="../unknown.enet"),
                    dict(KEY, provider="unknown"), dict(KEY, kind="shell")):
            with self.subTest(data_type=type(bad)):
                self.http(data=bad, status=400)
        self.http("/api/trial", {"key": []}, status=400)
        self.http("/api/exec", KEY, status=404)
        with self.server.lock:
            self.http(data=KEY, status=409)
        self.assertEqual(self.http(data=KEY)["report"]["status"], "不一致")
        self.request.assert_not_called()

    def test_missing_key_and_provider_failure_leave_offline_check_usable(self):
        online = dict(KEY, provider="deepseek")
        for path, data in (("/api/check", online), ("/api/trial", {})):
            self.assertEqual(self.http(path, data, status=422)["code"], "missing_key")
        self.request.assert_not_called()
        self.request.side_effect = deepseek.DeepSeekError("auth", "模拟认证失败")
        self.assertEqual(self.http(data=dict(online, key=MARKER), status=422)["code"], "auth")
        self.assertEqual(self.http(data=KEY)["report"]["status"], "不一致")
        self.assertEqual(list(self.output.iterdir()), [])

    def test_simulated_tool_call_and_invalid_second_reply(self):
        self.request.side_effect = responses("不一致", "params") + responses("一致", "hardware")
        data = dict(KEY, provider="deepseek", key=MARKER, question="哪个位置？")
        for verified in (True, False):
            result = self.http(data=data)
            self.assertIs(result["verified"], verified)
            self.assertEqual(result["report"]["status"], "不一致")
            self.assertEqual(result["state"]["kind"], "key")
        self.assertEqual(self.request.call_count, 4)

    def test_trial_persists_only_sanitized_cases_and_rejects_fallback(self):
        for success in (True, False):
            with self.subTest(success=success):
                self.request.reset_mock()
                self.request.side_effect = (responses("一致", "hardware") + responses("不一致", "params")
                                            + responses("待确认", "target" if success else "invalid"))
                result = self.http("/api/trial", {"key": MARKER})
                self.assertEqual(self.request.call_count, 6)
                self.assertIs(result["passed"], success)
                self.assertEqual([row["passed"] for row in result["cases"]], [True, True, success])
                self.assertIn("编译目标", result["cases"][-1]["answer"])
                record = (self.output / result.pop("file")).read_text(encoding="utf-8")
                self.assertNotIn(MARKER, record)
                self.assertNotIn("main.c", record)
                self.assertEqual(json.loads(record), result)

    def test_cancelled_cli_never_calls_model(self):
        with patch.object(deepseek_trial.getpass, "getpass", return_value=""), redirect_stdout(io.StringIO()):
            self.assertEqual(deepseek_trial.main(), 2)
        self.request.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])
