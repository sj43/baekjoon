"""Local code editor / runner for Baekjoon practice (Python 3 and C++17).

Start:  python tools/editor/server.py [--root PATH] [--port 8765]
Then open http://127.0.0.1:8765/ in a browser.

Only the Python standard library is used.
"""

import argparse
import ctypes
import importlib.util
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import gitops
import languages
import statement

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent.parent
DEFAULT_CACHE = HERE / ".cache"
# Custom tests are personal scratch data: git-ignored, never committed with the solutions.
DEFAULT_TESTS = HERE / ".local" / "tests"
STATIC_DIR = HERE / "static"

PROBLEM_RE = re.compile(r"^[1-9][0-9]{0,5}$")
BOJ_URL = "https://www.acmicpc.net/problem/{}"
# Bump when the cached problem JSON gains fields; older caches are refetched when needed.
CACHE_VERSION = 2
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
STARTER_CODE = languages.LANGUAGES["py"]["starter"]
SCRIPT_NAME = "solution.py"
MAX_BODY = 2 * 1024 * 1024

CONFIG = {
    "root": DEFAULT_ROOT,
    "cache_dir": DEFAULT_CACHE,
    "tests_dir": DEFAULT_TESTS,
    "python": sys.executable,
    "timeout": 10.0,
    "stdout_limit": 2 * 1024 * 1024,
    "stderr_limit": 256 * 1024,
}


def find_gxx():
    """Path to g++: PATH first, then where WinLibs is usually installed (an old shell's PATH may predate it)."""
    found = shutil.which("g++")
    if found:
        return found
    candidates = []
    drive = os.environ.get("SystemDrive")
    if drive:
        # README installs WinLibs here: this GCC cannot link from a folder whose path has spaces.
        candidates.append(Path(drive + os.sep) / "WinLibs" / "mingw64" / "bin" / "g++.exe")
    for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        for root in (Path(base) / "WinGet" / "Packages", Path(base) / "Microsoft" / "WinGet" / "Packages"):
            candidates += sorted(root.glob("BrechtSanders.WinLibs*/mingw64/bin/g++.exe"))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


CONFIG["gxx"] = find_gxx()


def find_pypy():
    """Path to PyPy 3: `pypy3` on PATH first, then winget's PyPy folders (an old shell's PATH may predate it).

    A bare `pypy` is not looked up: on many systems it is PyPy for Python 2.
    """
    found = shutil.which("pypy3")
    if found:
        return found
    for base, sub in ((os.environ.get("ProgramFiles"), ("WinGet", "Packages")),
                      (os.environ.get("LOCALAPPDATA"), ("Microsoft", "WinGet", "Packages"))):
        if not base:
            continue
        for candidate in sorted(Path(base).joinpath(*sub).glob("PyPy.PyPy*/*/pypy3.exe"), reverse=True):
            if candidate.is_file():
                return str(candidate)
    return None


CONFIG["pypy"] = find_pypy()


# --------------------------------------------------------------------------
# Running code
# --------------------------------------------------------------------------

def _kill_tree(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    try:
        proc.kill()
    except OSError:
        pass


class _Sink(list):
    overflow = False


if os.name == "nt":
    from ctypes import wintypes

    class _ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    try:
        _psapi = ctypes.WinDLL("psapi")
        _psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessMemoryCounters),
                                                wintypes.DWORD]
    except (OSError, AttributeError):
        _psapi = None


def _children_maxrss():
    """POSIX: the largest resident size of any waited-for child so far (None on Windows)."""
    if os.name == "nt":
        return None
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    except (ImportError, OSError, ValueError):
        return None


def _peak_memory_kb(proc, maxrss_before):
    """Peak memory of a finished child in kB, or None when it cannot be measured.

    Windows reads the peak working set through the process handle, which stays valid after exit
    (and after a kill) while the Popen object lives. Elsewhere getrusage only reports the largest
    child ever, so the value counts only when this child raised it.
    """
    try:
        if os.name == "nt":
            if _psapi is None:
                return None
            counters = _ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            if not _psapi.GetProcessMemoryInfo(int(proc._handle), ctypes.byref(counters), counters.cb):
                return None
            return counters.PeakWorkingSetSize // 1024
        after = _children_maxrss()
        if after is None or maxrss_before is None or after <= maxrss_before:
            return None
        return after // 1024 if sys.platform == "darwin" else after
    except (OSError, AttributeError, ValueError):
        return None


