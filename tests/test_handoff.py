"""用独立 Python 进程模拟多个窗口，只操作临时目录内的交接记录。"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.root = Path(temp) / "交接 练习"
        script = Path("tools/handoff.py")
        (self.root / script.parent).mkdir(parents=True)
        shutil.copyfile(Path(__file__).resolve().parents[1] / script, self.root / script)

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "tools/handoff.py", *args],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=15,
        )

    def cli(self, *args, success=True):
        result = self.invoke(*args)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode == 0, success, result)
        return result.stdout

    def claim(self, name, *files):
        ticket = self.cli("claim", name, "核对资料来源", *files).splitlines()[0]
        self.assertRegex(ticket, r"^[0-9a-f]{8}$")
        return ticket

    def concurrent_commands(self, *commands):
        start = Barrier(len(commands), timeout=10)

        def worker(command):
            start.wait()
            return self.invoke(*command)

        with ThreadPoolExecutor(max_workers=len(commands)) as pool:
            results = list(pool.map(worker, commands))
        for result in results:
            self.assertNotIn("Traceback", result.stderr)
        return results

    def concurrent_claims(self, *files):
        return self.concurrent_commands(*[
            ("claim", f"窗口{i}", f"检查{i}", path) for i, path in enumerate(files)
        ])

    def test_empty_list_is_read_only(self):
        self.cli("list")
        self.assertFalse((self.root / "out/handoff.sqlite3").exists())

    def report(self, name, body):
        path = self.root / "docs" / "progress" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def test_progress_is_independent_from_claims_and_read_only(self):
        self.assertEqual(self.cli("progress").count("尚未收到进度"), 3)
        self.assertFalse((self.root / "out").exists())
        self.assertFalse((self.root / "docs").exists())
        tickets = self.concurrent_claims(*(f"docs/progress/{a}.md" for a in "ABC"))
        for account, result in zip("ABC", tickets):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.report(account, f"# {account}\n## R1 | 待验收 | 2026-12-29 17:00\n- 结果：{account} 已核对")
        self.cli("claim", "另一个B", "抢写", "DOCS/progress/b.md", success=False)
        for result in tickets:
            self.cli("release", result.stdout.strip())
        self.assertNotIn("已核对", self.cli("list"))
        self.assertEqual(self.cli("progress").count("已核对"), 3)
        self.report("A", "## R1 | 进行中 | 今天\n- 已验收：B")
        board = self.cli("progress")
        self.assertIn("B  R1 | A 已验收", board)
        self.assertIn("C  R1 | 待验收", board)
        self.assertIn("待验收", (self.root / "docs/progress/B.md").read_text(encoding="utf-8"))

    def test_progress_shows_only_current_round_and_keeps_other_accounts_readable(self):
        self.report("A", "## R2 | 进行中 | 今天\n- 结果：本轮刚开始\n## R1 | 已完成 | 昨天\n- 结果：不应出现")
        self.report("B", "## R1 | 已完成 | 昨天\n- 结果：不应出现")
        c = self.report("C", "## R2 | 受阻 | 今天\n- 阻塞：等待授权")
        board = self.cli("progress")
        self.assertNotIn("不应出现", board)
        self.assertIn("B  R2 尚无回执", board)
        self.assertIn("等待授权", board)
        c.write_bytes(b"\xff")
        self.assertIn("报告暂不可读", self.cli("progress"))
        self.report("C", "## R2 | ")
        self.assertIn("报告标题格式待核对", self.cli("progress"))

    def test_status_uses_project_even_with_foreign_git_environment(self):
        (self.root / "read.md").write_text("交接入口", encoding="utf-8")
        for args in (["init", "-b", "main"], ["add", "read.md"],
                     ["-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                      "commit", "--no-gpg-sign", "-m", "project-root"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                           env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
        foreign = str(self.root.parent / "other")
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "tools/handoff.py"],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=15,
            env=dict(os.environ, GIT_DIR=foreign, GIT_WORK_TREE=foreign,
                     GIT_INDEX_FILE=foreign + ".index"),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("project-root", result.stdout)
        self.assertIn("账户进度", result.stdout)
        self.assertNotIn("D  read.md", result.stdout)
        self.assertNotIn("?? read.md", result.stdout)
        self.assertFalse((self.root / "out/handoff.sqlite3").exists())

    def test_same_file_has_one_winner(self):
        results = self.concurrent_claims("docs/plan.md", "docs/plan.md")
        winners = [i for i, result in enumerate(results) if result.returncode == 0]
        self.assertEqual(len(winners), 1, results)
        board = self.cli("list")
        self.assertIn(f"窗口{winners[0]}", board)
        self.assertNotIn(f"窗口{1 - winners[0]}", board)

    def test_different_files_can_be_claimed_together(self):
        results = self.concurrent_claims("docs/a.md", "docs/b.md")
        self.assertTrue(all(result.returncode == 0 for result in results), results)
        board = self.cli("list")
        for result in results:
            self.assertIn(result.stdout.splitlines()[0], board)

    def test_aliases_and_shared_editor_conflict(self):
        self.claim("甲", "docs/材料 说明.md", "@eda")
        for path in (r"DOCS\材料 说明.MD", "./docs/材料 说明.md", "@eda"):
            with self.subTest(path=path):
                self.cli("claim", "乙", "检查", path, success=False)

    def test_reject_paths_outside_project(self):
        for path in ("../other.md", str(self.root.parent / "other.md")):
            with self.subTest(path=path):
                self.cli("claim", "甲", "检查", path, success=False)

    def test_failed_claim_does_not_reserve_any_files(self):
        self.claim("甲", "docs/z.md")
        self.cli("claim", "乙", "检查", "docs/a.md", "docs/z.md", success=False)
        self.claim("丙", "docs/a.md")
        self.assertNotIn("乙", self.cli("list"))

    def test_failed_add_keeps_previous_files(self):
        first = self.claim("甲", "docs/a.md")
        second = self.claim("乙", "docs/b.md")
        self.cli("add", first, "read.md")
        self.cli("add", second, "read.md", success=False)
        self.cli("claim", "丙", "检查", "docs/b.md", success=False)
        self.cli("release", first)
        self.cli("add", second, "read.md")

    def test_resume_and_release_by_ticket(self):
        ticket = self.claim("甲", "docs/材料 说明.md")
        self.cli("note", ticket, "还需确认许可")
        wrong = f"{int(ticket, 16) ^ 1:08x}"
        self.cli("release", wrong, success=False)
        board = self.cli("list")
        for field in (ticket, "甲", "核对资料来源", "还需确认许可", "材料 说明.md"):
            self.assertIn(field, board)
        self.cli("release", ticket)
        self.assertNotIn(ticket, self.cli("list"))
        self.claim("乙", "docs/材料 说明.md")

    def test_take_changes_owner_and_retires_old_ticket(self):
        old = self.claim("窗口甲", "docs/待核对.md", "read.md")
        self.cli("note", old, "已查第一项，第二项待核")
        new = self.cli("take", old, "窗口乙").strip()
        self.assertRegex(new, r"^[0-9a-f]{8}$")
        self.assertNotEqual(old, new)
        for command in (("release", old), ("note", old, "覆盖"), ("add", old, "file.md")):
            self.cli(*command, success=False)
        board = self.cli("list")
        for field in (new, "窗口乙", "核对资料来源", "docs/待核对.md", "read.md", "第二项待核"):
            self.assertIn(field, board)
        self.assertNotIn(old, board)
        self.cli("claim", "窗口丙", "检查", "read.md", success=False)
        self.cli("release", new)
        self.claim("窗口丙", "read.md")

    def test_only_one_window_can_take_a_ticket(self):
        old = self.claim("窗口甲", "docs/PLAN.md")
        results = self.concurrent_commands(("take", old, "窗口乙"), ("take", old, "窗口丙"))
        winners = [r for r in results if r.returncode == 0]
        self.assertEqual(len(winners), 1, results)
        self.assertIn(winners[0].stdout.strip(), self.cli("list"))
