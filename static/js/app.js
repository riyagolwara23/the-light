// app.js — The Light frontend logic.
// Uses only relative /api/... paths so it works identically locally and on Vercel.

const state = {
  books: [],
  selectedBookId: null,
  scenario: null,
  currentSessionId: null,
  readingSeconds: 0,
  readingTimerHandle: null,
  readingRunning: false,
  mediaStream: null,
  mediaRecorder: null,
  audioChunks: [],
  speakSeconds: 0,
  speakTimerHandle: null,
  recordedBlob: null,
};

// ---------------------------------------------------------------------------
// Tabs
// ---------------------------------------------------------------------------
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "progress") loadProgress();
    if (btn.dataset.tab === "roleplay") loadVocabGoal();
  });
});

// ---------------------------------------------------------------------------
// Books
// ---------------------------------------------------------------------------
async function loadBooks() {
  const res = await fetch("/api/books");
  state.books = await res.json();
  renderBookSelect();
  renderBookList();
}

function renderBookSelect() {
  const sel = document.getElementById("bookSelect");
  sel.innerHTML = "";
  if (state.books.length === 0) {
    sel.innerHTML = `<option value="">No books yet — add one in Library</option>`;
    return;
  }
  state.books.forEach((b) => {
    const opt = document.createElement("option");
    opt.value = b._id;
    opt.textContent = `${b.title}${b.author ? " — " + b.author : ""}`;
    sel.appendChild(opt);
  });
  state.selectedBookId = state.books[0]._id;
  sel.addEventListener("change", (e) => (state.selectedBookId = e.target.value));
}

function renderBookList() {
  const list = document.getElementById("bookList");
  list.innerHTML = "";
  state.books.forEach((b) => {
    const li = document.createElement("li");
    li.innerHTML = `<span><b>${escapeHtml(b.title)}</b>${b.author ? " — " + escapeHtml(b.author) : ""}</span>`;
    const delBtn = document.createElement("button");
    delBtn.className = "btn danger";
    delBtn.textContent = "Delete";
    delBtn.onclick = async () => {
      await fetch(`/api/books?id=${b._id}`, { method: "DELETE" });
      loadBooks();
    };
    li.appendChild(delBtn);
    list.appendChild(li);
  });
}

document.getElementById("addBookForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const title = document.getElementById("bookTitle").value.trim();
  const author = document.getElementById("bookAuthor").value.trim();
  const notes = document.getElementById("bookNotes").value.trim();
  if (!title) return;
  await fetch("/api/books", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, author, notes }),
  });
  e.target.reset();
  loadBooks();
});

// ---------------------------------------------------------------------------
// Reading timer
// ---------------------------------------------------------------------------
let selectedMinutes = 10;

document.querySelectorAll(".preset-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("selected"));
    btn.classList.add("selected");
    selectedMinutes = parseInt(btn.dataset.mins, 10);
    state.readingSeconds = selectedMinutes * 60;
    updateTimerDisplay();
  });
});
document.querySelector('.preset-btn[data-mins="10"]').classList.add("selected");
state.readingSeconds = 10 * 60;

function updateTimerDisplay() {
  const m = Math.floor(state.readingSeconds / 60).toString().padStart(2, "0");
  const s = (state.readingSeconds % 60).toString().padStart(2, "0");
  document.getElementById("timerDisplay").textContent = `${m}:${s}`;
}
updateTimerDisplay();

document.getElementById("startReadingBtn").addEventListener("click", async () => {
  if (!state.selectedBookId) {
    document.getElementById("readingStatus").textContent = "Add a book first in the Library tab.";
    return;
  }
  const res = await fetch("/api/sessions/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bookId: state.selectedBookId, plannedMinutes: selectedMinutes }),
  });
  const session = await res.json();
  state.currentSessionId = session._id;

  state.readingRunning = true;
  document.getElementById("startReadingBtn").disabled = true;
  document.getElementById("pauseReadingBtn").disabled = false;
  document.getElementById("readingStatus").textContent = "Reading in progress...";

  state.readingTimerHandle = setInterval(() => {
    state.readingSeconds--;
    updateTimerDisplay();
    if (state.readingSeconds <= 0) {
      clearInterval(state.readingTimerHandle);
      readingDone();
    }
  }, 1000);
});