def _reader(stream, limit, sink, on_overflow):
    total = 0
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        if total < limit:
            sink.append(chunk[: limit - total])
        total += len(chunk)
        if total > limit and not sink.overflow:
            sink.overflow = True
            on_overflow()
        # keep draining so the child never blocks on a full pipe
    stream.close()


CPP_SOURCE = "Main.cc"
CPP_EXE = "Main.exe" if os.name == "nt" else "Main"
# BOJ's C++17 command line (https://www.acmicpc.net/help/language)
CPP_FLAGS = ["-O2", "-Wall", "-lm", "-static", "-std=gnu++17", "-DONLINE_JUDGE", "-DBOJ"]
if os.name == "nt":
    # Windows' default ~2 MB stack crashes deep recursion that passes on BOJ; reserve 256 MB.
    CPP_FLAGS.append("-Wl,--stack,268435456")
COMPILE_TIMEOUT = 60
COMPILE_TRUNCATED = "\n… (컴파일 메시지가 너무 길어 뒷부분을 생략했습니다)"


@dataclass
class Build:
    """A solution ready to execute: its temp folder, the command line, or why it failed to compile."""
    workdir: str
    argv: list
    compile_error: str | None = None


def _process_kwargs():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _strip_workdir(text, workdir):
    """Hide the temp folder so messages read `solution.py` / `Main.cc`."""
    for base in dict.fromkeys([workdir, str(Path(workdir).resolve())]):
        for prefix in (base + os.sep, base.replace("\\", "/") + "/", base):
            text = text.replace(prefix, "")
    return text


def _compile(b, code, gxx):
    (Path(b.workdir) / CPP_SOURCE).write_text(code, encoding="utf-8", newline="")
    env = dict(os.environ)
    # g++ finds as/ld next to itself even when an old shell's PATH predates the install.
    env["PATH"] = str(Path(gxx).parent) + os.pathsep + env.get("PATH", "")
    try:
        proc = subprocess.Popen([gxx, CPP_SOURCE, "-o", CPP_EXE, *CPP_FLAGS], cwd=b.workdir,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env=env, **_process_kwargs())
    except OSError as e:
        return f"g++를 실행할 수 없습니다: {e}"
    try:
        out, _ = proc.communicate(timeout=COMPILE_TIMEOUT)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        proc.communicate()
        return "컴파일 시간 초과"
    if proc.returncode == 0:
        return None
    text = _strip_workdir(out.decode("utf-8", errors="replace").replace("\r\n", "\n"), b.workdir).strip()
    if len(text) > CONFIG["stderr_limit"]:
        text = text[:CONFIG["stderr_limit"]] + COMPILE_TRUNCATED
    return text or f"g++ 실패 (exit {proc.returncode})"


def build(code, lang):
    """Write `code` to a temp folder and compile it if needed. Always pair with cleanup()."""
    lang = languages.get(lang)
    workdir = tempfile.mkdtemp(prefix="boj-run-")
    if languages.LANGUAGES[lang]["ext"] == ".py":
        (Path(workdir) / SCRIPT_NAME).write_text(code, encoding="utf-8", newline="")
        interpreter = CONFIG["python"] if lang == "py" else CONFIG.get("pypy")
        b = Build(workdir, [interpreter, "-X", "utf8", SCRIPT_NAME])
        if not interpreter:
            b.compile_error = "PyPy가 없어 실행할 수 없습니다. 설치 방법은 tools/editor/README.md를 보세요."
        return b
    b = Build(workdir, [str(Path(workdir) / CPP_EXE)])
    gxx = CONFIG.get("gxx")
    if not gxx:
        b.compile_error = "g++가 없어 C++을 컴파일할 수 없습니다. 설치 방법은 tools/editor/README.md를 보세요."
    else:
        b.compile_error = _compile(b, code, gxx)
    return b


def cleanup(b):
    for _ in range(5):
        shutil.rmtree(b.workdir, ignore_errors=True)
        if not os.path.exists(b.workdir):
            return
        time.sleep(0.1)  # a just-killed Main.exe can stay locked for a moment on Windows


def _compile_failure(b, timeout):
    return {"stdout": "", "stderr": b.compile_error, "exit_code": None, "elapsed_ms": 0, "timed_out": False,
            "output_exceeded": False, "timeout_sec": CONFIG["timeout"] if timeout is None else timeout,
            "peak_memory_kb": None, "compile_error": b.compile_error}


def run_code(code, stdin_text, timeout=None, lang="py"):
    """Build and run `code` once and return a result dict."""
    b = build(code, lang)
    try:
        if b.compile_error is not None:
            return _compile_failure(b, timeout)
        result = execute(b, stdin_text, timeout)
        result["compile_error"] = None
        return result
    finally:
        cleanup(b)


