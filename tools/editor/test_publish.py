import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gitops  # noqa: E402
import readme  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def fake_title(number):
    return f"Title {number}"


class ReadmeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_creates_table_from_solution_files_only(self):
        for name in ("10.py", "10.cpp", "9.cpp", "2557.exe", "notes.txt", "01.py"):
            (self.root / name).write_text("", encoding="utf-8")
        self.assertTrue(readme.update_readme(self.root, fake_title))
        text = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("| [9](https://www.acmicpc.net/problem/9) | Title 9 | C++ | [9.cpp](9.cpp) |", text)
        self.assertIn("| [10](https://www.acmicpc.net/problem/10) | Title 10 | Python 3, C++ | [10.py](10.py) · [10.cpp](10.cpp) |", text)
        self.assertLess(text.index("[9]("), text.index("[10]("))
        self.assertNotIn("2557", text)
        self.assertNotIn("01.py", text)
        self.assertIn("총 2문제", text)
        self.assertFalse(readme.update_readme(self.root, fake_title))

    def test_keeps_hand_written_text_and_previous_titles(self):
        (self.root / "5.py").write_text("", encoding="utf-8")
        readme.update_readme(self.root, lambda n: "A | B")
        path = self.root / "README.md"
        path.write_text("# Mine\n\nintro\n\n" + path.read_text(encoding="utf-8").split("## 푼 문제", 1)[1],
                        encoding="utf-8")
        (self.root / "6.py").write_text("", encoding="utf-8")

        def offline(number):
            raise OSError("offline")

        readme.update_readme(self.root, offline)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Mine\n\nintro\n"))
        self.assertIn("| [5](https://www.acmicpc.net/problem/5) | A \\| B |", text)
        self.assertIn("| [6](https://www.acmicpc.net/problem/6) |  | Python 3 |", text)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.remote = self.tmp / "remote.git"
        self.work = self.tmp / "work"
        self.other = self.tmp / "other"
        git(self.tmp, "init", "-q", "--bare", "--initial-branch=main", str(self.remote))
        for clone in (self.work, self.other):
            git(self.tmp, "clone", "-q", str(self.remote), str(clone))
            git(clone, "config", "user.name", "Test")
            git(clone, "config", "user.email", "test@example.com")
            git(clone, "config", "commit.gpgsign", "false")
            git(clone, "checkout", "-q", "-B", "main")
        (self.other / "1.cpp").write_text("// dummy\n", encoding="utf-8")
        (self.other / "notes.txt").write_text("v1\n", encoding="utf-8")
        git(self.other, "add", ".")
        git(self.other, "commit", "-q", "-m", "init")
        git(self.other, "push", "-q", "origin", "main")
        git(self.work, "pull", "-q", "origin", "main")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def remote_git(self, *args):
        return git(self.tmp, f"--git-dir={self.remote}", *args)

    def remote_files(self, rev="main"):
        return sorted(self.remote_git("show", "--name-only", "--format=", rev).split())

    def test_commits_only_confirmed_solution_files_and_readme(self):
        for name in ("2.py", "3.cpp", "x.exe", "4.txt"):
            (self.work / name).write_text("print('dummy')\n", encoding="utf-8")
        (self.work / "sub").mkdir()
        (self.work / "sub" / "5.py").write_text("", encoding="utf-8")
        (self.work / "notes.txt").write_text("v2\n", encoding="utf-8")
        git(self.work, "add", "notes.txt")  # unrelated staged change must stay out

        st = gitops.status(self.work)
        self.assertTrue(st["ok"], st)
        self.assertEqual(st["files"], ["2.py", "3.cpp"])

        # The remote moved on: the publish must fast-forward first.
        (self.other / "7.py").write_text("", encoding="utf-8")
        git(self.other, "add", "7.py")
        git(self.other, "commit", "-q", "-m", "remote change")
        git(self.other, "push", "-q", "origin", "main")
        (self.work / "6.py").write_text("", encoding="utf-8")  # appeared after confirmation

        r = gitops.publish(self.work, st["files"], fake_title)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["message"], "solve 2, 3")
        self.assertEqual(self.remote_git("rev-parse", "main").strip(), r["sha"])
        self.assertEqual(self.remote_files(), ["2.py", "3.cpp", "README.md"])
        readme_text = self.remote_git("show", "main:README.md")
        for n in (1, 2, 3, 6, 7):
            self.assertIn(f"| [{n}](https://www.acmicpc.net/problem/{n}) | Title {n} |", readme_text)
        status = git(self.work, "status", "--porcelain")
        self.assertIn("M  notes.txt", status)
        self.assertIn("?? 6.py", status)

        again = gitops.publish(self.work, [], fake_title)
        self.assertTrue(again["ok"], again)
        self.assertTrue(again.get("nothing"))

    def test_diverged_pull_fails_without_touching_anything(self):
        (self.work / "notes.txt").write_text("local\n", encoding="utf-8")
        git(self.work, "commit", "-q", "-am", "local commit")
        (self.other / "notes.txt").write_text("remote\n", encoding="utf-8")
        git(self.other, "commit", "-q", "-am", "remote commit")
        git(self.other, "push", "-q", "origin", "main")
        (self.work / "8.py").write_text("", encoding="utf-8")
        head = git(self.work, "rev-parse", "HEAD")

        r = gitops.publish(self.work, ["8.py"], fake_title)
        self.assertFalse(r["ok"])
        self.assertIn("pull", r["error"])
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), head)
        self.assertEqual((self.work / "notes.txt").read_text(encoding="utf-8"), "local\n")
        self.assertIn("?? 8.py", git(self.work, "status", "--porcelain"))

    def test_refuses_non_main_branch(self):
        git(self.work, "checkout", "-q", "-b", "feature")
        st = gitops.status(self.work)
        self.assertFalse(st["ok"])
        self.assertIn("feature", st["error"])


if __name__ == "__main__":
    unittest.main()
