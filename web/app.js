/* EchoUS Frontend Logic — XSS-Safe, Real MediaRecorder -> /api/assess, Dual Mode (Edit-Distance & GOP), DeepSeek-Harness Client */

const SAMPLES = [
  `Can you write a better letter to him?\nShe was able to get some water at the party.\nI think three people need to go to the store for a cup of coffee.`,
  `I think three people walked through the park.\nThis weather is much better than yesterday.`,
  `After revising my draft, I realized that clarity matters more than fancy words.\nI want to practice reading it aloud until it sounds natural.`
];

const PROMPT_PRESETS = {
  balanced: `你是我的美式英语发音私教。请只根据本地音素比对/GOP结果和我的常犯错误本讲解：\n1. 用通俗中文讲清舌位、唇形、清浊和送气动作；\n2. 优先指出我错题本里反复出现的问题；\n3. 每次给出 1 个立即可练的小技巧，不要说教。`,
  strict: `你是严格的美音正音考官。请直接指出每一个不地道的地方（包括未弱读的功能词、未发闪音的 Flap-T 和卷舌不足），给出精准口腔部位修正方案。`,
  warm: `你是温和鼓励型的美音陪伴教练。先肯定我读得自然的部分（尤其是弱读和闪音），再用轻松易懂的比喻讲解 1–2 个最值得优先改进的音。`,
  concise: `只用极简要点回复，每次不超过 3 行：每条写「错音 → 怎么摆舌头 → 对比词」，不要寒暄。`
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderSafeMarkdown(raw) {
  const safe = escapeHtml(raw);
  const lines = safe.split("\n").map(line => {
    if (line.startsWith("&gt; ")) {
      return `<div class="md-quote">${line.slice(5)}</div>`;
    }
    return line;
  });
  return lines
    .join("\n")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, '<code class="md-code">$1</code>');
}

function loadSavedApi() {
  try {
    return JSON.parse(localStorage.getItem("echous_api") || "null") || {
      provider: "openai",
      base_url: "https://api.openai.com/v1",
      model: "gpt-4o-mini",
      api_key: ""
    };
  } catch {
    return { provider: "openai", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini", api_key: "" };
  }
}

const state = {
  sentences: [],
  parsedCache: {},
  currentIdx: 0,
  showIpa: true,
  showHints: true,
  liquidGlass: true,
  flapPolicy: "both",
  scoringMode: localStorage.getItem("echous_scoring_mode") || "edit_distance", // "edit_distance" | "gop"
  isRecording: false,
  mediaRecorder: null,
  audioChunks: [],
  lastResult: null,
  loggedInAttempt: new Set(),
  selectedWordIdx: 0,
  resultSubTab: "latest",
  customPrompt: localStorage.getItem("echous_prompt") || PROMPT_PRESETS.balanced,
  apiConfig: loadSavedApi(),
  ctxEnabled: { draft: true, result: true, mistakes: true, settings: true },
  mistakes: [],
  sessions: [],
  activeSessionId: "sess_default",
  activeMessages: [],
};

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove("show"), 2000);
}

async function apiPost(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {})
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function switchTab(tab) {
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  $(`view-${tab}`).classList.add("active");
  document.querySelector(`.tab-btn[data-tab="${tab}"]`).classList.add("active");
  if (tab === "practice") renderPractice();
  if (tab === "result") { renderResult(); renderMistakes(); }
  if (tab === "chat") renderChatView();
}