document.getElementById("pauseReadingBtn").addEventListener("click", () => {
  clearInterval(state.readingTimerHandle);
  state.readingRunning = false;
  document.getElementById("pauseReadingBtn").hidden = true;
  document.getElementById("resumeReadingBtn").hidden = false;
  document.getElementById("resumeReadingBtn").disabled = false;
  document.getElementById("readingStatus").textContent = "Paused.";
});

document.getElementById("resumeReadingBtn").addEventListener("click", () => {
  document.getElementById("pauseReadingBtn").hidden = false;
  document.getElementById("resumeReadingBtn").hidden = true;
  document.getElementById("readingStatus").textContent = "Reading in progress...";
  state.readingTimerHandle = setInterval(() => {
    state.readingSeconds--;
    updateTimerDisplay();
    if (state.readingSeconds <= 0) {
      clearInterval(state.readingTimerHandle);
      readingDone();
    }
  }, 1000);
});

function readingDone() {
  document.getElementById("readingStatus").textContent = "✅ Reading done — time to speak!";
  document.getElementById("stepSpeaking").hidden = false;
  document.getElementById("stepSpeaking").scrollIntoView({ behavior: "smooth" });
}

// ---------------------------------------------------------------------------
// Speaking: camera live preview + audio-only capture
// ---------------------------------------------------------------------------
document.getElementById("startSpeakBtn").addEventListener("click", startSpeaking);
document.getElementById("stopSpeakBtn").addEventListener("click", stopSpeaking);
document.getElementById("rerecordBtn").addEventListener("click", resetSpeaking);

async function startSpeaking() {
  const statusEl = document.getElementById("speakStatus");
  try {
    state.mediaStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
  } catch (err) {
    statusEl.textContent = "Camera/mic permission denied. Please allow access to practice speaking.";
    return;
  }

  const video = document.getElementById("camPreview");
  video.srcObject = state.mediaStream; // live mirror only — never uploaded

  // Capture AUDIO ONLY into the recorder; video track stays local for preview.
  const audioOnlyStream = new MediaStream(state.mediaStream.getAudioTracks());
  state.audioChunks = [];
  state.mediaRecorder = new MediaRecorder(audioOnlyStream);
  state.mediaRecorder.ondataavailable = (e) => {
    if (e.data.size > 0) state.audioChunks.push(e.data);
  };
  state.mediaRecorder.start();

  state.speakSeconds = 0;
  updateSpeakTimer();
  state.speakTimerHandle = setInterval(() => {
    state.speakSeconds++;
    updateSpeakTimer();
  }, 1000);

  document.getElementById("startSpeakBtn").disabled = true;
  document.getElementById("stopSpeakBtn").disabled = false;
  statusEl.textContent = "Recording... explain what you read.";
}

function updateSpeakTimer() {
  const m = Math.floor(state.speakSeconds / 60).toString().padStart(2, "0");
  const s = (state.speakSeconds % 60).toString().padStart(2, "0");
  document.getElementById("speakTimer").textContent = `${m}:${s}`;
}

async function stopSpeaking() {
  clearInterval(state.speakTimerHandle);
  document.getElementById("stopSpeakBtn").disabled = true;
  document.getElementById("speakStatus").textContent = "Processing...";

  state.mediaRecorder.onstop = async () => {
    const blob = new Blob(state.audioChunks, { type: "audio/webm" });
    state.recordedBlob = blob;

    // Stop all tracks (camera + mic) — nothing stays on / recording.
    state.mediaStream.getTracks().forEach((t) => t.stop());

    // Local-only playback (never persisted server-side).
    const playbackAudio = document.getElementById("playbackAudio");
    playbackAudio.src = URL.createObjectURL(blob);
    document.getElementById("playbackWrap").hidden = false;

    await submitForAnalysis(blob);
  };
  state.mediaRecorder.stop();
}

