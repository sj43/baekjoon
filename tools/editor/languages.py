"""Languages the editor can write, run, format and submit.

Add a language here (plus how to build it in server.build and format it in
server.find_formatter) and the page picks it up from /api/config.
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
LANGUAGES = {
    "py": {"name": "Python 3", "boj_id": 28, "ext": ".py", "starter": PY_STARTER,
           "mode": "python", "indent": 4},
    "cpp": {"name": "C++17", "boj_id": 84, "ext": ".cpp", "starter": CPP_STARTER,
            "mode": "text/x-c++src", "indent": 2},
}
DEFAULT = "py"


def get(lang):
    """Validated language key; None or '' means the default (Python 3)."""
    if not lang:
        return DEFAULT
    if lang not in LANGUAGES:
        raise ValueError("unknown language")
    return lang
