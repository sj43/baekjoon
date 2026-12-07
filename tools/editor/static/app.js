(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const STARTER = "import sys\ninput = sys.stdin.readline\n\n";
  const LS_LAST = "boj-editor:last-problem";
  const LS_PANEL = "boj-editor:panel-height";
  const lsInputKey = (n) => `boj-editor:stdin:${n || "scratch"}`;

  const state = {
    problem: "",       // currently loaded problem number ("" = scratch buffer)
    savedCode: STARTER,
    samples: [],
    busy: false,
  };

  // ---------------------------------------------------------------- editor
  const editor = createEditor($("code"));

  function createEditor(textarea) {
    if (window.CodeMirror) {
      const cm = CodeMirror.fromTextArea(textarea, {
        mode: "python",
        theme: "material-darker",
        lineNumbers: true,
        indentUnit: 4,
        tabSize: 4,
        indentWithTabs: false,
        smartIndent: true,
        matchBrackets: true,
        autoCloseBrackets: true,
        styleActiveLine: true,
        viewportMargin: 50,
        extraKeys: {
          Tab: (c) => c.somethingSelected() ? c.indentSelection("add") : c.replaceSelection("    ", "end"),
          "Shift-Tab": (c) => c.indentSelection("subtract"),
          "Ctrl-/": "toggleComment",
          "Cmd-/": "toggleComment",
          "Ctrl-Enter": () => runCustom(),
          "Cmd-Enter": () => runCustom(),
          "Shift-Ctrl-Enter": () => runJudge(),
          "Shift-Cmd-Enter": () => runJudge(),
          "Ctrl-S": () => save(),
          "Cmd-S": () => save(),
        },
      });
      return {
        get: () => cm.getValue(),
        set: (v) => { cm.setValue(v); cm.clearHistory(); cm.setCursor(cm.lineCount(), 0); },
        onChange: (fn) => cm.on("change", fn),
        focus: () => cm.focus(),
        refresh: () => cm.refresh(),
      };
    }
    // Fallback when the CDN is unreachable: a plain textarea with 4-space tabs.
    textarea.addEventListener("keydown", (e) => {
      if (e.key === "Tab") {
        e.preventDefault();
        const s = textarea.selectionStart;
        textarea.setRangeText("    ", s, textarea.selectionEnd, "end");
        textarea.dispatchEvent(new Event("input"));
      }
    });
    return {
      get: () => textarea.value,
      set: (v) => { textarea.value = v; },
      onChange: (fn) => textarea.addEventListener("input", fn),
      focus: () => textarea.focus(),
      refresh: () => {},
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
      return;
    }
    const dirty = isDirty();
    const name = `${state.problem}.py`;
    s.textContent = dirty ? `● ${name} 수정됨` : state.fileExists ? `${name} 저장됨` : `${name} 새 파일 (저장 전)`;
    s.className = "save-state " + (dirty ? "dirty" : "muted");
    document.title = `${dirty ? "● " : ""}${state.problem}.py - BOJ Python3 Editor`;
  }

  function setRunStatus(content) {
    const box = $("run-status");
    box.replaceChildren(...(Array.isArray(content) ? content : [content]));
  }

  function setBusy(busy, label) {
    state.busy = busy;
    $("run").disabled = busy;
    $("judge").disabled = busy || !state.samples.length;
    if (busy) setRunStatus(el("span", { class: "muted", text: label }));
  }

  function switchTab(name) {
    document.querySelectorAll(".tabs button[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll("[data-tab-body]").forEach((b) => { b.hidden = b.dataset.tabBody !== name; });
  }

  function chip(text, kind) { return el("span", { class: `chip ${kind || ""}`, text }); }

  function resultChips(r) {
    const chips = [];
    if (r.timed_out) chips.push(chip(`시간 초과 (${r.timeout_sec}s)`, "bad"));
    else if (r.output_exceeded) chips.push(chip("출력 초과", "bad"));
    else chips.push(chip(`exit ${r.exit_code}`, r.exit_code === 0 ? "ok" : "bad"));
    chips.push(chip(`${r.elapsed_ms} ms`));
    return chips;
  }

  // ---------------------------------------------------------------- run
  async function runCustom() {
    if (state.busy) return;
    switchTab("io");
    setBusy(true, "실행 중…");
    $("stdout").textContent = "";
    $("stderr-wrap").hidden = true;
    try {
      const r = await api("/api/run", { code: editor.get(), input: $("stdin").value });
      $("stdout").textContent = r.stdout;
      $("stderr").textContent = r.stderr;
      $("stderr-wrap").hidden = !r.stderr;
      setRunStatus(resultChips(r));
    } catch (e) {
      setRunStatus(chip(`오류: ${e.message}`, "bad"));
    } finally {
      setBusy(false);
    }
  }

  async function runJudge() {
    if (state.busy || !state.problem || !state.samples.length) return;
    switchTab("samples");
    setBusy(true, "채점 중…");
    renderSamples();
    try {
      const data = await api("/api/judge", { code: editor.get(), problem: state.problem });
      renderSamples(data.results);
      const all = data.passed === data.total;
      $("judge-summary").replaceChildren(
        el("span", { class: `verdict ${all ? "AC" : "WA"}`, text: all ? "맞았습니다!!" : "틀렸습니다" }),
        ` 예제 ${data.passed} / ${data.total} 통과`);
      setRunStatus(chip(`예제 ${data.passed}/${data.total}`, all ? "ok" : "bad"));
    } catch (e) {
      setRunStatus(chip(`오류: ${e.message}`, "bad"));
    } finally {
      setBusy(false);
    }
  }

  // ---------------------------------------------------------------- samples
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

  function renderSamples(results) {
    const box = $("samples");
    box.replaceChildren();
    $("sample-count").textContent = state.samples.length ? `(${state.samples.length})` : "";
    state.samples.forEach((s, i) => {
      const r = results && results[i];
      const head = el("div", { class: "sample-head" },
        el("span", { class: "title", text: `예제 ${i + 1}` }),
        r ? el("span", { class: `verdict ${r.status}`, text: r.verdict }) : null,
        r ? chip(`${r.elapsed_ms} ms`) : null,
        el("span", { class: "spacer" }),
        el("button", {
          class: "small", text: "입력에 넣기", title: "이 예제 입력을 입력 탭에 복사",
          onclick: () => { $("stdin").value = s.input; persistInput(); switchTab("io"); },
        }));
      const grid = el("div", { class: "sample-grid" },
        el("div", {}, el("div", { class: "field-label", text: "입력" }), el("pre", { text: s.input })),
        el("div", {}, el("div", { class: "field-label", text: "기대 출력" }), el("pre", { text: s.output })));
      if (r && r.status !== "AC") {
        grid.append(el("div", {}, el("div", { class: "field-label err", text: "실제 출력" }), diffPre(r.stdout, s.output)));
        if (r.stderr) grid.append(el("div", {}, el("div", { class: "field-label err", text: "stderr" }), el("pre", { class: "err", text: r.stderr })));
      }
      box.append(el("div", { class: `sample ${r ? r.status : ""}` }, head, grid));
    });
  }

  async function loadSamples(n, refresh) {
    state.samples = [];
    renderSamples();
    $("judge").disabled = true;
    $("refresh-samples").hidden = false;
    $("judge-summary").textContent = "예제 불러오는 중…";
    try {
      const p = await api(`/api/problem/${n}${refresh ? "?refresh=1" : ""}`);
      if (n !== state.problem) return;
      if (p.title) {
        $("problem-link").textContent = `${n}번: ${p.title}`;
        document.title = `${n}번: ${p.title}`;
      }
      $("problem-limits").textContent = [p.time_limit && `시간 ${p.time_limit}`, p.memory_limit && `메모리 ${p.memory_limit}`]
        .filter(Boolean).join(" · ");
      state.samples = p.samples || [];
      renderSamples();
      $("judge-summary").textContent = p.error
        ? `${p.error} (입력 탭에서 직접 입력해 실행할 수 있습니다)`
        : state.samples.length ? `예제 ${state.samples.length}개${p.cached ? " (캐시)" : ""} — Ctrl+Shift+Enter로 채점` : "예제가 없습니다.";
      if (state.samples.length && !$("stdin").value) {
        $("stdin").value = state.samples[0].input;
      }
    } catch (e) {
      $("judge-summary").textContent = `예제를 불러오지 못했습니다: ${e.message}`;
    } finally {
      setBusy(state.busy);
      updateSaveState();
    }
  }

  // ---------------------------------------------------------------- problems & saving
  async function loadProblem(n) {
    n = String(n || "").trim();
    if (!/^[1-9][0-9]{0,5}$/.test(n)) {
      alert("문제 번호를 정확히 입력하세요.");
      return;
    }
    if (n === state.problem && !isDirty()) { loadSamples(n); return; }
    if (isDirty() && !confirm("저장하지 않은 변경 사항이 있습니다. 버리고 다른 문제를 열까요?")) {
      $("problem").value = state.problem;
      return;
    }
    let sol;
    try {
      sol = await api(`/api/solution/${n}`);
    } catch (e) {
      alert(`불러오기 실패: ${e.message}`);
      return;
    }
    state.problem = n;
    state.fileExists = sol.exists;
    state.savedCode = sol.code;
    editor.set(sol.code);
    localStorage.setItem(LS_LAST, n);
    $("problem").value = n;
    $("save").disabled = false;
    const link = $("problem-link");
    link.href = `https://www.acmicpc.net/problem/${n}`;
    link.textContent = `${n}번 문제 보기`;
    link.hidden = false;
    $("problem-limits").textContent = "";
    $("stdin").value = localStorage.getItem(lsInputKey(n)) || "";
    $("stdout").textContent = "";
    $("stderr-wrap").hidden = true;
    setRunStatus(sol.exists ? chip(`${n}.py 열림`) : chip(`새 파일 ${n}.py`, "warn"));
    updateSaveState();
    editor.focus();
    loadSamples(n);
  }

  async function save() {
    if (!state.problem) {
      alert("먼저 문제 번호를 불러오세요. 저장 위치: <문제번호>.py");
      return;
    }
    const code = editor.get();
    try {
      await api(`/api/solution/${state.problem}`, { code });
      state.savedCode = code;
      state.fileExists = true;
      updateSaveState();
      setRunStatus(chip(`${state.problem}.py 저장됨`, "ok"));
    } catch (e) {
      setRunStatus(chip(`저장 실패: ${e.message}`, "bad"));
    }
  }

  function persistInput() {
    localStorage.setItem(lsInputKey(state.problem), $("stdin").value);
  }

  // ---------------------------------------------------------------- splitter
  function initSplitter() {
    const splitter = $("splitter");
    const saved = localStorage.getItem(LS_PANEL);
    if (saved) document.documentElement.style.setProperty("--panel-h", saved);
    splitter.addEventListener("pointerdown", (e) => {
      splitter.setPointerCapture(e.pointerId);
      splitter.classList.add("dragging");
      const layout = $("layout").getBoundingClientRect();
      const move = (ev) => {
        const h = Math.min(Math.max(layout.bottom - ev.clientY, 90), layout.height - 120);
        document.documentElement.style.setProperty("--panel-h", `${h}px`);
        editor.refresh();
      };
      const up = () => {
        splitter.classList.remove("dragging");
        splitter.removeEventListener("pointermove", move);
        localStorage.setItem(LS_PANEL, getComputedStyle(document.documentElement).getPropertyValue("--panel-h").trim());
      };
      splitter.addEventListener("pointermove", move);
      splitter.addEventListener("pointerup", up, { once: true });
    });
  }

  // ---------------------------------------------------------------- wiring
  editor.set(STARTER);
  editor.onChange(updateSaveState);
  $("problem-form").addEventListener("submit", (e) => { e.preventDefault(); loadProblem($("problem").value); });
  $("run").addEventListener("click", runCustom);
  $("judge").addEventListener("click", runJudge);
  $("save").addEventListener("click", save);
  $("refresh-samples").addEventListener("click", () => state.problem && loadSamples(state.problem, true));
  $("stdin").addEventListener("input", persistInput);
  document.querySelectorAll(".tabs button[data-tab]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.addEventListener("keydown", (e) => {
    // Keys typed inside CodeMirror are handled by its extraKeys.
    if (!(e.ctrlKey || e.metaKey) || (e.target.closest && e.target.closest(".CodeMirror"))) return;
    if (e.key === "s" || e.key === "S") { e.preventDefault(); save(); }
    else if (e.key === "Enter") {
      e.preventDefault();
      e.shiftKey ? runJudge() : runCustom();
    }
  });
  window.addEventListener("beforeunload", (e) => {
    if (state.problem && isDirty()) { e.preventDefault(); e.returnValue = ""; }
  });
  initSplitter();
  updateSaveState();

  api("/api/config").then((c) => {
    $("footer").textContent = `Python ${c.python_version} · 시간 제한 ${c.timeout}s · 저장 위치 ${c.root}`;
    $("footer").title = c.python;
  }).catch(() => {});

  const last = new URLSearchParams(location.search).get("p") || localStorage.getItem(LS_LAST);
  if (last) loadProblem(last);
})();