function resetSpeaking() {
  document.getElementById("playbackWrap").hidden = true;
  document.getElementById("feedbackWrap").hidden = true;
  document.getElementById("stepSpeaking").hidden = false;
  document.getElementById("startSpeakBtn").disabled = false;
  document.getElementById("stopSpeakBtn").disabled = true;
  state.speakSeconds = 0;
  updateSpeakTimer();
  document.getElementById("speakStatus").textContent = "";
}

async function submitForAnalysis(blob) {
  if (!state.currentSessionId) return;

  document.getElementById("analyzingCard").hidden = false;
  document.getElementById("feedbackWrap").hidden = true;

  const formData = new FormData();
  formData.append("audio", blob, "recording.webm");
  formData.append("actualSpeakingSeconds", state.speakSeconds);
  if (state.selectedBookId) formData.append("bookId", state.selectedBookId);
  if (state.scenario) formData.append("scenario", state.scenario);

  try {
    const res = await fetch(`/api/sessions/${state.currentSessionId}/analyze`, {
      method: "POST",
      body: formData,
    });
    const feedback = await res.json();
    renderFeedback(feedback);
  } catch (err) {
    document.getElementById("speakStatus").textContent = "Something went wrong analyzing your recording. Please try again.";
  } finally {
    document.getElementById("analyzingCard").hidden = true;
  }
}

function renderFeedback(fb) {
  const wrap = document.getElementById("feedbackWrap");
  wrap.hidden = false;

  const fillerHtml = (fb.fillerWords || [])
    .map((f) => `<span class="pill">${escapeHtml(f.word)} × ${f.count}</span>`)
    .join("") || `<p class="hint">No filler words detected — great job!</p>`;

  const rewritesHtml = (fb.rewrites || [])
    .map(
      (r) => `<div class="rewrite-pair">
        <div class="orig">${escapeHtml(r.original)}</div>
        <div class="better">→ ${escapeHtml(r.improved)}</div>
      </div>`
    )
    .join("") || `<p class="hint">No major rewrites needed.</p>`;

  const vocabHtml = (fb.vocabulary || [])
    .map(
      (v) => `<div class="rewrite-pair"><b>${escapeHtml(v.term)}</b> → ${(v.suggestions || []).map(escapeHtml).join(", ")}</div>`
    )
    .join("") || `<p class="hint">Vocabulary looked varied — nice!</p>`;

  const pron = fb.pronunciation || { score: 0, issues: [] };
  const pronIssuesHtml = (pron.issues || [])
    .map((i) => `<span class="pill">${escapeHtml(i.word)} — ${escapeHtml(i.hint)}</span>`)
    .join("") || `<p class="hint">No specific pronunciation issues flagged.</p>`;

  const delivery = fb.delivery || {};
  const confidence = fb.confidence || {};

  wrap.innerHTML = `
    <div class="card">
      <div class="fb-score">${fb.score ?? 0}<span style="font-size:1rem;color:var(--muted)">/100</span></div>
      <p style="text-align:center">${escapeHtml(fb.summary || "")}</p>
    </div>

    <div class="card fb-section">
      <h3>Filler Words</h3>
      <div>${fillerHtml}</div>
    </div>

    <div class="card fb-section">
      <h3>Sentence Articulation — Before &amp; After</h3>
      ${rewritesHtml}
    </div>

    <div class="card fb-section">
      <h3>Vocabulary Upgrade</h3>
      ${vocabHtml}
    </div>

    <div class="card fb-section">
      <h3>Pronunciation — Score ${pron.score ?? 0}/100</h3>
      <div>${pronIssuesHtml}</div>
    </div>

    <div class="card fb-section">
      <h3>Delivery — ${delivery.paceWpm ?? 0} WPM</h3>
      <p>Pauses: ${escapeHtml(delivery.pauses || "-")}</p>
      <p>Fumbling: ${escapeHtml(delivery.fumbling || "-")} · Slurring: ${escapeHtml(delivery.slurring || "-")}</p>
      <ul>${(delivery.tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>
    </div>

    <div class="card fb-section">
      <h3>Confidence — ${confidence.score ?? 0}/100</h3>
      <ul>${(confidence.tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>
    </div>

    <div class="card fb-section">
      <h3>Model Answer</h3>
      <p>${escapeHtml(fb.modelAnswer || "")}</p>
    </div>
  `;

  loadStreak();
}

