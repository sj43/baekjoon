# BOJ Editor

A local web page for solving [Baekjoon Online Judge](https://www.acmicpc.net/) problems in Python 3, PyPy3 or C++17:
the full problem statement next to a code editor, a stdin box, Run, a judge for the samples and your own tests,
time and memory against BOJ's limits, a formatter, and a button that hands your code to the BOJ submit page.

The server uses only the Python standard library. `g++`, `pypy3`, `ruff`, and `clang-format` are called as external
programs; when one is missing, only the feature that needs it is turned off. CodeMirror and MathJax load
from a CDN. Without the CDN the editor falls back to a plain textarea and math shows as TeX source.

## Start

```powershell
python tools\editor\server.py
# custom solutions folder or port:
python tools\editor\server.py --root C:\Users\SEUNGHUNJANG\repos\baekjoon --port 8765
```

Open <http://127.0.0.1:8765/>. You can open a problem directly with `http://127.0.0.1:8765/?p=1000`.

| Option | Default | Meaning |
|---|---|---|
| `--root` | repo root | Folder where `<problem>.py` / `<problem>.cpp` are opened and saved |
| `--port` | `8765` | Port, bound to `127.0.0.1` only |
| `--python` | the interpreter running the server | Python 3 used to run your code |
| `--gxx` | `g++` on `PATH`, then `C:\WinLibs\mingw64\bin`, then winget's WinLibs folders | `g++` used to compile C++ |
| `--pypy` | `pypy3` on `PATH`, then winget's PyPy folders | PyPy 3 used for PyPy3 |
| `--timeout` | `10` | Seconds before a run is killed (시간 초과) |
| `--cache-dir` | `tools/editor/.cache` | Cache for fetched problems |
| `--tests-dir` | `tools/editor/.local/tests` | Your custom tests (git-ignored) |

## Prerequisites (C++, PyPy3 and formatting)

Python 3 solutions need nothing extra. For C++, PyPy3 and the **정렬** button, install these once.

**GCC (C++17)** – WinLibs (MinGW-w64 GCC, UCRT) from winget, in a folder whose path has no spaces:

```powershell
winget install --id BrechtSanders.WinLibs.POSIX.UCRT -e --scope machine --location C:\WinLibs
```

- This adds `C:\WinLibs\mingw64\bin` to the machine `PATH`. Open a new terminal, then check with `g++ --version`.
  The server also looks in `C:\WinLibs\mingw64\bin` itself, so a server started from an older terminal still finds it.
- Do not use winget's default machine location (`C:\Program Files\WinGet\Packages\...`). This GCC cannot link from a
  path with spaces: every compile fails with `ld.exe: cannot find C:/Program`.
- `--scope machine` needs an administrator terminal. From a normal terminal, drop `--scope machine` and the
  `--location` path is used the same way.

**PyPy3** – PyPy from winget (a portable zip):

```powershell
winget install --id PyPy.PyPy.3.11 -e --scope machine
```

- It lands in `C:\Program Files\WinGet\Packages\PyPy.PyPy.3.11_Microsoft.Winget.Source_8wekyb3d8bbwe\pypy3.11-v8.0.1-win64`
  and that folder is added to the machine `PATH`. Unlike GCC, PyPy runs fine from a path with spaces. The server also
  finds it there when an older terminal's `PATH` doesn't have it yet.
- The package also adds `python.exe` and `python3.exe` to that folder. `python` still runs your normal Python
  (`C:\Python313` comes first on `PATH`), but a bare `python3` in a new terminal now starts PyPy.
- BOJ's PyPy3 is PyPy 7.3 for Python 3.10, while this is PyPy 8.0 for Python 3.11, so 3.11-only syntax can pass here
  and fail on BOJ.

**Formatters** – install into the Python that runs the server:

```powershell
python -m pip install ruff clang-format
```

`ruff` runs as `python -m ruff`. `clang-format.exe` goes to that Python's `Scripts` folder (for example
`C:\Python313\Scripts`); the server looks there and in the user `Scripts` folder even when it is not on `PATH`.

The footer shows whether PyPy and `g++` were found. When a tool is missing, its buttons are disabled and their tooltip says why.

## Use