document.querySelectorAll(".tab-btn").forEach(btn => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
$("frameToggle").addEventListener("click", () => document.body.classList.toggle("frameless"));

function splitSentences(text) {
  return text.split(/(?<=[.!?])\s+|\n+/).map(s => s.trim()).filter(Boolean);
}

async function parseSentenceBackend(sentence) {
  if (state.parsedCache[sentence]) return state.parsedCache[sentence];
  try {
    const data = await apiPost("/api/parse", { text: sentence });
    state.parsedCache[sentence] = data.words;
    return data.words;
  } catch {
    return null;
  }
}

function refreshSentences() {
  const text = $("draftInput").value;
  state.sentences = splitSentences(text);
  if (state.currentIdx >= state.sentences.length) state.currentIdx = 0;
  const wordCount = text.trim() ? text.trim().split(/\s+/).length : 0;
  $("wordCountBadge").textContent = `${wordCount} 词 · ${state.sentences.length} 句`;

  const list = $("sentenceList");
  list.innerHTML = "";
  state.sentences.forEach((s, idx) => {
    const div = document.createElement("div");
    const wc = s.split(/\s+/).length;
    div.className = "sent-item" + (idx === state.currentIdx ? " selected" : "");
    const warnHtml = wc > 25 ? `<span style="color:var(--warn)">偏长(${wc}词)</span>` : `<span>${wc} 词</span>`;
    div.innerHTML = `<div class="sent-num"><span>句子 ${idx + 1}</span>${warnHtml}</div><div class="sent-text">${escapeHtml(s)}</div>`;
    div.addEventListener("click", () => { state.currentIdx = idx; refreshSentences(); });
    list.appendChild(div);
  });
}

$("draftInput").addEventListener("input", refreshSentences);
document.querySelectorAll(".chip[data-sample]").forEach(btn => {
  btn.addEventListener("click", () => {
    $("draftInput").value = SAMPLES[Number(btn.dataset.sample)];
    state.currentIdx = 0;
    refreshSentences();
    showToast("已载入示例定稿");
  });
});
$("pasteBtn").addEventListener("click", async () => {
  try {
    const clip = await navigator.clipboard.readText();
    if (clip) { $("draftInput").value = clip; state.currentIdx = 0; refreshSentences(); showToast("已粘贴剪贴板"); }
  } catch { showToast("请在文本框内按 Ctrl+V 粘贴"); }
});
$("startPracticeBtn").addEventListener("click", () => {
  if (!state.sentences.length) return showToast("请先粘贴英文定稿");
  switchTab("practice");
});

async function renderPractice() {
  syncScoringModeUI();
  const sent = state.sentences[state.currentIdx] || "";
  $("practiceCounter").textContent = `第 ${state.currentIdx + 1} / ${state.sentences.length} 句 · 跟读模式`;
  $("prevSentBtn").disabled = state.currentIdx <= 0;
  $("nextSentBtn").disabled = state.currentIdx >= state.sentences.length - 1;

  const wrap = $("readingWords");
  const words = await parseSentenceBackend(sent);
  wrap.innerHTML = "";
  if (!words) {
    wrap.innerHTML = `<div style="font-size:13px;color:var(--err);">本地解析服务暂不可用</div>`;
    return;
  }
  words.forEach(w => {
    const el = document.createElement("div");
    let cls = "r-word";
    if (state.showHints) {
      if (w.has_flap_t) cls += " hint-flap";
      else if (w.is_function_word) cls += " hint-weak";
    }
    el.className = cls;
    el.innerHTML = `<span class="w-txt">${escapeHtml(w.word)}</span>${state.showIpa ? `<span class="w-ipa">/${escapeHtml(w.ipa)}/</span>` : ""}`;
    wrap.appendChild(el);
  });
}

$("prevSentBtn").addEventListener("click", () => { if (state.currentIdx > 0) { state.currentIdx--; renderPractice(); } });
$("nextSentBtn").addEventListener("click", () => { if (state.currentIdx < state.sentences.length - 1) { state.currentIdx++; renderPractice(); } });
$("toggleIpaBtn").addEventListener("click", () => {
  state.showIpa = !state.showIpa;
  $("toggleIpaBtn").textContent = state.showIpa ? "隐藏音标" : "显示音标";
  $("swIpa").classList.toggle("on", state.showIpa);
  renderPractice();
});

// === DUAL SCORING MODE (Edit-Distance vs GOP) ===
function syncScoringModeUI() {
  ["scoringModeSeg", "scoringModeSegSettings"].forEach(id => {
    const seg = $(id);
    if (!seg) return;
    seg.querySelectorAll("button").forEach(b => b.classList.toggle("active", b.dataset.mode === state.scoringMode));
  });
}

["scoringModeSeg", "scoringModeSegSettings"].forEach(id => {
  const seg = $(id);
  if (!seg) return;
  seg.querySelectorAll("button").forEach(btn => {
    btn.addEventListener("click", () => {
      state.scoringMode = btn.dataset.mode;
      localStorage.setItem("echous_scoring_mode", state.scoringMode);
      syncScoringModeUI();
      showToast(state.scoringMode === "gop" ? "已切换：GOP 逐音素打分 (0-100)" : "已切换：编辑距离音素对齐");
    });
  });
});

// === REAL MICROPHONE RECORDING + /api/assess ===
async function runAssessment(payload) {
  $("micHint").textContent = state.scoringMode === "gop"
    ? "本地 Wav2Vec2 正在做 CTC 强制对齐与 GOP 打分…"
    : "本地 Wav2Vec2 正在识别音素并对齐…";
  try {
    const data = await apiPost("/api/assess", {
      ...payload,
      flap_policy: state.flapPolicy,
      scoring_mode: state.scoringMode,
    });
    state.lastResult = data.result;
    state.mistakes = data.mistakes || state.mistakes;
    state.loggedInAttempt = new Set();
    state.selectedWordIdx = Math.max(0, state.lastResult.words.findIndex(w => w.status === "err"));
    $("micHint").textContent = "点击开始真麦克风朗读";
    switchTab("result");
    showToast(`本地评估完成：${state.lastResult.score}${state.scoringMode === "gop" ? "分" : "%"}`);
  } catch (err) {
    $("micHint").textContent = "点击开始真麦克风朗读";
    showToast("评估失败：" + err.message);
  }
}

$("micBtn").addEventListener("click", async () => {
  if (!state.isRecording) {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.audioChunks = [];
      const mr = new MediaRecorder(stream);
      state.mediaRecorder = mr;
      mr.ondataavailable = (e) => { if (e.data.size > 0) state.audioChunks.push(e.data); };
      mr.onstop = async () => {
        stream.getTracks().forEach(t => t.stop());
        const blob = new Blob(state.audioChunks, { type: mr.mimeType || "audio/webm" });
        const reader = new FileReader();
        reader.onloadend = () => {
          const b64 = String(reader.result).split(",")[1] || "";
          const ext = (mr.mimeType || "").includes("wav") ? "wav" : "webm";
          const sent = state.sentences[state.currentIdx] || "";
          runAssessment({ text: sent, audio_b64: b64, audio_ext: ext });
        };
        reader.readAsDataURL(blob);
      };
      mr.start();
      state.isRecording = true;
      $("micBtn").classList.add("recording");
      $("recorderBox").classList.add("recording");
      $("micBtn").textContent = "⏹";
      $("micHint").textContent = "正在真麦克风收音… 读完再次点击结束";
    } catch (err) {
      showToast("无法打开麦克风：" + err.message);
    }
  } else {
    state.isRecording = false;
    $("micBtn").classList.remove("recording");
    $("recorderBox").classList.remove("recording");
    $("micBtn").textContent = "🎙️";
    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
      state.mediaRecorder.stop();
    }
  }
});

