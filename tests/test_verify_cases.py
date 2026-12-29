"""报告保持原有三态结论时，关键证据丢失仍须让案例失败。"""
import json
import unittest

from pincheck.check import check
from pincheck.firmware import scan
from tools.verify_cases import CASES, ROOT, SAMPLES, evidence_matches


class CaseEvidenceTests(unittest.TestCase):
    def test_each_case_rejects_corrupted_evidence(self):
        for case, kind, board, target, _ in CASES:
            with self.subTest(case=case):
                folder = ROOT / SAMPLES / kind
                raw = json.loads((folder / f"{board}.enet").read_bytes())
                result = check(raw, scan(folder / "project.uvprojx", target), kind)
                self.assertTrue(evidence_matches(case, result))
                if result["status"] == "待确认":
                    result["issues"] = ["原因不详"]
                elif case in ("L1", "O1", "O4"):
                    result["signals"][0]["path"] = "无关网络"
                else:
                    result["signals"][0]["actions"][0]["line"] += 1
                self.assertFalse(evidence_matches(case, result))