- Enter a problem number and press **불러오기**. The left pane shows the problem from acmicpc.net: title,
  time and memory limits, labels such as 스페셜 저지, every statement section (문제, 입력, 출력, 제한, 힌트,
  and others such as 인터랙션 or 서브태스크), and the samples with their explanations. Math is typeset with MathJax.
  Each sample has **입력에 넣기** (puts it in the stdin box) and **복사**. Collapse the pane with **◀**, reopen it
  with **▶ 문제**, and drag its edge to resize it. Width and collapsed state are remembered.
- The fetched HTML is cleaned on the server with an allow-list before it reaches the page: no scripts,
  event handlers, styles, or non-http(s) links. Images load without a referrer. Links inside math (`\href`) are
  turned off, and the page is served with a Content-Security-Policy that only runs scripts from the editor and
  its two CDNs.
- **언어** chooses Python 3, PyPy3 or C++17 for writing and submitting.
  - Picking a language on the toolbar also makes it your default for new problems.
  - Python 3 and PyPy3 share one file, `<n>.py`, and one draft. Switching between them only changes how the code
    runs (and its limits); the code in the editor stays as it is.
  - Opening a problem picks the language automatically and never changes the default: the language of its
    only solution file; if it has both `.py` and `.cpp`, the language you last picked for that problem (else
    the default); if it has none, the default (Python 3 at first). A `.py` file opens in Python 3 or PyPy3,
    whichever you last used for that problem (else the default if it is one of them, else Python 3).
  - Switching between `.py` and `.cpp` saves first (when 자동 저장 is on). Unsaved edits are kept as a draft, then
    the other language's file or template opens.
- New files start from a template with the cursor on the empty line: Python gets a `main()` with
  `read = sys.stdin.readline` and `write = sys.stdout.write`; C++ gets `#include <bits/stdc++.h>`,
  `using namespace std;`, and fast I/O. Tab inserts 4 spaces in Python and 2 in C++, and `Ctrl+/` toggles comments.
- **▶ 실행** (`Ctrl+Enter`) runs the code with the **입력** box as stdin. The page shows stdout, stderr or
  traceback, the exit code, the elapsed time and the peak memory. C++ is compiled first with BOJ's flags,
  `g++ Main.cc -o Main.exe -O2 -Wall -lm -static -std=gnu++17 -DONLINE_JUDGE -DBOJ`, plus
  `-Wl,--stack,268435456` locally. Windows' default ~2 MB stack would otherwise crash deep recursion that passes
  on BOJ. Compiling has a 60-second limit, and compiler errors show as 컴파일 에러.
  - The 256 MB stack is Windows-only. On Linux or macOS, raise the stack in the shell before starting the server,
    for example `ulimit -s unlimited` (macOS allows at most `ulimit -s 65532`).
