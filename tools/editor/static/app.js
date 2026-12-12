(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const LS_LAST = "boj-editor:last-problem";
  const LS_PANEL = "boj-editor:panel-height";
  const LS_LANG = "boj-editor:language"; // default language: changes only when the user picks one
  const LS_PROBLEM_W = "boj-editor:problem-w";
  const LS_PROBLEM_COLLAPSED = "boj-editor:problem-collapsed";
  const lsInputKey = (n) => `boj-editor:stdin:${n || "scratch"}`;
  const lsLangKey = (n) => `boj-editor:lang:${n}`; // language last picked for this problem
  const TAB_WIDTH = 4; // Python: indentation tabs become this many spaces
  const SUBMIT_URL = "https://www.acmicpc.net/submit/";
  const PROBLEM_URL = "https://www.acmicpc.net/problem/";
  const MATHJAX_URL = "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js";
  const SPECIAL_JUDGE = "스페셜 저지";

  // Used until /api/config answers (or when it cannot be reached).
  const FALLBACK_LANGS = {
    py: {
      key: "py", name: "Python 3", boj_id: 28, ext: ".py", mode: "python", indent: 4,
      starter: "import sys\n\n\ndef main():\n    read = sys.stdin.readline\n    write = sys.stdout.write\n    \n\n\nmain()\n",
      run: true, run_reason: "", format: false, format_reason: "서버 설정을 불러오지 못했습니다.",
    },
  };

  const state = {
    problem: "",       // currently loaded problem number ("" = scratch buffer)
    title: "",
    lang: "py",        // language of the code in the editor
    langs: FALLBACK_LANGS,
    savedCode: FALLBACK_LANGS.py.starter,
    fileExists: false,
    samples: [],
    samplesLoading: false, // the current problem's samples are being fetched
    labels: [],
    problemInfo: null, // the last /api/problem response for the current problem
    tests: [],         // custom tests of state.testsProblem: [{id, input, expected|null}]
    testsProblem: "",
    lastRun: null,     // {problem, input, stdout, ok} of the last ▶ 실행, for "테스트로 추가"
    judged: null,      // {problem, lang, code, tests} of the last judge run where everything passed
    busy: false,
  };
  const langInfo = (lang = state.lang) => state.langs[lang] || FALLBACK_LANGS.py;
  const fileName = (n = state.problem, lang = state.lang) => `${n}${langInfo(lang).ext}`;
  // Languages with the same extension share one solution file and one draft (Python 3 and PyPy3: <n>.py).
  const sameFile = (a, b) => langInfo(a).ext === langInfo(b).ext;
  // Python keeps the original key so drafts saved before languages existed still restore.
  const lsDraftKey = (n, lang) => (langInfo(lang).ext === ".py" ? `boj-editor:draft:${n}` : `boj-editor:draft:${n}:${lang}`);
  const isPython = () => langInfo().ext === ".py";
  const limitsFor = (lang = state.lang) => {
    const p = state.problemInfo;
    return (p && p.number === state.problem && p.limits && p.limits[lang]) || null;
  };
  function defaultLang() {
    const lang = localStorage.getItem(LS_LANG);
    return lang && state.langs[lang] ? lang : "py";
  }

  // ---------------------------------------------------------------- indentation tabs
  // Expand tabs in a run of leading whitespace that starts at visual column `col`.
  function expandIndent(ws, col = 0) {
    let out = "";
    for (const ch of ws) {
      if (ch === "\t") {
        const n = TAB_WIDTH - (col % TAB_WIDTH);
        out += " ".repeat(n);
        col += n;
      } else {
        out += ch;
        col += 1;
      }
    }
    return out;
  }

  const leadingWs = (line) => /^[ \t]*/.exec(line)[0];

  // Replace tabs in each line's indentation only; everything after it is untouched.
  function detabText(text) {
    let lines = 0;
    const out = text.split("\n").map((line) => {
      const ws = leadingWs(line);
      if (!ws.includes("\t")) return line;
      lines += 1;
      return expandIndent(ws) + line.slice(ws.length);
    }).join("\n");
    return { text: out, lines };
  }

  // ---------------------------------------------------------------- editor
  const editor = createEditor($("code"));

  function createEditor(textarea) {
    if (window.CodeMirror) {
      const cm = CodeMirror.fromTextArea(textarea, {
        mode: "python",
        theme: "material-darker",
        lineNumbers: true,
        indentUnit: TAB_WIDTH,
        tabSize: TAB_WIDTH,
        indentWithTabs: false,
        smartIndent: true,
        matchBrackets: true,
        autoCloseBrackets: true,
        styleActiveLine: true,
        viewportMargin: 50,
        extraKeys: {
          Tab: (c) => c.somethingSelected()
            ? c.indentSelection("add")
            : c.replaceSelection(" ".repeat(c.getOption("indentUnit")), "end"),
          "Shift-Tab": (c) => c.indentSelection("subtract"),
          "Ctrl-/": "toggleComment",
          "Cmd-/": "toggleComment",
          "Ctrl-Enter": () => runCustom(),
          "Cmd-Enter": () => runCustom(),
          "Shift-Ctrl-Enter": () => runJudge(),
          "Shift-Cmd-Enter": () => runJudge(),
          "Ctrl-S": () => save(),
          "Cmd-S": () => save(),
          "Shift-Alt-F": () => formatCode(),
        },
      });
      // Pasted/dropped Python: convert indentation tabs before they reach the buffer (TabError).
      cm.on("beforeChange", (c, change) => {
        if (!isPython() || (change.origin !== "paste" && change.origin !== "drop") || !change.update) return;
        const prefix = c.getLine(change.from.line).slice(0, change.from.ch);
        let fixed = 0;
        const lines = change.text.map((line, i) => {
          let col = 0;
          if (i === 0) {
            if (!/^[ \t]*$/.test(prefix)) return line;
            col = CodeMirror.countColumn(prefix, null, TAB_WIDTH);
          }
          const ws = leadingWs(line);
          if (!ws.includes("\t")) return line;
          fixed += 1;
          return expandIndent(ws, col) + line.slice(ws.length);
        });
        if (fixed) {
          change.update(null, null, lines);
          notify(`붙여넣은 코드의 들여쓰기 탭 ${fixed}줄을 공백 ${TAB_WIDTH}칸으로 바꿨습니다.`);
        }
      });
      return {
        get: () => cm.getValue(),
        set: (v) => { cm.setValue(v); cm.clearHistory(); cm.setCursor(cm.lineCount(), 0); },
        onChange: (fn) => cm.on("change", fn),
        focus: () => cm.focus(),
        refresh: () => cm.refresh(),
        setCursor: (line, ch) => cm.setCursor({ line, ch }),
        setLanguage: (info) => {
          cm.setOption("mode", info.mode);
          cm.setOption("indentUnit", info.indent);
          cm.setOption("tabSize", info.indent);
        },
        // Replace the whole buffer as one change, so a single Ctrl+Z restores it; keep the cursor's line.
        replaceAll: (text) => {
          const cur = cm.getCursor();
          const last = cm.lastLine();
          cm.operation(() => {
            cm.replaceRange(text, { line: 0, ch: 0 }, { line: last, ch: cm.getLine(last).length }, "format");
            const line = Math.min(cur.line, cm.lastLine());
            cm.setCursor({ line, ch: Math.min(cur.ch, cm.getLine(line).length) });
          });
        },
        // Rewrite indentation tabs in place (one undo step); returns the number of lines changed.
        detabIndent: () => {
          let fixed = 0;
          cm.operation(() => {
            for (let i = 0; i < cm.lineCount(); i++) {
              const ws = leadingWs(cm.getLine(i));
              if (!ws.includes("\t")) continue;
              cm.replaceRange(expandIndent(ws), { line: i, ch: 0 }, { line: i, ch: ws.length }, "+detab");
              fixed += 1;
            }
          });
          return fixed;
        },
      };
    }
    // Fallback when the CDN is unreachable: a plain textarea with space indentation.
    textarea.addEventListener("keydown", (e) => {
      if (e.key === "Tab") {
        e.preventDefault();
        const s = textarea.selectionStart;
        textarea.setRangeText(" ".repeat(langInfo().indent), s, textarea.selectionEnd, "end");
        textarea.dispatchEvent(new Event("input"));
      }
    });
    return {
      get: () => textarea.value,
      set: (v) => { textarea.value = v; },
      onChange: (fn) => textarea.addEventListener("input", fn),
      focus: () => textarea.focus(),
      refresh: () => {},
      setCursor: (line, ch) => {
        const lines = textarea.value.split("\n");
        const pos = lines.slice(0, line).reduce((n, l) => n + l.length + 1, 0) + ch;
        textarea.setSelectionRange(pos, pos);
      },
      setLanguage: () => {},
      replaceAll: (text) => {
        const pos = Math.min(textarea.selectionStart, text.length);
        textarea.focus();
        textarea.select();
        // execCommand keeps the browser's own undo history; assignment is the last resort.
        if (!document.execCommand("insertText", false, text)) {
          textarea.value = text;
          textarea.dispatchEvent(new Event("input"));
        }
        textarea.setSelectionRange(pos, pos);
      },
      detabIndent: () => {
        const r = detabText(textarea.value);
        if (r.lines) {
          const pos = textarea.selectionStart;
          textarea.value = r.text;
          textarea.setSelectionRange(Math.min(pos, r.text.length), Math.min(pos, r.text.length));
          textarea.dispatchEvent(new Event("input"));
        }
        return r.lines;
      },
    };
  }

  // ---------------------------------------------------------------- helpers
  async function api(path, body) {
    const opts = body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-BOJ-Editor": "1" },
      body: JSON.stringify(body),
    };
    const res = await fetch(path, opts);
    let data;
    try { data = await res.json(); } catch { data = {}; }
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    for (const c of children) if (c != null) node.append(c);
    return node;
  }

  const isDirty = () => editor.get() !== state.savedCode;

  function updateSaveState() {
    const s = $("save-state");
    if (!state.problem) {
      s.textContent = "임시 코드 (문제 번호를 불러오면 저장 가능)";
      s.className = "save-state muted";
      document.title = "BOJ Editor";
      return;
    }
    const dirty = isDirty();
    const name = fileName();
    s.textContent = dirty ? `● ${name} 수정됨` : state.fileExists ? `${name} 저장됨` : `${name} 새 파일 (저장 전)`;
    s.className = "save-state " + (dirty ? "dirty" : "muted");
    document.title = `${dirty ? "● " : ""}${name}${state.title ? ` · ${state.title}` : ""} - BOJ Editor`;
  }

  function setRunStatus(content) {
    const box = $("run-status");
    box.replaceChildren(...(Array.isArray(content) ? content : [content]));
  }

  function setBusy(busy, label) {
    state.busy = busy;
    const canRun = langInfo().run;
    $("run").disabled = busy || !canRun;
    $("judge").disabled = busy || !canRun || !state.problem || !(state.samples.length || state.tests.length);
    $("submit").disabled = busy || !state.problem;
    if (busy && label) setRunStatus(el("span", { class: "muted", text: label }));
  }

  function switchTab(name) {
    document.querySelectorAll(".tabs button[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll("[data-tab-body]").forEach((b) => { b.hidden = b.dataset.tabBody !== name; });
  }

  function chip(text, kind) { return el("span", { class: `chip ${kind || ""}`, text }); }

  let noticeTimer = 0;
  function notify(message, ms = 5000) {
    const n = $("notice");
    n.textContent = message;
    n.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { n.hidden = true; }, ms);
  }

  // Called before Run/Judge/Save so hidden tabs can never cause a TabError (Python only).
  function fixIndentTabs(action) {
    if (!isPython()) return;
    const fixed = editor.detabIndent();
    if (fixed) notify(`${action} 전에 들여쓰기 탭 ${fixed}줄을 공백 ${TAB_WIDTH}칸으로 바꿨습니다.`);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Embedded or insecure contexts may block the async clipboard; fall back to a hidden textarea.
      const ta = el("textarea", { class: "clipboard-helper", "aria-hidden": "true" });
      ta.value = text;
      document.body.append(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch { ok = false; }
      ta.remove();
      return ok;
    }
  }

  // Unsaved edits survive a page reload, a language switch and a problem switch.
  let draftTimer = 0;
  function writeDraftNow() {
    clearTimeout(draftTimer);
    if (!state.problem) return;
    const key = lsDraftKey(state.problem, state.lang);
    if (isDirty()) localStorage.setItem(key, editor.get());
    else localStorage.removeItem(key);
  }
  function persistDraft() {
    clearTimeout(draftTimer);
    draftTimer = setTimeout(writeDraftNow, 300);
  }
  // Keep the current buffer's unsaved edits as a draft before the editor shows other code.
  // A clean buffer still flushes, so a pending draft of an undone edit is removed now.
  function stashEdits() {
    if (!state.problem) return null;
    const dirty = isDirty();
    writeDraftNow();
    return dirty ? `${fileName()}의 저장하지 않은 수정은 임시 저장해 두었습니다.` : null;
  }

  function resultChips(r, lang = state.lang) {
    if (r.compile_error) return [chip("컴파일 에러", "bad")];
    const chips = [];
    if (r.timed_out) chips.push(chip(`시간 초과 (${r.timeout_sec}s)`, "bad"));
    else if (r.output_exceeded) chips.push(chip("출력 초과", "bad"));
    else chips.push(chip(`exit ${r.exit_code}`, r.exit_code === 0 ? "ok" : "bad"));
    return chips.concat(usageChips(r, lang));
  }

  // ---------------------------------------------------------------- time & memory against BOJ limits
  const fmtSec = (s) => `${+s.toFixed(3)}초`;
  const fmtMb = (mb) => `${mb >= 10 ? Math.round(mb) : +mb.toFixed(1)} MB`;
  const LOCAL_NOTE = "이 PC에서 잰 값이라 백준과 다를 수 있어요";

  function usageChip(used, limit, usedText, limitText, lim) {
    if (!limit) return el("span", { class: "chip", text: usedText, title: LOCAL_NOTE });
    const pct = (used / limit) * 100;
    const kind = pct > 100 ? "bad" : pct >= 50 ? "warn" : "";
    const tip = [lim.rule, lim.note, LOCAL_NOTE].filter(Boolean).join(" · ");
    return el("span", { class: `chip ${kind}`, text: `${usedText} / ${limitText} (${Math.round(pct)}%)`, title: tip });
  }

  // "312 ms / 5초 (6%)" and "24 MB / 544 MB (4%)": yellow from 50%, red over 100% of the language's limit.
  function usageChips(r, lang = state.lang) {
    const lim = limitsFor(lang);
    const chips = [usageChip(r.elapsed_ms, lim && lim.time_sec ? lim.time_sec * 1000 : null,
      `${r.elapsed_ms} ms`, lim && lim.time_sec ? fmtSec(lim.time_sec) : "", lim)];
    if (r.peak_memory_kb != null) {
      chips.push(usageChip(r.peak_memory_kb, lim && lim.memory_mb ? lim.memory_mb * 1024 : null,
        fmtMb(r.peak_memory_kb / 1024), lim && lim.memory_mb ? fmtMb(lim.memory_mb) : "", lim));
    }
    return chips;
  }

  // Python 3 that is slow against its limit: suggest PyPy3, which BOJ also accepts.
  function showAdvice(results, lang) {
    const box = $("advice");
    const lim = limitsFor(lang);
    const slow = results.some((r) => !r.compile_error
      && (r.timed_out || (lim && lim.time_sec && r.elapsed_ms >= lim.time_sec * 500)));
    if (lang !== "py" || !slow || lang !== state.lang) { hideAdvice(); return; }
    const pypy = state.langs.pypy;
    box.replaceChildren(
      el("span", { text: "PyPy3로 내면 보통 훨씬 빨라요. 재귀가 깊으면 PyPy3가 오히려 느리거나 메모리 초과가 날 수 있어요." }),
      pypy && pypy.run
        ? el("button", { class: "small", type: "button", text: "PyPy3로 바꾸기", onclick: switchToPyPy })
        : el("span", { class: "muted", text: pypy ? ` (${pypy.run_reason} — 설치 방법은 tools/editor/README.md)` : "" }));
    box.hidden = false;
  }

  function hideAdvice() { $("advice").hidden = true; }

  // Switch this problem to PyPy3 (the default language stays as the user picked it on the toolbar).
  function switchToPyPy() {
    if (state.problem) localStorage.setItem(lsLangKey(state.problem), "pypy");
    switchLanguage("pypy");
  }

  // ---------------------------------------------------------------- run
  async function runCustom() {
    if (state.busy || !langInfo().run) return;
    // Busy before the auto-save await, so a repeated shortcut cannot start a second run.
    setBusy(true, "실행 중…");
    hideAdvice();
    const lang = state.lang;
    const problem = state.problem;
    try {
      fixIndentTabs("실행");
      await flushAutoSave();
      switchTab("io");
      $("stdout").textContent = "";
      $("stderr-wrap").hidden = true;
      const stdinText = $("stdin").value;
      const r = await api("/api/run", { code: editor.get(), input: stdinText, lang });
      $("stdout").textContent = r.stdout;
      $("stderr").textContent = r.stderr;
      $("stderr-label").textContent = r.compile_error ? "컴파일 에러" : "에러 (stderr)";
      $("stderr-wrap").hidden = !r.stderr;
      setRunStatus(resultChips(r, lang));
      showAdvice([r], lang);
      // The problem the run was started on: one opened meanwhile must not get this output.
      state.lastRun = {
        problem, input: stdinText, stdout: r.stdout,
        ok: !r.compile_error && !r.timed_out && !r.output_exceeded && r.exit_code === 0,
      };
    } catch (e) {
      setRunStatus(chip(`오류: ${e.message}`, "bad"));
    } finally {
      setBusy(false);
    }
  }

  // Judging also runs the problem's custom tests (saved first), after the samples.
  async function runJudge() {
    if (state.busy || !state.problem || !(state.samples.length || state.tests.length) || !langInfo().run) return;
    setBusy(true, "채점 중…");
    hideAdvice();
    // A result only belongs to the problem, language and samples it was judged against.
    const problem = state.problem;
    const lang = state.lang;
    const samples = state.samples;
    const current = () => problem === state.problem && lang === state.lang && samples === state.samples;
    try {
      fixIndentTabs("채점");
      await flushAutoSave();
      // The suite as of this save, which is what the server then judges: edits made meanwhile must not count.
      const tests = testsSnapshot();
      const judgedTests = new Map(state.tests.map((t) => [t.id, { input: t.input, expected: t.expected }]));
      if (!(await saveTests())) {
        notify("내 테스트를 저장하지 못해 채점을 멈췄습니다.");
        return;
      }
      if (!current()) return;
      switchTab("samples");
      renderSamples();
      clearTestResults();
      const code = editor.get();
      state.judged = null;
      const data = await api("/api/judge", { code, problem, lang });
      if (!current()) {
        notify("채점하는 동안 문제, 언어나 예제가 바뀌어 결과를 표시하지 않았습니다.");
        return;
      }
      renderSamples(data.results, lang);
      renderTestResults(data.results, lang, judgedTests);
      const ce = data.results.length && data.results[0].status === "CE";
      // Output-only tests are not passed or failed, but a crash or timeout in one still fails the run.
      const broken = data.broken;
      const all = data.passed === data.total && !broken;
      const count = (kind, pred) => data.results.filter((r) => r.kind === kind && pred(r)).length;
      const parts = [];
      if (count("sample", () => true)) parts.push(`예제 ${count("sample", (r) => r.status === "AC")} / ${count("sample", () => true)} 통과`);
      const checked = count("custom", (r) => r.expected !== null);
      if (checked) parts.push(`내 테스트 ${count("custom", (r) => r.expected !== null && r.status === "AC")} / ${checked} 통과`);
      if (data.ran) parts.push(`출력만 확인 ${data.ran}개${broken ? ` 중 ${broken}개 실패` : ""}`);
      const label = ce ? "컴파일 에러" : !data.total ? (broken ? "실행 실패" : "실행됨") : all ? "맞았습니다!!" : "틀렸습니다";
      const cls = ce ? "CE" : !data.total ? (broken ? "RE" : "RUN") : all ? "AC" : "WA";
      $("judge-summary").replaceChildren(
        el("span", { class: `verdict ${cls}`, text: label }),
        ` ${parts.join(" · ")}${spjNote()}`, ...maxUsage(data.results, lang));
      setRunStatus(chip(ce ? "컴파일 에러" : `${data.passed}/${data.total}${data.ran ? ` +${data.ran}` : ""}`, all ? "ok" : "bad"));
      showAdvice(data.results, lang);
      // A pass counts only if the server judged every test of the snapshot, with the same expected output.
      const custom = new Map(data.results.filter((r) => r.kind === "custom").map((r) => [r.id, r]));
      const complete = [...judgedTests].every(([id, t]) => custom.has(id) && custom.get(id).expected === t.expected);
      if (all && complete) state.judged = { problem, lang, code, tests };
    } catch (e) {
      setRunStatus(chip(`오류: ${e.message}`, "bad"));
    } finally {
      setBusy(false);
    }
  }

  // ---------------------------------------------------------------- format
  let formatting = false;
  async function formatCode() {
    const info = langInfo();
    if (!info.format) { notify(info.format_reason || "이 언어는 정렬할 수 없습니다."); return; }
    if (formatting) return;
    formatting = true;
    $("format").disabled = true;
    const code = editor.get();
    const problem = state.problem;
    const lang = state.lang;
    try {
      const data = await api("/api/format", { code, lang });
      if (problem !== state.problem || lang !== state.lang || editor.get() !== code) {
        notify("정렬하는 동안 코드가 바뀌어 결과를 적용하지 않았습니다.");
      } else if (data.code === code) {
        notify("이미 정렬되어 있습니다.");
      } else {
        editor.replaceAll(data.code);
        notify("정렬했습니다. Ctrl+Z로 되돌릴 수 있습니다.");
      }
    } catch (e) {
      // The editor is left exactly as it was.
      notify(`정렬 실패: ${e.message}`, 10000);
    } finally {
      formatting = false;
      $("format").disabled = !langInfo().format;
    }
  }

  // ---------------------------------------------------------------- submit
  async function submitSolution() {
    if (!state.problem || state.busy) return;
    const n = state.problem;
    const lang = state.lang;
    if ((isDirty() || !state.fileExists) && !(await save())) {
      notify("저장하지 못해 제출을 멈췄습니다.");
      return;
    }
    if (n !== state.problem || lang !== state.lang) return;
    if (isDirty()) {
      notify("저장하는 동안 코드가 바뀌어 제출을 멈췄습니다. 다시 제출을 누르세요.");
      return;
    }
    const info = langInfo();
    const code = editor.get();
    const j = state.judged;
    const passed = j && j.problem === n && j.lang === lang && j.code === code && j.tests === testsSnapshot();
    if ((state.samples.length || state.samplesLoading || state.tests.length) && !passed) {
      const ok = await showDialog("제출", [
        el("p", { text: "예제와 내 테스트를 아직 모두 통과하지 않았어요. 그래도 제출할까요?" }),
        el("p", { class: "muted", text: "마지막 채점 뒤에 코드나 내 테스트가 바뀌었거나, 채점하지 않았거나, 통과하지 못한 것이 있습니다." }),
      ], "그래도 제출");
      if (!ok || n !== state.problem) return;
    }
    const copied = await copyText(code);
    const url = `${SUBMIT_URL}${n}`;
    const copyMsg = copied
      ? "코드를 복사했어요."
      : "클립보드에 복사하지 못했어요. 에디터에서 Ctrl+A, Ctrl+C로 복사하세요.";
    const how = `제출 페이지에서 언어 ${info.name}을(를) 고르고 소스 코드에 Ctrl+V 하세요.`;
    // A visible link too, in case the new tab opened somewhere unexpected.
    setRunStatus([
      chip(copied ? "코드 복사됨" : "복사 실패", copied ? "ok" : "bad"),
      el("a", { class: "chip chip-link", href: url, target: "_blank", rel: "noopener noreferrer", text: `${n}번 제출 페이지 ↗` }),
    ]);
    if (openInNewTab(url)) {
      notify(`${copyMsg} ${how}`, 15000);
      return;
    }
    // Embedded browser panels (such as this app's browser canvas) block every new tab.
    const here = await showDialog("새 탭을 열 수 없습니다", [
      el("p", { class: copied ? "ok" : "bad", text: copyMsg }),
      el("p", { text: "이 브라우저는 새 탭을 막고 있습니다 (앱의 브라우저 패널 등). 아래 주소를 평소 쓰는 브라우저에서 열거나, 이 창에서 열어 제출한 뒤 뒤로 가기로 에디터에 돌아오세요. 코드는 이미 저장했습니다." }),
      el("pre", { text: url }),
      el("p", { class: "muted", text: how }),
    ], "이 창에서 열기");
    if (here) location.assign(url);
  }

  // Open `url` in a new tab without giving it a handle on this page. Returns false when the
  // browser blocked it ("noopener" would make window.open return null even on success).
  function openInNewTab(url) {
    const tab = window.open("about:blank", "_blank");
    if (!tab) return false;
    try {
      tab.opener = null;
      tab.location.replace(url);
    } catch {
      tab.location = url;
    }
    return true;
  }

  // ---------------------------------------------------------------- samples tab
  function normLines(text) {
    const lines = text.replace(/\r\n?/g, "\n").split("\n").map((l) => l.replace(/\s+$/, ""));
    while (lines.length && lines[lines.length - 1] === "") lines.pop();
    return lines;
  }

  function diffPre(actual, expected) {
    const a = normLines(actual), b = normLines(expected);
    const pre = el("pre");
    const n = Math.max(a.length, 1);
    for (let i = 0; i < n; i++) {
      const line = a[i] ?? "";
      pre.append(el("span", { class: line !== (b[i] ?? null) ? "diff-line" : "", text: line }), i < n - 1 ? "\n" : "");
    }
    return pre;
  }

  const spjNote = () => (state.labels.includes(SPECIAL_JUDGE) ? " · 출력이 달라도 맞을 수 있는 문제예요" : "");

  // " · 최대 312 ms / 5초 (6%) 24 MB / 544 MB (4%)" for a judge run.
  function maxUsage(results, lang) {
    const ran = results.filter((r) => !r.compile_error);
    if (!ran.length) return [];
    const mems = ran.map((r) => r.peak_memory_kb).filter((m) => m != null);
    const worst = { elapsed_ms: Math.max(...ran.map((r) => r.elapsed_ms)), peak_memory_kb: mems.length ? Math.max(...mems) : null };
    return [" · 최대 ", ...usageChips(worst, lang)];
  }

  // Forget verdicts that belonged to other code (another language, edited tests, ...).
  function clearVerdicts() {
    hideAdvice();
    renderSamples();
    clearTestResults();
    if (state.samples.length) {
      $("judge-summary").textContent = `예제 ${state.samples.length}개 — Ctrl+Shift+Enter로 채점${spjNote()}`;
    }
  }

  function useSampleInput(text) {
    $("stdin").value = text;
    persistInput();
    switchTab("io");
  }

  function renderSamples(results, lang = state.lang) {
    const box = $("samples");
    box.replaceChildren();
    updateSampleCount();
    const ce = results && results.length && results[0].status === "CE" ? results[0] : null;
    if (ce) {
      box.append(el("div", { class: "compile-error" },
        el("div", { class: "field-label err", text: "컴파일 에러" }), el("pre", { class: "err", text: ce.stderr })));
    }
    const sampleResults = (results || []).filter((r) => (r.kind || "sample") === "sample");
    state.samples.forEach((s, i) => {
      const r = sampleResults[i];
      const head = el("div", { class: "sample-head" },
        el("span", { class: "title", text: `예제 ${i + 1}` }),
        r ? el("span", { class: `verdict ${r.status}`, text: r.verdict }) : null,
        ...(r && !ce ? usageChips(r, lang) : []),
        el("span", { class: "spacer" }),
        el("button", {
          class: "small", text: "입력에 넣기", title: "이 예제 입력을 입력 탭에 복사",
          onclick: () => useSampleInput(s.input),
        }));
      const grid = el("div", { class: "sample-grid" },
        el("div", {}, el("div", { class: "field-label", text: "입력" }), el("pre", { text: s.input })),
        el("div", {}, el("div", { class: "field-label", text: "기대 출력" }), el("pre", { text: s.output })));
      if (r && !ce && r.status !== "AC") {
        grid.append(el("div", {}, el("div", { class: "field-label err", text: "실제 출력" }), diffPre(r.stdout, s.output)));
        if (r.stderr) grid.append(el("div", {}, el("div", { class: "field-label err", text: "stderr" }), el("pre", { class: "err", text: r.stderr })));
      }
      box.append(el("div", { class: `sample ${r ? r.status : ""}` }, head, grid));
    });
  }

  // ---------------------------------------------------------------- custom tests (saved per problem on this PC)
  const MAX_TESTS = 50;
  const TESTS_SAVE_DELAY_MS = 500;
  let testsTimer = 0;
  let testsPending = false; // edits not yet sent to the server
  let testsQueue = Promise.resolve(true);
  let testsReady = false; // state.tests holds the current problem's saved suite: only then may it be edited
  let testsLoad = 0; // the latest loadTests call: an older one (even for the same problem) must not apply

  const newTestId = () => `t${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
  // What a judge pass was measured against: editing any test means the pass no longer counts.
  const testsSnapshot = () => JSON.stringify(state.tests.map((t) => [t.input, t.expected]));

  function updateSampleCount() {
    const s = state.samples.length, t = state.tests.length;
    $("sample-count").textContent = s || t ? `(${s}${t ? ` + 내 ${t}` : ""})` : "";
  }

  function setTestsStatus(text, kind) {
    const s = $("tests-status");
    s.textContent = text;
    s.className = kind === "bad" ? "bad" : "muted";
  }

  async function loadTests(n) {
    const load = ++testsLoad;
    // Send the previous problem's last edits; a failure is reported there and must not block judging this one.
    testsQueue = saveTests().then(() => true);
    testsPending = false;
    testsReady = false;
    state.tests = [];
    state.testsProblem = n;
    renderTests();
    setTestsStatus("", "");
    try {
      await testsQueue; // an earlier visit's save of this problem lands before it is read back
      const data = await api(`/api/tests/${n}`);
      if (load !== testsLoad) return;
      state.tests = data.tests || [];
      testsReady = true;
    } catch (e) {
      // Editing stays off: a save now would replace the suite that could not be read.
      if (load === testsLoad) setTestsStatus(`불러오지 못했습니다: ${e.message}`, "bad");
    }
    if (load === testsLoad) renderTests();
  }

  function scheduleTestsSave() {
    testsPending = true;
    setTestsStatus("저장 대기…", "");
    clearTimeout(testsTimer);
    testsTimer = setTimeout(saveTests, TESTS_SAVE_DELAY_MS);
  }

  // Send pending edits now (serialized). Resolves false when the server refused them.
  function saveTests() {
    clearTimeout(testsTimer);
    // Never send a suite that was not loaded: it would replace the one on disk.
    if (!testsPending || !testsReady) return testsQueue;
    testsPending = false;
    const n = state.testsProblem;
    const tests = state.tests.map((t) => ({ id: t.id, input: t.input, expected: t.expected }));
    testsQueue = testsQueue.then(async () => {
      try {
        await api(`/api/tests/${n}`, { tests });
        if (n === state.testsProblem && !testsPending) setTestsStatus("저장됨", "");
        return true;
      } catch (e) {
        if (n === state.testsProblem) {
          testsPending = true; // retried on the next edit, judge or problem switch
          setTestsStatus(`저장 실패: ${e.message}`, "bad");
        }
        notify(`내 테스트를 저장하지 못했습니다: ${e.message}`, 10000);
        return false;
      }
    });
    return testsQueue;
  }

  function addTest(input = "", expected = null) {
    if (!state.problem) { notify("먼저 문제 번호를 불러오세요."); return null; }
    if (!testsReady) { notify("내 테스트를 아직 불러오지 못해 추가할 수 없습니다."); return null; }
    if (state.tests.length >= MAX_TESTS) { notify(`내 테스트는 ${MAX_TESTS}개까지 저장할 수 있습니다.`); return null; }
    const t = { id: newTestId(), input, expected };
    state.tests.push(t);
    renderTests();
    scheduleTestsSave();
    return t;
  }

  // "테스트로 추가" on the I/O tab: the current input, plus the last output if the user wants it.
  async function addTestFromInput() {
    if (!state.problem) { notify("먼저 문제 번호를 불러오세요."); return; }
    const input = $("stdin").value;
    const run = state.lastRun;
    let expected = null;
    if (run && run.ok && run.problem === state.problem && run.input === input) {
      const keep = await showDialog("테스트로 추가", [
        el("p", { text: "출력도 기대 출력으로 저장할까요?" }),
        el("pre", { text: run.stdout }),
        el("p", { class: "muted", text: "입력만 저장하면 채점할 때 출력만 보여주고 맞았는지는 따지지 않아요." }),
      ], "기대 출력으로 저장", "입력만 저장");
      if (keep) expected = run.stdout;
    }
    if (addTest(input, expected)) notify(`내 테스트 ${state.tests.length}에 추가했어요. 예제 탭에서 편집하고 채점할 수 있어요.`);
  }

  function testCard(t, i) {
    const input = el("textarea", { class: "mono test-input", spellcheck: "false", rows: "3", "aria-label": `테스트 ${i + 1} 입력` });
    input.value = t.input;
    const expected = el("textarea", {
      class: "mono test-expected", spellcheck: "false", rows: "3", placeholder: "비우면 출력만 확인",
      "aria-label": `테스트 ${i + 1} 기대 출력`,
    });
    expected.value = t.expected ?? "";
    const badge = el("span", { class: "chip run-only", text: "출력만 확인" });
    badge.hidden = t.expected !== null;
    const result = el("div", { class: "test-result" });
    const card = el("div", { class: "sample test-card", "data-id": t.id });
    const edited = () => {
      card.className = "sample test-card";
      result.replaceChildren();
      scheduleTestsSave();
    };
    input.addEventListener("input", () => { t.input = input.value; edited(); });
    expected.addEventListener("input", () => {
      t.expected = expected.value.trim() ? expected.value : null;
      badge.hidden = t.expected !== null;
      edited();
    });
    const head = el("div", { class: "sample-head" },
      el("span", { class: "title", text: `테스트 ${i + 1}` }), badge,
      el("span", { class: "spacer" }),
      el("button", { class: "small", type: "button", text: "입력에 넣기", onclick: () => useSampleInput(t.input) }),
      el("button", {
        class: "small", type: "button", text: "삭제",
        onclick: () => {
          state.tests = state.tests.filter((x) => x !== t);
          renderTests();
          scheduleTestsSave();
        },
      }));
    const grid = el("div", { class: "sample-grid" },
      el("div", {}, el("div", { class: "field-label", text: "입력" }), input),
      el("div", {}, el("div", { class: "field-label", text: "기대 출력" }), expected));
    card.append(head, grid, result);
    card.setExpected = (text) => {
      expected.value = text;
      expected.dispatchEvent(new Event("input"));
    };
    return card;
  }

  function renderTests() {
    $("my-tests").replaceChildren(...state.tests.map(testCard));
    $("test-count").textContent = state.tests.length ? `(${state.tests.length})` : "";
    $("add-test").disabled = !state.problem || !testsReady || state.tests.length >= MAX_TESTS;
    $("save-as-test").disabled = Boolean(state.problem) && !testsReady;
    updateSampleCount();
    updatePaneTestsNote();
    setBusy(state.busy);
  }

  function clearTestResults() {
    for (const card of $("my-tests").children) {
      card.className = "sample test-card";
      card.querySelector(".test-result").replaceChildren();
    }
  }

  // Fill each test card's result area in place, so a textarea being edited keeps its focus.
  // `judged` maps test ids to the input and expected output they were judged with: a test edited since
  // keeps no result, so an old verdict or output never shows on its new text.
  function renderTestResults(results, lang, judged) {
    const cards = new Map([...$("my-tests").children].map((c) => [c.dataset.id, c]));
    for (const r of results.filter((x) => x.kind === "custom")) {
      const card = cards.get(r.id);
      const t = state.tests.find((x) => x.id === r.id);
      const was = judged.get(r.id);
      if (!card || !t || !was || t.input !== was.input || t.expected !== was.expected) continue;
      card.className = `sample test-card ${r.status}`;
      const parts = [el("div", { class: "sample-head" },
        el("span", { class: `verdict ${r.status}`, text: r.verdict }), ...(r.compile_error ? [] : usageChips(r, lang)))];
      if (r.status === "RUN") {
        parts.push(el("div", { class: "field-label", text: "실제 출력" }), el("pre", { text: r.stdout }),
          el("button", {
            class: "small", type: "button", text: "이 출력을 기대 출력으로",
            onclick: () => card.setExpected(r.stdout),
          }));
      } else if (r.status !== "AC" && r.status !== "CE") {
        parts.push(el("div", { class: "field-label err", text: "실제 출력" }),
          r.expected !== null ? diffPre(r.stdout, r.expected) : el("pre", { text: r.stdout }));
        if (r.stderr) parts.push(el("div", { class: "field-label err", text: "stderr" }), el("pre", { class: "err", text: r.stderr }));
      }
      card.querySelector(".test-result").replaceChildren(...parts);
    }
  }

  // ---------------------------------------------------------------- problem pane
  let mathJaxReady = null;
  let typesetQueue = Promise.resolve();

  function loadMathJax() {
    if (mathJaxReady) return mathJaxReady;
    window.MathJax = {
      // Statements come from acmicpc.net: the safe filter drops \href links (a scheme split by a tab
      // slips past protocol checks) and keeps \style and \cssId from page-covering styles or ids that
      // shadow our controls.
      loader: { load: ["ui/safe"] },
      tex: {
        inlineMath: [["$", "$"], ["\\(", "\\)"]],
        displayMath: [["$$", "$$"], ["\\[", "\\]"]],
        processEscapes: true,
      },
      options: {
        ignoreHtmlClass: "mathjax_ignore",
        safeOptions: { allow: { URLs: "none", classes: "safe", cssIDs: "safe", styles: "safe" } },
      },
      startup: { typeset: false },
    };
    mathJaxReady = new Promise((resolve, reject) => {
      const script = el("script", { src: MATHJAX_URL, async: "" });
      script.onload = () => window.MathJax.startup.promise.then(resolve, reject);
      script.onerror = reject;
      document.head.append(script);
    });
    return mathJaxReady;
  }

  // Typeset only the problem pane. Without MathJax (offline) the TeX source stays readable.
  function typeset(node) {
    typesetQueue = typesetQueue
      .then(() => loadMathJax())
      .then(() => window.MathJax.typesetPromise([node]))
      .catch(() => {});
  }

  function typesetClear(node) {
    if (window.MathJax && typeof window.MathJax.typesetClear === "function") window.MathJax.typesetClear([node]);
  }

  function renderProblemHeader(n, p) {
    const link = $("problem-link");
    link.href = `${PROBLEM_URL}${n}`;
    link.title = "acmicpc.net에서 원문 보기";
    link.textContent = p && p.title ? `${n}번: ${p.title}` : `${n}번 문제`;
    renderLimitsLine();
    $("problem-labels").replaceChildren(...((p && p.labels) || []).map((l) => el("span", { class: "badge", text: l })));
  }

  // "시간 1 초 (Python 3: 5초) · 메모리 256 MB (Python 3: 544 MB)" for the current language.
  function renderLimitsLine() {
    const p = state.problemInfo && state.problemInfo.number === state.problem ? state.problemInfo : null;
    const box = $("problem-limits");
    if (!p) { box.textContent = ""; box.title = ""; return; }
    const lim = limitsFor();
    const name = langInfo().name;
    const extra = (value, base, fmt) => (lim && value != null && value !== base ? ` (${name}: ${fmt(value)})` : "");
    box.textContent = [
      p.time_limit && `시간 ${p.time_limit}${extra(lim && lim.time_sec, lim && lim.base_time_sec, fmtSec)}`,
      p.memory_limit && `메모리 ${p.memory_limit}${extra(lim && lim.memory_mb, lim && lim.base_memory_mb, fmtMb)}`,
    ].filter(Boolean).join(" · ");
    box.title = lim ? [lim.rule, lim.note].filter(Boolean).join(" · ") : "";
  }

  function paneMessage(text, cls = "pane-empty") {
    return el("p", { class: cls, text });
  }

  function htmlBlock(cls, html) {
    const div = el("div", { class: cls });
    div.innerHTML = html; // already sanitized by the server (statement.sanitize_html)
    return div;
  }

  function paneSampleBlock(title, text, isInput) {
    return el("div", { class: "pane-sample-block" },
      el("div", { class: "pane-sample-head" },
        el("h4", { text: title }),
        isInput ? el("button", { class: "small", type: "button", text: "입력에 넣기", title: "입력 탭의 stdin에 넣기", onclick: () => useSampleInput(text) }) : null,
        el("button", {
          class: "small", type: "button", text: "복사",
          onclick: async () => notify((await copyText(text)) ? `${title}을(를) 복사했습니다.` : "복사하지 못했습니다."),
        })),
      el("pre", { text }));
  }

  function renderProblem(n, p) {
    renderProblemHeader(n, p);
    const body = $("problem-body");
    typesetClear(body);
    const parts = [];
    if (p.error) {
      parts.push(paneMessage(p.error, "pane-error"),
        el("p", {}, el("a", { href: `${PROBLEM_URL}${n}`, target: "_blank", rel: "noopener noreferrer", text: "acmicpc.net에서 문제 보기 ↗" })));
    } else if (!(p.sections || []).length) {
      parts.push(paneMessage("문제 본문이 없습니다. 예제 탭의 ↻ 새로고침으로 다시 가져오거나 원문 링크를 여세요."));
    }
    for (const s of p.sections || []) {
      parts.push(el("section", { class: "pane-section" }, el("h3", { text: s.heading }), htmlBlock("problem-html", s.html)));
    }
    (p.samples || []).forEach((s, i) => {
      const box = el("section", { class: "pane-section pane-sample" },
        el("div", { class: "pane-sample-io mathjax_ignore" },
          paneSampleBlock(`예제 입력 ${i + 1}`, s.input, true),
          paneSampleBlock(`예제 출력 ${i + 1}`, s.output, false)));
      if (s.explain) box.append(htmlBlock("problem-html sample-explain", s.explain));
      parts.push(box);
    });
    body.replaceChildren(...parts);
    body.scrollTop = 0;
    updatePaneTestsNote();
    typeset(body);
  }

  // "내 테스트 N개" after the samples in the problem pane.
  function updatePaneTestsNote() {
    const body = $("problem-body");
    let note = body.querySelector(".pane-tests-note");
    const n = state.problem === state.testsProblem ? state.tests.length : 0;
    if (!n || !state.problemInfo) { if (note) note.remove(); return; }
    if (!note) {
      note = el("p", { class: "pane-tests-note mathjax_ignore" });
      body.append(note);
    }
    note.textContent = `내 테스트 ${n}개 — 예제 탭에서 편집하고, ✓ 채점이 예제와 함께 돌려요.`;
  }

  async function loadProblemInfo(n, refresh) {
    // A pass only counts against the samples it was judged on.
    state.samples = [];
    state.samplesLoading = true;
    state.judged = null;
    state.labels = [];
    hideAdvice();
    if (!refresh) state.problemInfo = null;
    renderSamples();
    setBusy(state.busy);
    $("refresh-samples").hidden = false;
    $("judge-summary").textContent = "예제 불러오는 중…";
    if (!refresh) {
      renderProblemHeader(n, null);
      typesetClear($("problem-body"));
      $("problem-body").replaceChildren(paneMessage("문제를 불러오는 중…"));
    }
    try {
      const p = await api(`/api/problem/${n}${refresh ? "?refresh=1" : ""}`);
      if (n !== state.problem) return;
      state.title = p.title || "";
      state.samples = p.samples || [];
      state.judged = null;
      state.labels = p.labels || [];
      state.problemInfo = { ...p, number: n };
      renderProblem(n, p);
      renderSamples();
      $("judge-summary").textContent = (p.error
        ? `${p.error} (입력 탭에서 직접 입력해 실행할 수 있습니다)`
        : state.samples.length ? `예제 ${state.samples.length}개${p.cached ? " (캐시)" : ""} — Ctrl+Shift+Enter로 채점` : "예제가 없습니다.") + spjNote();
      if (state.samples.length && !$("stdin").value) {
        $("stdin").value = state.samples[0].input;
      }
    } catch (e) {
      if (n !== state.problem) return;
      $("problem-body").replaceChildren(paneMessage(`문제를 불러오지 못했습니다: ${e.message}`, "pane-error"));
      $("judge-summary").textContent = `예제를 불러오지 못했습니다: ${e.message}`;
    } finally {
      if (n === state.problem) state.samplesLoading = false;
      setBusy(state.busy);
      updateSaveState();
    }
  }

  function setProblemCollapsed(collapsed, remember = true) {
    $("layout").classList.toggle("problem-collapsed", collapsed);
    $("problem-expand").hidden = !collapsed;
    if (remember) localStorage.setItem(LS_PROBLEM_COLLAPSED, collapsed ? "1" : "0");
    editor.refresh();
  }

  function initProblemPane() {
    makeSplitter($("problem-splitter"), $("layout"), LS_PROBLEM_W, "--problem-w", (ev, box) => {
      const w = Math.min(Math.max(ev.clientX - box.left, 220), box.width - 320);
      return `${((w / box.width) * 100).toFixed(1)}%`;
    });
    setProblemCollapsed(localStorage.getItem(LS_PROBLEM_COLLAPSED) === "1", false);
    $("problem-collapse").addEventListener("click", () => setProblemCollapsed(true));
    $("problem-expand").addEventListener("click", () => setProblemCollapsed(false));
  }

  // ---------------------------------------------------------------- languages
  function populateLanguages() {
    $("language").replaceChildren(...Object.values(state.langs).map((l) => el("option", { value: l.key, text: l.name })));
    $("language").value = state.lang;
  }

  function applyLanguageUi() {
    const info = langInfo();
    $("language").value = state.lang;
    editor.setLanguage(info);
    const runHelp = info.run ? "" : `${info.run_reason} — 설치 방법은 tools/editor/README.md`;
    $("run").title = info.run ? "입력으로 실행 (Ctrl+Enter)" : runHelp;
    $("judge").title = info.run ? "예제 전체 채점 (Ctrl+Shift+Enter)" : runHelp;
    $("format").disabled = !info.format || formatting;
    $("format").title = info.format ? "코드 정렬 (Shift+Alt+F)" : info.format_reason;
    renderLimitsLine();
    setBusy(state.busy);
  }

  async function loadConfig() {
    try {
      const c = await api("/api/config");
      if (Array.isArray(c.languages) && c.languages.length) {
        state.langs = Object.fromEntries(c.languages.map((l) => [l.key, l]));
      }
      const { cpp, pypy } = state.langs;
      $("footer").textContent = [
        `Python ${c.python_version}`,
        pypy && `PyPy ${pypy.run ? "사용 가능" : "없음"}`,
        cpp && `g++ ${cpp.run ? "사용 가능" : "없음"}`,
        `시간 제한 ${c.timeout}s`,
        `저장 위치 ${c.root}`,
      ].filter(Boolean).join(" · ");
      $("footer").title = c.python;
    } catch {
      // keep the built-in Python 3 definition
    }
    populateLanguages();
    applyLanguageUi();
  }

  // Which language to open a problem in. Files count once per extension: if the problem has a file
  // in only one, use it; with several, the one last picked for this problem, then the default.
  // A .py file opens in the Python flavour last picked for the problem, else the default's, else Python 3.
  async function chooseSolution(n) {
    const def = defaultLang();
    let sol = await api(`/api/solution/${n}?lang=${def}`);
    const have = [...(sol.exists ? [def] : []), ...(sol.others || [])].filter((l) => state.langs[l]);
    const last = state.langs[localStorage.getItem(lsLangKey(n))] ? localStorage.getItem(lsLangKey(n)) : null;
    const flavour = (l) => [last, def].find((x) => x && sameFile(x, l)) || l;
    let lang = def;
    if (have.length === 1) {
      lang = flavour(have[0]);
    } else if (have.length > 1) {
      lang = (last && have.some((l) => sameFile(l, last))) ? last
        : have.some((l) => sameFile(l, def)) ? def : flavour(have[0]);
    }
    if (!sameFile(lang, sol.lang)) sol = await api(`/api/solution/${n}?lang=${lang}`);
    return { ...sol, lang };
  }

  // Show a solution file (or its unsaved draft) in the editor.
  function applySolution(n, sol, notes = []) {
    const lang = state.langs[sol.lang] ? sol.lang : "py";
    const draft = localStorage.getItem(lsDraftKey(n, lang));
    const restored = draft !== null && draft !== sol.code;
    let text = restored ? draft : sol.code;
    let detabbed = 0;
    if (langInfo(lang).ext === ".py") {
      const converted = detabText(text);
      text = converted.text;
      detabbed = converted.lines;
    }
    state.problem = n;
    state.lang = lang;
    state.fileExists = sol.exists;
    state.savedCode = sol.code;
    state.judged = null;
    applyLanguageUi();
    editor.set(text);
    setRunStatus(sol.exists ? chip(`${fileName()} 열림`) : chip(`새 파일 ${fileName()}`, "warn"));
    if (restored) notes.push("저장하지 않은 초안을 복원했습니다.");
    if (detabbed) notes.push(`들여쓰기 탭 ${detabbed}줄을 공백 ${TAB_WIDTH}칸으로 바꿨습니다 (저장 시 반영).`);
    if (notes.length) notify(notes.join(" "), 8000);
    updateSaveState();
    editor.focus();
    if (!sol.exists && !restored) cursorToTemplateBody();
  }

  async function onLanguagePicked() {
    const lang = $("language").value;
    if (!state.langs[lang]) return;
    localStorage.setItem(LS_LANG, lang);
    if (state.problem) localStorage.setItem(lsLangKey(state.problem), lang);
    await switchLanguage(lang);
  }

  async function switchLanguage(lang) {
    if (lang === state.lang) return;
    if (state.problem && sameFile(lang, state.lang)) {
      // Python 3 <-> PyPy3: same file, same buffer and draft; only the runner (and limits) change.
      state.lang = lang;
      state.judged = null;
      applyLanguageUi();
      clearVerdicts();
      updateSaveState();
      return;
    }
    if (!state.problem) {
      // Scratch buffer: swap in the new template only if the old one is untouched.
      const untouched = !isDirty();
      state.lang = lang;
      state.savedCode = langInfo().starter;
      state.judged = null;
      applyLanguageUi();
      if (untouched) {
        editor.set(state.savedCode);
        cursorToTemplateBody();
      }
      updateSaveState();
      return;
    }
    const n = state.problem;
    $("language").disabled = true;
    try {
      await flushAutoSave();
      let sol;
      try {
        sol = await api(`/api/solution/${n}?lang=${lang}`);
      } catch (e) {
        notify(`불러오기 실패: ${e.message}`);
        $("language").value = state.lang;
        return;
      }
      if (n !== state.problem) return;
      const note = stashEdits();
      applySolution(n, sol, note ? [note] : []);
      // The other language's verdicts don't belong to this solution.
      clearVerdicts();
    } finally {
      $("language").disabled = false;
    }
  }

  // ---------------------------------------------------------------- problems & saving
  async function loadProblem(n) {
    n = String(n || "").trim();
    if (!/^[1-9][0-9]{0,5}$/.test(n)) {
      notify("문제 번호를 정확히 입력하세요.");
      return;
    }
    if (n === state.problem) { loadProblemInfo(n); return; }
    // Scratch code has no file or draft to come back from, so opening a problem would lose it.
    if (!state.problem && isDirty()) {
      const discard = await showDialog("임시 코드 버리기", [
        el("p", { text: "문제를 열면 지금 작성한 임시 코드가 사라집니다. 버리고 문제를 열까요?" }),
        el("p", { class: "muted", text: "코드를 남기려면 취소한 뒤 복사해 두세요." }),
      ], "버리고 열기");
      if (!discard) {
        $("problem").value = state.problem;
        return;
      }
    }
    await flushAutoSave();
    if (!(await saveTests())) notify("이전 문제의 내 테스트를 저장하지 못했습니다. 다시 열면 마지막으로 저장된 상태가 보여요.", 10000);
    let sol;
    try {
      sol = await chooseSolution(n);
    } catch (e) {
      notify(`불러오기 실패: ${e.message}`);
      $("problem").value = state.problem;
      return;
    }
    const note = stashEdits();
    state.title = "";
    state.lastRun = null;
    applySolution(n, sol, note ? [note] : []);
    localStorage.setItem(LS_LAST, n);
    $("problem").value = n;
    $("save").disabled = false;
    $("stdin").value = localStorage.getItem(lsInputKey(n)) || "";
    $("stdout").textContent = "";
    $("stderr-wrap").hidden = true;
    loadTests(n);
    loadProblemInfo(n);
  }

  // Put the cursor on the blank indented line inside main() of the starter template.
  function cursorToTemplateBody() {
    const lines = editor.get().split("\n");
    const i = lines.findIndex((l) => /^[ \t]+$/.test(l));
    if (i >= 0) editor.setCursor(i, lines[i].length);
  }

  // Saves are serialized so an auto-save and Ctrl+S never race each other.
  let saveQueue = Promise.resolve(true);
  function save(opts = {}) {
    if (!state.problem) {
      if (!opts.auto) notify(`먼저 문제 번호를 불러오세요. 저장 위치: <문제 번호>${langInfo().ext}`);
      return Promise.resolve(false);
    }
    clearTimeout(autoSaveTimer);
    const target = { n: state.problem, lang: state.lang };
    saveQueue = saveQueue.then(() => doSave(target, opts), () => doSave(target, opts));
    return saveQueue;
  }

  async function doSave({ n, lang }, { auto = false } = {}) {
    // Python 3 and PyPy3 write the same file, so a switch between them doesn't cancel a save.
    if (n !== state.problem || !sameFile(lang, state.lang)) return false;
    if (auto && !isDirty()) return true;
    fixIndentTabs(auto ? "자동 저장" : "저장");
    const code = editor.get();
    if (auto) setAutoSaveStatus("저장 중…", "muted");
    try {
      await api(`/api/solution/${n}?lang=${lang}`, { code });
    } catch (e) {
      // The server writes atomically, so a failed save leaves the file as it was.
      setAutoSaveStatus(`저장 실패: ${e.message}`, "bad");
      if (!auto) setRunStatus(chip(`저장 실패: ${e.message}`, "bad"));
      return false;
    }
    if (n !== state.problem || !sameFile(lang, state.lang)) return true;
    state.savedCode = code;
    state.fileExists = true;
    if (!isDirty()) localStorage.removeItem(lsDraftKey(n, lang));
    updateSaveState();
    setAutoSaveStatus(`${auto ? "자동 저장됨" : "저장됨"} ${new Date().toTimeString().slice(0, 8)}`, "ok");
    if (!auto) setRunStatus(chip(`${fileName(n, lang)} 저장됨`, "ok"));
    return true;
  }

  // ---------------------------------------------------------------- auto-save
  const LS_AUTOSAVE = "boj-editor:autosave";
  const AUTOSAVE_DELAY_MS = 2000;
  let autoSaveTimer = 0;
  const autoSaveOn = () => $("autosave").checked;

  function setAutoSaveStatus(text, kind) {
    const s = $("autosave-status");
    s.textContent = text;
    s.className = `autosave-status ${kind || ""}`;
  }

  function scheduleAutoSave() {
    clearTimeout(autoSaveTimer);
    if (!autoSaveOn() || !state.problem || !isDirty()) return;
    autoSaveTimer = setTimeout(() => save({ auto: true }), AUTOSAVE_DELAY_MS);
  }

  // Before Run/Judge/switching problems or languages: write pending edits to disk now.
  async function flushAutoSave() {
    if (!autoSaveOn() || !state.problem || !isDirty()) return true;
    return save({ auto: true });
  }

  // ---------------------------------------------------------------- dialog
  const dialog = $("dialog");

  // In-page dialog (window.confirm can freeze embedded browser panels). Resolves true on confirm.
  function showDialog(title, body, confirmLabel, cancelLabel) {
    $("dialog-title").textContent = title;
    $("dialog-body").replaceChildren(...body.filter(Boolean));
    $("dialog-confirm").hidden = !confirmLabel;
    if (confirmLabel) $("dialog-confirm").textContent = confirmLabel;
    $("dialog-cancel").hidden = false;
    $("dialog-cancel").textContent = cancelLabel || (confirmLabel ? "취소" : "닫기");
    if (!dialog.open) dialog.showModal();
    return new Promise((resolve) => {
      const done = (value) => {
        $("dialog-confirm").onclick = $("dialog-cancel").onclick = dialog.oncancel = null;
        resolve(value);
      };
      $("dialog-confirm").onclick = () => { dialog.close(); done(true); };
      $("dialog-cancel").onclick = () => { dialog.close(); done(false); };
      dialog.oncancel = () => done(false);
    });
  }

  function showBusyDialog(title, text) {
    $("dialog-title").textContent = title;
    $("dialog-body").replaceChildren(el("p", { class: "muted", text }));
    $("dialog-confirm").hidden = true;
    $("dialog-cancel").hidden = true;
    dialog.oncancel = (e) => e.preventDefault();
    if (!dialog.open) dialog.showModal();
  }

  // ---------------------------------------------------------------- commit & push
  function gitLog(log) {
    if (!log || !log.length) return null;
    const text = log.map((l) => `$ ${l.cmd}${l.code ? `  (exit ${l.code})` : ""}\n${l.output}`.trim()).join("\n\n");
    return el("details", {}, el("summary", { text: "git 실행 로그" }), el("pre", { text }));
  }

  async function publish() {
    if (state.busy) return;
    if (state.problem && isDirty() && !(await save())) return;
    let st;
    try { st = await api("/api/git/status"); } catch (e) { st = { ok: false, error: e.message }; }
    if (!st.ok) {
      await showDialog("커밋 & 푸시를 할 수 없습니다", [el("p", { class: "bad", text: st.error }), gitLog(st.log)]);
      return;
    }
    const body = st.files.length
      ? [el("p", { text: `커밋할 풀이 파일 ${st.files.length}개:` }), el("ul", {}, ...st.files.map((f) => el("li", { text: f })))]
      : [el("p", { class: "muted", text: "새로 커밋할 풀이 파일이 없습니다. README 문제 목록만 확인합니다." })];
    body.push(
      el("p", { text: "+ README.md (문제 목록 갱신, 바뀐 경우)" }),
      el("p", { class: "muted", text: `git pull --ff-only → README 갱신 → git commit → git push origin HEAD:main (현재 브랜치: ${st.branch})` }));
    if (!(await showDialog("커밋 & 푸시", body, "커밋 & 푸시"))) return;

    showBusyDialog("커밋 & 푸시 진행 중…",
      "git pull, README 갱신(문제 제목 가져오기), commit, push를 실행하고 있습니다. 처음에는 시간이 조금 걸릴 수 있습니다.");
    let r;
    try { r = await api("/api/git/publish", { files: st.files }); } catch (e) { r = { ok: false, error: e.message }; }
    if (r.ok && r.nothing) {
      await showDialog("커밋 & 푸시", [el("p", { class: "ok", text: "커밋할 변경 사항이 없습니다. 이미 최신 상태입니다." }), gitLog(r.log)]);
    } else if (r.ok) {
      setRunStatus(chip(`푸시 완료 ${r.sha.slice(0, 7)}`, "ok"));
      await showDialog("커밋 & 푸시 완료", [
        el("p", { class: "ok", text: `푸시 완료: ${r.sha.slice(0, 7)}${r.message ? ` "${r.message}"` : ""}` }),
        r.files.length ? el("ul", {}, ...r.files.map((f) => el("li", { text: f }))) : null,
        gitLog(r.log),
      ]);
    } else {
      setRunStatus(chip("커밋 & 푸시 실패", "bad"));
      await showDialog("커밋 & 푸시 실패", [
        el("p", { class: "bad", text: r.error }),
        el("p", { class: "muted", text: "아무것도 강제로 덮어쓰거나 버리지 않았습니다. 로그를 확인한 뒤 다시 시도하세요." }),
        gitLog(r.log),
      ]);
    }
  }

  function persistInput() {
    localStorage.setItem(lsInputKey(state.problem), $("stdin").value);
  }

  // ---------------------------------------------------------------- splitter
  // Drag `splitter` to resize: `compute(ev, box)` turns the pointer position (box = the container's
  // rectangle when the drag started) into the value of the CSS variable `cssVar`, kept under `storeKey`.
  function makeSplitter(splitter, container, storeKey, cssVar, compute) {
    const root = document.documentElement;
    const saved = localStorage.getItem(storeKey);
    if (saved) root.style.setProperty(cssVar, saved);
    splitter.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      splitter.setPointerCapture(e.pointerId);
      splitter.classList.add("dragging");
      const box = container.getBoundingClientRect();
      const move = (ev) => {
        root.style.setProperty(cssVar, compute(ev, box));
        editor.refresh();
      };
      const up = () => {
        splitter.classList.remove("dragging");
        splitter.removeEventListener("pointermove", move);
        localStorage.setItem(storeKey, getComputedStyle(root).getPropertyValue(cssVar).trim());
      };
      splitter.addEventListener("pointermove", move);
      splitter.addEventListener("pointerup", up, { once: true });
    });
  }

  // ---------------------------------------------------------------- wiring
  editor.set(state.savedCode);
  cursorToTemplateBody();
  editor.onChange(() => { updateSaveState(); persistDraft(); scheduleAutoSave(); });
  $("autosave").checked = localStorage.getItem(LS_AUTOSAVE) !== "0";
  $("autosave").addEventListener("change", () => {
    localStorage.setItem(LS_AUTOSAVE, autoSaveOn() ? "1" : "0");
    if (autoSaveOn()) scheduleAutoSave();
    else { clearTimeout(autoSaveTimer); setAutoSaveStatus("", ""); }
  });
  $("problem-form").addEventListener("submit", (e) => { e.preventDefault(); loadProblem($("problem").value); });
  $("language").addEventListener("change", onLanguagePicked);
  $("run").addEventListener("click", runCustom);
  $("judge").addEventListener("click", runJudge);
  $("format").addEventListener("click", formatCode);
  $("save").addEventListener("click", () => save());
  $("submit").addEventListener("click", submitSolution);
  $("publish").addEventListener("click", publish);
  $("refresh-samples").addEventListener("click", () => state.problem && loadProblemInfo(state.problem, true));
  $("add-test").addEventListener("click", () => {
    const t = addTest();
    if (t) $("my-tests").lastElementChild.querySelector("textarea").focus();
  });
  $("save-as-test").addEventListener("click", addTestFromInput);
  $("stdin").addEventListener("input", persistInput);
  document.querySelectorAll(".tabs button[data-tab]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.addEventListener("keydown", (e) => {
    // Keys typed inside CodeMirror are handled by its extraKeys.
    if (e.target.closest && e.target.closest(".CodeMirror")) return;
    if (e.shiftKey && e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyF") {
      e.preventDefault();
      formatCode();
      return;
    }
    if (!(e.ctrlKey || e.metaKey)) return;
    if (e.key === "s" || e.key === "S") { e.preventDefault(); save(); }
    else if (e.key === "Enter") {
      e.preventDefault();
      e.shiftKey ? runJudge() : runCustom();
    }
  });
  // No beforeunload prompt: unsaved edits are restored from the localStorage draft,
  // and the prompt can freeze embedded browser panels.
  makeSplitter($("splitter"), $("work"), LS_PANEL, "--panel-h",
    (ev, box) => `${Math.min(Math.max(box.bottom - ev.clientY, 90), box.height - 120)}px`);
  initProblemPane();
  applyLanguageUi();
  updateSaveState();

  loadConfig().then(() => {
    const last = new URLSearchParams(location.search).get("p") || localStorage.getItem(LS_LAST);
    if (last) loadProblem(last);
    else switchLanguage(defaultLang());
  });
})();
