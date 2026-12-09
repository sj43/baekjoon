# BOJ Python3 Editor

A local web page for solving [Baekjoon Online Judge](https://www.acmicpc.net/) problems in Python 3:
a code editor, a stdin box, a Run button, and a sample judge.

It uses only the Python standard library. The CodeMirror editor loads from a CDN, and the page
falls back to a plain textarea when it is offline.

## Start

```powershell
python tools\editor\server.py
# custom solutions folder or port:
python tools\editor\server.py --root C:\Users\SEUNGHUNJANG\repos\baekjoon --port 8765
```

Open <http://127.0.0.1:8765/>. You can open a problem directly with `http://127.0.0.1:8765/?p=1000`.

| Option | Default | Meaning |
|---|---|---|
| `--root` | repo root | Folder where `<problem>.py` is opened and saved |
| `--port` | `8765` | Port, bound to `127.0.0.1` only |
| `--python` | the interpreter running the server | Python 3 used to run your code |
| `--timeout` | `10` | Seconds before a run is killed (시간 초과) |
| `--cache-dir` | `tools/editor/.cache` | Cache for fetched problem samples |

## Use

- Enter a problem number and press **불러오기**. It opens `<root>/<n>.py` if the file exists. Otherwise it
  starts from a template with a `main()` function that defines `read = sys.stdin.readline` and
  `write = sys.stdout.write`, with the cursor inside `main()`. It also fetches the problem title, limits, and sample I/O from acmicpc.net.
- **▶ 실행** (`Ctrl+Enter`) runs the code with the text in the **입력** box as stdin. The page shows
  stdout, stderr or traceback, the exit code, and elapsed time.
- **✓ 채점** (`Ctrl+Shift+Enter`) runs every sample and compares output the way BOJ does, ignoring
  trailing spaces and trailing blank lines. Each sample shows 맞았습니다!!, 틀렸습니다, 런타임 에러,
  시간 초과, or 출력 초과. Failed samples show the actual output with the differing lines highlighted.
- **저장** (`Ctrl+S`) writes `<root>/<n>.py`. The page warns before you switch problems or close
  the tab with unsaved changes.
- Tab inserts 4 spaces, and `Ctrl+/` toggles comments. Drag the bar above the tabs to resize the panel.
- Literal tab characters show as a highlighted `→`. Tabs in indentation are converted to 4 spaces when you
  paste or open a file, and again before Run/Judge/Save, so mixed tabs and spaces never cause a `TabError`.
  Tabs after the indentation, such as tabs inside strings, are left unchanged.
- Unsaved edits are kept as a draft in the browser, so reloading the page doesn't lose them.
- **자동 저장** (on by default; the checkbox setting is remembered) writes `<root>/<n>.py` 2 seconds after
  you stop typing, and also before Run, Judge, and switching problems. It uses the same save as `Ctrl+S`,
  including the tab-to-spaces conversion. The status next to the checkbox shows 저장 중…, 자동 저장됨 with
  the time, or the error. A failed save leaves the file unchanged. Nothing is saved until a problem number is loaded.
- **커밋 & 푸시** saves the current code and lists the files it will commit, then asks you to confirm.
  It then runs `git pull --ff-only origin main` and regenerates the problem table in the root `README.md`
  with `readme.py`. It commits only the uncommitted root-level `<n>.py` / `<n>.cpp` files you confirmed
  plus `README.md`, with a message like `solve 2751, 3052`, and runs `git push origin HEAD:main`.
  Nothing is forced, reset, or stashed. The `--root` folder must be the top of a git repo on `main`.
- To regenerate the README table by hand: `python tools\editor\readme.py`.

Runs use a temporary directory, UTF-8 I/O, a time limit, and an output limit (2 MB stdout, 256 KB stderr).
The server only accepts requests from local pages.

## Tests

```powershell
python -m unittest discover -s tools\editor -p "test_*.py"
```