- **Time and memory against BOJ's limits.** Each run and each judged case shows `312 ms / 5초 (6%)` and
  `24 MB / 544 MB (4%)`: yellow from 50% of the limit, red above 100%. The limit is the problem's, scaled the way
  BOJ does for the language ([language help](https://www.acmicpc.net/help/language)): Python 3 ×3+2 seconds and
  ×2+32 MB, PyPy3 ×3+2 seconds and ×2+128 MB, C++17 unchanged. "추가 시간 없음" / "추가 메모리 없음" keep the
  original value. When a limit says "하단 참고", the tooltip asks you to check the problem's 제한 section, because the
  real per-language limits are written there. The problem pane shows the scaled limits next to the original, for
  example `시간 1 초 (Python 3: 5초)`.
  - These are local measurements (peak working set on Windows, including the interpreter itself), so they only
    show how close you are. BOJ's numbers will differ.
  - When Python 3 takes at least half of its time limit or times out, the page suggests PyPy3, with a
    **PyPy3로 바꾸기** button that switches this problem (not your default) to PyPy3.
- **✓ 채점** (`Ctrl+Shift+Enter`) runs every sample and then your own tests, and compares output the way BOJ does,
  ignoring trailing spaces and trailing blank lines. C++ is compiled once and only run time is measured. Each case
  shows 맞았습니다!!, 틀렸습니다, 런타임 에러, 시간 초과, 출력 초과, or 컴파일 에러, with its time and memory, and
  the summary shows the slowest time and the largest memory. Failed cases show the actual output with the
  differing lines highlighted. For 스페셜 저지 problems, a different output can still be accepted.
- **내 테스트** (below the samples on the 예제 tab) are your own cases for the problem, judged after the samples.
  - **+ 테스트 추가** adds one. Type the input and the expected output; edits are saved half a second later.
    Leave the expected output empty to only see the output (출력만 확인): the case shows 실행됨 and the output, with
    **이 출력을 기대 출력으로** to keep it as the expected output. A crash or timeout still counts as a failure.
  - **테스트로 추가** on the 입력 / 출력 tab saves the current input as a test. After a clean ▶ 실행 with the same
    input, it asks whether to keep the output as the expected output too.
  - Tests are saved per problem (for any language) in `tools/editor/.local/tests/<n>.json`, at most 50 per problem,
    1 MB per input or output, and 8 MB in total. The folder is git-ignored, so tests stay on this PC and are never
    committed. If that file can't be read (for example, after a hand edit broke its JSON), the 예제 tab shows the
    error with the file's path, the tests can't be edited, and judging stops instead of skipping them. Fix or delete
    the file, then reload the page.
- **정렬** (`Shift+Alt+F`) formats the code: Python with `ruff format` (line length 88), C++ with
  `clang-format --style=Google`. The result replaces the code as one edit, so one `Ctrl+Z` undoes it. On a syntax
  error or a missing tool, the code is left untouched and the error is shown. clang-format formats broken C++ as
  best it can instead of reporting an error.
- **제출 ↗** saves the code, copies it to the clipboard, and opens `https://www.acmicpc.net/submit/<n>` in a new
  tab. If the current code has not passed every sample and every test with an expected output (not judged, failed,
  code or tests changed since the last judge, or the samples are still loading), it asks first. On the BOJ page,
  log in if needed, pick the same language (Python 3, PyPy3 or C++17), paste with `Ctrl+V`, and submit. The
  submit page is protected by Cloudflare Turnstile, so the final submit is always yours. The editor never stores
  your BOJ password or cookies.
  - In a regular browser (Edge, Chrome) the submit page opens in a new tab.
  - The GitHub Copilot app's browser panel blocks new tabs, so nothing would open. The editor detects this and
    shows the URL instead, with **이 창에서 열기** to open it in the same panel. The code is already saved, so go
    back to return. The panel has its own cookies, so you log in to BOJ there once. The clipboard may also be
    unavailable in the panel; the message tells you when to copy with `Ctrl+A`, `Ctrl+C` yourself.
- **저장** (`Ctrl+S`) writes `<root>/<n>.py` or `<root>/<n>.cpp`.
- Python only: literal tab characters show as a highlighted `→`, and tabs in indentation become 4 spaces when you
  paste or open a file and again before Run/Judge/Save, so mixed tabs and spaces never cause a `TabError`. C++
  files are left as they are.
- Unsaved edits are kept as a per-language draft in the browser. Reloading the page, switching language, or
  switching problems never loses them; they come back when you reopen that problem and language. Code typed before
  any problem is loaded has no draft, so opening a problem asks before replacing it.
- **자동 저장** (on by default; the checkbox setting is remembered) saves 2 seconds after you stop typing, and also
  before Run, Judge, and switching problems or languages. It uses the same save as `Ctrl+S`. The status next to the
  checkbox shows 저장 중…, 자동 저장됨 with the time, or the error. A failed save leaves the file unchanged.
  Nothing is saved until a problem number is loaded.
- **커밋 & 푸시** saves the current code and lists the files it will commit, then asks you to confirm.
  It then runs `git pull --ff-only origin main` and regenerates the problem table in the root `README.md`
  with `readme.py`. It commits only the uncommitted root-level `<n>.py` / `<n>.cpp` files you confirmed
  plus `README.md`, with a message like `solve 2751, 3052`, and runs `git push origin HEAD:main`.
  Nothing is forced, reset, or stashed. The `--root` folder must be the top of a git repo on `main`.
- To regenerate the README table by hand: `python tools\editor\readme.py`.

Runs use a temporary directory, UTF-8 I/O, a time limit, and an output limit (2 MB stdout, 256 KB stderr;
compiler messages are cut at the stderr limit too).
The server only accepts requests from local pages.

## Tests

```powershell
python -m unittest discover -s tools\editor -p "test_*.py"
```

The C++ tests (`CppTests`) are skipped when `g++` is not found (the deep-recursion test also needs Windows), the PyPy
tests (`PyPyTests`) when PyPy is not found, the peak-memory test off Windows where memory can't be measured, and the
formatter tests when `ruff` or `clang-format` is missing. Everything else runs with the standard library only.