def execute(b, stdin_text, timeout=None):
    """Run a built solution with a time limit, output limits and a process-tree kill."""
    timeout = CONFIG["timeout"] if timeout is None else timeout
    workdir = b.workdir
    if stdin_text and not stdin_text.endswith("\n"):
        stdin_text += "\n"

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONSTARTUP", None)

    out, err = _Sink(), _Sink()
    timed_out = False
    maxrss_before = _children_maxrss()
    start = time.perf_counter()
    proc = subprocess.Popen(
        b.argv,
        cwd=workdir,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        **_process_kwargs(),
    )

    def kill():
        _kill_tree(proc)

    readers = [
        threading.Thread(target=_reader, args=(proc.stdout, CONFIG["stdout_limit"], out, kill), daemon=True),
        threading.Thread(target=_reader, args=(proc.stderr, CONFIG["stderr_limit"], err, kill), daemon=True),
    ]
    for t in readers:
        t.start()

    def feed():
        try:
            proc.stdin.write((stdin_text or "").encode("utf-8"))
        except OSError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    threading.Thread(target=feed, daemon=True).start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(proc)
        proc.wait()
    elapsed = time.perf_counter() - start
    for t in readers:
        t.join(timeout=2)
    exit_code = proc.returncode
    peak_kb = _peak_memory_kb(proc, maxrss_before)

    def decode(sink):
        return b"".join(sink).decode("utf-8", errors="replace").replace("\r\n", "\n")

    # Show tracebacks as `File "solution.py"` instead of the temp path.
    stderr = _strip_workdir(decode(err), workdir)

    return {
        "stdout": decode(out),
        "stderr": stderr,
        "exit_code": exit_code,
        "elapsed_ms": round(elapsed * 1000),
        "peak_memory_kb": peak_kb,
        "timed_out": timed_out,
        "output_exceeded": out.overflow or err.overflow,
        "timeout_sec": timeout,
    }


# --------------------------------------------------------------------------
# Judging
# --------------------------------------------------------------------------

