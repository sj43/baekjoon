(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const STARTER = "import sys\n\n\ndef main():\n    read = sys.stdin.readline\n    write = sys.stdout.write\n    \n\n\nmain()\n";
  const LS_LAST = "boj-editor:last-problem";
  const LS_PANEL = "boj-editor:panel-height";
  const lsInputKey = (n) => `boj-editor:stdin:${n || "scratch"}`;
  const lsDraftKey = (n) => `boj-editor:draft:${n}`;
  const TAB_WIDTH = 4;

  const state = {
    problem: "",       // currently loaded problem number ("" = scratch buffer)
    savedCode: STARTER,
    samples: [],
    busy: false,
  };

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
      // Pasted/dropped text: convert indentation tabs before they reach the buffer.
      cm.on("beforeChange", (c, change) => {
        if ((change.origin !== "paste" && change.origin !== "drop") || !change.update) return;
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
      setCursor: (line, ch) => {
        const lines = textarea.value.split("\n");
        const pos = lines.slice(0, line).reduce((n, l) => n + l.length + 1, 0) + ch;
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

  let noticeTimer = 0;
  function notify(message) {
    const n = $("notice");
    n.textContent = message;
    n.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { n.hidden = true; }, 5000);
  }

  // Called before Run/Judge/Save so hidden tabs can never cause a TabError.
  function fixIndentTabs(action) {
    const fixed = editor.detabIndent();
    if (fixed) notify(`${action} 전에 들여쓰기 탭 ${fixed}줄을 공백 ${TAB_WIDTH}칸으로 바꿨습니다.`);
  }

  // Unsaved edits survive a page reload.
  let draftTimer = 0;
  function persistDraft() {
    clearTimeout(draftTimer);
    draftTimer = setTimeout(() => {
      if (!state.problem) return;
      if (isDirty()) localStorage.setItem(lsDraftKey(state.problem), editor.get());
      else localStorage.removeItem(lsDraftKey(state.problem));
    }, 300);
  }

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
    fixIndentTabs("실행");
    await flushAutoSave();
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
    fixIndentTabs("채점");
    await flushAutoSave();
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
    if (n !== state.problem) await flushAutoSave();
    if (isDirty()) {
      if (!confirm("저장하지 않은 변경 사항이 있습니다. 버리고 다른 문제를 열까요?")) {
        $("problem").value = state.problem;
        return;
      }
      if (state.problem) localStorage.removeItem(lsDraftKey(state.problem));
    }
    let sol;
    try {
      sol = await api(`/api/solution/${n}`);
    } catch (e) {
      alert(`불러오기 실패: ${e.message}`);
      return;
    }
    const draft = localStorage.getItem(lsDraftKey(n));
    const restored = draft !== null && draft !== sol.code;
    const converted = detabText(restored ? draft : sol.code);
    state.problem = n;
    state.fileExists = sol.exists;
    state.savedCode = sol.code;
    editor.set(converted.text);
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
    const notes = [];
    if (restored) notes.push("저장하지 않은 초안을 복원했습니다.");
    if (converted.lines) notes.push(`들여쓰기 탭 ${converted.lines}줄을 공백 ${TAB_WIDTH}칸으로 바꿨습니다 (저장 시 반영).`);
    if (notes.length) notify(notes.join(" "));
    updateSaveState();
    editor.focus();
    if (!sol.exists && !restored) cursorToTemplateBody();
    loadSamples(n);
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
      if (!opts.auto) alert("먼저 문제 번호를 불러오세요. 저장 위치: <문제번호>.py");
      return Promise.resolve(false);
    }
    clearTimeout(autoSaveTimer);
    saveQueue = saveQueue.then(() => doSave(opts), () => doSave(opts));
    return saveQueue;
  }

  async function doSave({ auto = false } = {}) {
    const n = state.problem;
    if (!n || n !== state.problem) return false;
    if (auto && !isDirty()) return true;
    fixIndentTabs(auto ? "자동 저장" : "저장");
    const code = editor.get();
    if (auto) setAutoSaveStatus("저장 중…", "muted");
    try {
      await api(`/api/solution/${n}`, { code });
    } catch (e) {
      // The server writes atomically, so a failed save leaves the file as it was.
      setAutoSaveStatus(`저장 실패: ${e.message}`, "bad");
      if (!auto) setRunStatus(chip(`저장 실패: ${e.message}`, "bad"));
      return false;
    }
    if (n !== state.problem) return true;
    state.savedCode = code;
    state.fileExists = true;
    if (!isDirty()) localStorage.removeItem(lsDraftKey(n));
    updateSaveState();
    setAutoSaveStatus(`${auto ? "자동 저장됨" : "저장됨"} ${new Date().toTimeString().slice(0, 8)}`, "ok");
    if (!auto) setRunStatus(chip(`${n}.py 저장됨`, "ok"));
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

  // Before Run/Judge/switching problems: write pending edits to disk now.
  async function flushAutoSave() {
    if (!autoSaveOn() || !state.problem || !isDirty()) return true;
    return save({ auto: true });
  }

  // ---------------------------------------------------------------- commit & push
  const gitDialog = $("git-dialog");

  // In-page dialog (window.confirm can freeze embedded browser panels).
  function showGitDialog(title, body, confirmLabel) {
    $("git-title").textContent = title;
    $("git-body").replaceChildren(...body);
    $("git-confirm").hidden = !confirmLabel;
    if (confirmLabel) $("git-confirm").textContent = confirmLabel;
    $("git-cancel").hidden = false;
    $("git-cancel").textContent = confirmLabel ? "취소" : "닫기";
    if (!gitDialog.open) gitDialog.showModal();
    return new Promise((resolve) => {
      const done = (value) => {
        $("git-confirm").onclick = $("git-cancel").onclick = gitDialog.oncancel = null;
        resolve(value);
      };
      $("git-confirm").onclick = () => done(true);
      $("git-cancel").onclick = () => { gitDialog.close(); done(false); };
      gitDialog.oncancel = () => done(false);
    });
  }

  function showGitBusy(text) {
    $("git-title").textContent = "커밋 & 푸시 진행 중…";
    $("git-body").replaceChildren(el("p", { class: "muted", text }));
    $("git-confirm").hidden = true;
    $("git-cancel").hidden = true;
    gitDialog.oncancel = (e) => e.preventDefault();
  }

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
      await showGitDialog("커밋 & 푸시를 할 수 없습니다", [el("p", { class: "bad", text: st.error }), gitLog(st.log)]);
      return;
    }
    const body = st.files.length
      ? [el("p", { text: `커밋할 풀이 파일 ${st.files.length}개:` }), el("ul", {}, ...st.files.map((f) => el("li", { text: f })))]
      : [el("p", { class: "muted", text: "새로 커밋할 풀이 파일이 없습니다. README 문제 목록만 확인합니다." })];
    body.push(
      el("p", { text: "+ README.md (문제 목록 갱신, 바뀐 경우)" }),
      el("p", { class: "muted", text: `git pull --ff-only → README 갱신 → git commit → git push origin HEAD:main (현재 브랜치: ${st.branch})` }));
    if (!(await showGitDialog("커밋 & 푸시", body, "커밋 & 푸시"))) return;

    showGitBusy("git pull, README 갱신(문제 제목 가져오기), commit, push를 실행하고 있습니다. 처음에는 시간이 조금 걸릴 수 있습니다.");
    let r;
    try { r = await api("/api/git/publish", { files: st.files }); } catch (e) { r = { ok: false, error: e.message }; }
    if (r.ok && r.nothing) {
      await showGitDialog("커밋 & 푸시", [el("p", { class: "ok", text: "커밋할 변경 사항이 없습니다. 이미 최신 상태입니다." }), gitLog(r.log)]);
    } else if (r.ok) {
      setRunStatus(chip(`푸시 완료 ${r.sha.slice(0, 7)}`, "ok"));
      await showGitDialog("커밋 & 푸시 완료", [
        el("p", { class: "ok", text: `푸시 완료: ${r.sha.slice(0, 7)}${r.message ? ` "${r.message}"` : ""}` }),
        r.files.length ? el("ul", {}, ...r.files.map((f) => el("li", { text: f }))) : null,
        gitLog(r.log),
      ]);
    } else {
      setRunStatus(chip("커밋 & 푸시 실패", "bad"));
      await showGitDialog("커밋 & 푸시 실패", [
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
  cursorToTemplateBody();
  editor.onChange(() => { updateSaveState(); persistDraft(); scheduleAutoSave(); });
  $("autosave").checked = localStorage.getItem(LS_AUTOSAVE) !== "0";
  $("autosave").addEventListener("change", () => {
    localStorage.setItem(LS_AUTOSAVE, autoSaveOn() ? "1" : "0");
    if (autoSaveOn()) scheduleAutoSave();
    else { clearTimeout(autoSaveTimer); setAutoSaveStatus("", ""); }
  });
  $("problem-form").addEventListener("submit", (e) => { e.preventDefault(); loadProblem($("problem").value); });
  $("run").addEventListener("click", runCustom);
  $("judge").addEventListener("click", runJudge);
  $("save").addEventListener("click", () => save());
  $("publish").addEventListener("click", publish);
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
  // No beforeunload prompt: unsaved edits are restored from the localStorage draft,
  // and the prompt can freeze embedded browser panels.
  initSplitter();
  updateSaveState();

  api("/api/config").then((c) => {
    $("footer").textContent = `Python ${c.python_version} · 시간 제한 ${c.timeout}s · 저장 위치 ${c.root}`;
    $("footer").title = c.python;
  }).catch(() => {});

  const last = new URLSearchParams(location.search).get("p") || localStorage.getItem(LS_LAST);
  if (last) loadProblem(last);
})();
