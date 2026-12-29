import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from pincheck.__main__ import main
from pincheck.check import check
from pincheck.firmware import scan


EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "pincheck"


class PinCheckTests(unittest.TestCase):
    def inspect(self, kind, target="Match", board="board"):
        folder = EXAMPLES / kind
        args = ["--netlist", str(folder / f"{board}.enet"), "--keil", str(folder / "project.uvprojx"),
                "--check", kind, "--json"]
        if target:
            args += ["--target", target]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rc = main(args)
        result = json.loads(output.getvalue())
        self.assertEqual(rc, {"一致": 0, "不一致": 1, "待确认": 2}[result["status"]])
        return result

    def load(self, kind):
        folder = EXAMPLES / kind
        return json.loads((folder / "board.enet").read_bytes()), scan(folder / "project.uvprojx", "Match")

    def test_led_path_and_write(self):
        result = self.inspect("led")
        self.assertEqual(result["status"], "一致")
        led, = result["signals"]
        self.assertEqual(led["path"], "U1-10 — LED_EN — R1-1 / R1-2 — LED_A — D1-2")
        self.assertEqual(led["actions"][0]["gpio"], "PA0")
        wrong = self.inspect("led", "Wrong")
        self.assertEqual(wrong["status"], "不一致")
        action = wrong["signals"][0]["actions"][0]
        self.assertEqual((action["gpio"], action["file"], action["line"]), ("PA1", "main.c", 15))
        self.assertIn("U1-11", str(wrong["signals"][0]["issues"]))
        self.assertIn("LED_PIN", str(action["definitions"]))

    def test_missing_macro_is_not_an_output_mismatch(self):
        result = self.inspect("led", "Missing")
        self.assertEqual(result["status"], "待确认")
        self.assertIn("LED_PIN", str(result["issues"]))

    def test_key_has_distinct_init_and_read(self):
        self.assertEqual(self.inspect("key")["status"], "一致")
        wrong = self.inspect("key", "Wrong")
        self.assertEqual(wrong["status"], "不一致")
        key, = wrong["signals"]
        self.assertIn("SW1-1", key["path"])
        self.assertEqual(key["initialization"][0]["gpio"], "PB0")
        self.assertEqual(key["actions"][0]["gpio"], "PB1")
        self.assertEqual(key["actions"][0]["line"], 15)
        self.assertNotIn("初始化", str(key["issues"]))

    def test_no_target_does_not_select_first(self):
        result = self.inspect("key", None)
        self.assertEqual(result["status"], "待确认")
        self.assertIsNone(result["target"])
        self.assertIn("Match", str(result["issues"]))
        self.assertIn("Wrong", str(result["issues"]))

    def test_software_bus_checks_roles_not_only_pin_set(self):
        self.assertEqual(self.inspect("oled")["status"], "一致")
        swapped = self.inspect("oled", "Wrong")
        self.assertEqual(swapped["status"], "不一致")
        self.assertEqual([(s["role"], s["gpio"], s["actions"][0]["gpio"], s["status"])
                          for s in swapped["signals"]],
                         [("SCL", "PB6", "PB7", "不一致"), ("SDA", "PB7", "PB6", "不一致")])
        self.assertEqual(self.inspect("oled", board="unknown")["status"], "待确认")
        self.assertEqual(self.inspect("oled", "Wrong", "swapped")["status"], "一致")

    def test_no_false_led_path_through_ground_and_boot_resistor(self):
        data, fw = self.load("led")
        parts = data["components"]
        parts["part1"]["pinInfoMap"]["11"]["net"] = "BOOT1"
        parts["pull"] = {"props": {"Designator": "R7"}, "pinInfoMap": {
            "1": {"number": "1", "name": "1", "net": "BOOT1"},
            "2": {"number": "2", "name": "2", "net": "GND"}}}
        self.assertEqual(check(data, fw, "led")["status"], "一致")
        del parts["part2"]
        self.assertEqual(check(data, fw, "led")["status"], "待确认")

    def test_led_with_resistor_on_supply_side_needs_explicit_polarity_and_supply(self):
        data, fw = self.load("led")
        parts = data["components"]
        lamp = parts["part3"]["pinInfoMap"]
        lamp["1"].update(net="LED_EN", name="K")
        supply = parts["part2"]["pinInfoMap"]["1"]
        supply["net"] = "VCC3V3"
        report = check(data, fw, "led")
        self.assertEqual(report["status"], "一致")
        self.assertIn("D1-1 / D1-2 — LED_A — R1-2 / R1-1 — VCC3V3", report["signals"][0]["path"])
        supply["net"] = "AUX"
        self.assertEqual(check(data, fw, "led")["status"], "待确认")
        supply["net"] = "VCC"
        lamp["1"]["name"] = "?"
        self.assertEqual(check(data, fw, "led")["status"], "待确认")

    def test_role_hint_does_not_replace_an_explicit_role(self):
        data, fw = self.load("key")
        for u in fw["uses"]:
            u.update(pin_expression="GPIO_Pin_0", role_hint="KEY")
        self.assertEqual(check(data, fw, "key")["status"], "一致")
        fw["uses"][0]["pin_expression"] = "LED_PIN"
        self.assertEqual(check(data, fw, "key")["status"], "待确认")

    def test_multiple_paths_or_conflicting_package_numbers(self):
        data, fw = self.load("led")
        pins = data["components"]["part1"]["pinInfoMap"]
        pins["11"]["net"] = pins["10"]["net"]
        self.assertEqual(check(data, fw, "led")["status"], "待确认")
        pins["11"]["net"] = ""
        pins["10"]["name"] = "PA1"
        self.assertEqual(check(data, fw, "led")["status"], "待确认")

    def test_anonymous_bus_can_use_explicit_connector_names(self):
        folder = EXAMPLES / "oled"
        data = json.loads((folder / "unknown.enet").read_bytes())
        fw = scan(folder / "project.uvprojx", "Match")
        pins = data["components"]["part2"]["pinInfoMap"]
        pins["3"]["name"], pins["4"]["name"] = "SCL", "SDA"
        self.assertEqual(check(data, fw, "oled")["status"], "一致")
        pins["3"]["name"] = "SDA"
        self.assertEqual(check(data, fw, "oled")["status"], "待确认")

    def test_unrelated_or_multiple_readers_are_inconclusive(self):
        data, fw = self.load("key")
        read = next(u for u in fw["uses"] if u["operation"] == "read")
        read["pin_expression"] = "OTHER_PIN"
        self.assertEqual(check(data, fw, "key")["status"], "待确认")
        read["pin_expression"] = "KEY_READ_PIN"
        fw["uses"].append(dict(read, gpio="PB1"))
        self.assertEqual(check(data, fw, "key")["status"], "待确认")

    def test_output_register_read_cannot_prove_button_input(self):
        data, fw = self.load("key")
        read = next(u for u in fw["uses"] if u["operation"] == "read")
        read["function"] = "GPIO_ReadOutputDataBit"
        self.assertEqual(check(data, fw, "key")["status"], "待确认")

    def test_bad_netlist_returns_json_without_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "错误 网表.enet"
            for raw in (b"", b"null", b"{}", b'{"version":1,"version":2}', b"\xff"):
                path.write_bytes(raw)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = main(["--netlist", str(path), "--keil", str(EXAMPLES / "key/project.uvprojx"),
                               "--check", "key", "--target", "Match", "--json"])
                self.assertEqual(rc, 2)
                self.assertTrue(json.loads(out.getvalue())["issues"])