$("simGoodBtn").addEventListener("click", () => {
  runAssessment({ demo_audio: "sent_good", text: "Can you write a better letter to him?" });
});
$("simErrBtn").addEventListener("click", () => {
  runAssessment({ demo_audio: "err_think_sink", text: "think" });
});

// === RESULTS & SERVER-PERSISTED MISTAKES ===
$("resultSubSeg").querySelectorAll("button").forEach(btn => {
  btn.addEventListener("click", () => {
    $("resultSubSeg").querySelectorAll("button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    state.resultSubTab = btn.dataset.sub;
    $("sub-latest").style.display = state.resultSubTab === "latest" ? "block" : "none";
    $("sub-mistakes").style.display = state.resultSubTab === "mistakes" ? "block" : "none";
    if (state.resultSubTab === "mistakes") renderMistakes();
  });
});

async function recordMistakeServer(pattern, title, exampleWord, attemptKey) {
  if (attemptKey && state.loggedInAttempt.has(attemptKey)) {
    return showToast("本次录音已记录过该词");
  }
  try {
    const data = await apiPost("/api/mistakes/add", { pattern, title, example_word: exampleWord });
    if (attemptKey) state.loggedInAttempt.add(attemptKey);
    state.mistakes = data.mistakes;
    renderMistakes();
    renderResult();
    showToast(`已持久化记入错题本：${pattern}`);
  } catch (err) {
    showToast("保存错题失败：" + err.message);
  }
}

async function markMasteredServer(id) {
  try {
    const data = await apiPost("/api/mistakes/master", { mistake_id: id });
    state.mistakes = data.mistakes;
    renderMistakes();
    showToast("已标记掌握并移出错题本");
  } catch (err) {
    showToast("操作失败：" + err.message);
  }
}

function renderMistakes() {
  $("mistakeCountSeg").textContent = state.mistakes.length;
  $("mistakeTabBadge").textContent = state.mistakes.length;
  $("mistakeTabBadge").style.display = state.mistakes.length ? "inline-block" : "none";
  const list = $("mistakeList");
  list.innerHTML = "";
  if (!state.mistakes.length) {
    list.innerHTML = `<div class="card" style="text-align:center;color:var(--ink-muted);font-size:13px;">当前没有待攻克的常犯错误！</div>`;
    return;
  }
  state.mistakes.forEach(m => {
    const card = document.createElement("div");
    card.className = "mistake-card";
    const exHtml = (m.examples || []).map(e => `<span class="ex-pill">${escapeHtml(e)}</span>`).join("");
    card.innerHTML = `
      <div class="mistake-top">
        <span class="mistake-pattern">${escapeHtml(m.pattern)}</span>
        <span class="mistake-count">累计 ${Number(m.count || 0)} 次</span>
      </div>
      <div class="mistake-title">${escapeHtml(m.title)}</div>
      <div class="mistake-examples">${exHtml}</div>
      <div class="mistake-foot">
        <span>最近：${escapeHtml(m.lastSeen || "")}</span>
        <div style="display:flex;gap:6px;">
          <button class="btn-ghost js-ask-mistake" style="padding:4px 8px;font-size:11px;">问 AI 怎么改</button>
          <button class="btn-ghost js-master-mistake" style="padding:4px 8px;font-size:11px;color:var(--ok);">✓ 已掌握</button>
        </div>
      </div>
    `;
    card.querySelector(".js-ask-mistake").addEventListener("click", () => {
      switchTab("chat");
      sendUserMessage(`我错题本里的「${m.pattern}」（${m.title}，例词：${(m.examples || []).join(" / ")}）已经错 ${m.count} 次了，教我怎么练`);
    });
    card.querySelector(".js-master-mistake").addEventListener("click", () => markMasteredServer(m.id));
    list.appendChild(card);
  });
}

$("drillMistakesBtn").addEventListener("click", () => {
  switchTab("chat");
  sendUserMessage("针对我错题本里最常犯的 2 个音，出 3 句顺口溜练习");
});
$("askAiFromResultBtn").addEventListener("click", () => {
  switchTab("chat");
  sendUserMessage("请调用 read_latest_result 读取我刚才的真实评估结果，逐项讲解怎么改善口型和舌位");
});

function renderResult() {
  const r = state.lastResult;
  if (!r) {
    $("scoreRing").style.setProperty("--pct", 0);
    $("scoreNum").textContent = "--";
    $("scoreHeadline").textContent = "还没有真实录音评估";
    $("scoreSummary").textContent = "去「跟读」页点击麦克风朗读，或点下方「实测音频」按钮用本地 Wav2Vec2 跑一次！";
    $("statBadges").innerHTML = "";
    $("resWords").innerHTML = "";
    $("wordDetail").innerHTML = `<div class="wd-note" style="color:var(--ink-muted);">评估结果将显示在这里（支持编辑距离对齐 & GOP 逐音素打分）。</div>`;
    $("coachList").innerHTML = "";
    $("payloadBox").textContent = "";
    $("payloadLen").textContent = "0";
    return;
  }

  $("scoreRing").style.setProperty("--pct", Number(r.score || 0));
  $("scoreNum").textContent = r.mode === "gop" ? `${r.score}分` : `${r.score}%`;
  $("scoreHeadline").textContent = r.headline || "";
  $("scoreSummary").textContent = r.summary || "";
  $("statBadges").innerHTML = (r.badges || []).map(b => `<span class="badge ${escapeHtml(b.cls)}">${escapeHtml(b.text)}</span>`).join("");

  const rw = $("resWords");
  rw.innerHTML = "";
  (r.words || []).forEach((w, idx) => {
    const el = document.createElement("div");
    el.className = `res-word st-${escapeHtml(w.status)}` + (idx === state.selectedWordIdx ? " selected" : "");
    el.innerHTML = `<span>${escapeHtml(w.word)}</span><span class="sub-tag">${escapeHtml(w.sub)}</span>`;
    el.addEventListener("click", () => { state.selectedWordIdx = idx; renderResult(); });
    rw.appendChild(el);
  });

  const cur = (r.words || [])[state.selectedWordIdx];
  if (cur) {
    const attemptKey = `${state.selectedWordIdx}:${cur.word}:${cur.pattern || ""}`;
    const alreadyLogged = state.loggedInAttempt.has(attemptKey);
    const canLog = Boolean(cur.pattern);
    const gopBarHtml = (cur.phones && cur.phones.length)
      ? `<div class="gop-phone-row">${cur.phones.map(p =>
          `<div class="gop-pill ${escapeHtml(p.status)}" title="声学最像 /${escapeHtml(p.competitor)}/ (${p.start}s-${p.end}s)">
            <span class="gp-ipa">/${escapeHtml(p.ipa)}/</span>
            <span class="gp-sc">${p.score}分</span>
          </div>`
        ).join("")}</div>`
      : "";

    $("wordDetail").innerHTML = `
      <div class="wd-top">
        <span class="wd-word">${escapeHtml(cur.word)}</span>
        <span class="badge ${escapeHtml(cur.status)}">${escapeHtml(cur.sub)}</span>
      </div>
      <div class="wd-ipa-row"><span>目标：/${escapeHtml(cur.target)}/</span><span>识别：/${escapeHtml(cur.rec)}/</span></div>
      ${gopBarHtml}
      <div class="wd-note">${escapeHtml(cur.note)}</div>
      <div class="wd-actions">
        ${canLog ? `<button class="btn-ghost" id="logMistakeBtn" ${alreadyLogged ? "disabled" : ""}>${alreadyLogged ? "✓ 本次已记入" : "📌 记入错题本 (+1)"}</button>` : ""}
        <button class="btn-ghost" id="askWordAiBtn">💬 问 AI 怎么读</button>
      </div>
    `;
    if (canLog && !alreadyLogged) {
      $("logMistakeBtn").addEventListener("click", () => recordMistakeServer(cur.pattern, cur.pTitle, cur.word, attemptKey));
    }
    $("askWordAiBtn").addEventListener("click", () => {
      switchTab("chat");
      sendUserMessage(`请教我怎么把「${cur.word}」读地道（目标 /${cur.target}/，本地模型识别为 /${cur.rec}/）`);
    });
  }

  $("coachList").innerHTML = (r.coach || []).map(c =>
    `<div class="coach-item ${escapeHtml(c.type)}"><div class="coach-title">${escapeHtml(c.title)}</div><div class="coach-body">${escapeHtml(c.body)}</div></div>`
  ).join("");
  $("payloadBox").textContent = r.payload || "";
  $("payloadLen").textContent = String((r.payload || "").length);
}

$("togglePayloadBtn").addEventListener("click", () => {
  const box = $("payloadBox");
  const open = box.style.display === "none";
  box.style.display = open ? "block" : "none";
  $("payloadArrow").textContent = open ? "收起 ▴" : "展开 ▾";
});

// === ECHOUS AGENT HARNESS CLIENT ===
function collectAppCtx() {
  return {
    custom_prompt: state.customPrompt,
    sentences: state.sentences,
    current_index: state.currentIdx,
    flap_policy: state.flapPolicy,
    scoring_mode: state.scoringMode,
    show_ipa: state.showIpa,
    show_hints: state.showHints,
    ctx_enabled: state.ctxEnabled,
  };
}

function updateApiBadges() {
  const hasKey = Boolean(state.apiConfig.api_key && state.apiConfig.api_key.trim());
  const badge = $("apiBadge");
  if (hasKey) {
    badge.className = "badge ok";
    badge.textContent = `已接真 AI · ${state.apiConfig.model}`;
    $("apiStatusInline").textContent = `🟢 Harness (${state.apiConfig.model}) · 工具权限`;
  } else {
    badge.className = "badge warn";
    badge.textContent = "未填 Key · 离线演示";
    $("apiStatusInline").textContent = "⚙️ 离线演示（真实调用 7 个 App 工具）";
  }
}

async function loadSessionFromServer(sessionId) {
  try {
    const data = await apiPost("/api/agent/session/load", { session_id: sessionId || "" });
    state.activeSessionId = data.session_id;
    state.sessions = data.sessions || [];
    state.activeMessages = data.messages || [];
    renderChatView();
  } catch (_) {}
}

function renderChatView() {
  updateApiBadges();
  const sel = $("threadSelect");
  if (state.sessions.length) {
    sel.innerHTML = state.sessions.map(t =>
      `<option value="${escapeHtml(t.id)}" ${t.id === state.activeSessionId ? "selected" : ""}>💬 ${escapeHtml(t.title)} (${Number(t.message_count || 0)})</option>`
    ).join("");
  }

  const pillDefs = [
    { key: "draft", label: "📄 read_draft" },
    { key: "result", label: "✨ read_result" },
    { key: "mistakes", label: "📌 read_mistakes" },
    { key: "settings", label: "⚙️ settings" },
  ];
  $("ctxPills").innerHTML = pillDefs.map(p =>
    `<span class="ctx-pill ${state.ctxEnabled[p.key] ? "" : "off"}" data-ctx="${p.key}">${p.label}</span>`
  ).join("");
  $("ctxPills").querySelectorAll(".ctx-pill").forEach(el => {
    el.addEventListener("click", () => {
      const k = el.dataset.ctx;
      state.ctxEnabled[k] = !state.ctxEnabled[k];
      renderChatView();
      showToast(state.ctxEnabled[k] ? "已允许 Agent 调用此工具" : "已禁用 Agent 读取此工具");
    });
  });

  const box = $("chatMessages");
  box.innerHTML = state.activeMessages.map(m => {
    const toolsHtml = (m.tools && m.tools.length)
      ? `<div class="tool-trace-list">${m.tools.map(t => {
          const vals = t.args ? Object.values(t.args).map(v => escapeHtml(String(v))).join(",") : "";
          return `<span class="tool-pill ${t.ok ? "" : "err"}">🔧 ${escapeHtml(t.name)}(${vals}) ${t.ok ? "✓" : "✗"}</span>`;
        }).join("")}</div>`
      : "";
    const bodyHtml = m.role === "user" ? escapeHtml(m.text) : renderSafeMarkdown(m.text);
    return `<div class="msg ${escapeHtml(m.role)}">${toolsHtml}<div>${bodyHtml}</div>${m.meta ? `<div class="msg-meta">${escapeHtml(m.meta)}</div>` : ""}</div>`;
  }).join("");
  box.scrollTop = box.scrollHeight;
}

async function sendUserMessage(text) {
  const msg = (text || "").trim();
  if (!msg) return;
  state.activeMessages.push({ role: "user", text: msg });
  state.activeMessages.push({ role: "ai", text: "Harness ReAct 执行中…", meta: "思考中" });
  renderChatView();

  try {
    const data = await apiPost("/api/agent/turn", {
      session_id: state.activeSessionId,
      user_text: msg,
      app_ctx: collectAppCtx(),
      api_cfg: state.apiConfig
    });
    state.activeSessionId = data.session_id;
    state.sessions = data.sessions || state.sessions;
    state.activeMessages = data.messages || state.activeMessages;
    if (Array.isArray(data.mistakes)) {
      state.mistakes = data.mistakes;
      renderMistakes();
      if (data.mistakes_mutated) showToast("AI 工具已同步更新服务端错题本");
    }
  } catch (err) {
    state.activeMessages[state.activeMessages.length - 1] = { role: "ai", text: "⚠️ " + err.message, meta: "错误" };
  }
  renderChatView();
}

$("sendChatBtn").addEventListener("click", () => { sendUserMessage($("chatInput").value); $("chatInput").value = ""; });
$("chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter") { sendUserMessage($("chatInput").value); $("chatInput").value = ""; } });
$("quickPrompts").querySelectorAll(".chip").forEach(btn => btn.addEventListener("click", () => sendUserMessage(btn.dataset.q)));
$("threadSelect").addEventListener("change", (e) => loadSessionFromServer(e.target.value));
$("newThreadBtn").addEventListener("click", async () => {
  try {
    const data = await apiPost("/api/agent/session/new", {});
    state.activeSessionId = data.session_id;
    state.sessions = data.sessions;
    state.activeMessages = data.messages;
    renderChatView();
    showToast("已新建 JSONL 持久化会话");
  } catch (err) { showToast(err.message); }
});
$("compactBtn").addEventListener("click", async () => {
  try {
    const data = await apiPost("/api/agent/compact", { session_id: state.activeSessionId });
    state.activeMessages = data.messages;
    renderChatView();
    showToast(data.result.compacted ? `已压缩早期 ${data.result.compacted_count} 条消息` : data.result.reason);
  } catch (err) { showToast(err.message); }
});
$("inspectCtxBtn").addEventListener("click", async () => {
  try {
    const data = await apiPost("/api/agent/inspect", { app_ctx: collectAppCtx() });
    $("ctxSnapshotText").textContent =
      `【已挂载可见工具 (${data.tools.length})】\n${data.tools.join(", ")}\n\n` +
      `【SystemPromptRegistry 有序组装结果】\n${data.system_prompt}`;
    $("ctxModal").classList.add("open");
  } catch (err) { showToast(err.message); }
});
$("closeCtxModalBtn").addEventListener("click", () => $("ctxModal").classList.remove("open"));
$("ctxModal").addEventListener("click", (e) => { if (e.target === $("ctxModal")) $("ctxModal").classList.remove("open"); });
$("openPromptModalBtn").addEventListener("click", () => { switchTab("settings"); $("customPromptInput").focus(); });

