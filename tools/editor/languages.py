"""Languages the editor can write, run, format and submit.

The page reads this table from /api/config, but a new language also needs code in:
- server.py: `build` (how to compile and run it), `RUNNERS` (which tool it needs; `language_list`
  reports it), `find_formatter` and `FORMATTER_NAMES` (how to format it; `language_list` raises
  KeyError without a name);
- static/app.js: the per-language branches (`FALLBACK_LANGS`, `isPython()` and its callers,
  the detab in `applySolution`, and the tool notes in `loadConfig`'s footer);
- readme.py and gitops.py (see the comment on LANGUAGES).
"""

PY_STARTER = (
    "import sys\n"
    "\n"
    "\n"
    "def main():\n"
    "    read = sys.stdin.readline\n"
    "    write = sys.stdout.write\n"
    "    \n"
    "\n"
    "\n"
    "main()\n"
)

CPP_STARTER = (
    "#include <bits/stdc++.h>\n"
    "using namespace std;\n"
    "\n"
    "int main() {\n"
    "  ios::sync_with_stdio(false);\n"
    "  cin.tie(NULL);\n"
    "  \n"
    "  return 0;\n"
    "}\n"
)

# boj_id: the language number on acmicpc.net (https://www.acmicpc.net/help/language)
# limits: how BOJ scales a problem's limits for the language, [multiplier, extra seconds / extra MB]
# (same page). Languages with the same ext share one solution file and one draft.
# Update together: readme.py (SOLUTION_RE, LANGS, LANG_ORDER) and gitops.py (SOLUTION_RE) keep their
# own lists of solution extensions, so the README table and Commit & push ignore a language missing there.
LANGUAGES = {
    "py": {"name": "Python 3", "boj_id": 28, "ext": ".py", "starter": PY_STARTER,
           "mode": "python", "indent": 4, "limits": {"time": [3, 2], "memory": [2, 32]}},
    "pypy": {"name": "PyPy3", "boj_id": 73, "ext": ".py", "starter": PY_STARTER,
             "mode": "python", "indent": 4, "limits": {"time": [3, 2], "memory": [2, 128]}},
    "cpp": {"name": "C++17", "boj_id": 84, "ext": ".cpp", "starter": CPP_STARTER,
            "mode": "text/x-c++src", "indent": 2, "limits": {"time": [1, 0], "memory": [1, 0]}},
}
DEFAULT = "py"


def get(lang):
    """Validated language key; None or '' means the default (Python 3)."""
    if not lang:
        return DEFAULT
    if lang not in LANGUAGES:
        raise ValueError("unknown language")
    return lang
