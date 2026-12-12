"""Regenerate the solved-problems table in the repo README.

Usage:  python tools/editor/readme.py [--root PATH]

The table lives between the PROBLEMS_START / PROBLEMS_END markers, so the rest
of README.md can be edited by hand. Titles come from acmicpc.net through the
editor's sample cache; when a fetch fails the previous title in README is kept.
"""

import argparse
import re
from pathlib import Path

SOLUTION_RE = re.compile(r"^([1-9][0-9]*)\.(py|cpp)$")
LANGS = {"py": "Python 3", "cpp": "C++"}
LANG_ORDER = {"py": 0, "cpp": 1}
PROBLEMS_START = "<!-- problems:start -->"
PROBLEMS_END = "<!-- problems:end -->"
README_NAME = "README.md"
_ROW_RE = re.compile(r"^\|\s*\[(\d+)\]\([^)]*\)\s*\|\s*((?:\\\||[^|])*?)\s*\|", re.M)

TEMPLATE = """# Baekjoon 풀이

[백준 온라인 저지](https://www.acmicpc.net/) 문제를 직접 풀며 알고리즘을 연습하는 저장소입니다.
앞으로의 풀이는 **Python 3**로 작성하고, 예전 풀이는 C++로 되어 있습니다.
풀이 파일은 저장소 루트에 `<문제 번호>.py` / `<문제 번호>.cpp` 이름으로 있습니다.

## 에디터 실행

Python 3, PyPy3, C++17로 풀고 제출할 수 있는 에디터([tools/editor](tools/editor/README.md))로 문제를 풉니다.

```powershell
python tools\\editor\\server.py --port 8765
```

브라우저에서 <http://127.0.0.1:8765/>를 엽니다. 풀이는 선택한 언어에 따라 저장소 루트에 `<문제 번호>.py` 또는 `<문제 번호>.cpp`로 저장됩니다.

- 문제 번호를 불러오면 왼쪽에 문제 본문과 예제가 보이고, **✓ 채점**으로 예제와 내 테스트를 한 번에 채점하고, 걸린 시간과 메모리를 백준의 언어별 제한과 비교합니다.
- **정렬**은 코드를 정렬하고(ruff, clang-format), **제출 ↗**은 코드를 복사한 뒤 백준 제출 페이지를 엽니다.
- **커밋 & 푸시** 버튼은 현재 코드를 저장하고 `git pull --ff-only` → 아래 문제 목록 갱신 →
  커밋하지 않은 풀이 파일과 README.md만 커밋 → `git push origin HEAD:main`을 실행합니다.

## 푼 문제

아래 표는 `python tools/editor/readme.py`(또는 에디터의 **커밋 & 푸시**)로 자동 생성됩니다.

__PROBLEMS__
"""


def scan_solutions(root):
    """Return {problem number: [file names]} for <n>.py / <n>.cpp at the top of `root`."""
    found = {}
    for path in Path(root).iterdir():
        m = SOLUTION_RE.match(path.name)
        if m and path.is_file():
            found.setdefault(int(m.group(1)), []).append(path.name)
    for files in found.values():
        files.sort(key=lambda f: LANG_ORDER[f.rsplit(".", 1)[1]])
    return dict(sorted(found.items()))


def existing_titles(text):
    start, end = text.find(PROBLEMS_START), text.find(PROBLEMS_END)
    if start < 0 or end < start:
        return {}
    return {int(n): t.replace("\\|", "|") for n, t in _ROW_RE.findall(text[start:end])}


def _cell(text):
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_table(solutions, titles):
    lines = [f"총 {len(solutions)}문제", "", "| 번호 | 제목 | 언어 | 풀이 |", "|---:|---|---|---|"]
    for number, files in solutions.items():
        langs = ", ".join(LANGS[f.rsplit(".", 1)[1]] for f in files)
        links = " · ".join(f"[{f}]({f})" for f in files)
        url = f"https://www.acmicpc.net/problem/{number}"
        lines.append(f"| [{number}]({url}) | {_cell(titles.get(number, ''))} | {langs} | {links} |")
    return "\n".join(lines)


def render_readme(old_text, table):
    block = f"{PROBLEMS_START}\n{table}\n{PROBLEMS_END}"
    if old_text is None:
        return TEMPLATE.replace("__PROBLEMS__", block)
    start, end = old_text.find(PROBLEMS_START), old_text.find(PROBLEMS_END)
    if start >= 0 and end > start:
        return old_text[:start] + block + old_text[end + len(PROBLEMS_END):]
    return old_text.rstrip("\n") + "\n\n## 푼 문제\n\n" + block + "\n"


def update_readme(root, get_title):
    """Rewrite README.md in `root`. `get_title(number:str) -> str` may raise or return ''.

    Returns True when the file content changed.
    """
    path = Path(root) / README_NAME
    old_text = path.read_text(encoding="utf-8") if path.is_file() else None
    previous = existing_titles(old_text or "")
    solutions = scan_solutions(root)
    titles = {}
    for number in solutions:
        try:
            title = get_title(str(number)) or ""
        except Exception:  # a title is optional; never block the README on the network
            title = ""
        titles[number] = title or previous.get(number, "")
    new_text = render_readme(old_text, render_table(solutions, titles))
    if new_text == old_text:
        return False
    path.write_text(new_text, encoding="utf-8", newline="\n")
    return True


def main(argv=None):
    import server  # local import: server imports this module too

    ap = argparse.ArgumentParser(description="Regenerate the solved-problems table in README.md")
    ap.add_argument("--root", default=str(server.DEFAULT_ROOT), help="repo root (default: this repo)")
    args = ap.parse_args(argv)
    changed = update_readme(Path(args.root).resolve(), server.title_for)
    print("README.md updated" if changed else "README.md already up to date")


if __name__ == "__main__":
    main()