// ---------------------------------------------------------------------------
// Roleplay
// ---------------------------------------------------------------------------
document.getElementById("startRoleplayBtn").addEventListener("click", async () => {
  const scenario = document.getElementById("scenarioSelect").value;
  state.scenario = scenario;
  const res = await fetch("/api/sessions/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scenario, plannedMinutes: 10 }),
  });
  const session = await res.json();
  state.currentSessionId = session._id;

  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  document.querySelector('.tab-btn[data-tab="practice"]').classList.add("active");
  document.getElementById("tab-practice").classList.add("active");
  document.getElementById("stepSpeaking").hidden = false;
  document.getElementById("stepSpeaking").scrollIntoView({ behavior: "smooth" });
});

async function loadVocabGoal() {
  const res = await fetch("/api/vocab-goal?range=week");
  const goal = await res.json();
  const list = document.getElementById("vocabGoalList");
  list.innerHTML = "";
  (goal.words || []).forEach((w) => {
    const li = document.createElement("li");
    li.innerHTML = `<span>${escapeHtml(w.word)}</span><span class="${w.used ? "badge-used" : "badge-pending"}">${w.used ? "✓ used" : "pending"}</span>`;
    list.appendChild(li);
  });
}

// ---------------------------------------------------------------------------
// Progress
// ---------------------------------------------------------------------------
async function loadProgress() {
  const res = await fetch("/api/progress?range=week");
  const data = await res.json();

  document.getElementById("progressSummary").innerHTML = `
    <h2>Am I improving?</h2>
    <p style="font-size:1.05rem">${escapeHtml(data.verdict)}</p>
    <p class="hint">Total sessions: ${data.totalSessions} · Current streak: 🔥 ${data.streak} day(s)</p>
    <div style="display:flex; gap:20px; margin-top:10px;">
      <div><b>This week</b><br/>Avg score: ${data.thisWeek.avgScore}<br/>Fillers/min: ${data.thisWeek.fillersPerMinute}</div>
      <div><b>Last week</b><br/>Avg score: ${data.lastWeek.avgScore}<br/>Fillers/min: ${data.lastWeek.fillersPerMinute}</div>
    </div>
  `;

  const chart = document.getElementById("trendChart");
  chart.innerHTML = "";
  data.trend.forEach((t) => {
    const bar = document.createElement("div");
    bar.className = "trend-bar";
    bar.style.height = `${Math.max(4, t.score)}px`;
    bar.title = `Score: ${t.score}`;
    chart.appendChild(bar);
  });

  document.getElementById("streakBadge").textContent = `🔥 ${data.streak}`;
}

async function loadStreak() {
  const res = await fetch("/api/progress?range=week");
  const data = await res.json();
  document.getElementById("streakBadge").textContent = `🔥 ${data.streak}`;
}

// ---------------------------------------------------------------------------
// Utils
// ---------------------------------------------------------------------------
function escapeHtml(str) {
  if (str === undefined || str === null) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

// Init
loadBooks();
loadStreak();