// === API CONFIG UI ===
function syncApiForm() {
  $("apiProviderSeg").querySelectorAll("button").forEach(b => b.classList.toggle("active", b.dataset.provider === state.apiConfig.provider));
  $("baseUrlWrap").style.display = state.apiConfig.provider === "openai" ? "block" : "none";
  $("apiBaseUrl").value = state.apiConfig.base_url || "https://api.openai.com/v1";
  $("apiModel").value = state.apiConfig.model || "gpt-4o-mini";
  $("apiKey").value = state.apiConfig.api_key || "";
  updateApiBadges();
}

$("apiProviderSeg").querySelectorAll("button").forEach(btn => {
  btn.addEventListener("click", () => {
    state.apiConfig.provider = btn.dataset.provider;
    if (state.apiConfig.provider === "gemini" && !state.apiConfig.model.includes("gemini")) state.apiConfig.model = "gemini-2.5-flash";
    else if (state.apiConfig.provider === "openai" && state.apiConfig.model.includes("gemini")) state.apiConfig.model = "gpt-4o-mini";
    syncApiForm();
  });
});
$("modelQuickChips").querySelectorAll(".chip").forEach(btn => {
  btn.addEventListener("click", () => {
    state.apiConfig.provider = btn.dataset.p;
    state.apiConfig.model = btn.dataset.m;
    if (btn.dataset.u) state.apiConfig.base_url = btn.dataset.u;
    syncApiForm();
  });
});

