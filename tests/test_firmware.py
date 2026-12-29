import tempfile
import unittest
from pathlib import Path

from pincheck.firmware import scan


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "引脚 工程"
        self.root.mkdir()
        (self.root / "inc").mkdir()
        self.project = self.root / "example.uvprojx"
        self.main = self.root / "main.c"
        self.header = self.root / "inc" / "board.h"
        self.project_xml({"Debug": "GOOD", "Release": "BAD"})
        self.header.write_text("""\
#ifndef BOARD_H
#define BOARD_H
#define KEY_PORT GPIOB
#define PIN GPIO_Pin_12
#if defined(BAD)
#define READER GPIO_Pin_13
#elif defined(GOOD) || defined(OTHER)
#define READER PIN
#else
#error Unknown selection
#endif
#endif
""", encoding="utf-8")
        self.main.write_text("""\
#include "stm32f10x.h"
#include "board.h"
void loop(void) {
    GPIO_InitTypeDef key;
    key.GPIO_Pin = PIN;
    GPIO_Init(KEY_PORT, &key);
    if (GPIO_ReadInputDataBit(KEY_PORT, READER)) {
        GPIO_WriteBit(GPIOA, GPIO_Pin_5, Bit_SET);
    }
}
""", encoding="utf-8")

    def project_xml(self, targets, extra=""):
        body = "".join(f"""
          <Target><TargetName>{name}</TargetName>
          <TargetOption><TargetArmAds><Cads><VariousControls>
          <Define>USE_STDPERIPH_DRIVER,{macros}</Define><IncludePath>inc</IncludePath>
          </VariousControls></Cads></TargetArmAds></TargetOption>
          <Groups><Group><Files><File><FilePath>main.c</FilePath></File>{extra}
          </Files></Group></Groups></Target>""" for name, macros in targets.items())
        self.project.write_text(f"<Project><Targets>{body}</Targets></Project>", encoding="utf-8")

    def test_selected_target_changes_read_but_not_init(self):
        for target, read in [("Debug", "PB12"), ("Release", "PB13")]:
            with self.subTest(target=target):
                result = scan(self.project, target)
                self.assertEqual(result["issues"], [])
                self.assertEqual(result["target"], target)
                self.assertEqual([(u["operation"], u["gpio"], u["line"]) for u in result["uses"]],
                                 [("init", "PB12", 6), ("read", read, 7), ("write", "PA5", 8)])
                item = result["uses"][1]
                self.assertEqual(item["file"], "main.c")
                self.assertIn("READER", item["expression"])
                self.assertIn("inc/board.h:", " ".join(item["definitions"]))
                self.assertNotIn(str(self.root), str(result))

    def test_ambiguous_or_missing_target_never_combines_defines(self):
        for name in (None, "Other"):
            result = scan(self.project, name)
            self.assertFalse(result["uses"])
            self.assertIn("Debug", result["issues"][0])
            self.assertIn("Release", result["issues"][0])
        self.project_xml({"None": ""})
        self.assertIn("#error", str(scan(self.project)["issues"]))

    def test_no_guess_on_missing_macro_or_unknown_condition(self):
        self.main.write_text("GPIO_SetBits(GPIOB, INDICATOR_PIN);", encoding="utf-8")
        result = scan(self.project, "Debug")
        self.assertFalse(result["uses"])
        self.assertIn("INDICATOR_PIN", result["issues"][0])
        self.main.write_text("#if MODE > 1\nGPIO_SetBits(GPIOB, GPIO_Pin_1);\n#endif", encoding="utf-8")
        self.assertTrue(scan(self.project, "Debug")["issues"])
        self.assertFalse(scan(self.project, "Debug")["uses"])

    def test_outputs_combined_mask_and_ignores_strings_and_comments(self):
        self.project_xml({"Only": "OUT=GPIOA"})
        raw = """\
/* GPIO_SetBits(GPIOA, GPIO_Pin_5);
   中文注释 */
const char *s = "GPIO_ResetBits(GPIOB, GPIO_Pin_3);";
// GPIO_Init(GPIOC, &test);
#ifdef OUT
GPIO_SetBits(OUT,
     GPIO_Pin_1 | GPIO_Pin_2);
GPIO_ResetBits(OUT, GPIO_Pin_2);
#endif
""".replace("\n", "\r\n").encode("gbk")
        self.main.write_bytes(raw)
        result = scan(self.project)
        self.assertFalse(result["issues"])
        self.assertEqual([(i["line"], i["gpio"]) for i in result["uses"]],
                         [(6, "PA1"), (6, "PA2"), (8, "PA2")])
        self.assertEqual(self.main.read_bytes(), raw)

    def test_excluded_and_out_of_tree_sources(self):
        forbidden = self.root.parent / "outside.h"
        forbidden.write_text("#define VALUE GPIO_Pin_6", encoding="utf-8")
        self.main.write_text('#include "../outside.h"\nGPIO_SetBits(GPIOB, VALUE);', encoding="utf-8")
        self.assertFalse(scan(self.project, "Debug")["uses"])
        self.assertTrue(scan(self.project, "Debug")["issues"])
        self.main.write_text("GPIO_SetBits(GPIOB, GPIO_Pin_7);", encoding="utf-8")
        self.project_xml({"One": ""}, """<File><FilePath>ignored.c</FilePath><FileOption>
        <CommonProperty><IncludeInBuild>0</IncludeInBuild></CommonProperty></FileOption></File>""")
        self.assertFalse(scan(self.project)["issues"])
        self.project_xml({"One": ""}, """<File><FilePath>../outside.c</FilePath></File>""")
        self.assertTrue(scan(self.project)["issues"])

    def test_multiple_reads_per_line_and_parenthesized_mask(self):
        self.main.write_text("""\
GPIO_SetBits((GPIOA), (GPIO_Pin_1) | (GPIO_Pin_2));
if (GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_1) && GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_2)) {}
""", encoding="utf-8")
        result = scan(self.project, "Debug")
        self.assertFalse(result["issues"])
        self.assertEqual([(u["line"], u["gpio"]) for u in result["uses"]],
                         [(1, "PA1"), (1, "PA2"), (2, "PB1"), (2, "PB2")])

    def test_macros_are_scoped_to_each_c_file(self):
        self.main.write_text("#define PIN GPIO_Pin_5\nGPIO_SetBits(GPIOB, PIN);", encoding="utf-8")
        (self.root / "second.c").write_text("GPIO_SetBits(GPIOA, PIN);", encoding="utf-8")
        self.project_xml({"App": ""}, "<File><FilePath>second.c</FilePath></File>")
        result = scan(self.project)
        self.assertEqual([u["gpio"] for u in result["uses"]], ["PB5"])
        self.assertIn("second.c:1", result["issues"][0])

    def test_malformed_input_and_cyclic_definitions(self):
        self.main.write_bytes(b"\xff")
        self.assertIn("解码", scan(self.project, "Debug")["issues"][0])
        self.main.write_text("#define A B\n#define B A\nGPIO_SetBits(GPIOA, A);", encoding="utf-8")
        self.assertIn("循环", scan(self.project, "Debug")["issues"][0])
        self.project.write_text("<!DOCTYPE Project><Project/>", encoding="utf-8")
        self.assertIn("DTD", scan(self.project)["issues"][0])
        self.project.write_text("<Project>", encoding="utf-8")
        self.assertTrue(scan(self.project)["issues"])