def normalize_output(text):
    """BOJ-style: ignore trailing spaces on each line and trailing blank lines."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def outputs_match(actual, expected):
    return normalize_output(actual) == normalize_output(expected)


def verdict_for(result, expected):
    """(status, label) for a run; `expected=None` means the output is only shown, not checked."""
    if result.get("compile_error"):
        return "CE", "컴파일 에러"
    if result["timed_out"]:
        return "TLE", "시간 초과"
    if result["output_exceeded"]:
        return "OLE", "출력 초과"
    if result["exit_code"] != 0:
        return "RE", "런타임 에러"
    if expected is None:
        return "RUN", "실행됨"
    if outputs_match(result["stdout"], expected):
        return "AC", "맞았습니다!!"
    return "WA", "틀렸습니다"


def judge(code, samples, lang="py", tests=()):
    """Build once, then run every sample and then every custom test with the same program.

    Each result carries `kind` ("sample" / "custom") and a 1-based `index` within its kind; custom
    results also carry the test's `id`. Only run time is measured.
    """
    cases = [("sample", i, None, s.get("input", ""), s.get("output", "")) for i, s in enumerate(samples, 1)]
    cases += [("custom", i, t["id"], t["input"], t["expected"]) for i, t in enumerate(tests, 1)]
    b = build(code, lang)
    try:
        results = []
        for kind, index, test_id, stdin_text, expected in cases:
            if b.compile_error is not None:
                result = _compile_failure(b, None)
            else:
                result = execute(b, stdin_text)
                result["compile_error"] = None
            status, label = verdict_for(result, expected)
            result.update({"kind": kind, "index": index, "status": status, "verdict": label, "expected": expected})
            if test_id is not None:
                result["id"] = test_id
            results.append(result)
        return results
    finally:
        cleanup(b)


def judge_summary(results):
    """Counts for the judge response: only results with an expected output are passed/failed.

    `broken` counts output-only results that did not end as RUN (a crash, timeout, output or compile
    error): they are not passed or failed, but they still fail the run.
    """
    checked = [r for r in results if r["expected"] is not None]
    return {"passed": sum(r["status"] == "AC" for r in checked), "total": len(checked),
            "ran": len(results) - len(checked),
            "broken": sum(r["expected"] is None and r["status"] != "RUN" for r in results)}


# --------------------------------------------------------------------------
# Problem samples (acmicpc.net)
# --------------------------------------------------------------------------

class _ProblemParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts = {}
        self.info_cells = []
        self._capture = None  # [id, tag, depth, chunks]
        self._info_depth = 0
        self._td = None

    def handle_starttag(self, tag, attrs):
        el_id = dict(attrs).get("id") or ""
        if self._capture is not None:
            if tag == self._capture[1]:
                self._capture[2] += 1
        elif el_id == "problem_title" or el_id.startswith(("sample-input-", "sample-output-")):
            self._capture = [el_id, tag, 1, []]
        if el_id == "problem-info":
            self._info_depth = 1
        elif self._info_depth and tag == "table":
            self._info_depth += 1
        if self._info_depth and tag == "td":
            self._td = []

    def handle_endtag(self, tag):
        if self._capture is not None and tag == self._capture[1]:
            self._capture[2] -= 1
            if self._capture[2] == 0:
                self.texts[self._capture[0]] = "".join(self._capture[3])
                self._capture = None
        if self._info_depth:
            if tag == "td" and self._td is not None:
                self.info_cells.append(" ".join("".join(self._td).split()))
                self._td = None
            elif tag == "table":
                self._info_depth -= 1

    def handle_data(self, data):
        if self._capture is not None:
            self._capture[3].append(data)
        if self._td is not None:
            self._td.append(data)


def parse_problem_html(page):
    parser = _ProblemParser()
    parser.feed(page)
    parser.close()
    texts = {k: v.replace("\r\n", "\n") for k, v in parser.texts.items()}
    samples = []
    i = 1
    while f"sample-input-{i}" in texts or f"sample-output-{i}" in texts:
        samples.append({
            "input": texts.get(f"sample-input-{i}", ""),
            "output": texts.get(f"sample-output-{i}", ""),
        })
        i += 1
    cells = parser.info_cells
    body = statement.extract(page)
    for index, explain in body["explains"].items():
        if index <= len(samples):
            samples[index - 1]["explain"] = explain
    return {
        "title": " ".join(texts.get("problem_title", "").split()),
        "time_limit": cells[0] if len(cells) > 0 else "",
        "memory_limit": cells[1] if len(cells) > 1 else "",
        "samples": samples,
        "labels": body["labels"],
        "sections": body["sections"],
    }


def _fetch_html(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def get_problem(number, refresh=False, fetch=None, need_statement=True):
    """Problem info from the cache or acmicpc.net.

    `need_statement=False` accepts caches written before statements were stored (enough
    for titles), so README generation never refetches every solved problem. `refresh=True`
    always refetches, but still falls back to the cache when the new page is unusable.
    """
    fetch = fetch or _fetch_html
    url = BOJ_URL.format(number)
    cache_file = Path(CONFIG["cache_dir"]) / f"problem-{number}.json"
    stale = None
    if cache_file.is_file():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            data["cached"] = True
            if not refresh and (not need_statement or data.get("version", 1) >= CACHE_VERSION):
                return data
            stale = data
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    base = {"number": number, "url": url, "title": "", "samples": []}
    try:
        info = parse_problem_html(fetch(url))
    except urllib.error.HTTPError as e:
        if stale:
            return stale
        msg = "문제를 찾을 수 없습니다." if e.code == 404 else f"acmicpc.net 응답 오류 (HTTP {e.code})"
        return {**base, "error": msg}
    except (urllib.error.URLError, OSError, ValueError) as e:
        if stale:
            return stale
        return {**base, "error": f"예제를 가져오지 못했습니다: {getattr(e, 'reason', e)}"}

    info.update({"number": number, "url": url, "version": CACHE_VERSION})
    if not info["title"] and not info["samples"]:
        if stale:
            return stale
        info["error"] = "페이지에서 문제 정보를 찾지 못했습니다."
        return info
    if stale and stale.get("samples") and not info["samples"]:
        return stale  # never trade samples already on disk for a page that lost them
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    info["cached"] = False
    return info


_LIMIT_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
LIMIT_SEE_BELOW_NOTE = "문제의 제한 섹션을 확인하세요"


def _first_number(text):
    m = _LIMIT_NUMBER_RE.search(text or "")
    return float(m.group()) if m else None


def effective_limits(time_limit, memory_limit, lang):
    """A problem's time (seconds) and memory (MB) limits for `lang`, by BOJ's per-language rules.

    "추가 시간 없음" / "추가 메모리 없음" keep the original value; "하단 참고" keeps the rule but adds
    a note, because the real per-language limits are then in the problem text. Unreadable cells give None.
    """
    time_limit, memory_limit = time_limit or "", memory_limit or ""
    spec = languages.LANGUAGES[languages.get(lang)]
    parts = []

    def scaled(text, rule, no_extra, label, unit):
        base = _first_number(text)
        mult, add = (1, 0) if no_extra in text else rule
        if no_extra in text:
            parts.append(no_extra)
        elif (mult, add) == (1, 0):
            parts.append(f"{label} 그대로")
        else:
            parts.append(f"{label} ×{mult}+{add}{unit}")
        return base, None if base is None else round(base * mult + add, 3)

    base_time, time_sec = scaled(time_limit, spec["limits"]["time"], "추가 시간 없음", "시간", "초")
    base_memory, memory_mb = scaled(memory_limit, spec["limits"]["memory"], "추가 메모리 없음", "메모리", " MB")
    note = LIMIT_SEE_BELOW_NOTE if "하단 참고" in time_limit + memory_limit else ""
    return {"time_sec": time_sec, "memory_mb": memory_mb, "base_time_sec": base_time, "base_memory_mb": base_memory,
            "rule": f"{spec['name']}: " + ", ".join(parts), "note": note}


def problem_limits(info):
    """effective_limits for every language, for the /api/problem response (never cached)."""
    return {key: effective_limits(info.get("time_limit", ""), info.get("memory_limit", ""), key)
            for key in languages.LANGUAGES}


def title_for(number):
    """Problem title for README generation ('' when unavailable)."""
    info = get_problem(number, need_statement=False)
    if not info.get("cached"):
        time.sleep(0.3)  # be gentle with acmicpc.net when filling the cache
    return info.get("title", "")


# --------------------------------------------------------------------------
# Solution files
# --------------------------------------------------------------------------

def solution_path(number, lang="py"):
    if not PROBLEM_RE.match(number):
        raise ValueError("invalid problem number")
    lang = languages.get(lang)
    return Path(CONFIG["root"]) / f"{number}{languages.LANGUAGES[lang]['ext']}"


def load_solution(number, lang="py"):
    lang = languages.get(lang)
    path = solution_path(number, lang)
    # Other files this problem has, one entry per extension (Python 3 and PyPy3 share <n>.py).
    exts = {languages.LANGUAGES[lang]["ext"]}
    others = []
    for key, spec in languages.LANGUAGES.items():
        if spec["ext"] not in exts:
            exts.add(spec["ext"])
            if solution_path(number, key).is_file():
                others.append(key)
    result = {"number": number, "lang": lang, "others": others, "path": str(path)}
    if not path.is_file():
        return {**result, "exists": False, "code": languages.LANGUAGES[lang]["starter"]}
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            code = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        code = raw.decode("utf-8", errors="replace")
    return {**result, "exists": True, "code": code.replace("\r\n", "\n")}


def _write_atomic(path, text):
    """Write to a temp file, then swap it in: a failed write never leaves a partial file.

    Each write gets its own temp file, so concurrent saves of the same file never mix their bytes.
    """
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save_solution(number, code, lang="py"):
    path = solution_path(number, lang)
    _write_atomic(path, code)
    return {"number": number, "lang": languages.get(lang), "saved": True, "path": str(path)}


# --------------------------------------------------------------------------
# Custom tests
# --------------------------------------------------------------------------

MAX_TESTS = 50
MAX_TEST_BYTES = 1024 * 1024
MAX_SUITE_BYTES = 8 * 1024 * 1024
# The whole suite comes in one POST, and JSON may escape a control character as \uXXXX: 6 bytes for 1.
MAX_TESTS_BODY = 6 * MAX_SUITE_BYTES + 64 * 1024
TEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
TESTS_FILE_VERSION = 1


class TestsFileError(Exception):
    """A custom-test file exists but cannot be read; it is reported, never treated as empty."""


def _tests_path(number):
    if not PROBLEM_RE.match(number):
        raise ValueError("invalid problem number")
    return Path(CONFIG["tests_dir"]) / f"{number}.json"


def _validate_tests(tests):
    """Normalized copy of a test list, or ValueError with a message for the page."""
    if not isinstance(tests, list):
        raise ValueError("tests must be a list")
    if len(tests) > MAX_TESTS:
        raise ValueError(f"테스트는 {MAX_TESTS}개까지 저장할 수 있습니다.")
    out, ids = [], set()
    total = 0
    for t in tests:
        if not isinstance(t, dict):
            raise ValueError("each test must be an object")
        test_id, stdin_text, expected = t.get("id"), t.get("input"), t.get("expected")
        if not isinstance(test_id, str) or not TEST_ID_RE.match(test_id) or test_id in ids:
            raise ValueError("invalid test id")
        if not isinstance(stdin_text, str) or not (expected is None or isinstance(expected, str)):
            raise ValueError("input and expected must be strings")
        for text in (stdin_text, expected or ""):
            size = len(text.encode("utf-8"))
            if size > MAX_TEST_BYTES:
                raise ValueError("입력과 기대 출력은 각각 1 MB까지입니다.")
            total += size
        if total > MAX_SUITE_BYTES:
            raise ValueError(f"입력과 기대 출력은 모두 합쳐 {MAX_SUITE_BYTES // (1024 * 1024)} MB까지입니다.")
        ids.add(test_id)
        out.append({"id": test_id, "input": stdin_text.replace("\r\n", "\n"),
                    "expected": None if expected is None else expected.replace("\r\n", "\n")})
    return out


def load_tests(number):
    """A problem's custom tests; a missing file gives an empty list, an unreadable one TestsFileError."""
    path = _tests_path(number)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return _validate_tests(data.get("tests"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError) as e:
        sys.stderr.write(f"custom tests: cannot read {path}: {e}\n")
        raise TestsFileError(f"내 테스트 파일을 읽지 못했습니다 ({path}): {e}") from e


def save_tests(number, tests):
    """Replace a problem's custom tests (atomically); an empty list removes the file."""
    path = _tests_path(number)
    tests = _validate_tests(tests)
    if not tests:
        path.unlink(missing_ok=True)
        return tests
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(path, json.dumps({"version": TESTS_FILE_VERSION, "tests": tests}, ensure_ascii=False, indent=1))
    return tests


# The CONFIG entry each language needs to run, and the reason shown when it is missing.
RUNNERS = {"py": ("python", ""), "pypy": ("pypy", "PyPy 없음"), "cpp": ("gxx", "g++ 없음")}


def language_list():
    """Each language's table entry plus whether it can run and be formatted on this machine."""
    out = []
    for key, spec in languages.LANGUAGES.items():
        tool, missing = RUNNERS[key]
        run_ok = bool(CONFIG.get(tool))
        fmt_ok = find_formatter(key) is not None
        out.append({"key": key, **spec, "run": run_ok, "run_reason": "" if run_ok else missing,
                    "format": fmt_ok, "format_reason": "" if fmt_ok else _formatter_missing(key)})
    return out


# --------------------------------------------------------------------------
# Formatting
# --------------------------------------------------------------------------

FORMATTER_NAMES = {"py": "ruff", "pypy": "ruff", "cpp": "clang-format"}
FORMATTER_INSTALL = "pip install ruff clang-format"
FORMAT_TIMEOUT = 20


def _formatter_missing(lang):
    return f"{FORMATTER_NAMES[lang]} 없음: {FORMATTER_INSTALL}"


def _find_clang_format():
    found = shutil.which("clang-format")
    if found:
        return found
    exe = "clang-format.exe" if os.name == "nt" else "clang-format"
    scheme = f"{os.name}_user" if os.name == "nt" else "posix_user"
    for scripts in (sysconfig.get_path("scripts"), sysconfig.get_path("scripts", scheme)):
        if scripts and (Path(scripts) / exe).is_file():
            return str(Path(scripts) / exe)
    return None


def find_formatter(lang):
    """Command line that formats stdin to stdout for `lang`, or None when the tool is missing."""
    if lang in ("py", "pypy"):
        if importlib.util.find_spec("ruff") is None:
            return None
        return [sys.executable, "-m", "ruff", "format", "--stdin-filename", SCRIPT_NAME, "-"]
    if lang == "cpp":
        path = _find_clang_format()
        return [path, f"--assume-filename={CPP_SOURCE}", "--style=Google"] if path else None
    return None


def format_code(code, lang):
    """{"code": formatted} or {"error": message}; the caller's code is never partially changed."""
    lang = languages.get(lang)
    argv = find_formatter(lang)
    if not argv:
        return {"error": _formatter_missing(lang)}
    try:
        # A private working folder: `python -m` puts the cwd first on sys.path, and the shared
        # temp folder could hold a planted ruff.py.
        with tempfile.TemporaryDirectory(prefix="boj-fmt-", ignore_cleanup_errors=True) as workdir:
            r = subprocess.run(argv, input=code.encode("utf-8"), capture_output=True, timeout=FORMAT_TIMEOUT,
                               cwd=workdir)
    except subprocess.TimeoutExpired:
        return {"error": "정렬 시간 초과"}
    except OSError as e:
        return {"error": f"{FORMATTER_NAMES[lang]}를 실행할 수 없습니다: {e}"}
    if r.returncode != 0:
        message = r.stderr.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        return {"error": message or f"{FORMATTER_NAMES[lang]} 실패 (exit {r.returncode})"}
    return {"code": r.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")}


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

STATIC_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
# The page shows statement HTML from acmicpc.net: only our own and the CDNs' scripts may run.
PAGE_CSP = "script-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; object-src 'none'; base-uri 'none'"
LOCAL_ORIGIN_RE = re.compile(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$")
PUBLISH_LOCK = threading.Lock()


def _query_lang(query):
    return parse_qs(query).get("lang", [None])[0]


class Handler(BaseHTTPRequestHandler):
    server_version = "BOJEditor/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status, body, content_type, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status=HTTPStatus.OK):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status, message):
        self._json({"error": message}, status)

    def _host_ok(self):
        # Reject DNS-rebinding style requests: only local host names are served.
        host = (self.headers.get("Host") or "").strip().lower()
        host = re.sub(r":\d+$", "", host).strip("[]")
        return host in ("127.0.0.1", "localhost", "::1")

    def _api_post_ok(self):
        # Requests that run code or write files must come from our own page:
        # a JSON body plus a custom header forces a CORS preflight we never allow.
        if self.headers.get("X-BOJ-Editor") != "1":
            return False
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return False
        origin = self.headers.get("Origin")
        return not origin or bool(LOCAL_ORIGIN_RE.match(origin))

    def _read_json(self, limit=MAX_BODY):
        length = int(self.headers.get("Content-Length") or 0)
        if length > limit:
            raise ValueError("request too large")
        data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def do_GET(self):
        if not self._host_ok():
            return self._error(HTTPStatus.FORBIDDEN, "forbidden host")
        path, _, query = self.path.partition("?")
        if path == "/":
            path = "/index.html"
        if path == "/api/config":
            return self._json({
                "root": str(CONFIG["root"]),
                "python": CONFIG["python"],
                "python_version": CONFIG.get("python_version", platform.python_version()),
                "timeout": CONFIG["timeout"],
                "languages": language_list(),
            })
        if path == "/api/git/status":
            return self._json(gitops.status(CONFIG["root"]))
        m = re.match(r"^/api/solution/(\d+)$", path)
        if m:
            try:
                return self._json(load_solution(m.group(1), _query_lang(query)))
            except ValueError as e:
                return self._error(HTTPStatus.BAD_REQUEST, str(e))
        m = re.match(r"^/api/problem/(\d+)$", path)
        if m:
            number = m.group(1)
            if not PROBLEM_RE.match(number):
                return self._error(HTTPStatus.BAD_REQUEST, "invalid problem number")
            info = get_problem(number, refresh="refresh=1" in query)
            return self._json({**info, "limits": problem_limits(info)})
        m = re.match(r"^/api/tests/(\d+)$", path)
        if m:
            if not PROBLEM_RE.match(m.group(1)):
                return self._error(HTTPStatus.BAD_REQUEST, "invalid problem number")
            try:
                return self._json({"tests": load_tests(m.group(1))})
            except TestsFileError as e:
                return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, str(e))
        return self._static(path)

    def _static(self, path):
        target = (STATIC_DIR / path.lstrip("/")).resolve()
        if STATIC_DIR.resolve() not in target.parents or not target.is_file():
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        headers = {"Content-Security-Policy": PAGE_CSP} if target.suffix == ".html" else None
        self._send(HTTPStatus.OK, target.read_bytes(), STATIC_TYPES.get(target.suffix, "application/octet-stream"),
                   headers)

    def do_POST(self):
        if not self._host_ok() or not self._api_post_ok():
            return self._error(HTTPStatus.FORBIDDEN, "forbidden")
        path = self.path.partition("?")[0]
        tests_route = re.match(r"^/api/tests/(\d+)$", path)
        try:
            data = self._read_json(MAX_TESTS_BODY if tests_route else MAX_BODY)
        except (ValueError, UnicodeDecodeError) as e:
            return self._error(HTTPStatus.BAD_REQUEST, f"bad request: {e}")

        if path == "/api/git/publish":
            files = data.get("files")
            if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
                return self._error(HTTPStatus.BAD_REQUEST, "files must be a list of names")
            if not PUBLISH_LOCK.acquire(blocking=False):
                return self._error(HTTPStatus.CONFLICT, "이미 커밋 & 푸시가 진행 중입니다.")
            try:
                return self._json(gitops.publish(CONFIG["root"], files, title_for))
            finally:
                PUBLISH_LOCK.release()

        if tests_route:
            try:
                return self._json({"tests": save_tests(tests_route.group(1), data.get("tests"))})
            except ValueError as e:
                return self._error(HTTPStatus.BAD_REQUEST, str(e))
            except OSError as e:
                return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"테스트 저장 실패: {e}")

        code = data.get("code")
        if not isinstance(code, str):
            return self._error(HTTPStatus.BAD_REQUEST, "missing code")
        lang = data.get("lang")
        if lang is not None and not isinstance(lang, str):
            return self._error(HTTPStatus.BAD_REQUEST, "lang must be a string")
        try:
            lang = languages.get(lang)
        except ValueError as e:
            return self._error(HTTPStatus.BAD_REQUEST, str(e))

        if path == "/api/run":
            stdin_text = data.get("input") or ""
            if not isinstance(stdin_text, str):
                return self._error(HTTPStatus.BAD_REQUEST, "input must be a string")
            return self._json(run_code(code, stdin_text, lang=lang))

        if path == "/api/format":
            result = format_code(code, lang)
            if "error" not in result:
                return self._json(result)
            missing = find_formatter(lang) is None
            return self._json(result, HTTPStatus.BAD_REQUEST if missing else HTTPStatus.UNPROCESSABLE_ENTITY)

        if path == "/api/judge":
            number = str(data.get("problem", ""))
            if not PROBLEM_RE.match(number):
                return self._error(HTTPStatus.BAD_REQUEST, "invalid problem number")
            problem = get_problem(number, need_statement=False)
            samples = problem.get("samples") or []
            try:
                tests = load_tests(number)
            except TestsFileError as e:
                return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, str(e))
            if not samples and not tests:
                return self._error(HTTPStatus.BAD_GATEWAY, problem.get("error") or "예제가 없습니다.")
            results = judge(code, samples, lang=lang, tests=tests)
            return self._json({"problem": number, "results": results, **judge_summary(results)})

        m = re.match(r"^/api/solution/(\d+)$", path)
        if m:
            try:
                return self._json(save_solution(m.group(1), code, _query_lang(self.path.partition("?")[2])))
            except ValueError as e:
                return self._error(HTTPStatus.BAD_REQUEST, str(e))
            except OSError as e:
                return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"저장 실패: {e}")

        return self._error(HTTPStatus.NOT_FOUND, "not found")