function readApiForm() {
  state.apiConfig.base_url = $("apiBaseUrl").value.trim() || "https://api.openai.com/v1";
  state.apiConfig.model = $("apiModel").value.trim() || (state.apiConfig.provider === "gemini" ? "gemini-2.5-flash" : "gpt-4o-mini");
  state.apiConfig.api_key = $("apiKey").value.trim();
}

$("saveApiBtn").addEventListener("click", () => {
  readApiForm();
  localStorage.setItem("echous_api", JSON.stringify(state.apiConfig));
  updateApiBadges();
  showToast(state.apiConfig.api_key ? "API 配置已保存" : "已清空 Key，切回离线演示");
});
$("fetchModelsBtn").addEventListener("click", async () => {
  readApiForm();
  if (!state.apiConfig.api_key) return showToast("请先填入 API Key");
  const btn = $("fetchModelsBtn");
  btn.disabled = true;
  btn.textContent = "拉取中…";
  try {
    const data = await apiPost("/api/models", {
      provider: state.apiConfig.provider,
      base_url: state.apiConfig.base_url,
      api_key: state.apiConfig.api_key,
    });
    const models = data.models || [];
    const sel = $("fetchedModelsSelect");
    if (!models.length) {
      sel.style.display = "none";
      showToast("未返回可用模型列表");
    } else {
      sel.innerHTML = `<option value="">-- 选择已拉取的模型（共 ${models.length} 个）--</option>` +
        models.map(m => `<option value="${escapeHtml(m)}" ${m === state.apiConfig.model ? "selected" : ""}>${escapeHtml(m)}</option>`).join("");
      sel.style.display = "block";
      showToast(`已拉取 ${models.length} 个模型，请下拉选择`);
    }
  } catch (err) {
    showToast("拉取失败：" + err.message.slice(0, 36));
  } finally {
    btn.disabled = false;
    btn.textContent = "🔄 拉取模型";
  }
});
$("fetchedModelsSelect").addEventListener("change", (e) => {
  if (!e.target.value) return;
  $("apiModel").value = e.target.value;
  state.apiConfig.model = e.target.value;
  localStorage.setItem("echous_api", JSON.stringify(state.apiConfig));
  updateApiBadges();
  showToast("已切换模型：" + e.target.value);
});
$("testApiBtn").addEventListener("click", async () => {
  readApiForm();
  if (!state.apiConfig.api_key) return showToast("请先填入 API Key");
  showToast("正在测试连通性…");
  try {
    const data = await apiPost("/api/chat", { ...state.apiConfig, messages: [{ role: "user", text: "Reply OK" }] });
    localStorage.setItem("echous_api", JSON.stringify(state.apiConfig));
    updateApiBadges();
    showToast("🟢 连接成功：" + String(data.reply || "").slice(0, 24));
  } catch (err) { showToast("❌ 连接失败：" + err.message.slice(0, 36)); }
});

