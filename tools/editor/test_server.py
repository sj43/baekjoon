import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

PAGE = """<html><body>
<span id="problem_title">Echo &amp; Test</span>
<table id="problem-info"><thead><tr><th>시간 제한</th><th>메모리 제한</th></tr></thead>
<tbody><tr><td>1 초 </td><td>256 MB</td><td>5</td></tr></tbody></table>
<pre class="sampledata" id="sample-input-1">a b\r\n</pre>
<pre class="sampledata" id="sample-output-1">a b\r\n</pre>
<pre class="sampledata" id="sample-input-2">x&lt;y\n</pre>
<pre class="sampledata" id="sample-output-2">x&lt;y</pre>
</body></html>"""

PAGE_WITH_STATEMENT = PAGE.replace("</body>", """
<section id="description" class="problem-section"><div class="headline"><h2>문제</h2></div>
<div id="problem_description" class="problem-text"><p>입력을 그대로 출력한다.<script>x()</script></p></div></section>
<section id="sample_explain_1" class="problem-section">
<div id="problem_sample_explain_1" class="problem-text"><p>그대로 출력</p></div></section>
</body>""")

ECHO = "import sys\nsys.stdout.write(sys.stdin.read())\n"


class RunTests(unittest.TestCase):
    def test_stdin_stdout_and_unicode(self):
        r = server.run_code(ECHO + "print('한글')\n", "1 2\n")
        self.assertEqual(r["exit_code"], 0)
        self.assertEqual(r["stdout"], "1 2\n한글\n")
        self.assertFalse(r["timed_out"])

    def test_starter_template_runs_cleanly(self):
        r = server.run_code(server.STARTER_CODE, "1 2\n")
        self.assertEqual((r["exit_code"], r["stdout"], r["stderr"]), (0, "", ""))

    def test_traceback_hides_temp_path(self):
        r = server.run_code("x = 1\nraise ValueError('boom')\n", "")
        self.assertNotEqual(r["exit_code"], 0)
        self.assertIn('File "solution.py", line 2', r["stderr"])
        self.assertIn("ValueError: boom", r["stderr"])

    def test_timeout_kills_process(self):
        r = server.run_code("while True:\n    pass\n", "", timeout=1)
        self.assertTrue(r["timed_out"])
        self.assertLess(r["elapsed_ms"], 5000)

    def test_output_limit(self):
        old = server.CONFIG["stdout_limit"]
        server.CONFIG["stdout_limit"] = 1000
        try:
            r = server.run_code("while True:\n    print('x' * 100)\n", "", timeout=5)
        finally:
            server.CONFIG["stdout_limit"] = old
        self.assertTrue(r["output_exceeded"])
        self.assertFalse(r["timed_out"])
        self.assertLessEqual(len(r["stdout"]), 1000)

    def test_cpp_without_gxx_is_a_compile_error(self):
        with mock.patch.dict(server.CONFIG, {"gxx": None}):
            r = server.run_code("int main(){}\n", "", lang="cpp")
            res = server.judge("int main(){}\n", [{"input": "", "output": ""}], lang="cpp")
        self.assertTrue(r["compile_error"])
        self.assertIsNone(r["exit_code"])
        self.assertEqual(res[0]["status"], "CE")

    def test_compiler_that_cannot_start_is_a_compile_error(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with mock.patch.dict(server.CONFIG, {"gxx": str(Path(tmp) / "missing" / "g++.exe")}):
            r = server.run_code("int main(){}\n", "", lang="cpp")
        self.assertIn("실행할 수 없습니다", r["compile_error"])
        self.assertIsNone(r["exit_code"])

    def test_compile_timeout_kills_compiler(self):
        # Python stands in for g++: it runs Main.cc as a script and ignores the g++ flags.
        start = time.monotonic()
        with mock.patch.dict(server.CONFIG, {"gxx": sys.executable}), mock.patch.object(server, "COMPILE_TIMEOUT", 0.5):
            r = server.run_code("import time\ntime.sleep(30)\n", "", lang="cpp")
        self.assertEqual(r["compile_error"], "컴파일 시간 초과")
        self.assertLess(time.monotonic() - start, 10)

    def test_pypy_without_pypy_is_reported(self):
        with mock.patch.dict(server.CONFIG, {"pypy": None}):
            r = server.run_code(ECHO, "x\n", lang="pypy")
            res = server.judge(ECHO, [{"input": "x\n", "output": "x\n"}], lang="pypy")
        self.assertIn("PyPy", r["compile_error"])
        self.assertIsNone(r["exit_code"])
        self.assertEqual(res[0]["status"], "CE")


@unittest.skipUnless(server.CONFIG["pypy"], "PyPy not installed")
class PyPyTests(unittest.TestCase):
    def test_echo_unicode_and_verdicts(self):
        r = server.run_code(ECHO + "print('한글')\n", "1 2\n", lang="pypy")
        self.assertEqual((r["exit_code"], r["stdout"], r["compile_error"]), (0, "1 2\n한글\n", None))
        samples = [{"input": "a\n", "output": "a\n"}, {"input": "a\n", "output": "b\n"}]
        self.assertEqual([x["status"] for x in server.judge(ECHO, samples, lang="pypy")], ["AC", "WA"])
        probe = server.run_code("import sys\nprint(sys.implementation.name)\n", "", lang="pypy")
        self.assertEqual(probe["stdout"], "pypy\n")


class JudgeTests(unittest.TestCase):
    def test_boj_style_comparison(self):
        self.assertTrue(server.outputs_match("1 2  \n3\n\n\n", "1 2\n3"))
        self.assertTrue(server.outputs_match("a\r\nb\r\n", "a\nb\n"))
        self.assertFalse(server.outputs_match("1\n2\n", "1\n\n2\n"))
        self.assertFalse(server.outputs_match(" 1\n", "1\n"))

    def test_verdicts(self):
        samples = [{"input": "a\n", "output": "a\n"}, {"input": "a\n", "output": "b\n"}]
        self.assertEqual([r["status"] for r in server.judge(ECHO, samples)], ["AC", "WA"])
        self.assertEqual(server.judge("raise SystemExit(3)\n", samples[:1])[0]["status"], "RE")

    def test_custom_tests_run_after_samples(self):
        code = ("import sys\ns = sys.stdin.read()\nif s.strip() == 'boom':\n    raise SystemExit(3)\n"
                "sys.stdout.write(s)\n")
        samples = [{"input": "a\n", "output": "a\n"}, {"input": "a\n", "output": "b\n"}]
        tests = [{"id": "t1", "input": "x\n", "expected": "x\n"}, {"id": "t2", "input": "y\n", "expected": None},
                 {"id": "t3", "input": "boom\n", "expected": None}]
        res = server.judge(code, samples, tests=tests)
        self.assertEqual([(r["kind"], r["index"], r["status"]) for r in res],
                         [("sample", 1, "AC"), ("sample", 2, "WA"), ("custom", 1, "AC"), ("custom", 2, "RUN"),
                          ("custom", 3, "RE")])
        self.assertEqual([r.get("id") for r in res[2:]], ["t1", "t2", "t3"])
        self.assertEqual((res[3]["verdict"], res[3]["stdout"], res[3]["expected"]), ("실행됨", "y\n", None))
        self.assertEqual(server.judge_summary(res), {"passed": 2, "total": 3, "ran": 2, "broken": 1})

    def test_custom_tests_share_a_compile_error(self):
        with mock.patch.dict(server.CONFIG, {"gxx": None}):
            res = server.judge("int main(){}\n", [], lang="cpp", tests=[{"id": "a", "input": "", "expected": None}])
        self.assertEqual([(r["kind"], r["status"]) for r in res], [("custom", "CE")])
        self.assertEqual(server.judge_summary(res)["broken"], 1)

    def test_empty_expected_output_is_checked(self):
        # "" expects no output, unlike None (output only): a silent run passes, a printing one fails.
        tests = [{"id": "s", "input": "", "expected": ""}, {"id": "p", "input": "x\n", "expected": ""}]
        res = server.judge(ECHO, [], tests=tests)
        self.assertEqual([r["status"] for r in res], ["AC", "WA"])
        self.assertEqual(server.judge_summary(res), {"passed": 1, "total": 2, "ran": 0, "broken": 0})


class TestStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        patcher = mock.patch.dict(server.CONFIG, {"tests_dir": Path(self.dir)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_and_load(self):
        tests = [{"id": "a1", "input": "1 2\r\n", "expected": "3\n"}, {"id": "b_2", "input": "x", "expected": None}]
        saved = server.save_tests("1000", tests)
        self.assertEqual(saved[0]["input"], "1 2\n")
        self.assertEqual(server.load_tests("1000"), saved)
        data = json.loads((Path(self.dir) / "1000.json").read_text(encoding="utf-8"))
        self.assertEqual((data["version"], data["tests"]), (1, saved))
        self.assertEqual(server.save_tests("1000", []), [])
        self.assertFalse((Path(self.dir) / "1000.json").exists())

    def test_limits_and_shape(self):
        bad = [
            [{"id": f"t{i}", "input": "", "expected": None} for i in range(51)],
            [{"id": "a", "input": "x" * (1024 * 1024 + 1), "expected": None}],
            [{"id": "a", "input": "", "expected": "가" * (400 * 1024)}],
            [{"id": "../x", "input": "", "expected": None}],
            [{"id": "a", "input": 1, "expected": None}],
            [{"id": "a", "input": "", "expected": None}, {"id": "a", "input": "", "expected": None}],
            [{"id": f"t{i}", "input": "x" * server.MAX_TEST_BYTES, "expected": None} for i in range(9)],
            "nope",
        ]
        for tests in bad:
            with self.subTest(tests=str(tests)[:40]):
                with self.assertRaises(ValueError):
                    server.save_tests("1000", tests)
        self.assertEqual(len(server.save_tests("1000", [{"id": f"t{i}", "input": "", "expected": None}
                                                         for i in range(50)])), 50)

    def test_damaged_file_is_an_error(self):
        path = Path(self.dir) / "1000.json"
        for content in ("{", "[]", '{"tests": [{"id": 1}]}', '{"tests": "x"}', None):
            with self.subTest(content=content):
                if content is None:
                    path.unlink()
                    path.mkdir()  # unreadable, like a locked file
                else:
                    path.write_text(content, encoding="utf-8")
                with mock.patch.object(server.sys, "stderr") as stderr, \
                        self.assertRaises(server.TestsFileError) as caught:
                    server.load_tests("1000")
                self.assertIn(str(path), str(caught.exception))
                self.assertIn(str(path), stderr.write.call_args[0][0])
        self.assertEqual(server.load_tests("9999"), [])

    def test_failed_save_keeps_existing_file(self):
        server.save_tests("1000", [{"id": "a", "input": "old", "expected": None}])
        with mock.patch.object(server.os, "replace", side_effect=PermissionError("locked")):
            with self.assertRaises(OSError):
                server.save_tests("1000", [{"id": "a", "input": "new", "expected": None}])
        self.assertEqual(server.load_tests("1000")[0]["input"], "old")
        self.assertEqual(sorted(p.name for p in Path(self.dir).iterdir()), ["1000.json"])

    def test_overlapping_saves_use_their_own_temp_files(self):
        # A second save of the same file starts while the first is about to swap its temp file in.
        real_replace = os.replace
        temps = []

        def replace(src, dst):
            temps.append(str(src))
            if len(temps) == 1:
                server.save_tests("1000", [{"id": "b", "input": "second", "expected": None}])
            real_replace(src, dst)

        with mock.patch.object(server.os, "replace", side_effect=replace):
            server.save_tests("1000", [{"id": "a", "input": "first", "expected": None}])
        self.assertEqual(len(set(temps)), 2)
        self.assertEqual(server.load_tests("1000"), [{"id": "a", "input": "first", "expected": None}])
        self.assertEqual(sorted(p.name for p in Path(self.dir).iterdir()), ["1000.json"])


CPP_ECHO = ('#include <bits/stdc++.h>\nusing namespace std;\nint main(){string s,t;'
            'while(getline(cin,s)) t+=s+"\\n"; cout<<t<<"한글\\n";}\n')


class LimitTests(unittest.TestCase):
    def pair(self, lim):
        return lim["time_sec"], lim["memory_mb"]

    def test_boj_language_rules(self):
        self.assertEqual(self.pair(server.effective_limits("1 초", "256 MB", "py")), (5.0, 544.0))
        self.assertEqual(self.pair(server.effective_limits("1 초", "256 MB", "pypy")), (5.0, 640.0))
        self.assertEqual(self.pair(server.effective_limits("1 초", "256 MB", "cpp")), (1.0, 256.0))
        lim = server.effective_limits("1 초", "256 MB", "py")
        self.assertEqual((lim["base_time_sec"], lim["base_memory_mb"], lim["note"]), (1.0, 256.0, ""))
        self.assertIn("×3+2", lim["rule"])

    def test_no_extra_time_or_memory(self):
        lim = server.effective_limits("2 초 (추가 시간 없음)", "128 MB (추가 메모리 없음)", "py")
        self.assertEqual(self.pair(lim), (2.0, 128.0))
        self.assertIn("추가 시간 없음", lim["rule"])
        self.assertEqual(self.pair(server.effective_limits("2 초 (추가 시간 없음)", "128 MB", "pypy")), (2.0, 384.0))

    def test_see_below_keeps_rule_and_adds_note(self):
        lim = server.effective_limits("0.1 초 (하단 참고)", "128 MB", "py")
        self.assertAlmostEqual(lim["time_sec"], 2.3)
        self.assertEqual(lim["note"], "문제의 제한 섹션을 확인하세요")
        lim = server.effective_limits("1 초 (추가 시간 없음) (하단 참고)", "128 MB", "py")
        self.assertEqual((self.pair(lim), lim["note"]), ((1.0, 288.0), "문제의 제한 섹션을 확인하세요"))
        lim = server.effective_limits("1 초", "4 MB (하단 참고)", "py")
        self.assertEqual(lim["note"], "문제의 제한 섹션을 확인하세요")

    def test_unreadable_cells(self):
        lim = server.effective_limits("", "", "py")
        self.assertEqual(self.pair(lim), (None, None))
        self.assertEqual(self.pair(server.effective_limits("?", "MB", "cpp")), (None, None))

    def test_problem_limits_cover_every_language(self):
        limits = server.problem_limits({"time_limit": "1 초", "memory_limit": "256 MB"})
        self.assertEqual(set(limits), set(server.languages.LANGUAGES))
        self.assertEqual(self.pair(server.problem_limits({})["py"]), (None, None))


class MemoryTests(unittest.TestCase):
    def test_peak_memory_of_a_50_mb_buffer(self):
        r = server.run_code("x = bytearray(50 * 1024 * 1024)\nx[::4096] = b'1' * len(x[::4096])\n", "")
        if os.name == "nt":
            self.assertIsNotNone(r["peak_memory_kb"])
        elif r["peak_memory_kb"] is None:
            self.skipTest("peak memory not measurable here")
        self.assertGreater(r["peak_memory_kb"], 40 * 1024)
        small = server.run_code("print(1)\n", "")
        # Off Windows a run below an earlier child's peak has no reading.
        if small["peak_memory_kb"] is not None:
            self.assertLess(small["peak_memory_kb"], r["peak_memory_kb"])

    def test_timed_out_run(self):
        r = server.run_code("while True:\n    pass\n", "", timeout=1)
        self.assertTrue(r["timed_out"])
        if os.name == "nt":
            self.assertIsNotNone(r["peak_memory_kb"])

    def test_compile_failure_has_no_memory(self):
        with mock.patch.dict(server.CONFIG, {"gxx": None}):
            self.assertIsNone(server.run_code("int main(){}\n", "", lang="cpp")["peak_memory_kb"])


class FindGxxTests(unittest.TestCase):
    def test_finds_winget_install_when_not_on_path(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        bin_dir = Path(tmp) / "WinGet" / "Packages" / "BrechtSanders.WinLibs.POSIX.UCRT_x" / "mingw64" / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "g++.exe").write_bytes(b"")
        with mock.patch.object(server.shutil, "which", return_value=None), \
                mock.patch.dict(server.os.environ, {"ProgramFiles": tmp, "LOCALAPPDATA": tmp, "SystemDrive": ""}):
            self.assertEqual(server.find_gxx(), str(bin_dir / "g++.exe"))
        with mock.patch.object(server.shutil, "which", return_value=None), \
                mock.patch.dict(server.os.environ, {"ProgramFiles": "", "LOCALAPPDATA": "", "SystemDrive": tmp}):
            self.assertIsNone(server.find_gxx())

    def test_finds_space_free_winlibs_location(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        bin_dir = Path(tmp) / "WinLibs" / "mingw64" / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "g++.exe").write_bytes(b"")
        with mock.patch.object(server.shutil, "which", return_value=None), \
                mock.patch.dict(server.os.environ, {"ProgramFiles": "", "LOCALAPPDATA": "", "SystemDrive": tmp}):
            self.assertEqual(server.find_gxx(), str(bin_dir / "g++.exe"))


class FindPypyTests(unittest.TestCase):
    def test_path_then_winget(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        exe = (Path(tmp) / "Microsoft" / "WinGet" / "Packages" / "PyPy.PyPy.3.11_Microsoft.Winget.Source_8wekyb3d8bbwe"
               / "pypy3.11-v8.0.1-win64" / "pypy3.exe")
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        with mock.patch.dict(server.os.environ, {"ProgramFiles": tmp, "LOCALAPPDATA": tmp}):
            with mock.patch.object(server.shutil, "which", return_value=None):
                self.assertEqual(server.find_pypy(), str(exe))
            with mock.patch.object(server.shutil, "which", side_effect={"pypy3": "pypy3-on-path"}.get):
                self.assertEqual(server.find_pypy(), "pypy3-on-path")

    def test_bare_pypy_on_path_is_not_used(self):
        # A bare `pypy` is often Python 2; with no pypy3 and no winget install there is no PyPy3.
        with mock.patch.object(server.shutil, "which", side_effect={"pypy": "pypy2-on-path"}.get), \
                mock.patch.dict(server.os.environ, {"ProgramFiles": "", "LOCALAPPDATA": ""}):
            self.assertIsNone(server.find_pypy())


@unittest.skipUnless(server.CONFIG["gxx"], "g++ not installed")
class CppTests(unittest.TestCase):
    def test_run_echo_and_unicode(self):
        r = server.run_code(CPP_ECHO, "1 2\n3\n", lang="cpp")
        self.assertEqual((r["exit_code"], r["stdout"], r["compile_error"]), (0, "1 2\n3\n한글\n", None))

    def test_compile_error(self):
        r = server.run_code("int main( {", "", lang="cpp")
        self.assertIsNotNone(r["compile_error"])
        self.assertIn("Main.cc", r["compile_error"])
        self.assertNotIn("boj-run-", r["compile_error"])
        self.assertIsNone(r["exit_code"])
        res = server.judge("int main( {", [{"input": "", "output": ""}], lang="cpp")
        self.assertEqual((res[0]["status"], res[0]["verdict"]), ("CE", "컴파일 에러"))

    def test_long_compile_error_is_truncated(self):
        with mock.patch.dict(server.CONFIG, {"stderr_limit": 40}):
            r = server.run_code("int main( {", "", lang="cpp")
        self.assertEqual(len(r["compile_error"]), 40 + len(server.COMPILE_TRUNCATED))
        self.assertTrue(r["compile_error"].endswith(server.COMPILE_TRUNCATED))

    def test_verdicts(self):
        samples = [{"input": "a\n", "output": "a\n한글\n"}, {"input": "a\n", "output": "b\n"}]
        self.assertEqual([r["status"] for r in server.judge(CPP_ECHO, samples, lang="cpp")], ["AC", "WA"])
        self.assertEqual(server.run_code("int main(){return 3;}", "", lang="cpp")["exit_code"], 3)
        self.assertTrue(server.run_code("int main(){for(;;);}", "", timeout=1, lang="cpp")["timed_out"])

    def test_cpp17_and_boj_defines(self):
        code = ("#ifndef ONLINE_JUDGE\n#error ONLINE_JUDGE is not defined\n#endif\n"
                "#ifndef BOJ\n#error BOJ is not defined\n#endif\n"
                "static_assert(__cplusplus == 201703L, \"not C++17\");\nint main(){}\n")
        r = server.run_code(code, "", lang="cpp")
        self.assertEqual((r["compile_error"], r["exit_code"]), (None, 0))

    @unittest.skipUnless(os.name == "nt", "the 256 MB stack flag is Windows-only")
    def test_deep_recursion(self):
        # volatile frame keeps GCC from turning the recursion into a loop; ~200000 frames need well over 2 MB
        code = ("#include <cstdio>\nint f(int n){volatile char b[128]; b[0]=(char)n; return n?f(n-1)+(b[0]&1):0;}\n"
                'int main(){printf("%d", f(200000));}\n')
        r = server.run_code(code, "", lang="cpp")
        self.assertEqual((r["exit_code"], r["stdout"]), (0, "100000"))


class FormatTests(unittest.TestCase):
    @unittest.skipUnless(server.find_formatter("py"), "ruff not installed")
    def test_python(self):
        self.assertEqual(server.format_code("x=[1,2]\ndef f( a ):\n  return a\n", "py"),
                         {"code": "x = [1, 2]\n\n\ndef f(a):\n    return a\n"})

    @unittest.skipUnless(server.find_formatter("cpp"), "clang-format not installed")
    def test_cpp_google_style(self):
        out = server.format_code("#include<cstdio>\nint main(){\nif(1){puts(\"한글\");}\n}\n", "cpp")["code"]
        self.assertIn("#include <cstdio>\n", out)
        self.assertIn("int main() {\n  if (1) {\n", out)
        self.assertIn('puts("한글");', out)
        self.assertNotIn("\r", out)

    @unittest.skipUnless(server.find_formatter("py"), "ruff not installed")
    def test_syntax_error_returns_error(self):
        result = server.format_code("def f(:\n", "py")
        self.assertIn("error", result)
        self.assertNotIn("code", result)

    def test_missing_tool_returns_install_hint(self):
        with mock.patch.object(server, "find_formatter", return_value=None):
            self.assertIn("pip install ruff clang-format", server.format_code("x=1\n", "py")["error"])

    def test_formatter_failures_return_only_an_error(self):
        cases = [
            (subprocess.TimeoutExpired("clang-format", server.FORMAT_TIMEOUT), "정렬 시간 초과"),
            (OSError("denied"), "clang-format를 실행할 수 없습니다: denied"),
            (subprocess.CompletedProcess([], 1, stdout=b"partial", stderr=b"bad"), "bad"),
        ]
        for outcome, error in cases:
            with self.subTest(error=error), \
                    mock.patch.object(server, "find_formatter", return_value=["fake-clang-format"]), \
                    mock.patch.object(server.subprocess, "run", side_effect=[outcome]):
                result = server.format_code("int main(){}\n", "cpp")
                self.assertNotIn("code", result)
                self.assertEqual(result["error"], error)

    @unittest.skipUnless(server.find_formatter("py"), "ruff not installed")
    def test_ruff_planted_in_temp_folder_is_not_run(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (Path(tmp) / "ruff.py").write_text("raise SystemExit('planted ruff.py ran')\n", encoding="utf-8")
        with mock.patch.object(server.tempfile, "tempdir", tmp):
            self.assertEqual(server.format_code("x=1\n", "py"), {"code": "x = 1\n"})


class ProblemTests(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.mkdtemp()
        server.CONFIG["cache_dir"] = Path(self.cache)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def test_parse_and_cache(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return PAGE

        info = server.get_problem("1234", fetch=fetch)
        self.assertEqual(info["title"], "Echo & Test")
        self.assertEqual((info["time_limit"], info["memory_limit"]), ("1 초", "256 MB"))
        self.assertEqual(info["samples"], [{"input": "a b\n", "output": "a b\n"}, {"input": "x<y\n", "output": "x<y"}])
        self.assertTrue(server.get_problem("1234", fetch=fetch)["cached"])
        self.assertEqual(calls, ["https://www.acmicpc.net/problem/1234"])

    def test_fetch_failure_is_reported_not_cached(self):
        def fetch(url):
            raise urllib.error.URLError("offline")

        info = server.get_problem("1234", fetch=fetch)
        self.assertIn("offline", info["error"])
        self.assertEqual(info["samples"], [])
        self.assertFalse(any(Path(self.cache).iterdir()))

    def test_statement_in_problem_and_cache_version(self):
        info = server.get_problem("1234", fetch=lambda url: PAGE_WITH_STATEMENT)
        self.assertEqual(info["version"], server.CACHE_VERSION)
        self.assertEqual(info["sections"][0]["heading"], "문제")
        self.assertNotIn("<script", info["sections"][0]["html"])
        self.assertEqual(info["samples"][0]["explain"], "<p>그대로 출력</p>")
        self.assertNotIn("explain", info["samples"][1])
        self.assertEqual(info["labels"], [])

    def test_explanation_without_its_sample_is_ignored(self):
        page = PAGE.replace("</body>", '<section id="sample_explain_3" class="problem-section">'
                                       '<div class="problem-text"><p>셋째</p></div></section></body>')
        info = server.get_problem("1234", fetch=lambda url: page)
        self.assertNotIn("error", info)
        self.assertEqual(len(info["samples"]), 2)
        self.assertFalse(any("explain" in s for s in info["samples"]))

    def test_non_object_cache_is_refetched(self):
        for content in ("[]", "null"):
            with self.subTest(content=content):
                (Path(self.cache) / "problem-1234.json").write_text(content, encoding="utf-8")
                fetch = mock.Mock(return_value=PAGE)
                self.assertEqual(server.get_problem("1234", fetch=fetch)["title"], "Echo & Test")
                fetch.assert_called_once()

    def test_old_cache_refetched_for_statement_but_not_for_title(self):
        old = {"number": "1234", "url": "u", "title": "Old", "samples": []}
        (Path(self.cache) / "problem-1234.json").write_text(json.dumps(old), encoding="utf-8")
        calls = []

        def fetch(url):
            calls.append(url)
            return PAGE_WITH_STATEMENT

        self.assertEqual(server.title_for("1234"), "Old")
        self.assertEqual(calls, [])
        self.assertEqual(server.get_problem("1234", fetch=fetch)["version"], server.CACHE_VERSION)
        self.assertEqual(len(calls), 1)
        self.assertTrue(server.get_problem("1234", fetch=fetch)["cached"])
        self.assertEqual(len(calls), 1)

    def test_old_cache_still_served_when_refetch_fails(self):
        old = {"number": "1234", "url": "u", "title": "Old", "samples": [{"input": "1\n", "output": "1\n"}]}
        (Path(self.cache) / "problem-1234.json").write_text(json.dumps(old), encoding="utf-8")
        for refresh in (False, True):
            for error in (urllib.error.HTTPError("u", 403, "Forbidden", None, None), urllib.error.URLError("offline")):
                with self.subTest(refresh=refresh, error=error):
                    info = server.get_problem("1234", refresh=refresh, fetch=mock.Mock(side_effect=error))
                    self.assertEqual((info["title"], info["samples"], info["cached"]), ("Old", old["samples"], True))
                    self.assertNotIn("error", info)

    def test_old_cache_kept_when_refetch_has_no_samples(self):
        old = {"number": "1234", "url": "u", "title": "Old", "samples": [{"input": "1\n", "output": "1\n"}]}
        cache_file = Path(self.cache) / "problem-1234.json"
        cache_file.write_text(json.dumps(old), encoding="utf-8")
        title_only = '<html><body><span id="problem_title">New</span></body></html>'
        for refresh in (False, True):
            for page in ("<html></html>", title_only):
                with self.subTest(refresh=refresh, page=page):
                    info = server.get_problem("1234", refresh=refresh, fetch=mock.Mock(return_value=page))
                    self.assertEqual((info["title"], info["samples"]), ("Old", old["samples"]))
                    self.assertNotIn("error", info)
                    self.assertEqual(json.loads(cache_file.read_text(encoding="utf-8")), old)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp()
        (Path(cls.root) / "other.txt").write_text("keep", encoding="utf-8")
        server.CONFIG["root"] = Path(cls.root)
        # Keep the developer's own custom tests out of judge results.
        cls.tests_dir = tempfile.mkdtemp()
        server.CONFIG["tests_dir"] = Path(cls.tests_dir)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.root, ignore_errors=True)
        shutil.rmtree(cls.tests_dir, ignore_errors=True)

    def request(self, path, body=None, headers=None):
        h = {"Content-Type": "application/json", "X-BOJ-Editor": "1"}
        h.update(headers or {})
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, headers=h)
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_save_and_load_solution(self):
        status, data = self.request("/api/solution/1234")
        self.assertEqual((status, data["exists"]), (200, False))
        self.assertEqual(data["code"], server.STARTER_CODE)
        status, _ = self.request("/api/solution/1234", {"code": "print(1)\n"})
        self.assertEqual(status, 200)
        self.assertEqual((Path(self.root) / "1234.py").read_text(encoding="utf-8"), "print(1)\n")
        self.assertEqual(self.request("/api/solution/1234")[1]["code"], "print(1)\n")
        self.assertEqual(sorted(p.name for p in Path(self.root).iterdir()), ["1234.py", "other.txt"])

    def test_rejects_invalid_number(self):
        self.assertEqual(self.request("/api/solution/0123", {"code": ""})[0], 400)

    def test_solution_per_language(self):
        status, data = self.request("/api/solution/2222?lang=cpp")
        self.assertEqual((status, data["exists"], data["lang"]), (200, False, "cpp"))
        self.assertIn("int main() {", data["code"])
        self.request("/api/solution/2222?lang=cpp", {"code": "int main(){}\n"})
        self.request("/api/solution/2222", {"code": "print(1)\n"})
        self.assertTrue((Path(self.root) / "2222.cpp").is_file())
        self.assertEqual(self.request("/api/solution/2222")[1]["others"], ["cpp"])
        self.assertEqual(self.request("/api/solution/2222?lang=cpp")[1]["code"], "int main(){}\n")
        for name in ("2222.cpp", "2222.py"):
            (Path(self.root) / name).unlink()

    def test_pypy_shares_py_file(self):
        status, data = self.request("/api/solution/2223?lang=pypy", {"code": "print(2)\n"})
        self.assertEqual((status, data["lang"]), (200, "pypy"))
        self.assertTrue((Path(self.root) / "2223.py").is_file())
        self.assertEqual(self.request("/api/solution/2223?lang=py")[1]["code"], "print(2)\n")
        self.assertEqual(self.request("/api/solution/2223?lang=pypy")[1]["exists"], True)
        self.assertEqual(self.request("/api/solution/2223?lang=cpp")[1]["others"], ["py"])
        self.assertEqual(self.request("/api/solution/2223?lang=pypy")[1]["others"], [])
        (Path(self.root) / "2223.py").unlink()

    def test_unknown_language_rejected(self):
        before = sorted(p.name for p in Path(self.root).iterdir())
        self.assertEqual(self.request("/api/solution/2222?lang=java")[0], 400)
        self.assertEqual(self.request("/api/solution/2222?lang=java", {"code": "x"})[0], 400)
        self.assertEqual(sorted(p.name for p in Path(self.root).iterdir()), before)

    def test_config_lists_languages(self):
        for gxx, run, reason in (("g++", True, ""), (None, False, "g++ 없음")):
            with self.subTest(gxx=gxx), mock.patch.dict(server.CONFIG, {"gxx": gxx}):
                langs = {l["key"]: l for l in self.request("/api/config")[1]["languages"]}
                self.assertEqual((langs["py"]["boj_id"], langs["cpp"]["boj_id"]), (28, 84))
                self.assertEqual((langs["py"]["ext"], langs["cpp"]["ext"]), (".py", ".cpp"))
                self.assertEqual((langs["py"]["run"], langs["py"]["run_reason"]), (True, ""))
                self.assertEqual((langs["cpp"]["run"], langs["cpp"]["run_reason"]), (run, reason))
        for pypy, run, reason in (("pypy3", True, ""), (None, False, "PyPy 없음")):
            with self.subTest(pypy=pypy), mock.patch.dict(server.CONFIG, {"pypy": pypy}):
                langs = {l["key"]: l for l in self.request("/api/config")[1]["languages"]}
                self.assertEqual((langs["pypy"]["name"], langs["pypy"]["boj_id"], langs["pypy"]["ext"]),
                                 ("PyPy3", 73, ".py"))
                self.assertEqual((langs["pypy"]["run"], langs["pypy"]["run_reason"]), (run, reason))

    def test_failed_save_keeps_existing_file(self):
        target = Path(self.root) / "4321.py"
        target.write_text("old\n", encoding="utf-8")
        with mock.patch.object(server.os, "replace", side_effect=PermissionError("locked")):
            status, data = self.request("/api/solution/4321", {"code": "new\n"})
        self.assertEqual(status, 500)
        self.assertIn("locked", data["error"])
        self.assertEqual(target.read_text(encoding="utf-8"), "old\n")
        self.assertEqual(list(Path(self.root).glob(".4321.py*")), [])
        target.unlink()

    def test_run_endpoint(self):
        status, data = self.request("/api/run", {"code": ECHO, "input": "hi"})
        self.assertEqual((status, data["stdout"]), (200, "hi\n"))

    def test_run_and_judge_reject_unknown_language(self):
        self.assertEqual(self.request("/api/run", {"code": ECHO, "lang": "java"})[0], 400)
        self.assertEqual(self.request("/api/judge", {"code": ECHO, "problem": "1000", "lang": "java"})[0], 400)
        self.assertEqual(self.request("/api/run", {"code": ECHO, "lang": ["cpp"]}),
                         (400, {"error": "lang must be a string"}))

    def test_run_and_judge_route_cpp(self):
        cache = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cache, ignore_errors=True)
        # A cache from before statements were stored: judging uses its samples without refetching.
        old = {"number": "1000", "url": "u", "title": "A+B", "samples": [{"input": "1 2\n", "output": "3\n"}]}
        (Path(cache) / "problem-1000.json").write_text(json.dumps(old), encoding="utf-8")
        with mock.patch.dict(server.CONFIG, {"gxx": None, "cache_dir": Path(cache)}), \
                mock.patch.object(server, "_fetch_html") as fetch:
            status, run = self.request("/api/run", {"code": CPP_ECHO, "lang": "cpp"})
            self.assertEqual(status, 200)
            self.assertTrue(run["compile_error"])
            self.assertIsNone(run["exit_code"])
            status, data = self.request("/api/judge", {"code": CPP_ECHO, "problem": "1000", "lang": "cpp"})
            self.assertEqual((status, [r["status"] for r in data["results"]]), (200, ["CE"]))
        fetch.assert_not_called()

    def test_problem_response_has_limits(self):
        cache = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cache, ignore_errors=True)
        info = {"number": "1001", "url": "u", "title": "A-B", "time_limit": "2 초", "memory_limit": "128 MB",
                "samples": [], "labels": [], "sections": [], "version": server.CACHE_VERSION}
        (Path(cache) / "problem-1001.json").write_text(json.dumps(info), encoding="utf-8")
        with mock.patch.dict(server.CONFIG, {"cache_dir": Path(cache)}):
            status, data = self.request("/api/problem/1001")
        self.assertEqual(status, 200)
        self.assertEqual((data["limits"]["py"]["time_sec"], data["limits"]["pypy"]["memory_mb"]), (8.0, 384.0))
        self.assertEqual(data["limits"]["cpp"]["time_sec"], 2.0)
        self.assertNotIn("limits", json.loads((Path(cache) / "problem-1001.json").read_text(encoding="utf-8")))

    def test_tests_api(self):
        tests_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tests_dir, ignore_errors=True)
        with mock.patch.dict(server.CONFIG, {"tests_dir": Path(tests_dir)}):
            self.assertEqual(self.request("/api/tests/1000"), (200, {"tests": []}))
            body = {"tests": [{"id": "a", "input": "1 2\n", "expected": "3\n"}]}
            self.assertEqual(self.request("/api/tests/1000", body), (200, body))
            self.assertEqual(self.request("/api/tests/1000"), (200, body))
            status, data = self.request("/api/tests/1000", {"tests": [{"id": "a", "input": "x" * (1024 * 1024 + 1),
                                                                      "expected": None}]})
            self.assertEqual(status, 400)
            self.assertIn("1 MB", data["error"])
            self.assertEqual(self.request("/api/tests/1000", {"tests": "x"})[0], 400)
            self.assertEqual(self.request("/api/tests/0123")[0], 400)
            self.assertEqual(self.request("/api/tests/0123", body)[0], 400)
            other = {"tests": [{"id": "b", "input": "evil\n", "expected": None}]}
            self.assertEqual(self.request("/api/tests/1000", other, {"X-BOJ-Editor": ""})[0], 403)
            self.assertEqual(self.request("/api/tests/1000")[1], body)
        self.assertEqual(sorted(p.name for p in Path(tests_dir).iterdir()), ["1000.json"])

    def test_largest_test_fits_in_one_request(self):
        tests_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tests_dir, ignore_errors=True)
        # Newlines double in JSON: about 4 MB, over the cap for other requests.
        half = server.MAX_TEST_BYTES // 2
        body = {"tests": [{"id": "big", "input": "1\n" * half, "expected": "2\n" * half}]}
        with mock.patch.dict(server.CONFIG, {"tests_dir": Path(tests_dir)}):
            self.assertEqual(self.request("/api/tests/1000", body)[0], 200)
            self.assertEqual(self.request("/api/tests/1000")[1], body)

    def post_headers_only(self, path, length):
        # Claims a `length`-byte body but sends none: a capped route answers before reading it.
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        self.addCleanup(conn.close)
        conn.putrequest("POST", path)
        for name, value in (("Content-Type", "application/json"), ("X-BOJ-Editor", "1"),
                            ("Content-Length", str(length))):
            conn.putheader(name, value)
        conn.endheaders()
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())

    def test_oversize_bodies_are_rejected(self):
        tests_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tests_dir, ignore_errors=True)
        with mock.patch.dict(server.CONFIG, {"tests_dir": Path(tests_dir)}):
            status, data = self.post_headers_only("/api/tests/1000", server.MAX_TESTS_BODY + 1)
        self.assertEqual((status, data["error"]), (400, "bad request: request too large"))
        self.assertEqual(list(Path(tests_dir).iterdir()), [])
        status, data = self.post_headers_only("/api/run", server.MAX_BODY + 1)
        self.assertEqual((status, data["error"]), (400, "bad request: request too large"))

    def test_unreadable_tests_file_is_reported_not_skipped(self):
        cache, tests_dir = tempfile.mkdtemp(), tempfile.mkdtemp()
        for d in (cache, tests_dir):
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        info = {"number": "1003", "url": "u", "title": "T", "samples": [{"input": "1\n", "output": "1\n"}],
                "version": server.CACHE_VERSION}
        (Path(cache) / "problem-1003.json").write_text(json.dumps(info), encoding="utf-8")
        path = Path(tests_dir) / "1003.json"
        path.write_text("{", encoding="utf-8")
        with mock.patch.dict(server.CONFIG, {"cache_dir": Path(cache), "tests_dir": Path(tests_dir)}):
            for status, data in (self.request("/api/tests/1003"),
                                 self.request("/api/judge", {"code": ECHO, "problem": "1003"})):
                self.assertEqual(status, 500)
                self.assertIn(str(path), data["error"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{")

    def test_judge_custom_tests_without_samples(self):
        cache, tests_dir = tempfile.mkdtemp(), tempfile.mkdtemp()
        for d in (cache, tests_dir):
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        info = {"number": "1002", "url": "u", "title": "No samples", "samples": [], "version": server.CACHE_VERSION}
        (Path(cache) / "problem-1002.json").write_text(json.dumps(info), encoding="utf-8")
        with mock.patch.dict(server.CONFIG, {"cache_dir": Path(cache), "tests_dir": Path(tests_dir)}):
            self.assertEqual(self.request("/api/judge", {"code": ECHO, "problem": "1002"})[0], 502)
            server.save_tests("1002", [{"id": "a", "input": "hi\n", "expected": "hi\n"},
                                       {"id": "b", "input": "yo\n", "expected": None}])
            status, data = self.request("/api/judge", {"code": ECHO, "problem": "1002"})
        self.assertEqual(status, 200)
        self.assertEqual([(r["kind"], r["status"]) for r in data["results"]], [("custom", "AC"), ("custom", "RUN")])
        self.assertEqual((data["passed"], data["total"], data["ran"]), (1, 1, 1))

    def test_rejects_cross_site_requests(self):
        self.assertEqual(self.request("/api/run", {"code": ECHO}, {"X-BOJ-Editor": ""})[0], 403)
        self.assertEqual(self.request("/api/run", {"code": ECHO}, {"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(self.request("/api/run", {"code": ECHO}, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.request("/api/format", {"code": ECHO}, {"X-BOJ-Editor": ""})[0], 403)
        self.assertEqual(self.request("/api/config", headers={"Host": "evil.example"})[0], 403)

    def test_page_sends_content_security_policy(self):
        with urllib.request.urlopen(self.base + "/") as resp:
            csp = resp.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net;", csp)
        self.assertIn("object-src 'none'", csp)
        with urllib.request.urlopen(self.base + "/api/config") as resp:
            self.assertNotIn("Content-Security-Policy", resp.headers)

    def test_format_endpoint(self):
        with mock.patch.object(server, "find_formatter", return_value=None):
            status, data = self.request("/api/format", {"code": "x=1\n", "lang": "py"})
            langs = {l["key"]: l for l in self.request("/api/config")[1]["languages"]}
        self.assertEqual(status, 400)
        self.assertIn("pip install", data["error"])
        self.assertEqual((langs["py"]["format"], langs["cpp"]["format"]), (False, False))
        self.assertIn("ruff 없음", langs["py"]["format_reason"])
        self.assertEqual(self.request("/api/format", {"code": "x=1\n", "lang": "java"})[0], 400)

    @unittest.skipUnless(server.find_formatter("py"), "ruff not installed")
    def test_format_endpoint_with_ruff(self):
        self.assertEqual(self.request("/api/format", {"code": "x=1\n", "lang": "py"}), (200, {"code": "x = 1\n"}))
        status, data = self.request("/api/format", {"code": "def f(:\n", "lang": "py"})
        self.assertEqual(status, 422)
        self.assertIn("error", data)
        self.assertNotIn("code", data)


if __name__ == "__main__":
    unittest.main()