def _detect_python_version(python):
    try:
        out = subprocess.run([python, "-c", "import platform;print(platform.python_version())"],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Local editor/runner for Baekjoon practice (Python 3, PyPy3, C++17)")
    ap.add_argument("--root", default=str(DEFAULT_ROOT),
                    help="folder where <problem>.py / <problem>.cpp solutions are loaded/saved (default: repo root)")
    ap.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--python", default=sys.executable, help="Python 3 interpreter used to run code")
    ap.add_argument("--gxx", default=None,
                    help="g++ used to compile C++ (default: PATH, then C:\\WinLibs\\mingw64\\bin, then winget's WinLibs)")
    ap.add_argument("--pypy", default=None, help="PyPy 3 used for PyPy3 (default: pypy3 on PATH, then winget's PyPy)")
    ap.add_argument("--timeout", type=float, default=10.0, help="run time limit in seconds (default: 10)")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE), help="where fetched problem samples are cached")
    ap.add_argument("--tests-dir", default=str(DEFAULT_TESTS), help="where custom tests are kept (git-ignored)")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        ap.error(f"--root does not exist: {root}")
    gxx = CONFIG["gxx"]
    if args.gxx:
        gxx = shutil.which(args.gxx)
        if not gxx:
            ap.error(f"--gxx not found: {args.gxx}")
    pypy = CONFIG["pypy"]
    if args.pypy:
        pypy = shutil.which(args.pypy)
        if not pypy:
            ap.error(f"--pypy not found: {args.pypy}")
    CONFIG.update({
        "root": root,
        "cache_dir": Path(args.cache_dir).resolve(),
        "tests_dir": Path(args.tests_dir).resolve(),
        "python": args.python,
        "gxx": gxx,
        "pypy": pypy,
        "timeout": args.timeout,
        "python_version": _detect_python_version(args.python),
    })

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"BOJ editor: http://{args.host}:{args.port}/", flush=True)
    print(f"  solutions: {root}", flush=True)
    print(f"  python:    {args.python} ({CONFIG['python_version']})", flush=True)
    print(f"  g++:       {gxx or '없음 (C++ 실행 꺼짐)'}", flush=True)
    print(f"  pypy:      {pypy or '없음 (PyPy3 실행 꺼짐)'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