// Prompt & Switches
$("customPromptInput").value = state.customPrompt;
$("promptPresets").querySelectorAll(".chip").forEach(btn => {
  btn.addEventListener("click", () => {
    $("promptPresets").querySelectorAll(".chip").forEach(b => b.classList.remove("active-chip"));
    btn.classList.add("active-chip");
    state.customPrompt = PROMPT_PRESETS[btn.dataset.preset];
    $("customPromptInput").value = state.customPrompt;
    localStorage.setItem("echous_prompt", state.customPrompt);
    showToast("已切换 AI 偏好提示词");
  });
});
$("savePromptBtn").addEventListener("click", () => {
  state.customPrompt = $("customPromptInput").value.trim() || PROMPT_PRESETS.balanced;
  localStorage.setItem("echous_prompt", state.customPrompt);
  showToast("偏好提示词已保存");
});
$("flapPolicySeg").querySelectorAll("button").forEach(btn => {
  btn.addEventListener("click", () => {
    $("flapPolicySeg").querySelectorAll("button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    state.flapPolicy = btn.dataset.policy;
    showToast(state.flapPolicy === "strict" ? "已切换：严格美音 Flap-T" : "已切换：/t/ 与 /ɾ/ 都算对");
  });
});
$("swGlass").addEventListener("click", () => {
  state.liquidGlass = !state.liquidGlass;
  $("swGlass").classList.toggle("on", state.liquidGlass);
  document.body.classList.toggle("flat-mode", !state.liquidGlass);
});
$("swHints").addEventListener("click", () => { state.showHints = !state.showHints; $("swHints").classList.toggle("on", state.showHints); renderPractice(); });
$("swIpa").addEventListener("click", () => {
  state.showIpa = !state.showIpa;
  $("swIpa").classList.toggle("on", state.showIpa);
  $("toggleIpaBtn").textContent = state.showIpa ? "隐藏音标" : "显示音标";
  renderPractice();
});

// Init from server state
async function bootstrap() {
  syncApiForm();
  syncScoringModeUI();
  refreshSentences();
  try {
    const res = await fetch("/api/state");
    if (res.ok) {
      const data = await res.json();
      state.mistakes = data.mistakes || [];
      state.lastResult = data.latest_result || null;
      renderMistakes();
      renderResult();
    }
  } catch (_) {}
  loadSessionFromServer();
}

bootstrap();
