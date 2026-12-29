"""用本地提交的临时副本验证 Git 选择与隐私检查，不创建测试提交。"""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import preflight


class GitChecks(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.root = Path(temp) / "临时 仓库"
        self.root.mkdir()
        # 不继承外部仓库、索引或用户配置，禁止网络传输。
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ALLOW_PROTOCOL="file", XDG_CONFIG_HOME=temp, HOME=temp,
        )
        self.enterContext(patch.dict(os.environ, env, clear=True))
        source = preflight.ROOT
        if (source / "private/PinCheck.git/HEAD").is_file():
            source = source / "private/PinCheck.git"
        self.git("clone", "--local", "--no-hardlinks", "--quiet", "--", str(source), ".")
        # 提交前即可验证当前工作区的规则，避免只检查上次提交。
        self.ignore = self.root / ".gitignore"
        shutil.copyfile(preflight.ROOT / ".gitignore", self.ignore)
        self.enterContext(patch.object(preflight, "ROOT", self.root))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.metadata = self.root / ".git"
        self.legacy = self.root / "private/PinCheck.git"

    def git(self, *args):
        subprocess.run(
            ["git", "--no-optional-locks", *args], cwd=self.root, timeout=15, check=True
        )

    def test_normal_clone(self):
        preflight.check_repo()

    def test_topic_in_both_publication_texts(self):
        video = self.root / "docs/VIDEO.md"
        original = video.read_text(encoding="utf-8")
        video.write_text(preflight.TOPIC + "\n" + original.replace(preflight.TOPIC, "话题待填"),
                         encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "视频简介草稿"):
            preflight.check_repo()
        video.write_text(original, encoding="utf-8")
        (self.root / "README.md").write_text(preflight.TOPIC + "其他", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "README"):
            preflight.check_repo()

    def test_empty_root_with_separate_history(self):
        self.legacy.parent.mkdir()
        self.metadata.rename(self.legacy)
        self.git("init", "--quiet", "--initial-branch=main")
        preflight.check_repo()

    def test_unborn_head_with_staged_files(self):
        self.legacy.parent.mkdir()
        self.metadata.rename(self.legacy)
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("add", "--", "README.md")
        with self.assertRaisesRegex(ValueError, "暂存"):
            preflight.git_command()

    def test_two_histories(self):
        shutil.copytree(self.metadata, self.legacy)
        with self.assertRaises(ValueError):
            preflight.git_command()

    def test_unborn_head_with_other_branch(self):
        shutil.copytree(self.metadata, self.legacy)
        self.git("symbolic-ref", "HEAD", "refs/heads/unborn")
        with self.assertRaises(ValueError):
            preflight.git_command()

    def test_damaged_root_with_separate_history(self):
        shutil.copytree(self.metadata, self.legacy)
        (self.metadata / "HEAD").write_text("invalid HEAD\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            preflight.git_command()

    def test_forced_private_file(self):
        path = self.root / "private/board.eprj3"
        path.parent.mkdir()
        path.write_text("test\n", encoding="utf-8", newline="\n")
        self.git("add", "--force", "--", "private/board.eprj3")
        with self.assertRaises(ValueError):
            preflight.check_repo()

    def test_local_exclude_cannot_replace_project_rule(self):
        rules = self.ignore.read_text(encoding="utf-8")
        self.assertIn("/private/\n", rules)
        self.ignore.write_text(rules.replace("/private/\n", ""), encoding="utf-8")
        exclude = self.metadata / "info/exclude"
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text("/private/\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "未保护 private/"):
            preflight.check_repo()

    def test_global_excludes_do_not_hide_public_examples(self):
        excludes = self.root / "user-excludes"
        excludes.write_text("*.uvprojx\n", encoding="utf-8")
        self.git("config", "--local", "core.excludesFile", str(excludes))
        preflight.check_repo()

    def test_public_keil_project_must_remain_visible(self):
        with self.ignore.open("a", encoding="utf-8") as stream:
            stream.write("\n/examples/Project.uvprojx\n")
        with self.assertRaisesRegex(ValueError, "examples/Project.uvprojx"):
            preflight.check_repo()


if __name__ == "__main__":
    unittest.main()
