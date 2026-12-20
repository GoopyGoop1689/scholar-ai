/**
 * Scholar.AI Frontend Controller (v0.8)
 * Orchestrates Curriculum Studio, PDF/TXT Ingestion, 4-Tier Pedagogical Viewer,
 * Cross-Company Peer AI Audit Display, Manual Educator Override, Sequence Reordering,
 * Shared Community Library, and the 6-AI Multi-Company Benchmark Dashboard.
 */

const state = {
  inputMode: "prompt", // 'prompt' | 'upload'
  currentUserId: null,
  currentUserName: "",
  currentUserEmail: "",
  authToken: localStorage.getItem("scholar_jwt_token") || "",
  usersList: [],
  currentModule: null,
  currentTelemetry: null,
  activeCourseId: null,
  activeModuleId: null,
  activeView: "studio",
  activeTier: "tier-1",
  activeSlideTemplateId: "",
  activeSlideTemplateName: "",
  isSavingCourse: false,
  isAppendingModule: false,
  isGenerating: false,
  evaluationSummary: null,
  revealAllQuizAnswers: false,
  acmPresets: [],
  workspaceInitialized: false
};

function getAuthHeaders(extra = {}) {
  const headers = { ...extra };
  if (state.authToken) {
    headers["Authorization"] = `Bearer ${state.authToken}`;
  }
  return headers;
}

const _JS_CODING_TOPIC_RE =
  /\b(python|java|javascript|typescript|c\+\+|c#|golang|rust|ruby|php|swift|kotlin|html|css|sql|nosql|database|normalization|postgres|mysql|sqlite|mongodb|algorithm|algorithms|data\s+structure|data\s+structures|linked\s+list|binary\s+tree|hash\s+table|oop|object[- ]oriented|programming|coding|code|software|script|scripting|shell|bash|linux|git|docker|kubernetes|api|rest|http|tcp|network|web\s+dev|frontend|backend|react|vue|angular|node\.?js|fastapi|flask|django|compiler|operating\s+system|concurrency|multithreading|recursion|machine\s+learning|deep\s+learning|neural\s+network|nlp|llm|rag|data\s+science|cryptography|cybersecurity|rsa|encryption|jwt|owasp|blockchain|distributed\s+consensus|raft|arduino|microcontroller|esp32|raspberry\s+pi|verilog|vhdl|fpga|embedded\s+c|firmware|mind\+|scratch|matlab|simulink|pid\s+control|autonomous\s+drone)\b/i;

const _JS_PROGRAMMING_SNIPPET_RE =
  /(^|\n)\s*(def\s+\w+|class\s+\w+|import\s+\w+|from\s+\w+\s+import|function\s+\w+|const\s+\w+|let\s+\w+|var\s+\w+|#include|public\s+class|SELECT\s+|CREATE\s+TABLE|mkdir\s+|cd\s+|npm\s+|pip\s+|python\s+|#!\/)|print\s*\(|console\.log\s*\(|return\s+|export\s+function|if\s+__name__\s*==/;

function isMeaningfulCodeForTopic(rawCode, mod = null) {
  const s = String(rawCode || "").trim();
  if (!s) return false;
  if (/^(none|null|n\/a|na|not applicable|no code required|none required)$/i.test(s)) {
    return false;
  }
  const lines = s.split(/\r?\n/).map((ln) => ln.trim()).filter(Boolean);
  if (lines.length && lines.every((ln) => /^(#|\/\/|\/\*|\*)/.test(ln))) {
    return false;
  }
  if (mod) {
    const topicCtx = `${mod.module_title || ""} ${mod.theory?.title || ""} ${mod.practical_application?.project_title || ""}`;
    if (!_JS_CODING_TOPIC_RE.test(topicCtx) && _JS_PROGRAMMING_SNIPPET_RE.test(s)) {
      return false;
    }
  }
  return true;
}

/**
 * Word-boundary truncation helper (v2.1.0): never cuts mid-word or leaves an unclosed '('
 * such as 'Battery (st'.
 */
function smartTruncate(text, maxLen = 85) {
  const clean = String(text || "").replace(/\*\*/g, "").replace(/\s+/g, " ").trim();
  if (!clean || clean.length <= maxLen) return clean;
  let cut = clean.slice(0, maxLen);
  const lastSpace = cut.lastIndexOf(" ");
  if (lastSpace > Math.floor(maxLen * 0.4)) {
    cut = cut.slice(0, lastSpace);
  }
  const openParens = (cut.match(/\(/g) || []).length;
  const closeParens = (cut.match(/\)/g) || []).length;
  if (openParens > closeParens) {
    cut = cut.slice(0, cut.lastIndexOf("("));
  }
  cut = cut.replace(/[\s\-—:;,/\(\[]+$/, "").trim();
  return cut || clean.slice(0, maxLen).trim();
}

/**
 * Client-side citation deduplicator mirroring backend DOI/URL/title canonicalization
 * so both new and legacy saved modules display zero duplicate sources.
 */
function deduplicateCitationsClientSide(citations) {
  const unique = [];
  const seenDois = new Set();
  const seenUrls = new Set();
  const seenTitles = new Set();
  for (const c of citations || []) {
    if (!c || !String(c.title || "").trim()) continue;
    const rawUrl = String(c.url || "").trim();
    const doiMatch = rawUrl.match(/(10\.\d{4,9}\/[^\s"'<>]+)/i);
    const normDoi = doiMatch ? doiMatch[1].replace(/[.,;)]+$/, "").toLowerCase() : "";
    let normUrl = "";
    if (rawUrl) {
      const cleaned = rawUrl
        .toLowerCase()
        .replace(/^https?:\/\/(www\.|dx\.)?/, "")
        .split("?")[0]
        .replace(/\/+$/, "");
      if (!["openalex.org", "search.crossref.org", "dl.acm.org", "ieeexplore.ieee.org"].includes(cleaned)) {
        normUrl = cleaned;
      }
    }
    const coreTitle = String(c.title || "")
      .trim()
      .replace(/^(?:journal\/study paper|crossref peer-reviewed journal\/book|perplexity academic reference)\s*:\s*/i, "")
      .replace(/\s*\([^)]*\)\s*(?:—.*)?$/, "");
    const normTitle = coreTitle.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

    if ((normDoi && seenDois.has(normDoi)) || (normUrl && seenUrls.has(normUrl)) || (normTitle && seenTitles.has(normTitle))) {
      continue;
    }
    if (normDoi) seenDois.add(normDoi);
    if (normUrl) seenUrls.add(normUrl);
    if (normTitle) seenTitles.add(normTitle);
    unique.push(c);
  }
  return unique;
}

const WORKSPACE_SESSION_KEY = "scholar_workspace_nav_v1";

function persistWorkspaceSessionState(extra = {}) {
  if (!state.currentUserId) return;
  try {
    const prevRaw = sessionStorage.getItem(WORKSPACE_SESSION_KEY);
    const prev = prevRaw ? JSON.parse(prevRaw) : {};
    const snapshot = {
      userId: state.currentUserId,
      view: extra.view ?? state.activeView ?? "studio",
      tier: extra.tier ?? state.activeTier ?? "tier-1",
      courseDetailId:
        extra.courseDetailId !== undefined
          ? extra.courseDetailId
          : state.activeView === "courses" && state.selectedCourseDetail
          ? state.selectedCourseDetail.course_id
          : null,
      activeCourseId: state.activeCourseId ?? null,
      activeModuleId: state.activeModuleId ?? null,
      draftModule:
        !state.activeCourseId && state.currentModule
          ? state.currentModule
          : prev.draftModule && !state.activeCourseId
          ? prev.draftModule
          : null
    };
    sessionStorage.setItem(WORKSPACE_SESSION_KEY, JSON.stringify(snapshot));
  } catch (_) {
    // Ignore storage quota / private-browsing restrictions
  }
}

function clearWorkspaceSessionState() {
  try {
    sessionStorage.removeItem(WORKSPACE_SESSION_KEY);
  } catch (_) {}
}

function readWorkspaceSessionState() {
  try {
    const raw = sessionStorage.getItem(WORKSPACE_SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && parsed.userId && state.currentUserId && parsed.userId !== state.currentUserId) {
      return null;
    }
    return parsed;
  } catch (_) {
    return null;
  }
}

async function withColdStartNotice(asyncFn, delayMs = 3000) {
  const notice = document.getElementById("gate-wakeup-notice");
  let shown = false;
  const timer = setTimeout(() => {
    shown = true;
    notice?.classList.remove("hidden");
  }, delayMs);
  try {
    return await asyncFn();
  } finally {
    clearTimeout(timer);
    if (shown) notice?.classList.add("hidden");
  }
}

/**
 * Safely parses JSON from a Fetch Response without ever exposing raw browser
 * syntax errors like "Unexpected token ',' / '<' ... is not valid JSON"
 * when an upstream server/gateway returns plain text, HTML, or truncated output.
 */
async function safeParseJsonResponse(res, fallbackError = "The server returned an unexpected response. Please try again.") {
  const rawText = await res.text();
  if (!rawText || !rawText.trim()) {
    if (!res.ok) {
      throw new Error(`${fallbackError} (HTTP ${res.status})`);
    }
    return {};
  }
  try {
    return JSON.parse(rawText);
  } catch (_) {
    if (res.status === 502 || res.status === 503 || res.status === 504) {
      throw new Error("The server is temporarily busy or waking up (gateway timeout). Please wait a few seconds and try again.");
    }
    if (res.status >= 500) {
      throw new Error("The server encountered a temporary error while generating content. Please try again in a moment.");
    }
    throw new Error(fallbackError);
  }
}

// Utility: Safe HTML escaping
function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

// Utility: Safe inline Markdown formatting (**bold**, *italic*, `code`) with zero XSS and no stray raw ** symbols
function formatInlineRichHtml(str) {
  if (str === null || str === undefined) return "";
  let s = escapeHtml(str);
  // Clean accidental doubled periods & spacing before punctuation
  s = s.replace(/[ \t]+([,.;:?!])/g, "$1");
  s = s.replace(/(?<!\.)\.\.(?!\.)/g, ".");
  s = s.replace(/([?!])\./g, "$1");
  // Convert **bold**, __bold__, `code`, and *italic*
  s = s.replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/__([^_\n]+?)__/g, "<strong>$1</strong>");
  s = s.replace(/`([^`\n]+?)`/g, "<code>$1</code>");
  s = s.replace(/(^|[^*])\*([^*\s][^*\n]*?[^*\s]|[^*\s])\*(?!\*)/g, "$1<em>$2</em>");
  // Strip any leftover orphan ** markers
  s = s.replace(/\*\*/g, "");
  return s;
}

// Utility: Safe multi-paragraph rich prose renderer for Detailed Lesson Notes & Scenarios
function formatRichProseHtml(str) {
  if (str === null || str === undefined) return "";
  const lines = String(str).replace(/\r\n/g, "\n").split("\n");
  const blocks = [];
  let paraBuf = [];
  let listBuf = [];

  const flushPara = () => {
    if (paraBuf.length) {
      blocks.push(`<p>${formatInlineRichHtml(paraBuf.join(" "))}</p>`);
      paraBuf = [];
    }
  };
  const flushList = () => {
    if (listBuf.length) {
      blocks.push(`<ul>${listBuf.map((item) => `<li>${formatInlineRichHtml(item)}</li>`).join("")}</ul>`);
      listBuf = [];
    }
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      flushPara();
      flushList();
      continue;
    }
    const headingMatch = line.match(/^#{1,6}\s+(.+)$/);
    if (headingMatch) {
      flushPara();
      flushList();
      blocks.push(`<h5>${formatInlineRichHtml(headingMatch[1])}</h5>`);
      continue;
    }
    const bulletMatch = line.match(/^[-*•]\s+(.+)$/);
    if (bulletMatch) {
      flushPara();
      listBuf.push(bulletMatch[1]);
      continue;
    }
    flushList();
    paraBuf.push(line);
  }
  flushPara();
  flushList();

  return blocks.join("") || `<p>${formatInlineRichHtml(str)}</p>`;
}

// Initialize Dashboard on DOM Load (First Page = Single-Account Sign In / Register Gate)
document.addEventListener("DOMContentLoaded", async () => {
  bindAuthGateScreen();
  bindNavigation();
  bindUserControls();
  bindStudioControls();
  bindOverrideModal();
  bindCoursesAndLibraryControls();
  bindAddTopicModal();
  bindVersionHistoryModal();
  bindModuleTargetModal();

  await bootstrapAuthSession();
});

// ============================================================================
// 1. TOP-LEVEL WORKSPACE NAVIGATION & BROWSER BACK HISTORY SUPPORT
// ============================================================================
function pushAppHistoryState(viewName, extra = {}) {
  if (!state.currentUserId) return;
  const nextState = {
    view: viewName,
    courseDetailId: extra.courseDetailId ?? null,
    tier: extra.tier ?? state.activeTier ?? "tier-1"
  };
  const cur = window.history.state;
  if (
    cur &&
    cur.view === nextState.view &&
    (cur.courseDetailId ?? null) === nextState.courseDetailId &&
    (cur.tier ?? "tier-1") === nextState.tier
  ) {
    return;
  }
  try {
    const hash = nextState.courseDetailId
      ? `#courses/${nextState.courseDetailId}`
      : `#${nextState.view}`;
    window.history.pushState(nextState, "", hash);
  } catch (err) {
    // Ignore history push restrictions in sandboxed environments
  }
}

function activateLessonTierTab(targetTier, { pushHistory = false } = {}) {
  state.activeTier = targetTier;
  const tierButtons = document.querySelectorAll(".tier-tab");
  tierButtons.forEach((b) => {
    b.classList.toggle("active", b.dataset.tier === targetTier);
  });
  document.querySelectorAll(".tier-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== targetTier);
  });
  if (pushHistory && state.activeView === "viewer") {
    pushAppHistoryState("viewer", { tier: targetTier });
  }
  persistWorkspaceSessionState({ tier: targetTier });
}

function bindNavigation() {
  const navButtons = document.querySelectorAll(".nav-btn");
  navButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetView = btn.dataset.view;
      switchWorkspaceView(targetView, { pushHistory: true });
    });
  });

  // 4-Section Sub-navigation inside Lesson Viewer
  const tierButtons = document.querySelectorAll(".tier-tab");
  tierButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      activateLessonTierTab(btn.dataset.tier, { pushHistory: true });
    });
  });

  // Handle Browser Back / Forward ("Undo Page") smoothly inside the web app
  window.addEventListener("popstate", async (e) => {
    if (!state.currentUserId) return;
    const st = e.state;
    if (!st || !st.view) {
      // Prevent accidental exit: keep user on studio and restore entry
      switchWorkspaceView("studio", { pushHistory: false });
      try {
        window.history.pushState({ view: "studio", courseDetailId: null, tier: "tier-1" }, "", "#studio");
      } catch (err) {}
      return;
    }
    if (st.view === "courses" && st.courseDetailId) {
      switchWorkspaceView("courses", { pushHistory: false, skipResetStage: true });
      await window.inspectCourseDetail(st.courseDetailId, { pushHistory: false });
    } else {
      switchWorkspaceView(st.view, { pushHistory: false });
      if (st.view === "viewer" && st.tier) {
        activateLessonTierTab(st.tier, { pushHistory: false });
      }
    }
  });

  // Warn only if an active generation is still running so normal page refreshes restore seamlessly
  window.addEventListener("beforeunload", (e) => {
    if (state.isGenerating) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}

function switchWorkspaceView(viewName, { pushHistory = true, skipResetStage = false } = {}) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });
  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `view-${viewName}`);
  });
  if (viewName === "viewer" && state.currentModule) {
    applyMaterialSelectionVisibility();
    const container = document.getElementById("theory-slides");
    if (container && container.children.length === 0) {
      renderChapterSlideSets(state.currentModule);
    }
  }
  if (viewName === "courses") {
    if (!skipResetStage) {
      showModulesListStage();
      loadMyCourses();
    }
  }
  if (viewName === "library") loadCommunityLibrary();
  if (viewName === "benchmarks") fetchAiTestingDecisionLogs();

  if (pushHistory) {
    pushAppHistoryState(viewName, { courseDetailId: null });
  }
  persistWorkspaceSessionState({
    view: viewName,
    courseDetailId: viewName === "courses" && skipResetStage ? state.selectedCourseDetail?.course_id ?? null : null
  });
}

// ============================================================================
// 2. API GATEWAY STATUS & PRESETS
// ============================================================================
async function fetchGatewayStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await safeParseJsonResponse(res);
    const configured = data?.providers_configured || {};
    filterModelDropdownsByConfiguredProviders(configured);
  } catch (err) {
    // Status check silent in simplified UI
  }
}

function filterModelDropdownsByConfiguredProviders(configured) {
  const selectIds = ["model-select", "add-topic-model-select", "regen-model-select"];
  selectIds.forEach((id) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    let firstValidValue = null;
    Array.from(sel.options).forEach((opt) => {
      const [prov] = (opt.value || "").split("|");
      const isAvail = Boolean(configured[prov]);
      opt.disabled = !isAvail;
      opt.hidden = !isAvail;
      if (isAvail && !firstValidValue) firstValidValue = opt.value;
    });
    const currentOpt = sel.options[sel.selectedIndex];
    if (currentOpt && currentOpt.disabled && firstValidValue) {
      sel.value = firstValidValue;
    }
  });
}

async function fetchModelsAndPresets() {
  try {
    const res = await fetch("/api/models");
    const data = await safeParseJsonResponse(res);
    state.acmPresets = data.acm_presets || [];
  } catch (err) {
    console.error("Failed to fetch models:", err);
  }
}

// ============================================================================
// 3. CURRICULUM STUDIO CONTROLS (PROMPT + PDF/TXT UPLOAD)
// ============================================================================
function bindStudioControls() {
  // Mode switcher (Prompt vs Upload)
  const modeTabs = document.querySelectorAll(".mode-tab");
  modeTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      modeTabs.forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      state.inputMode = tab.dataset.mode;
      document
        .getElementById("upload-group")
        .classList.toggle("hidden", state.inputMode !== "upload");
    });
  });

  // Quick Presets removed in v1.1.5 — educators type or upload any custom topic directly
  document.getElementById("preset-oop")?.addEventListener("click", () => {
    const p = state.acmPresets[0];
    if (p) {
      document.getElementById("topic-input").value = p.title;
      document.getElementById("complexity-select").value = p.complexity;
      document.getElementById("notes-input").value = p.notes;
      checkTopicComplexityAlignment();
      checkDuplicateCourseTopic();
    }
  });

  document.getElementById("preset-ds")?.addEventListener("click", () => {
    const p = state.acmPresets[1];
    if (p) {
      document.getElementById("topic-input").value = p.title;
      document.getElementById("complexity-select").value = p.complexity;
      document.getElementById("notes-input").value = p.notes;
      checkTopicComplexityAlignment();
      checkDuplicateCourseTopic();
    }
  });

  const customBtn = document.getElementById("preset-custom");
  if (customBtn) {
    customBtn.addEventListener("click", () => {
      const topicEl = document.getElementById("topic-input");
      const notesEl = document.getElementById("notes-input");
      topicEl.value = "";
      notesEl.value = "";
      document.getElementById("duplicate-course-alert")?.classList.add("hidden");
      topicEl.focus();
    });
  }

  // Automatically clear preset OOP/DS notes when user types a custom topic & schedule semantic alignment check
  let alignmentDebounceTimer = null;
  document.getElementById("topic-input").addEventListener("input", (e) => {
    const val = e.target.value.trim().toLowerCase();
    const notesEl = document.getElementById("notes-input");
    const currentNotes = notesEl.value.trim();
    const isPresetNote =
      currentNotes.includes("CS2023-SDF-OOP") ||
      currentNotes.includes("CS2023-SDF-DS");
    const isPresetTopic =
      val.includes("object-oriented") ||
      val.includes("oop") ||
      val.includes("data structures") ||
      val.includes("big-o");
    if (isPresetNote && !isPresetTopic) {
      notesEl.value = "";
    }
    if (alignmentDebounceTimer) clearTimeout(alignmentDebounceTimer);
    alignmentDebounceTimer = setTimeout(() => {
      checkTopicComplexityAlignment();
      checkDuplicateCourseTopic();
    }, 450);
  });

  // Check Topic-to-Complexity Alignment & Duplicate Courses when complexity tier changes
  document
    .getElementById("complexity-select")
    .addEventListener("change", () => {
      checkTopicComplexityAlignment();
      checkDuplicateCourseTopic();
    });

  // Duplicate Warning Banner Action Buttons
  document
    .getElementById("btn-dup-open-existing")
    ?.addEventListener("click", async () => {
      const top = state.lastDuplicateReport?.matches?.[0];
      if (!top) return;
      if (top.first_module_id) {
        await window.openSavedModuleInStudio(top.course_id, top.first_module_id);
      } else {
        switchWorkspaceView("courses");
        await window.inspectCourseDetail(top.course_id);
      }
    });

  document
    .getElementById("btn-dup-add-to-course")
    ?.addEventListener("click", async () => {
      const top = state.lastDuplicateReport?.matches?.[0];
      if (!top) return;
      const res = await fetch(`/api/courses/${top.course_id}`, {
        headers: getAuthHeaders()
      });
      if (!res.ok) return;
      const course = await res.json();
      const topicVal = document.getElementById("topic-input")?.value.trim() || "";
      openAddTopicModal(course, topicVal);
    });

  document
    .getElementById("btn-dup-create-anyway")
    ?.addEventListener("click", () => {
      const topic = document.getElementById("topic-input")?.value.trim() || "";
      const complexity = document.getElementById("complexity-select")?.value || "";
      state.confirmedDuplicateKey = `${state.currentUserId}|${complexity}|${topic.toLowerCase()}`;
      document.getElementById("duplicate-course-alert")?.classList.add("hidden");
    });

  const alignBtn = document.getElementById("btn-align-canonical");
  if (alignBtn) {
    alignBtn.addEventListener("click", () => {
      if (state.lastAlignmentReport?.canonical_complexity) {
        document.getElementById("complexity-select").value =
          state.lastAlignmentReport.canonical_complexity;
        checkTopicComplexityAlignment();
      }
    });
  }

  const reframeBtn = document.getElementById("btn-apply-spiral-reframe");
  if (reframeBtn) {
    reframeBtn.addEventListener("click", () => {
      const rep = state.lastAlignmentReport;
      if (rep && rep.reframed_outline?.length) {
        const notesEl = document.getElementById("notes-input");
        notesEl.value =
          `[4-Framework Reframed Outline — ${rep.framework_applied}]:\n` +
          rep.reframed_outline.map((u) => `- ${u}`).join("\n");
        const titleEl = document.getElementById("alignment-alert-title");
        if (titleEl) {
          titleEl.textContent = `✓ Pedagogical Reframing Applied (${rep.selected_complexity} Spiral/ZPD Mode Active)`;
          titleEl.style.color = "#065f46";
        }
      }
    });
  }

  // Update Peer Auditor Hint when primary model changes
  document.getElementById("model-select").addEventListener("change", (e) => {
    const [prov] = e.target.value.split("|");
    const hintEl = document.getElementById("peer-auditor-hint");
    if (prov === "gemini") {
      hintEl.innerHTML =
        "Stage 3B Cross-Company Peer Auditor: <strong>OpenAI GPT-OSS 120B (Groq)</strong> will independently audit Google's output.";
    } else {
      hintEl.innerHTML =
        "Stage 3B Cross-Company Peer Auditor: <strong>Google Gemini 3.1 Flash-Lite</strong> will independently audit this model's output.";
    }
  });

  // Preview PDF/TXT Extraction (if present)
  document
    .getElementById("btn-preview-extract")
    ?.addEventListener("click", handlePreviewExtract);

  // Form Submission (Live Generation)
  document
    .getElementById("generation-form")
    ?.addEventListener("submit", handleGenerateSubmit);

  // Instant Demo Loader Buttons
  document.querySelectorAll("#instant-load-buttons button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = parseInt(btn.dataset.logIndex, 10);
      loadBenchmarkedModelIntoStudio(idx);
    });
  });

  // Toggle All Quiz Answer Keys
  document
    .getElementById("btn-toggle-answers")
    ?.addEventListener("click", () => {
      state.revealAllQuizAnswers = !state.revealAllQuizAnswers;
      document.getElementById("btn-toggle-answers").textContent =
        state.revealAllQuizAnswers
          ? "Hide Answers"
          : "Reveal Answers";
      if (state.currentModule) {
        renderQuizSection(state.currentModule.mini_assessment);
        renderChapterMiniQuizzes(state.currentModule);
      }
    });

  // Save Course to SQLite Database
  document
    .getElementById("btn-save-course")
    ?.addEventListener("click", handleSaveCurrentCourse);

  // Append Current Module to Selected Existing Course
  const appendBtn = document.getElementById("btn-append-module");
  if (appendBtn) {
    appendBtn.addEventListener("click", handleAppendCurrentModule);
  }

  // Direct Course Outline PDF Upload inside Course Outline section
  const outlinePdfInput = document.getElementById("course-outline-pdf");
  if (outlinePdfInput) {
    outlinePdfInput.addEventListener("change", handleCourseOutlinePdfUpload);
  }

  // Optional Custom PowerPoint (.pptx) Slide Template Upload
  const slideTplInput = document.getElementById("slide-template-input");
  if (slideTplInput) {
    slideTplInput.addEventListener("change", handleSlideTemplateUpload);
  }
  document.getElementById("btn-clear-slide-template")?.addEventListener("click", () => {
    state.activeSlideTemplateId = "";
    state.activeSlideTemplateName = "";
    const inp = document.getElementById("slide-template-input");
    if (inp) inp.value = "";
    const statusEl = document.getElementById("slide-template-status");
    if (statusEl) {
      statusEl.textContent = "";
      statusEl.classList.add("hidden");
    }
    document.getElementById("btn-clear-slide-template")?.classList.add("hidden");
  });

  // Export PowerPoint (.pptx)
  const pptxBtn = document.getElementById("btn-export-pptx");
  if (pptxBtn) {
    pptxBtn.addEventListener("click", () => window.exportCurrentModulePptx());
  }

  // Export Full Lesson PDF (.pdf)
  const pdfBtn = document.getElementById("btn-export-pdf");
  if (pdfBtn) {
    pdfBtn.addEventListener("click", () =>
      window.exportCurrentModulePdf("full_lesson")
    );
  }

  // Export JSON
  document.getElementById("btn-export-json")?.addEventListener("click", () => {
    submitNativeDownloadForm("json", "full_lesson", "");
  });

  // Chapter Count Selector (5, 8, 10, or 12 Chapter Sets)
  document
    .getElementById("chapter-count-select")
    ?.addEventListener("change", () => {
      if (state.currentModule) {
        const selVal = parseInt(document.getElementById("chapter-count-select")?.value || "12", 10) || 12;
        ensureModuleChaptersInitialized(state.currentModule, selVal, true);
        renderAllChapterViews(state.currentModule);
        persistCurrentModuleIfSaved();
      }
    });

  // Customizable Material Tick-Boxes & Slides-per-Topic Slider
  const chkSlides = document.getElementById("chk-gen-slides");
  const chkScript = document.getElementById("chk-gen-script");
  const chkFlashcards = document.getElementById("chk-gen-flashcards");
  const slidesSlider = document.getElementById("slides-per-chapter-slider");

  const handleMaterialOptionsChange = () => {
    applyMaterialSelectionVisibility();
    updateChapterDropdownOptionLabels();
    if (state.currentModule) {
      renderChapterSlideSets(state.currentModule);
      renderSupplementalAssetsSection(state.currentModule);
    }
  };

  chkSlides?.addEventListener("change", handleMaterialOptionsChange);
  chkScript?.addEventListener("change", handleMaterialOptionsChange);
  chkFlashcards?.addEventListener("change", handleMaterialOptionsChange);
  slidesSlider?.addEventListener("input", () => {
    const valEl = document.getElementById("slides-per-chapter-val");
    if (valEl) valEl.textContent = slidesSlider.value;
    handleMaterialOptionsChange();
  });

  // Inline button to re-enable slides directly from Lesson Viewer if unchecked
  document
    .getElementById("btn-enable-slides-inline")
    ?.addEventListener("click", () => {
      const chk = document.getElementById("chk-gen-slides");
      if (chk) chk.checked = true;
      handleMaterialOptionsChange();
    });

  // Expand All / Collapse All helper for Chapter Slides, Mini Challenges, and Mini Quizzes
  const bindToggleAllDetails = (btnId, containerId) => {
    document.getElementById(btnId)?.addEventListener("click", () => {
      const container = document.getElementById(containerId);
      const btn = document.getElementById(btnId);
      if (!container || !btn) return;
      const detailsList = Array.from(
        container.querySelectorAll("details.expandable-details")
      );
      const anyClosed = detailsList.some((d) => !d.open);
      detailsList.forEach((d) => {
        d.open = anyClosed;
      });
      btn.textContent = anyClosed ? "Collapse All" : "Expand All";
    });
  };
  bindToggleAllDetails("btn-toggle-all-slides", "theory-slides");
  bindToggleAllDetails("btn-toggle-all-labs", "chapter-practical-labs");
  bindToggleAllDetails("btn-toggle-all-challenges", "chapter-mini-challenges");
  bindToggleAllDetails("btn-toggle-all-quizzes", "chapter-mini-quizzes");

  bindGoogleFormsModal();
  bindQuizExportModal();
  bindLowSourcesModal();
  bindRegenSectionModal();
  bindChapterEditModal();

  // Close any open chapter/toolbar action menus when clicking outside
  document.addEventListener("click", () => {
    window.closeAllChapterMenus();
  });

  // Switch between Create Course and Lesson Viewer
  document
    .getElementById("btn-back-to-create")
    ?.addEventListener("click", () => switchWorkspaceView("studio"));

  // Bind arrow icon toggling (▾ <-> ▴) on static <details class="expandable-details">
  bindExpandableDetailsArrows(document);
  applyMaterialSelectionVisibility();
  updateChapterDropdownOptionLabels();
}

function getSelectedSlidesPerChapter() {
  const slider = document.getElementById("slides-per-chapter-slider");
  const val = parseInt(slider?.value || "5", 10);
  if (Number.isNaN(val)) return 5;
  return Math.max(3, Math.min(10, val));
}

function getSelectedMaterialOptions() {
  const chkSlides = document.getElementById("chk-gen-slides");
  const chkScript = document.getElementById("chk-gen-script");
  const chkFlashcards = document.getElementById("chk-gen-flashcards");
  return {
    slides: chkSlides ? chkSlides.checked : true,
    script: chkScript ? chkScript.checked : true,
    flashcards: chkFlashcards ? chkFlashcards.checked : true,
    slidesPerChapter: getSelectedSlidesPerChapter()
  };
}

function applyMaterialSelectionVisibility() {
  const opts = getSelectedMaterialOptions();
  const sliderGroup = document.getElementById("slides-slider-group");
  if (sliderGroup) {
    sliderGroup.classList.toggle("hidden", !opts.slides);
  }
  const chapterSlidesSection = document.getElementById("chapter-slides-section");
  if (chapterSlidesSection) {
    chapterSlidesSection.classList.toggle("hidden", !opts.slides);
  }
  const slidesNotice = document.getElementById("slides-disabled-notice");
  if (slidesNotice) {
    slidesNotice.classList.toggle("hidden", opts.slides);
  }
  const exportPptxBtn = document.getElementById("btn-export-pptx");
  if (exportPptxBtn) {
    exportPptxBtn.classList.toggle("hidden", !opts.slides);
  }
  const tier1TabBtn = document.getElementById("tab-btn-tier-1");
  if (tier1TabBtn) {
    tier1TabBtn.innerHTML = opts.slides
      ? `<span class="tab-step-num">1</span> Theory &amp; Slides`
      : `<span class="tab-step-num">1</span> Theory`;
  }
}

function updateChapterDropdownOptionLabels() {
  const sel = document.getElementById("chapter-count-select");
  if (!sel) return;
  const spc = getSelectedSlidesPerChapter();
  Array.from(sel.options).forEach((opt) => {
    const ch = parseInt(opt.value, 10) || 12;
    opt.textContent = `${ch} Chapters (${ch} Sets / ${ch * spc} Slides)`;
  });
}

function bindExpandableDetailsArrows(rootEl = document) {
  const detailsList = rootEl.querySelectorAll("details.expandable-details");
  detailsList.forEach((dt) => {
    if (dt.dataset.arrowBound === "true") return;
    dt.dataset.arrowBound = "true";
    const syncArrow = () => {
      const badge = dt.querySelector(":scope > summary .chevron-badge");
      if (!badge) return;
      const curText = badge.textContent || "";
      if (dt.open) {
        badge.textContent = curText.replace("▾", "▴");
      } else {
        badge.textContent = curText.replace("▴", "▾");
      }
    };
    dt.addEventListener("toggle", syncArrow);
    syncArrow();
  });
}

async function checkTopicComplexityAlignment() {
  const topic = document.getElementById("topic-input")?.value.trim();
  const complexity = document.getElementById("complexity-select")?.value;
  const alertBox = document.getElementById("alignment-alert-box");
  if (!alertBox) return;

  if (!topic || topic.length < 3) {
    alertBox.classList.add("hidden");
    return;
  }

  try {
    const res = await fetch(
      `/api/check-alignment?topic=${encodeURIComponent(
        topic
      )}&target_complexity=${encodeURIComponent(complexity)}`
    );
    if (!res.ok) return;
    const rep = await res.json();
    state.lastAlignmentReport = rep;

    const discBadge = document.getElementById("alignment-discipline-badge");
    const depthMapEl = document.getElementById("alignment-depth-map");
    const actionBtns = document.getElementById("alignment-action-buttons");

    if (discBadge) {
      discBadge.textContent =
        rep.detected_discipline || "Academic Discipline";
    }
    if (depthMapEl && rep.depth_ceiling_map) {
      const dm = rep.depth_ceiling_map;
      depthMapEl.innerHTML = [
        `<li><strong>Year 1 (Foundational):</strong> ${escapeHtml(
          dm.Foundational || ""
        )}</li>`,
        `<li><strong>Year 2 (Intermediate):</strong> ${escapeHtml(
          dm.Intermediate || ""
        )}</li>`,
        `<li><strong>Year 3 (Advanced Ceiling):</strong> ${escapeHtml(
          dm.Advanced || ""
        )}</li>`
      ].join("");
    }

    if (!rep.has_contradiction) {
      alertBox.classList.add("hidden");
      return;
    }

    const titleEl = document.getElementById("alignment-alert-title");
    const msgEl = document.getElementById("alignment-alert-msg");
    const fwEl = document.getElementById("alignment-framework-label");
    const alignBtn = document.getElementById("btn-align-canonical");
    const reframeBtn = document.getElementById("btn-apply-spiral-reframe");
    const alignDetails = document.getElementById("alignment-alert-details");

    if (titleEl) {
      titleEl.style.color = "#8c4f19";
      titleEl.textContent = `Warning: Academic level mismatch (suggested: ${rep.canonical_complexity})`;
    }
    if (msgEl) msgEl.textContent = rep.warning_message;
    if (fwEl) fwEl.textContent = rep.framework_applied;
    if (alignDetails) alignDetails.open = false;
    if (actionBtns) actionBtns.classList.remove("hidden");
    if (alignBtn) {
      alignBtn.textContent = `Switch to ${rep.canonical_complexity}`;
    }
    if (reframeBtn) {
      reframeBtn.textContent = `Keep ${rep.selected_complexity} & Adjust Outline`;
    }
    alertBox.classList.remove("hidden");
  } catch (err) {
    // Non-blocking alignment check
  }
}

async function handleSlideTemplateUpload(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  const statusEl = document.getElementById("slide-template-status");
  const clearBtn = document.getElementById("btn-clear-slide-template");
  const errEl = document.getElementById("error-banner");
  errEl?.classList.add("hidden");

  if (!file.name.toLowerCase().endsWith(".pptx")) {
    showError("Please upload a PowerPoint (.pptx) file for your slide template.");
    e.target.value = "";
    return;
  }

  if (statusEl) {
    statusEl.textContent = `Uploading slide template "${file.name}"...`;
    statusEl.style.color = "var(--muted)";
    statusEl.classList.remove("hidden");
  }

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/export/upload-template", {
      method: "POST",
      body: formData
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) {
      throw new Error(data.detail || "Could not upload slide template.");
    }
    state.activeSlideTemplateId = data.template_id;
    state.activeSlideTemplateName = data.filename || file.name;
    if (statusEl) {
      statusEl.style.color = "var(--emerald)";
      statusEl.textContent = `✓ Slide template active: "${state.activeSlideTemplateName}" (${data.layout_count} layouts ready for .pptx export)`;
      statusEl.classList.remove("hidden");
    }
    clearBtn?.classList.remove("hidden");
  } catch (err) {
    state.activeSlideTemplateId = "";
    state.activeSlideTemplateName = "";
    if (statusEl) statusEl.classList.add("hidden");
    clearBtn?.classList.add("hidden");
    showError(err.message);
  }
}

async function handleCourseOutlinePdfUpload(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  const statusEl = document.getElementById("outline-pdf-status");
  const notesEl = document.getElementById("notes-input");
  const errEl = document.getElementById("error-banner");
  errEl.classList.add("hidden");

  if (statusEl) {
    statusEl.textContent = `Extracting course outline from ${file.name}...`;
    statusEl.classList.remove("hidden");
  }

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/ingest/extract", {
      method: "POST",
      body: formData
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) {
      throw new Error(data.detail || "Failed to extract PDF course outline.");
    }
    notesEl.value = data.extracted_text;
    if (statusEl) {
      statusEl.textContent = `✓ Uploaded & extracted ${data.page_count} page(s) (${data.char_count || data.extracted_text.length} chars) from "${data.filename}" into Course Outline`;
    }
  } catch (err) {
    if (statusEl) statusEl.classList.add("hidden");
    showError(err.message);
  }
}

function getSelectedChapterCount() {
  if (state.currentModule?.theory?.slide_breakdown_notes?.length && state.currentModule._chaptersInitialized) {
    return state.currentModule.theory.slide_breakdown_notes.length;
  }
  const sel = document.getElementById("chapter-count-select");
  return parseInt(sel?.value || "12", 10) || 12;
}

function ensureModuleChaptersInitialized(mod, desiredCount = null, forceResize = false) {
  if (!mod || !mod.theory) return [];
  if (!mod.theory.chapter_overrides || typeof mod.theory.chapter_overrides !== "object") {
    mod.theory.chapter_overrides = {};
  }
  if (!Array.isArray(mod.theory.slide_breakdown_notes)) {
    mod.theory.slide_breakdown_notes = [];
  }

  const sel = document.getElementById("chapter-count-select");
  const targetN = desiredCount || parseInt(sel?.value || "12", 10) || 12;

  if (!mod._chaptersInitialized || forceResize) {
    const concepts = mod.theory.foundational_concepts?.length
      ? mod.theory.foundational_concepts
      : ["Core Concept"];
    const base = [...mod.theory.slide_breakdown_notes];
    while (base.length < targetN) {
      const idx = base.length;
      const concept = concepts[idx % concepts.length];
      const theme = SEMESTER_CHAPTER_THEMES[idx % SEMESTER_CHAPTER_THEMES.length];
      base.push(`${concept} — ${theme}`);
    }
    mod.theory.slide_breakdown_notes = base.slice(0, Math.max(1, targetN));
    mod._chaptersInitialized = true;
  }
  return mod.theory.slide_breakdown_notes;
}

function renderAllChapterViews(module) {
  if (!module) return;
  renderChapterSlideSets(module);
  renderChapterPracticalLabs(module);
  renderChapterMiniChallenges(module);
  renderChapterMiniQuizzes(module);
  renderSupplementalAssetsSection(module);
}

async function persistCurrentModuleIfSaved(changeSummary = "Manual educator edit") {
  if (!state.activeCourseId || !state.activeModuleId || !state.currentModule) return;
  const mod = state.currentModule;
  try {
    await fetch(
      `/api/courses/${state.activeCourseId}/modules/${state.activeModuleId}`,
      {
        method: "PUT",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          module_title: mod.module_title,
          theory: mod.theory,
          practical_application: mod.practical_application,
          problem_solving_scenario: mod.problem_solving_scenario,
          mini_assessment: mod.mini_assessment,
          citations: mod.citations,
          change_summary: changeSummary
        })
      }
    );
  } catch (err) {
    // Non-blocking background sync
  }
}

window.deleteChapterAtIndex = async function (zeroIdx) {
  const mod = state.currentModule;
  if (!mod || !mod.theory) return;
  ensureModuleChaptersInitialized(mod);
  const notes = mod.theory.slide_breakdown_notes;
  if (notes.length <= 1) {
    showError("A course module must keep at least 1 chapter.");
    return;
  }
  if (!window.confirm(`Delete Chapter ${zeroIdx + 1} from slides, labs, mini challenges, and mini quizzes?`)) {
    return;
  }
  const removedKey = notes[zeroIdx];
  notes.splice(zeroIdx, 1);
  if (mod.theory.chapter_overrides && removedKey && mod.theory.chapter_overrides[removedKey]) {
    delete mod.theory.chapter_overrides[removedKey];
  }
  renderAllChapterViews(mod);
  await persistCurrentModuleIfSaved();
};

async function reorderChaptersInModule(fromIdx, toIdx) {
  const mod = state.currentModule;
  if (!mod || !mod.theory) return;
  ensureModuleChaptersInitialized(mod);
  const notes = mod.theory.slide_breakdown_notes;
  if (fromIdx < 0 || toIdx < 0 || fromIdx >= notes.length || toIdx >= notes.length || fromIdx === toIdx) {
    return;
  }
  const [moved] = notes.splice(fromIdx, 1);
  notes.splice(toIdx, 0, moved);
  renderAllChapterViews(mod);
  await persistCurrentModuleIfSaved();
}

function bindChapterDragAndDrop(containerEl) {
  if (!containerEl) return;
  const items = Array.from(containerEl.querySelectorAll("details.chapter-draggable"));
  let draggedIdx = null;
  let dropTargetIdx = null;
  let dropPosition = "above";

  const clearIndicators = () => {
    items.forEach((el) => el.classList.remove("drag-over", "drop-above", "drop-below"));
  };

  // Enable dragging ONLY when pressing the ⋮⋮ handle so all text inside chapters remains selectable!
  items.forEach((item) => {
    item.draggable = false;
    const handle = item.querySelector(".chapter-drag-handle");
    if (handle) {
      const enableDrag = () => {
        item.draggable = true;
      };
      const disableDrag = () => {
        if (draggedIdx === null) item.draggable = false;
      };
      handle.addEventListener("pointerdown", enableDrag);
      handle.addEventListener("mousedown", enableDrag);
      handle.addEventListener("pointerup", disableDrag);
      handle.addEventListener("mouseup", disableDrag);
      // Prevent toggling <details> open/closed when clicking the drag handle
      handle.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
      });
    }

    item.addEventListener("dragstart", (e) => {
      if (!item.draggable) {
        e.preventDefault();
        return;
      }
      draggedIdx = parseInt(item.dataset.chapterIdx, 10);
      item.classList.add("dragging");
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", String(draggedIdx));
      }
    });

    item.addEventListener("dragend", () => {
      item.classList.remove("dragging");
      item.draggable = false;
      clearIndicators();
      draggedIdx = null;
      dropTargetIdx = null;
    });
  });

  // Container-level dragover/drop computes nearest midpoint so dropping BETWEEN chapters always snaps cleanly
  const computeDropSlot = (clientY) => {
    let bestEl = null;
    let bestIdx = null;
    let bestPos = "below";
    let minDist = Infinity;

    items.forEach((el) => {
      const idx = parseInt(el.dataset.chapterIdx, 10);
      const rect = el.getBoundingClientRect();
      const midY = rect.top + rect.height / 2;
      const dist = Math.abs(clientY - midY);
      if (dist < minDist) {
        minDist = dist;
        bestEl = el;
        bestIdx = idx;
        bestPos = clientY < midY ? "above" : "below";
      }
    });

    return { bestEl, bestIdx, bestPos };
  };

  containerEl.ondragover = (e) => {
    if (draggedIdx === null) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
    const { bestEl, bestIdx, bestPos } = computeDropSlot(e.clientY);
    clearIndicators();
    if (bestEl !== null && bestIdx !== null && bestIdx !== draggedIdx) {
      bestEl.classList.add(bestPos === "above" ? "drop-above" : "drop-below");
      dropTargetIdx = bestIdx;
      dropPosition = bestPos;
    } else {
      dropTargetIdx = null;
    }
  };

  containerEl.ondragleave = (e) => {
    if (!containerEl.contains(e.relatedTarget)) {
      clearIndicators();
    }
  };

  containerEl.ondrop = async (e) => {
    if (draggedIdx === null) return;
    e.preventDefault();
    const { bestIdx, bestPos } = computeDropSlot(e.clientY);
    clearIndicators();
    const targetIdx = dropTargetIdx !== null ? dropTargetIdx : bestIdx;
    const pos = dropTargetIdx !== null ? dropPosition : bestPos;
    const fromIdx = draggedIdx;
    draggedIdx = null;
    dropTargetIdx = null;

    if (targetIdx === null || Number.isNaN(targetIdx) || fromIdx === targetIdx) {
      return;
    }
    let insertIdx = pos === "above" ? targetIdx : targetIdx + 1;
    if (fromIdx < insertIdx) insertIdx -= 1;
    if (insertIdx !== fromIdx) {
      await reorderChaptersInModule(fromIdx, insertIdx);
    }
  };
}

function submitNativeDownloadForm(
  formatType,
  docType = "full_lesson",
  rawText = "",
  chapterIndex = ""
) {
  if (!state.currentModule) {
    showError("No course module loaded to export yet.");
    return;
  }
  const form = document.getElementById("native-download-form");
  if (!form) return;
  document.getElementById("dl-module-json").value = JSON.stringify(
    state.currentModule
  );
  document.getElementById("dl-format-type").value = formatType;
  document.getElementById("dl-doc-type").value = docType;
  document.getElementById("dl-raw-text").value = rawText || "";
  const chCountEl = document.getElementById("dl-target-chapters");
  const chIdxEl = document.getElementById("dl-chapter-index");
  const spcEl = document.getElementById("dl-slides-per-chapter");
  const tplEl = document.getElementById("dl-template-id");
  if (chCountEl) chCountEl.value = String(getSelectedChapterCount());
  if (chIdxEl) chIdxEl.value = chapterIndex ? String(chapterIndex) : "";
  if (spcEl) spcEl.value = String(getSelectedSlidesPerChapter());
  if (tplEl) tplEl.value = state.activeSlideTemplateId || "";
  form.submit();
}

window.exportCurrentModulePptx = function (chapterIndex = "") {
  submitNativeDownloadForm("pptx", "slides", "", chapterIndex);
};

window.exportCurrentModulePdf = function (
  docType = "full_lesson",
  chapterIndex = ""
) {
  submitNativeDownloadForm("pdf", docType, "", chapterIndex);
};

window.exportQuizCsv = function (chapterIndex = "") {
  submitNativeDownloadForm("csv", "quiz", "", chapterIndex);
};

window.exportQuizPptx = function (chapterIndex = "") {
  submitNativeDownloadForm("quiz_pptx", "quiz", "", chapterIndex);
};

window.exportQuizBlackboard = function (chapterIndex = "") {
  submitNativeDownloadForm("blackboard", "quiz", "", chapterIndex);
};

window.exportFlashcardsPptx = function () {
  submitNativeDownloadForm("flashcards_pptx", "flashcard", "", "");
};

window.exportGoogleFormsScript = function (chapterIndex = "") {
  submitNativeDownloadForm("gs", "quiz", "", chapterIndex);
};

function bindQuizExportModal() {
  const modal = document.getElementById("quiz-export-modal");
  const form = document.getElementById("quiz-export-form");
  if (!modal || !form) return;

  const customInput = document.getElementById("quiz-custom-format-input");
  const customRadio = document.getElementById("radio-quiz-fmt-custom");
  const alertEl = document.getElementById("quiz-export-alert");
  const loadingEl = document.getElementById("quiz-custom-loading");
  const loadingTextEl = document.getElementById("quiz-custom-loading-text");
  const resultEl = document.getElementById("quiz-custom-result");
  const submitBtn = document.getElementById("btn-confirm-quiz-export");

  document.getElementById("btn-close-quiz-export")?.addEventListener("click", () => modal.close());
  document.getElementById("btn-cancel-quiz-export")?.addEventListener("click", () => modal.close());

  const cards = Array.from(form.querySelectorAll("[data-quiz-fmt]"));
  const setActiveCard = (fmtVal) => {
    cards.forEach((c) => {
      const isMatch = c.dataset.quizFmt === fmtVal;
      c.classList.toggle("active", isMatch);
      const r = c.querySelector("input[type='radio']");
      if (r && isMatch) r.checked = true;
    });
    if (submitBtn) {
      submitBtn.textContent =
        fmtVal === "ai_custom" ? "Search Format & Export with AI" : "Export Selected Format";
    }
  };

  cards.forEach((card) => {
    const radio = card.querySelector("input[type='radio']");
    radio?.addEventListener("change", () => {
      setActiveCard(card.dataset.quizFmt);
      alertEl?.classList.add("hidden");
    });
  });

  // Focusing or typing into the custom format input automatically selects "AI Format Search & Export"
  customInput?.addEventListener("focus", () => {
    if (customRadio) setActiveCard("ai_custom");
  });
  customInput?.addEventListener("input", () => {
    if (customRadio) setActiveCard("ai_custom");
    alertEl?.classList.add("hidden");
  });

  // Quick-fill example chips
  form.querySelectorAll(".quiz-custom-chip").forEach((chip) => {
    chip.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const sample = chip.dataset.formatSample || chip.textContent.trim();
      if (customInput) {
        customInput.value = sample;
        customInput.focus();
      }
      setActiveCard("ai_custom");
      alertEl?.classList.add("hidden");
    });
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alertEl?.classList.add("hidden");
    resultEl?.classList.add("hidden");

    const chosen = form.querySelector("input[name='quiz_export_format']:checked")?.value || "quiz_pptx";
    const chIdx = state.activeQuizExportChapterIndex || "";

    if (chosen !== "ai_custom") {
      modal.close();
      if (chosen === "quiz_pptx") {
        window.exportQuizPptx(chIdx);
      } else if (chosen === "blackboard") {
        window.exportQuizBlackboard(chIdx);
      } else if (chosen === "gforms") {
        window.openGoogleFormsModal(chIdx);
      } else if (chosen === "quiz_student") {
        window.exportCurrentModulePdf("quiz_student", chIdx);
      } else if (chosen === "quiz_answer_key") {
        window.exportCurrentModulePdf("quiz_answer_key", chIdx);
      } else if (chosen === "csv") {
        window.exportQuizCsv(chIdx);
      }
      return;
    }

    // AI Custom Format Search & Export
    const requestedFormat = (customInput?.value || "").trim();
    if (requestedFormat.length < 2) {
      if (alertEl) {
        alertEl.textContent = "Please type the quiz format you want (e.g., Moodle GIFT, Kahoot CSV, Canvas QTI XML, Blooket, Aiken, Anki).";
        alertEl.classList.remove("hidden");
      }
      customInput?.focus();
      return;
    }

    if (loadingTextEl) {
      loadingTextEl.textContent = `Searching "${requestedFormat}" import specification and converting quiz...`;
    }
    loadingEl?.classList.remove("hidden");
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Searching & Formatting...";
    }

    try {
      const fd = new FormData();
      fd.append("module_json", JSON.stringify(state.currentModule));
      fd.append("requested_format", requestedFormat);
      fd.append("target_chapters", String(getSelectedChapterCount()));
      fd.append("chapter_index", chIdx ? String(chIdx) : "");
      fd.append("template_id", state.uploadedSlideTemplate?.template_id || "");

      const res = await fetch("/api/export/quiz-custom", {
        method: "POST",
        body: fd
      });

      if (!res.ok) {
        let errDetail = "Unable to export custom quiz format.";
        try {
          const errJson = await res.json();
          if (errJson?.detail) errDetail = errJson.detail;
        } catch (_) {}
        throw new Error(errDetail);
      }

      const blob = await res.blob();
      const rawFilename = res.headers.get("X-Scholar-Filename");
      const filename = rawFilename
        ? decodeURIComponent(rawFilename)
        : `scholar_ai_quiz_${requestedFormat.toLowerCase().replace(/[^a-z0-9]+/g, "_")}.txt`;
      const fmtName = res.headers.get("X-Scholar-Export-Format")
        ? decodeURIComponent(res.headers.get("X-Scholar-Export-Format"))
        : requestedFormat;
      const engineUsed = res.headers.get("X-Scholar-Export-Engine")
        ? decodeURIComponent(res.headers.get("X-Scholar-Export-Engine"))
        : "AI Format Exporter";
      const importTip = res.headers.get("X-Scholar-Import-Instructions")
        ? decodeURIComponent(res.headers.get("X-Scholar-Import-Instructions"))
        : "Your formatted quiz file has been downloaded.";

      // Trigger browser download cleanly
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = dlUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(dlUrl), 1500);

      if (resultEl) {
        resultEl.innerHTML = `
          <div><strong>Downloaded:</strong> <code>${escapeHtml(filename)}</code> (${escapeHtml(fmtName)})</div>
          <div style="margin-top:0.25rem;"><strong>How to import:</strong> ${escapeHtml(importTip)}</div>
          <div class="muted small" style="margin-top:0.2rem; color:#2b5b3e;">Format Engine: ${escapeHtml(engineUsed)}</div>`;
        resultEl.classList.remove("hidden");
      }
    } catch (err) {
      if (alertEl) {
        alertEl.textContent = err.message || "Failed to search and export custom quiz format.";
        alertEl.classList.remove("hidden");
      }
    } finally {
      loadingEl?.classList.add("hidden");
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = "Search Format & Export with AI";
      }
    }
  });
}

window.openQuizExportModal = function (chapterIndex = "") {
  if (!state.currentModule) {
    showError("No course module loaded to export yet.");
    return;
  }
  const modal = document.getElementById("quiz-export-modal");
  if (!modal) return;
  state.activeQuizExportChapterIndex = chapterIndex ? String(chapterIndex) : "";
  const titleEl = document.getElementById("quiz-export-modal-title");
  if (titleEl) {
    titleEl.textContent = chapterIndex
      ? `Export Chapter ${chapterIndex} Mini Quiz — Choose or Type Format`
      : "Export Full Quiz — Choose or Type Any Format";
  }
  document.getElementById("quiz-export-alert")?.classList.add("hidden");
  document.getElementById("quiz-custom-loading")?.classList.add("hidden");
  document.getElementById("quiz-custom-result")?.classList.add("hidden");
  modal.showModal();
};

function bindGoogleFormsModal() {
  const modal = document.getElementById("google-forms-modal");
  if (!modal) return;
  document.getElementById("btn-close-gforms")?.addEventListener("click", () => modal.close());
  document.getElementById("btn-cancel-gforms")?.addEventListener("click", () => modal.close());

  document.getElementById("btn-download-gforms-script")?.addEventListener("click", () => {
    window.exportGoogleFormsScript(state.activeGFormsChapterIndex || "");
  });

  document.getElementById("btn-copy-gforms-script")?.addEventListener("click", async () => {
    const codeText = state.activeGFormsScript || "";
    const statusEl = document.getElementById("gforms-copy-status");
    if (!codeText) return;
    try {
      await navigator.clipboard.writeText(codeText);
      if (statusEl) {
        statusEl.textContent = "Copied! Now paste into script.google.com and click Run.";
        statusEl.classList.remove("hidden");
      }
    } catch (err) {
      const ta = document.createElement("textarea");
      ta.value = codeText;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      if (statusEl) {
        statusEl.textContent = "Copied! Now paste into script.google.com and click Run.";
        statusEl.classList.remove("hidden");
      }
    }
  });
}

window.openGoogleFormsModal = async function (chapterIndex = "") {
  if (!state.currentModule) {
    showError("No course module loaded to export yet.");
    return;
  }
  const modal = document.getElementById("google-forms-modal");
  const titleEl = document.getElementById("gforms-modal-title");
  const previewEl = document.getElementById("gforms-script-preview");
  const statusEl = document.getElementById("gforms-copy-status");
  if (!modal || !previewEl) return;

  state.activeGFormsChapterIndex = chapterIndex ? String(chapterIndex) : "";
  state.activeGFormsScript = "";
  if (statusEl) statusEl.classList.add("hidden");
  if (titleEl) {
    titleEl.textContent = chapterIndex
      ? `Export Chapter ${chapterIndex} Mini Quiz to Google Forms`
      : "Export Full Module Quiz to Google Forms";
  }
  previewEl.textContent = "Generating Google Apps Script (.gs)...";
  modal.showModal();

  try {
    const numChapters = getSelectedChapterCount();
    const qs = new URLSearchParams({ target_chapters: String(numChapters) });
    if (chapterIndex) qs.set("chapter_index", String(chapterIndex));
    const res = await fetch(`/api/export/google-forms-script?${qs.toString()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state.currentModule)
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) throw new Error(data.detail || "Failed to build Google Forms script.");
    state.activeGFormsScript = data.script || "";
    previewEl.textContent = state.activeGFormsScript;
    if (titleEl) {
      titleEl.textContent = `Google Forms Export: ${data.quiz_title} (${data.question_count} Questions)`;
    }
  } catch (err) {
    previewEl.textContent = `Error: ${err.message}`;
  }
};

async function handlePreviewExtract() {
  const fileInput = document.getElementById("syllabus-file");
  const previewEl = document.getElementById("extract-preview");
  const errEl = document.getElementById("error-banner");
  errEl.classList.add("hidden");

  if (!fileInput.files || fileInput.files.length === 0) {
    showError("Please select a .pdf, .txt, or .md file first.");
    return;
  }

  const formData = new FormData();
  formData.append("file", fileInput.files[0]);

  try {
    const res = await fetch("/api/ingest/extract", {
      method: "POST",
      body: formData
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) {
      throw new Error(data.detail || "Document extraction failed.");
    }
    previewEl.classList.remove("hidden");
    previewEl.textContent = `[Extracted ${data.character_count} chars from ${data.filename} (${data.page_count} page(s))]\n\n${data.extracted_text.slice(0, 800)}...`;
  } catch (err) {
    showError(err.message);
  }
}

async function checkDuplicateCourseTopic() {
  const topic = document.getElementById("topic-input")?.value.trim() || "";
  const complexity = document.getElementById("complexity-select")?.value || "Foundational";
  const alertBox = document.getElementById("duplicate-course-alert");
  if (!alertBox) return null;

  if (topic.length < 3) {
    state.lastDuplicateReport = null;
    alertBox.classList.add("hidden");
    return null;
  }

  try {
    const res = await fetch(
      `/api/courses/check-duplicate?user_id=${encodeURIComponent(
        state.currentUserId
      )}&topic=${encodeURIComponent(topic)}&target_complexity=${encodeURIComponent(
        complexity
      )}`,
      { headers: getAuthHeaders() }
    );
    if (!res.ok) return null;
    const rep = await res.json();
    state.lastDuplicateReport = rep;

    const confirmKey = `${state.currentUserId}|${complexity}|${topic.toLowerCase()}`;
    if (!rep.has_duplicate || state.confirmedDuplicateKey === confirmKey) {
      alertBox.classList.add("hidden");
      return rep;
    }

    const titleEl = document.getElementById("duplicate-alert-title");
    const msgEl = document.getElementById("duplicate-alert-msg");
    const openBtn = document.getElementById("btn-dup-open-existing");
    const dupDetails = document.getElementById("duplicate-alert-details");
    const top = rep.matches?.[0];

    if (rep.duplicate_scope === "same_level_course") {
      alertBox.classList.add("warning-amber");
      alertBox.classList.remove("warning-sage");
      if (titleEl) {
        titleEl.style.color = "#8c4f19";
        titleEl.textContent = "Warning: Duplicate course detected";
      }
    } else {
      alertBox.classList.add("warning-sage");
      alertBox.classList.remove("warning-amber");
      if (titleEl) {
        titleEl.style.color = "var(--primary-hover)";
        titleEl.textContent = "Notice: Similar course found at another level";
      }
    }
    if (dupDetails) dupDetails.open = false;
    if (msgEl) msgEl.textContent = rep.warning_message || "";
    if (openBtn && top) {
      openBtn.textContent = `Open "${top.course_title.slice(0, 32)}${
        top.course_title.length > 32 ? "..." : ""
      }"`;
    }
    alertBox.classList.remove("hidden");
    return rep;
  } catch (err) {
    return null;
  }
}

async function handleGenerateSubmit(e) {
  e.preventDefault();
  const topic = document.getElementById("topic-input").value.trim();
  const complexity = document.getElementById("complexity-select").value;

  // Guard against accidental same-level double generation (Proposal Pages 15-18 soft warning)
  const confirmKey = `${state.currentUserId}|${complexity}|${topic.toLowerCase()}`;
  if (state.confirmedDuplicateKey !== confirmKey) {
    const dupRep = await checkDuplicateCourseTopic();
    if (dupRep && dupRep.has_duplicate && dupRep.duplicate_scope === "same_level_course") {
      const alertBox = document.getElementById("duplicate-course-alert");
      if (alertBox) {
        alertBox.classList.remove("hidden");
        alertBox.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      return;
    }
  }

  // Ask educator which Module to place this generated topic under (New Module vs Existing Module)
  await openModuleTargetModal(topic);
}

function bindModuleTargetModal() {
  const modal = document.getElementById("module-target-modal");
  const form = document.getElementById("module-target-form");
  if (!modal || !form) return;

  const radioNew = document.getElementById("radio-target-new");
  const radioExisting = document.getElementById("radio-target-existing");
  const cardNew = document.getElementById("choice-card-new");
  const cardExisting = document.getElementById("choice-card-existing");
  const groupNew = document.getElementById("target-new-module-group");
  const groupExisting = document.getElementById("target-existing-module-group");

  const syncModeUI = () => {
    const isExisting = radioExisting?.checked;
    cardNew?.classList.toggle("active", !isExisting);
    cardExisting?.classList.toggle("active", Boolean(isExisting));
    groupNew?.classList.toggle("hidden", Boolean(isExisting));
    groupExisting?.classList.toggle("hidden", !isExisting);
  };

  radioNew?.addEventListener("change", syncModeUI);
  radioExisting?.addEventListener("change", syncModeUI);
  document.getElementById("btn-close-module-target")?.addEventListener("click", () => modal.close());
  document.getElementById("btn-cancel-module-target")?.addEventListener("click", () => modal.close());

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const alertEl = document.getElementById("module-target-alert");
    alertEl?.classList.add("hidden");

    const mode = radioExisting?.checked ? "existing" : "new";
    const newModuleTitle = document.getElementById("target-new-module-title")?.value.trim() || "";
    const existingCourseId = parseInt(
      document.getElementById("target-existing-module-select")?.value || "0",
      10
    );

    if (mode === "new" && newModuleTitle.length < 3) {
      if (alertEl) {
        alertEl.textContent = "Please enter a Module Name (at least 3 characters).";
        alertEl.classList.remove("hidden");
      }
      return;
    }
    if (mode === "existing" && !existingCourseId) {
      if (alertEl) {
        alertEl.textContent = "Please choose an existing module from the dropdown, or select 'Create a New Module'.";
        alertEl.classList.remove("hidden");
      }
      return;
    }

    modal.close();
    await executeTopicGeneration({ mode, newModuleTitle, existingCourseId });
  });
}

async function openModuleTargetModal(topicText) {
  const modal = document.getElementById("module-target-modal");
  if (!modal) {
    await executeTopicGeneration({ mode: "new", newModuleTitle: topicText, existingCourseId: 0 });
    return;
  }

  document.getElementById("module-target-alert")?.classList.add("hidden");
  const titleInput = document.getElementById("target-new-module-title");
  if (titleInput) {
    titleInput.value = (topicText || "New STEM Module").split(":")[0].trim().slice(0, 90);
  }

  // Fetch up-to-date list of this educator's modules
  let courses = [];
  try {
    const res = await fetch(`/api/courses/?user_id=${state.currentUserId}`, {
      headers: getAuthHeaders()
    });
    if (res.ok) courses = await res.json();
  } catch (err) {
    courses = state.myCoursesCache || [];
  }

  const sel = document.getElementById("target-existing-module-select");
  const radioNew = document.getElementById("radio-target-new");
  const radioExisting = document.getElementById("radio-target-existing");
  const cardNew = document.getElementById("choice-card-new");
  const cardExisting = document.getElementById("choice-card-existing");
  const groupNew = document.getElementById("target-new-module-group");
  const groupExisting = document.getElementById("target-existing-module-group");

  if (sel) {
    if (courses.length > 0) {
      const selfMade = courses.filter((c) => c.source_type !== "community_saved");
      const commSaved = courses.filter((c) => c.source_type === "community_saved");
      let html = "";
      if (selfMade.length) {
        html += `<optgroup label="Self-Made Modules">${selfMade
          .map(
            (c) =>
              `<option value="${c.course_id}">${escapeHtml(c.course_title)} (${c.module_count} topic${
                c.module_count === 1 ? "" : "s"
              } • ${escapeHtml(c.target_complexity)})</option>`
          )
          .join("")}</optgroup>`;
      }
      if (commSaved.length) {
        html += `<optgroup label="Saved from Community Library">${commSaved
          .map(
            (c) =>
              `<option value="${c.course_id}">${escapeHtml(c.course_title)} (${c.module_count} topic${
                c.module_count === 1 ? "" : "s"
              } • ${escapeHtml(c.target_complexity)})</option>`
          )
          .join("")}</optgroup>`;
      }
      sel.innerHTML = html;
      if (radioExisting) radioExisting.disabled = false;
      cardExisting?.classList.remove("disabled-choice");
    } else {
      sel.innerHTML = `<option value="">No existing modules yet — create a new module instead</option>`;
      if (radioExisting) radioExisting.disabled = true;
      cardExisting?.classList.add("disabled-choice");
    }
  }

  if (radioNew) radioNew.checked = true;
  if (radioExisting) radioExisting.checked = false;
  cardNew?.classList.add("active");
  cardExisting?.classList.remove("active");
  groupNew?.classList.remove("hidden");
  groupExisting?.classList.add("hidden");

  modal.showModal();
}

function getEstimatedGenerationSeconds(modelId = "") {
  const m = (modelId || "").toLowerCase();
  if (m.includes("flash-lite")) return 32;
  if (m.includes("qwen")) return 38;
  if (m.includes("gpt-oss")) return 42;
  if (m.includes("gemini-3-flash")) return 48;
  if (m.includes("gemma")) return 65;
  if (m.includes("nemotron")) return 95;
  return 45;
}

function startGenerationLoadingScreen({ topic, model, targetLabel }) {
  stopGenerationLoadingScreen();
  state.isGenerating = true;
  const studioPanel = document.getElementById("studio-control-panel");
  const loadingBanner = document.getElementById("loading-banner");
  const errEl = document.getElementById("error-banner");
  const targetBadge = document.getElementById("loading-target-badge");
  const titleEl = document.getElementById("loading-title");
  const stepEl = document.getElementById("loading-step");
  const countdownEl = document.getElementById("loading-countdown-display");
  const progressEl = document.getElementById("loading-progress-fill");
  const s1 = document.getElementById("loading-stage-1");
  const s2 = document.getElementById("loading-stage-2");
  const s3 = document.getElementById("loading-stage-3");

  errEl?.classList.add("hidden");
  studioPanel?.classList.add("hidden");
  loadingBanner?.classList.remove("hidden");

  if (targetBadge) targetBadge.textContent = targetLabel || "Saving to Module";
  if (titleEl) {
    const shortTopic = smartTruncate(topic || "New Topic", 64);
    titleEl.textContent = `Generating "${shortTopic}"`;
  }

  const totalEst = getEstimatedGenerationSeconds(model);
  const estLow = Math.max(20, Math.round(totalEst * 0.75));
  const estHigh = Math.round(totalEst * 1.35);
  let elapsed = 0;

  const updateTick = () => {
    // Smooth asymptotic progress curve that never freezes prematurely at 10s
    const pct =
      elapsed <= totalEst
        ? Math.min(88, Math.max(5, Math.round((elapsed / totalEst) * 82) + 5))
        : Math.min(96, 88 + Math.round((1 - Math.exp(-(elapsed - totalEst) / 35)) * 8));
    if (progressEl) progressEl.style.width = `${pct}%`;

    if (countdownEl) {
      countdownEl.textContent =
        elapsed <= totalEst
          ? `${elapsed}s elapsed • typical ${estLow}–${estHigh}s`
          : `${elapsed}s elapsed • finishing quality checks...`;
    }

    const ratio = elapsed / totalEst;
    if (ratio < 0.28) {
      if (stepEl) stepEl.textContent = "Step 1 of 3: Checking your topic and finding suitable teaching sources...";
      s1?.classList.add("active");
      s1?.classList.remove("done");
      s2?.classList.remove("active", "done");
      s3?.classList.remove("active", "done");
    } else if (ratio < 0.78) {
      if (stepEl) stepEl.textContent = "Step 2 of 3: Writing your slides, practical activity, challenge, and quiz...";
      s1?.classList.remove("active");
      s1?.classList.add("done");
      s2?.classList.add("active");
      s2?.classList.remove("done");
      s3?.classList.remove("active", "done");
    } else if (elapsed <= totalEst + 25) {
      if (stepEl) stepEl.textContent = "Step 3 of 3: Cross-checking lesson facts, safety order, and saving...";
      s1?.classList.remove("active");
      s1?.classList.add("done");
      s2?.classList.remove("active");
      s2?.classList.add("done");
      s3?.classList.add("active");
    } else {
      if (stepEl) stepEl.textContent = "Still working — the AI review step is taking a little longer than usual. Thank you for waiting...";
      s1?.classList.remove("active");
      s1?.classList.add("done");
      s2?.classList.remove("active");
      s2?.classList.add("done");
      s3?.classList.add("active");
    }
  };

  updateTick();
  state.loadingCountdownTimer = setInterval(() => {
    elapsed += 1;
    updateTick();
  }, 1000);
}

function stopGenerationLoadingScreen() {
  state.isGenerating = false;
  if (state.loadingCountdownTimer) {
    clearInterval(state.loadingCountdownTimer);
    state.loadingCountdownTimer = null;
  }
  document.getElementById("loading-banner")?.classList.add("hidden");
  document.getElementById("studio-control-panel")?.classList.remove("hidden");
}

function bindLowSourcesModal() {
  const modal = document.getElementById("low-sources-modal");
  if (!modal) return;

  const closeAndFocusTopic = () => {
    modal.close();
    state.pendingLowSourcesGeneration = null;
    const topicEl = document.getElementById("topic-input");
    topicEl?.focus();
  };

  document.getElementById("btn-close-low-sources")?.addEventListener("click", closeAndFocusTopic);
  document.getElementById("btn-low-sources-cancel")?.addEventListener("click", closeAndFocusTopic);

  document.getElementById("btn-low-sources-upload")?.addEventListener("click", () => {
    modal.close();
    state.pendingLowSourcesGeneration = null;
    const pdfBtn = document.getElementById("btn-upload-outline-pdf") || document.getElementById("outline-pdf-input");
    if (pdfBtn) pdfBtn.click();
  });

  document.getElementById("btn-low-sources-proceed")?.addEventListener("click", () => {
    const pending = state.pendingLowSourcesGeneration;
    modal.close();
    state.pendingLowSourcesGeneration = null;
    if (pending) {
      executeTopicGeneration({ ...pending, allowLowSources: true });
    }
  });
}

function openLowSourcesModal(detail, pendingTarget) {
  const modal = document.getElementById("low-sources-modal");
  if (!modal) return;
  state.pendingLowSourcesGeneration = pendingTarget;

  const msgEl = document.getElementById("low-sources-message");
  if (msgEl) {
    msgEl.textContent =
      detail?.message ||
      "Not enough reliable sources were found for this topic.";
  }

  const listWrap = document.getElementById("low-sources-list-wrap");
  const listEl = document.getElementById("low-sources-list");
  const titles = Array.isArray(detail?.verified_titles) ? detail.verified_titles : [];
  if (listWrap && listEl) {
    if (titles.length > 0) {
      listEl.innerHTML = titles.map((t) => `<li>${escapeHtml(t)}</li>`).join("");
      listWrap.classList.remove("hidden");
    } else {
      listEl.innerHTML = "";
      listWrap.classList.add("hidden");
    }
  }
  modal.showModal();
}

async function executeTopicGeneration({ mode, newModuleTitle, existingCourseId, allowLowSources = false }) {
  const topic = document.getElementById("topic-input").value.trim();
  const complexity = document.getElementById("complexity-select").value;
  const notes = document.getElementById("notes-input").value.trim();
  const [provider, model] = document
    .getElementById("model-select")
    .value.split("|");

  const btnGen = document.getElementById("btn-generate");
  btnGen.disabled = true;

  let targetLabel = `Creating New Module: ${newModuleTitle || topic.slice(0, 40)}`;
  if (mode === "existing" && existingCourseId) {
    const existingObj = (state.myCoursesCache || []).find((c) => c.course_id === existingCourseId);
    targetLabel = `Appending to Module: ${existingObj ? existingObj.course_title : `#${existingCourseId}`}`;
  }
  startGenerationLoadingScreen({ topic, model, targetLabel });

  try {
    // Path A: Appending directly into an Existing Module (injects prior-topic continuity & auto-saves!)
    if (mode === "existing" && existingCourseId && state.inputMode !== "upload") {
      const res = await fetch(`/api/courses/${existingCourseId}/generate-module`, {
        method: "POST",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          topic,
          additional_notes: notes,
          insert_after_sequence: null,
          provider,
          model,
          allow_low_sources: Boolean(allowLowSources)
        })
      });
      const data = await safeParseJsonResponse(res);
      if (res.status === 409 && data?.detail?.code === "insufficient_sources") {
        stopGenerationLoadingScreen();
        openLowSourcesModal(data.detail, { mode, newModuleTitle, existingCourseId });
        return;
      }
      if (!res.ok) {
        const detail =
          typeof data.detail === "string"
            ? data.detail
            : data.detail?.message || JSON.stringify(data.detail);
        throw new Error(detail);
      }

      state.activeCourseId = data.course?.course_id || existingCourseId;
      state.activeModuleId = data.new_module?.module_id || null;
      renderModuleIntoStudio(
        {
          ...data.new_module,
          target_complexity: data.course?.target_complexity || complexity
        },
        data.generation_telemetry || {}
      );
      await fetchUsers();
      await loadMyCourses();
      await fetchAiTestingDecisionLogs();
      switchWorkspaceView("viewer");
      return;
    }

    // Path B: Generate topic then save into New Module (or append if upload + existing)
    let res;
    if (state.inputMode === "upload") {
      const fileInput = document.getElementById("syllabus-file");
      if (!fileInput.files || fileInput.files.length === 0) {
        throw new Error(
          "Please attach a .pdf or .txt syllabus file in Upload mode, or switch to Topic mode."
        );
      }
      const formData = new FormData();
      formData.append("file", fileInput.files[0]);
      if (topic) formData.append("topic", topic);
      formData.append("target_complexity", complexity);
      if (notes) formData.append("additional_notes", notes);
      formData.append("provider", provider);
      formData.append("model", model);

      res = await fetch("/api/ingest/generate", {
        method: "POST",
        body: formData
      });
    } else {
      res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          topic,
          target_complexity: complexity,
          additional_notes: notes,
          provider,
          model,
          allow_low_sources: Boolean(allowLowSources)
        })
      });
    }

    const data = await safeParseJsonResponse(res);
    if (res.status === 409 && data?.detail?.code === "insufficient_sources") {
      stopGenerationLoadingScreen();
      openLowSourcesModal(data.detail, { mode, newModuleTitle, existingCourseId });
      return;
    }
    if (!res.ok) {
      const detail =
        typeof data.detail === "string"
          ? data.detail
          : data.detail?.message || JSON.stringify(data.detail);
      throw new Error(detail);
    }

    // Auto-save into the chosen Module so it immediately appears in My Courses with Version History v1 active
    state.activeCourseId = null;
    state.activeModuleId = null;
    try {
      if (mode === "existing" && existingCourseId) {
        const appRes = await fetch(`/api/courses/${existingCourseId}/modules`, {
          method: "POST",
          headers: getAuthHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify(data.module)
        });
        if (appRes.ok) {
          const savedCourse = await appRes.json();
          state.activeCourseId = savedCourse.course_id;
          state.activeModuleId =
            savedCourse.modules?.[savedCourse.modules.length - 1]?.module_id || null;
        }
      } else {
        const createRes = await fetch("/api/courses/", {
          method: "POST",
          headers: getAuthHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({
            user_id: state.currentUserId,
            course_title: newModuleTitle || data.module.module_title,
            target_complexity: data.module.target_complexity || complexity,
            modules: [data.module]
          })
        });
        if (createRes.ok) {
          const savedCourse = await createRes.json();
          state.activeCourseId = savedCourse.course_id;
          state.activeModuleId = savedCourse.modules?.[0]?.module_id || null;
        }
      }
      await fetchUsers();
      await loadMyCourses();
    } catch (saveErr) {
      console.warn("Auto-save to chosen module skipped:", saveErr);
    }

    renderModuleIntoStudio(data.module, {
      provider_used: data.provider_used,
      model_used: data.model_used,
      validator_model_used: data.validator_model_used,
      peer_validation_report: data.peer_validation_report,
      latency_seconds: data.latency_seconds,
      retry_count: data.retry_count,
      retrieval_source_used: data.retrieval_source_used,
      external_resources_found: data.external_resources_found,
      used_fallback_cache: data.used_fallback_cache,
      fallback_reason: data.fallback_reason
    });
    await fetchAiTestingDecisionLogs();
    switchWorkspaceView("viewer");
  } catch (err) {
    showError(err.message);
  } finally {
    stopGenerationLoadingScreen();
    btnGen.disabled = false;
  }
}

function showError(msg) {
  const errEl = document.getElementById("error-banner");
  errEl.textContent = msg;
  errEl.classList.remove("hidden");
}

// ============================================================================
// 4. RENDER 4-TIER MODULE & TELEMETRY INTO STUDIO
// ============================================================================
function renderModuleIntoStudio(module, telemetry = {}) {
  state.currentModule = module;
  state.currentTelemetry = telemetry;

  document.getElementById("empty-studio-state").classList.add("hidden");
  document.getElementById("module-workspace").classList.remove("hidden");

  // Top Header & Telemetry
  document.getElementById("mod-complexity-badge").textContent =
    module.target_complexity || "Foundational";
  document.getElementById("mod-title-display").textContent =
    module.module_title;

  // Always keep Version History button visible; update context badge & Save button label to prevent double-saving
  const ctxBadge = document.getElementById("mod-course-context-badge");
  const saveBtn = document.getElementById("btn-save-course");
  if (ctxBadge) {
    if (state.activeCourseId && state.activeModuleId) {
      ctxBadge.className = "badge published";
      ctxBadge.textContent = "Saved in My Courses";
    } else {
      ctxBadge.className = "badge draft";
      ctxBadge.textContent = "Unsaved Draft";
    }
  }
  if (saveBtn) {
    saveBtn.textContent =
      state.activeCourseId && state.activeModuleId ? "Save Changes" : "Save Course";
  }

  // Toggle Safe Cached Fallback banner if fallback was triggered
  const fbBanner = document.getElementById("fallback-cache-banner");
  const fbReason = document.getElementById("fallback-cache-reason");
  if (fbBanner && fbReason) {
    if (telemetry?.used_fallback_cache) {
      fbReason.textContent =
        telemetry.fallback_reason ||
        "Live AI providers were temporarily busy; loaded a saved backup lesson.";
      fbBanner.classList.remove("hidden");
    } else {
      fbBanner.classList.add("hidden");
    }
  }

  // Null-safe optional telemetry updates (removed from Lesson Viewer in v2.0.0)
  const s1SourceEl = document.getElementById("telemetry-stage1-source");
  const s1CountEl = document.getElementById("telemetry-stage1-count");
  if (s1SourceEl && s1CountEl) {
    s1SourceEl.textContent = telemetry.retrieval_source_used || "Academic Literature";
    const extCount = telemetry.external_resources_found ?? (module.citations?.length || 4);
    s1CountEl.textContent = `${extCount} Citations Grounded`;
  }
  const synthModelEl = document.getElementById("telemetry-synth-model");
  if (synthModelEl) synthModelEl.textContent = telemetry.model_used || "";
  const synthProvEl = document.getElementById("telemetry-synth-provider");
  if (synthProvEl) synthProvEl.textContent = telemetry.provider_used || "";
  const latencyEl = document.getElementById("telemetry-latency");
  if (latencyEl) {
    latencyEl.textContent = `Latency: ${telemetry.latency_seconds ?? "N/A"}s (${telemetry.retry_count ?? 0} retries)`;
  }
  const auditorModelEl = document.getElementById("telemetry-auditor-model");
  if (auditorModelEl) {
    auditorModelEl.textContent =
      telemetry.validator_model_used ||
      telemetry.peer_validation_report?.auditor_model ||
      "";
  }
  const rep = telemetry.peer_validation_report;
  const scoresEl = document.getElementById("telemetry-auditor-scores");
  const notesEl = document.getElementById("telemetry-auditor-notes");
  if (scoresEl && notesEl) {
    if (rep) {
      const p1 = rep.prerequisite_consistency_passed ? "PASS" : "FLAG";
      const p2 = rep.factual_and_quiz_accuracy_passed ? "PASS" : "FLAG";
      const p3 = rep.blooms_taxonomy_alignment_passed ? "PASS" : "FLAG";
      scoresEl.textContent = `Prerequisites: ${p1} • Quiz Facts: ${p2} • Bloom's: ${p3} (${rep.confidence_score}/5.0)`;
      notesEl.textContent = (rep.critique_notes || []).join(" | ");
      notesEl.classList.remove("hidden");
    } else {
      notesEl.classList.add("hidden");
    }
  }

  // Tier 1: Theory
  const t = module.theory;
  document.getElementById("theory-title").textContent = t.title;
  document.getElementById("theory-concepts").innerHTML = (
    t.foundational_concepts || []
  )
    .map((c) => `<span class="concept-chip">${formatInlineRichHtml(c)}</span>`)
    .join("");
  document.getElementById("theory-rules").innerHTML = (
    t.core_syntax_or_rules || []
  )
    .map((r) => `<li>${formatInlineRichHtml(r)}</li>`)
    .join("");
  const theoryExpEl = document.getElementById("theory-explanation");
  if (theoryExpEl) {
    theoryExpEl.classList.add("rich-prose");
    theoryExpEl.innerHTML = formatRichProseHtml(t.detailed_explanation);
  }
  ensureModuleChaptersInitialized(module);
  renderChapterSlideSets(module);

  // Tier 2: Practical Application
  const p = module.practical_application;
  document.getElementById("practical-title").textContent = p.project_title;
  document.getElementById("practical-prereqs").innerHTML = (
    p.prerequisites_covered || []
  )
    .map((c) => `<span class="concept-chip">✓ ${formatInlineRichHtml(c)}</span>`)
    .join("");
  document.getElementById("practical-steps").innerHTML = (p.steps || [])
    .map(
      (st) => `
      <div class="step-item">
        <div class="step-title">Step ${st.step_number}: ${formatInlineRichHtml(
          st.instruction
        )}</div>
        ${
          isMeaningfulCodeForTopic(st.code_or_command, module)
            ? `<pre class="code-block"><code>${escapeHtml(
                st.code_or_command
              )}</code></pre>`
            : ""
        }
        <div class="expected-box"><strong>Expected Verification Outcome:</strong> ${formatInlineRichHtml(
          st.expected_outcome
        )}</div>
      </div>`
    )
    .join("");
  const solBlockEl = document.getElementById("practical-solution-block");
  const solCodeEl = document.getElementById("practical-solution");
  if (isMeaningfulCodeForTopic(p.complete_solution_code, module)) {
    if (solCodeEl) solCodeEl.textContent = p.complete_solution_code.trim();
    solBlockEl?.classList.remove("hidden");
  } else {
    if (solCodeEl) solCodeEl.textContent = "";
    solBlockEl?.classList.add("hidden");
  }
  renderChapterPracticalLabs(module);

  // Tier 3: Problem-Solving Scenario
  const sc = module.problem_solving_scenario;
  document.getElementById("scenario-title").textContent = sc.scenario_title;
  const scCtxEl = document.getElementById("scenario-context");
  if (scCtxEl) {
    scCtxEl.classList.add("rich-prose");
    scCtxEl.innerHTML = formatRichProseHtml(sc.background_context);
  }
  const scChalEl = document.getElementById("scenario-challenge");
  if (scChalEl) {
    scChalEl.innerHTML = formatInlineRichHtml(sc.unguided_challenge);
  }
  document.getElementById("scenario-hints").innerHTML = (sc.hints || [])
    .map((h) => `<li>${formatInlineRichHtml(h)}</li>`)
    .join("");
  document.getElementById("scenario-criteria").innerHTML = (
    sc.evaluation_criteria || []
  )
    .map((c) => `<li>${formatInlineRichHtml(c)}</li>`)
    .join("");
  renderChapterMiniChallenges(module);

  // Mini-Assessment Quiz + Per-Chapter Mini Quizzes
  renderQuizSection(module.mini_assessment);
  renderChapterMiniQuizzes(module);

  // Citations (strictly deduplicated client-side as well so legacy saved modules show zero duplicates)
  const cits = deduplicateCitationsClientSide(module.citations || []);
  document.getElementById("citation-count-badge").textContent = cits.length;
  document.getElementById("citations-list").innerHTML = cits
    .map(
      (c, i) => `
      <div class="citation-item">
        <div><strong>[${i + 1}] ${escapeHtml(c.title)}</strong></div>
        ${
          c.url
            ? `<div><a href="${escapeHtml(
                c.url
              )}" target="_blank" rel="noopener noreferrer">${escapeHtml(
                c.url
              )}</a></div>`
            : ""
        }
        <p class="muted small" style="margin-top:0.3rem;">${escapeHtml(
          c.snippet
        )}</p>
      </div>`
    )
    .join("");

  // Supplemental Study Assets (Proposal Page 20 ERD Table #4: supplemental_assets)
  renderSupplementalAssetsSection(module);
  persistWorkspaceSessionState();
}

const SEMESTER_CHAPTER_THEMES = [
  "Core Concepts & Key Definitions",
  "Key Principles, Laws & Mechanisms",
  "Essential Rules, Equations & Notation",
  "Worked Examples & Step-by-Step Analysis",
  "Guided Practical Activity & Observations",
  "Comparing Related Concepts & Patterns",
  "Real-World Applications & Case Studies",
  "Common Misconceptions & How to Avoid Them",
  "Experimental Analysis & Evidence Evaluation",
  "Extended Practice & Problem Decomposition",
  "Cross-Topic Connections & Synthesis",
  "Comprehensive Review & Mastery Check"
];

const _JS_SEMANTIC_STOPWORDS = new Set([
  "the", "and", "for", "with", "from", "into", "that", "this", "how", "what", "why", "when",
  "where", "which", "chapter", "slide", "unit", "week", "lesson", "module", "using", "about",
  "your", "their", "over", "under", "through", "apply", "applying", "core", "key", "rule",
  "rules", "principle", "principles", "concept", "concepts", "introduction", "intro", "basics",
  "basic", "overview", "part", "step", "steps", "student", "students", "learners", "pupils",
  "understand", "understanding", "explain", "explaining", "works", "work", "real", "world"
]);

const _JS_SAFETY_CHAPTER_RE =
  /\b(safety|safe|hazard|hazards|pre-?flight|preflight|checklist|protect|protection|guard|guards|emergency|caution|warning|warnings|risk|risks|ppe|goggles|lab\s+rules)\b/i;

function _jsSemanticTokens(text) {
  const words = String(text || "").toLowerCase().match(/[a-z0-9]{3,}/g) || [];
  return new Set(words.filter((w) => !_JS_SEMANTIC_STOPWORDS.has(w)));
}

function _jsSemanticOverlapScore(queryText, candText) {
  const qToks = _jsSemanticTokens(queryText);
  const cToks = _jsSemanticTokens(candText);
  if (!qToks.size || !cToks.size) return 0;
  let exact = 0;
  for (const w of qToks) {
    if (cToks.has(w)) exact += 1;
  }
  const qStems = new Set([...qToks].filter((w) => w.length >= 5).map((w) => w.slice(0, 5)));
  const cStems = new Set([...cToks].filter((w) => w.length >= 5).map((w) => w.slice(0, 5)));
  let stemHits = 0;
  for (const st of qStems) {
    if (cStems.has(st)) stemHits += 1;
  }
  return exact * 2 + stemHits;
}

function _jsMatchBestIndex(queryText, candidates, fallbackIdx, usedSet = null) {
  if (!candidates || !candidates.length) return 0;
  let bestIdx = fallbackIdx % candidates.length;
  let bestScore = -1;
  for (let idx = 0; idx < candidates.length; idx++) {
    let score = _jsSemanticOverlapScore(queryText, candidates[idx]);
    if (usedSet && usedSet.has(idx) && score > 0) score -= 0.15;
    if (score > bestScore) {
      bestScore = score;
      bestIdx = idx;
    }
  }
  return bestScore <= 0 ? fallbackIdx % candidates.length : bestIdx;
}

function _jsResolveChapterAlignment(chIdx, rawNotes, concepts, rules, steps, moduleTitle, usedConcepts, usedRules) {
  let chTitle;
  let chFocus;
  let chKey;
  if (chIdx < rawNotes.length) {
    const cleanNote = String(rawNotes[chIdx] || "")
      .replace(/\*\*/g, "")
      .replace(/^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*/i, "")
      .trim();
    chTitle = smartTruncate(cleanNote, 85);
    chFocus = String(rawNotes[chIdx] || "").replace(/\*\*/g, "").trim();
    chKey = rawNotes[chIdx];
  } else {
    const fbConcept = concepts[chIdx % concepts.length];
    const theme = SEMESTER_CHAPTER_THEMES[chIdx % SEMESTER_CHAPTER_THEMES.length];
    chTitle = smartTruncate(`${fbConcept} — ${theme}`, 85);
    chFocus = `Exploring ${fbConcept} through ${theme.toLowerCase()} in ${moduleTitle}.`;
    chKey = chTitle;
  }

  const queryStr = `${chTitle} ${chFocus}`;
  const isSafety = _JS_SAFETY_CHAPTER_RE.test(queryStr);

  const cIdx = _jsMatchBestIndex(queryStr, concepts, chIdx, usedConcepts);
  let concept = String(concepts[cIdx] || "").replace(/\*\*/g, "").trim();
  const cScore = _jsSemanticOverlapScore(queryStr, concept);

  const rIdx = _jsMatchBestIndex(`${queryStr} ${concept}`, rules, cIdx < rules.length ? cIdx : chIdx, usedRules);
  let rule = String(rules[rIdx] || "").replace(/\*\*/g, "").trim();
  const rScore = _jsSemanticOverlapScore(`${queryStr} ${concept}`, rule);

  if (isSafety) {
    if (!_JS_SAFETY_CHAPTER_RE.test(concept) && cScore <= 0) {
      concept = chTitle.length <= 55 ? chTitle : "Safety Rules & Pre-Operation Checks";
    }
    if (!_JS_SAFETY_CHAPTER_RE.test(rule) && rScore <= 0) {
      rule = `Always complete safety checks, clear the area, and verify protective controls before operating or testing equipment in ${moduleTitle}.`;
    }
  } else if (cScore <= 0 && chIdx < rawNotes.length) {
    const shortHead = smartTruncate(chTitle.split(/[:\-—]/)[0].trim(), 55);
    if (shortHead.length >= 4) concept = shortHead;
  }

  usedConcepts?.add(cIdx);
  usedRules?.add(rIdx);

  const nextConcept = String(concepts[(cIdx + 1) % concepts.length] || "").replace(/\*\*/g, "").trim();
  const altRule = String(rules[(rIdx + 1) % rules.length] || "").replace(/\*\*/g, "").trim();

  let step = null;
  let altStep = null;
  if (steps && steps.length) {
    const stepTexts = steps.map((st) => `${st.instruction || ""} ${st.expected_outcome || ""}`);
    const sIdx = _jsMatchBestIndex(`${queryStr} ${concept} ${rule}`, stepTexts, chIdx);
    step = steps[sIdx];
    altStep = steps[(sIdx + 1) % steps.length];
  }

  return { chTitle, chFocus, chKey, concept, nextConcept, rule, altRule, step, altStep, isSafety };
}

function _jsMatchRuleExplanation(rule, concept, chTitle, sentences, matchedQuizQ = null) {
  const candidates = [];
  if (matchedQuizQ && matchedQuizQ.explanation) {
    const qExp = String(matchedQuizQ.explanation).replace(/\*\*/g, "").trim();
    if (_jsSemanticOverlapScore(`${rule} ${concept}`, qExp) >= 2) {
      return qExp;
    }
    candidates.push(qExp);
  }
  candidates.push(...(sentences || []));
  let bestSent = "";
  let bestScore = 0;
  for (const sent of candidates) {
    const sc = _jsSemanticOverlapScore(`${rule} ${concept}`, sent);
    if (sc > bestScore) {
      bestScore = sc;
      bestSent = sent;
    }
  }
  if (bestSent && bestScore >= 2) return bestSent;
  return `Applying this rule ensures ${concept} works reliably and helps learners predict what will happen during ${chTitle}.`;
}

function buildChapterSlideSetsClientSide(
  mod,
  numChapters = 12,
  slidesPerChapter = 5
) {
  const rawNotes = mod.theory?.slide_breakdown_notes || [];
  const concepts = mod.theory?.foundational_concepts?.length
    ? mod.theory.foundational_concepts
    : [mod.module_title || "Key Concept"];
  const rules = mod.theory?.core_syntax_or_rules?.length
    ? mod.theory.core_syntax_or_rules
    : [`Apply the core principles of ${mod.module_title || "this topic"}.`];
  const steps = mod.practical_application?.steps || [];
  const questions = mod.mini_assessment?.questions || [];
  const hints = mod.problem_solving_scenario?.hints?.length
    ? mod.problem_solving_scenario.hints
    : [`Break down the problem step by step using ${concepts[0]}.`];

  const rawExplanation = (mod.theory?.detailed_explanation || "").replace(/\*\*/g, "");
  const sentences = rawExplanation
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter((s) => s.length > 20);
  if (sentences.length === 0) {
    sentences.push(rawExplanation || `Core principles and applications of ${mod.module_title}.`);
  }

  const numSlides = Math.max(1, Math.min(10, parseInt(slidesPerChapter, 10) || 5));
  const usedConcepts = new Set();
  const usedRules = new Set();
  const alignments = [];
  for (let i = 0; i < numChapters; i++) {
    alignments.push(
      _jsResolveChapterAlignment(i, rawNotes, concepts, rules, steps, mod.module_title, usedConcepts, usedRules)
    );
  }

  // Assign each base assessment question at most once to its single best-matching chapter
  const assignedQuizByCh = new Map();
  for (const q of questions) {
    const qText = `${q.prompt || ""} ${q.explanation || ""}`;
    let bestCh = -1;
    let bestSc = 0;
    for (let idx = 0; idx < alignments.length; idx++) {
      if (assignedQuizByCh.has(idx)) continue;
      const al = alignments[idx];
      const sc = _jsSemanticOverlapScore(`${al.chTitle} ${al.concept} ${al.rule}`, qText);
      if (sc > bestSc) {
        bestSc = sc;
        bestCh = idx;
      }
    }
    if (bestCh >= 0 && bestSc >= 2) {
      assignedQuizByCh.set(bestCh, q);
    }
  }

  const chapterSets = [];

  for (let i = 0; i < numChapters; i++) {
    const chNum = i + 1;
    const al = alignments[i];
    const { chTitle, chFocus, chKey, concept, nextConcept, rule, altRule, step, altStep, isSafety } = al;
    const quizQ = assignedQuizByCh.get(i) || null;
    const hint = hints[_jsMatchBestIndex(`${chTitle} ${concept} ${rule}`, hints, i)];

    const sIdx = _jsMatchBestIndex(`${chTitle} ${concept} ${rule}`, sentences, i);
    const s1 = sentences[sIdx];
    const s2 = sentences[(sIdx + 1) % sentences.length];
    const s3 = sentences[(sIdx + 2) % sentences.length];
    const s4 = sentences[(sIdx + 3) % sentences.length];
    const ruleWhy = _jsMatchRuleExplanation(rule, concept, chTitle, sentences, quizQ);

    let labBullets;
    if (isSafety) {
      labBullets = [
        `Safety Activity: ${smartTruncate(chTitle, 70)}`,
        `Pre-Operation Check: ${rule}`,
        `Checklist Verification: Inspect workspace, equipment, and emergency stop steps before proceeding.`,
        `Expected Result: Every learner completes the safety check accurately before hands-on operation.`
      ];
    } else {
      labBullets = [
        `Activity: ${mod.practical_application?.project_title || "Guided Practical Activity"}`,
        `Guided Step: ${step ? step.instruction : `Work through a structured example applying ${concept}.`}`
      ];
      if (step && isMeaningfulCodeForTopic(step.code_or_command, mod)) {
        labBullets.push(`Method / Example: ${smartTruncate(step.code_or_command, 160)}`);
      }
      labBullets.push(
        `Expected Result: ${step ? step.expected_outcome : `Clear demonstration of ${concept} in practice.`}`
      );
    }

    const extLabBullets = [
      `Follow-Up Task: ${altStep ? altStep.instruction : `Connect ${concept} with ${nextConcept} in a second worked example.`}`
    ];
    if (altStep && isMeaningfulCodeForTopic(altStep.code_or_command, mod)) {
      extLabBullets.push(`Worked Method: ${smartTruncate(altStep.code_or_command, 160)}`);
    }
    extLabBullets.push(
      `Expected Outcome: ${altStep ? altStep.expected_outcome : `Accurate application of both ${concept} and ${nextConcept}.`}`,
      `Key Tip: ${hint}`
    );

    const checkQuestion = quizQ ? quizQ.prompt : `How should you apply "${concept}" during ${chTitle}?`;
    const checkAnsLabel = quizQ ? quizQ.correct_answer : concept;
    const checkExplanation = quizQ && quizQ.explanation ? quizQ.explanation : `${rule} — ${ruleWhy}`;

    const candidatePool = [
      {
        slide_title: `Chapter ${chNum}: ${chTitle}`,
        bullets: [
          `Topic Focus: ${chFocus}`,
          `Key Concept: ${concept} (${mod.target_complexity || "Foundational"} Level)`,
          `Learning Goal 1: Explain ${concept} clearly in your own words.`,
          `Learning Goal 2: Apply the key principle — ${rule}`
        ]
      },
      {
        slide_title: `Understanding ${concept}`,
        bullets: [
          _jsSemanticOverlapScore(`${chTitle} ${concept}`, s1) > 0
            ? s1
            : `${concept} is the core focus of ${chTitle} in ${mod.module_title}.`,
          s2 !== s1 && _jsSemanticOverlapScore(`${chTitle} ${concept}`, s2) > 0 ? s2 : ruleWhy,
          `How It Connects: Understanding ${concept} prepares learners for ${nextConcept}.`,
          `Key Rule to Remember: ${rule}`
        ]
      },
      {
        slide_title: `Key Principles & Worked Explanation: ${concept}`,
        bullets: [
          `Core Rule / Principle: ${rule}`,
          `Why It Works: ${ruleWhy}`,
          altRule !== rule && _jsSemanticOverlapScore(`${chTitle} ${concept} ${rule}`, altRule) > 0
            ? `Supporting Principle: ${altRule}`
            : step && step.instruction && !isSafety
            ? `In Practice: ${smartTruncate(step.instruction, 150)}`
            : `Key Focus: ${chFocus}`,
          `Study Tip: ${hint}`
        ]
      },
      {
        slide_title: `Guided Activity: Applying ${concept}`,
        bullets: labBullets
      },
      {
        slide_title: `Concept Check & Worked Answer`,
        bullets: [
          `Question: ${checkQuestion}`,
          `Answer (${checkAnsLabel}): ${checkExplanation}`,
          `Practical Clue: ${hint}`,
          `Up Next: Moving from ${concept} into ${nextConcept}.`
        ]
      },
      {
        slide_title: `Closer Look: Linking ${concept} & ${nextConcept}`,
        bullets: [
          s3,
          s4 !== s3 ? s4 : `Connecting ${concept} with ${nextConcept} clarifies how concepts build across ${mod.module_title}.`,
          `Related Principle: ${altRule}`,
          `Key Comparison: Notice when to apply "${concept}" versus "${nextConcept}".`
        ]
      },
      {
        slide_title: `Extended Practice: ${chTitle}`,
        bullets: extLabBullets
      },
      {
        slide_title: `Common Misconceptions & How to Avoid Them`,
        bullets: [
          `Common Mistake: Overlooking the core principle — ${rule}`,
          `Accurate Explanation: ${ruleWhy}`,
          `How to Check Your Work: ${hint}`,
          `Remember: Distinguish clearly between ${concept} and ${nextConcept}.`
        ]
      },
      {
        slide_title: `Real-World Application: ${mod.problem_solving_scenario?.scenario_title || chTitle}`,
        bullets: [
          `Context: ${smartTruncate(mod.problem_solving_scenario?.background_context || s1, 200)}`,
          `Problem to Solve: ${smartTruncate(mod.problem_solving_scenario?.unguided_challenge || chFocus, 200)}`,
          `Applying ${concept}: Use "${rule}" to analyze and justify your answer.`
        ]
      },
      {
        slide_title: `Chapter ${chNum} Summary & Key Takeaways`,
        bullets: [
          `Key Concept Covered: ${concept}`,
          `Core Rule / Takeaway: ${rule}`,
          `Explanation to Remember: ${smartTruncate(ruleWhy, 180)}`,
          `Next Topic Preview: ${nextConcept}`
        ]
      }
    ];

    const overrides = mod.theory?.chapter_overrides || {};
    const customSlides = overrides[chKey]?.slides;

    const slides =
      Array.isArray(customSlides) && customSlides.length > 0
        ? customSlides.slice(0, numSlides).map((item, sIdx) => ({
            slide_code: `${chNum}.${sIdx + 1}`,
            slide_title: item.slide_title || `Chapter ${chNum} Slide ${sIdx + 1}`,
            bullets: item.bullets || []
          }))
        : candidatePool.slice(0, numSlides).map((item, sIdx) => ({
            slide_code: `${chNum}.${sIdx + 1}`,
            slide_title: item.slide_title,
            bullets: item.bullets
          }));

    chapterSets.push({
      chapter_number: chNum,
      chapter_index: i,
      chapter_key: chKey,
      chapter_title: `Chapter ${chNum}: ${chTitle}`,
      concept_focus: concept,
      slides
    });
  }
  return chapterSets;
}

function renderChapterSlideSets(module) {
  applyMaterialSelectionVisibility();
  updateChapterDropdownOptionLabels();
  ensureModuleChaptersInitialized(module);

  const numChapters = getSelectedChapterCount();
  const slidesPerChapter = getSelectedSlidesPerChapter();
  const sets = buildChapterSlideSetsClientSide(
    module,
    numChapters,
    slidesPerChapter
  );
  const headingEl = document.getElementById("chapter-sets-heading");
  if (headingEl) {
    headingEl.textContent = `Multi-Chapter Presentation Slide Sets (${slidesPerChapter} Teaching Slides + 1 References Slide per Chapter)`;
  }
  const subtitleEl = document.getElementById("chapter-sets-subtitle");
  if (subtitleEl) {
    subtitleEl.textContent = `${sets.length} Chapters × (${slidesPerChapter} slides + 1 References slide) = ${
      sets.length * (slidesPerChapter + 1)
    } Slides Total — Drag by ⋮⋮ to rearrange chapters, click any chapter to expand slides, regenerate a chapter, or delete unwanted chapters.`;
  }

  const container = document.getElementById("theory-slides");
  if (!container) return;

  const refList = deduplicateCitationsClientSide(module.citations || []).slice(0, 8);
  const buildChapterRefSlideCard = (chNum, refSlideIdx, isLastChapter) => `
    <div class="slide-card final-ref-slide-card"${isLastChapter ? ' id="final-references-slide-preview"' : ""} style="margin-top:0;">
      <div class="slide-num" style="color:var(--primary-hover);">Slide ${chNum}.${refSlideIdx} • References &amp; Source Credits</div>
      ${
        refList.length
          ? `<ol class="rule-list" style="margin:0.35rem 0 0; font-size:0.78rem;">
              ${refList
                .map(
                  (c) => `<li><strong>${escapeHtml(c.title)}</strong>${
                    c.url
                      ? ` — <a href="${escapeHtml(c.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.url)}</a>`
                      : ""
                  }</li>`
                )
                .join("")}
            </ol>`
          : `<p class="muted small" style="margin:0.35rem 0 0;">Grounded in course syllabus and verified academic sources.</p>`
      }
    </div>`;

  container.innerHTML = sets
    .map(
      (ch, idx) => `
      <details class="citation-item expandable-details chapter-draggable" data-chapter-idx="${idx}" style="margin-bottom:0.85rem;">
        <summary class="uniform-card-header expandable-summary">
          <div class="chapter-title-with-handle">
            <span class="chapter-drag-handle" title="Drag to rearrange chapter" aria-hidden="true">⋮⋮</span>
            <h4 style="margin:0;">${escapeHtml(ch.chapter_title)}</h4>
          </div>
          <div class="uniform-right-actions">
            <div class="chapter-menu-wrap" onclick="event.stopPropagation();">
              <button type="button" class="chapter-menu-btn" onclick="toggleChapterActionMenu(this)">
                Actions ▾
              </button>
              <div class="chapter-menu-dropdown hidden">
                <span class="chapter-menu-group-label">Export</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportCurrentModulePptx(${
                  ch.chapter_number
                })">Download PowerPoint (.pptx)</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportCurrentModulePdf('slides', ${
                  ch.chapter_number
                })">Download Slides (.pdf)</button>
                <div class="chapter-menu-divider"></div>
                <span class="chapter-menu-group-label">Manage Chapter</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openChapterManualEditor('slides', ${idx})">Edit Slides Manually</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openRegenSectionModal('theory', ${
                  ch.chapter_number
                })">Regenerate Chapter with AI</button>
                <button type="button" class="chapter-menu-item danger" onclick="closeAllChapterMenus(); deleteChapterAtIndex(${idx})">Delete Chapter</button>
              </div>
            </div>
            <span class="chevron-badge">▾ Slides</span>
          </div>
        </summary>

        <div class="slides-grid" style="margin-top:0.85rem; padding-top:0.75rem; border-top:1px solid var(--border);">
          ${ch.slides
            .map(
              (sl) => `
            <div class="slide-card">
              <div class="slide-num">Slide ${escapeHtml(sl.slide_code)} • ${escapeHtml(
                sl.slide_title
              )}</div>
              <ul class="rule-list" style="margin-top:0.35rem; font-size:0.8rem;">
                ${sl.bullets
                  .map((b) => `<li>${formatInlineRichHtml(b)}</li>`)
                  .join("")}
              </ul>
            </div>`
            )
            .join("")}
          ${buildChapterRefSlideCard(ch.chapter_number, ch.slides.length + 1, idx === sets.length - 1)}
        </div>
      </details>`
    )
    .join("");

  bindExpandableDetailsArrows(container);
  bindChapterDragAndDrop(container);
  const toggleAllBtn = document.getElementById("btn-toggle-all-slides");
  if (toggleAllBtn) toggleAllBtn.textContent = "Expand All";
}

function buildChapterPracticalLabsClientSide(mod, numChapters = 12) {
  const rawNotes = mod.theory?.slide_breakdown_notes || [];
  const concepts = mod.theory?.foundational_concepts?.length
    ? mod.theory.foundational_concepts
    : ["Core Concept"];
  const rules = mod.theory?.core_syntax_or_rules?.length
    ? mod.theory.core_syntax_or_rules
    : ["Apply the core principle accurately."];
  const steps = mod.practical_application?.steps || [];
  const overrides = mod.theory?.chapter_overrides || {};

  const usedConcepts = new Set();
  const usedRules = new Set();
  const labs = [];
  for (let i = 0; i < numChapters; i++) {
    const chNum = i + 1;
    const al = _jsResolveChapterAlignment(i, rawNotes, concepts, rules, steps, mod.module_title, usedConcepts, usedRules);
    const { chTitle, chKey, concept, rule, step: step1, altStep: step2, isSafety } = al;

    const customLab = overrides[chKey]?.lab;
    if (customLab && typeof customLab === "object") {
      labs.push({
        chapter_number: chNum,
        chapter_index: i,
        chapter_key: chKey,
        chapter_title: `Chapter ${chNum}: ${chTitle}`,
        concept_focus: concept,
        lab_title: customLab.lab_title || `Chapter ${chNum} Lab: ${concept}`,
        duration_mins: customLab.duration_mins || "20–30 min",
        prerequisites: customLab.prerequisites || [concept],
        steps: customLab.steps || [],
        reference_code: customLab.reference_code || ""
      });
      continue;
    }

    const labSteps = isSafety
      ? [
          {
            step_number: 1,
            instruction: `Complete a pre-operation safety inspection for ${chTitle}: check equipment, clear the workspace, and confirm emergency stop procedures.`,
            code_or_command: "",
            expected_outcome: "All safety hazards are identified and cleared before any power-on or hands-on operation."
          },
          {
            step_number: 2,
            instruction: `Verify and sign off the safety rule: ${rule}`,
            code_or_command: "",
            expected_outcome: "Learners demonstrate safe setup habits and explain what to do if an unsafe condition occurs."
          }
        ]
      : [
          {
            step_number: 1,
            instruction: step1
              ? step1.instruction
              : `Complete the guided activity for ${concept} applying: ${rule}`,
            code_or_command:
              step1 && isMeaningfulCodeForTopic(step1.code_or_command, mod) ? step1.code_or_command : "",
            expected_outcome: step1
              ? step1.expected_outcome
              : `Clear demonstration and observation of ${concept}.`
          },
          {
            step_number: 2,
            instruction: `Apply "${concept}" using the rule: ${rule}${
              step2 ? ` — next: ${step2.instruction}` : "."
            }`,
            code_or_command:
              step2 && isMeaningfulCodeForTopic(step2.code_or_command, mod) ? step2.code_or_command : "",
            expected_outcome:
              (step2 && step2.expected_outcome) ||
              `Verified result showing accurate application of ${concept}.`
          }
        ];

    labs.push({
      chapter_number: chNum,
      chapter_index: i,
      chapter_key: chKey,
      chapter_title: `Chapter ${chNum}: ${chTitle}`,
      concept_focus: concept,
      lab_title: `Chapter ${chNum} Practical Activity: ${concept}`,
      duration_mins: "20–30 min",
      prerequisites: [concept],
      steps: labSteps,
      reference_code: isSafety
        ? ""
        : (step1 && isMeaningfulCodeForTopic(step1.code_or_command, mod) ? step1.code_or_command : "") ||
          (isMeaningfulCodeForTopic(mod.practical_application?.complete_solution_code, mod)
            ? mod.practical_application.complete_solution_code.slice(0, 500)
            : "")
    });
  }
  return labs;
}

function renderChapterPracticalLabs(module) {
  const container = document.getElementById("chapter-practical-labs");
  if (!container) return;
  ensureModuleChaptersInitialized(module);
  const numChapters = getSelectedChapterCount();
  const labs = buildChapterPracticalLabsClientSide(module, numChapters);

  const subEl = document.getElementById("chapter-labs-subtitle");
  if (subEl) {
    subEl.textContent = `${labs.length} Per-Chapter Practical Labs (20–30 min each) — Drag by ⋮⋮ to rearrange chapters, regenerate a chapter lab, print a handout, or delete unwanted chapters.`;
  }

  container.innerHTML = labs
    .map(
      (lab, idx) => `
      <details class="citation-item expandable-details chapter-draggable" data-chapter-idx="${idx}" style="margin-bottom:0.85rem;">
        <summary class="uniform-card-header expandable-summary">
          <div class="chapter-title-with-handle">
            <span class="chapter-drag-handle" title="Drag to rearrange chapter" aria-hidden="true">⋮⋮</span>
            <h4 style="margin:0;">${escapeHtml(lab.chapter_title)}</h4>
          </div>
          <div class="uniform-right-actions">
            <div class="chapter-menu-wrap" onclick="event.stopPropagation();">
              <button type="button" class="chapter-menu-btn" onclick="toggleChapterActionMenu(this)">
                Actions ▾
              </button>
              <div class="chapter-menu-dropdown hidden">
                <span class="chapter-menu-group-label">Export</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportCurrentModulePdf('lab_handout', ${
                  lab.chapter_number
                })">Printable Lab Handout (.pdf)</button>
                <div class="chapter-menu-divider"></div>
                <span class="chapter-menu-group-label">Manage Chapter</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openChapterManualEditor('lab', ${idx})">Edit Lab Manually</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openRegenSectionModal('practical_application', ${
                  lab.chapter_number
                })">Regenerate Chapter Lab with AI</button>
                <button type="button" class="chapter-menu-item danger" onclick="closeAllChapterMenus(); deleteChapterAtIndex(${idx})">Delete Chapter</button>
              </div>
            </div>
            <span class="chevron-badge">▾ Chapter Lab</span>
          </div>
        </summary>

        <div style="margin-top:0.85rem; padding-top:0.75rem; border-top:1px solid var(--border);">
          <p class="muted small" style="margin-bottom:0.65rem;"><strong>${escapeHtml(
            lab.lab_title
          )}</strong> • <strong>Est. Time:</strong> ${escapeHtml(
            lab.duration_mins
          )} • <strong>Focus:</strong> ${escapeHtml(lab.concept_focus)}</p>
          ${(lab.steps || [])
            .map(
              (st) => `
            <div class="step-item" style="padding:0.8rem; margin-bottom:0.65rem;">
              <div class="step-title" style="font-size:0.86rem;">Step ${st.step_number}: ${escapeHtml(
                st.instruction
              )}</div>
              ${
                st.code_or_command
                  ? `<pre class="code-block" style="padding:0.75rem; font-size:0.8rem;"><code>${escapeHtml(
                      st.code_or_command
                    )}</code></pre>`
                  : ""
              }
              <div class="expected-box"><strong>Expected Verification:</strong> ${escapeHtml(
                st.expected_outcome
              )}</div>
            </div>`
            )
            .join("")}
        </div>
      </details>`
    )
    .join("");

  bindExpandableDetailsArrows(container);
  bindChapterDragAndDrop(container);
  const toggleBtn = document.getElementById("btn-toggle-all-labs");
  if (toggleBtn) toggleBtn.textContent = "Expand All";
}

function buildChapterMiniChallengesClientSide(mod, numChapters = 12) {
  const rawNotes = mod.theory?.slide_breakdown_notes || [];
  const concepts = mod.theory?.foundational_concepts?.length
    ? mod.theory.foundational_concepts
    : ["Core Concept"];
  const rules = mod.theory?.core_syntax_or_rules?.length
    ? mod.theory.core_syntax_or_rules
    : ["Apply the core principle accurately."];
  const steps = mod.practical_application?.steps || [];
  const hints = mod.problem_solving_scenario?.hints?.length
    ? mod.problem_solving_scenario.hints
    : ["Break the task into clear steps."];
  const criteria = mod.problem_solving_scenario?.evaluation_criteria?.length
    ? mod.problem_solving_scenario.evaluation_criteria
    : ["Explain your reasoning clearly."];

  const usedConcepts = new Set();
  const usedRules = new Set();
  const list = [];
  for (let i = 0; i < numChapters; i++) {
    const chNum = i + 1;
    const al = _jsResolveChapterAlignment(i, rawNotes, concepts, rules, steps, mod.module_title, usedConcepts, usedRules);
    const { chTitle, chKey, concept, rule, step, isSafety } = al;
    const h1 = hints[_jsMatchBestIndex(`${chTitle} ${concept} ${rule}`, hints, i)];
    const c1 = criteria[_jsMatchBestIndex(`${chTitle} ${concept} ${rule}`, criteria, i)];

    const customChallenge = mod.theory?.chapter_overrides?.[chKey]?.challenge;
    if (customChallenge && typeof customChallenge === "object") {
      list.push({
        chapter_number: chNum,
        chapter_index: i,
        chapter_key: chKey,
        chapter_title: `Chapter ${chNum}: ${chTitle}`,
        concept_focus: concept,
        duration_mins: customChallenge.duration_mins || "10–15 min",
        mini_scenario: customChallenge.mini_scenario || "",
        prompt: customChallenge.prompt || "",
        hints: customChallenge.hints || [],
        rubric_criteria: customChallenge.rubric_criteria || []
      });
      continue;
    }

    if (isSafety) {
      list.push({
        chapter_number: chNum,
        chapter_index: i,
        chapter_key: chKey,
        chapter_title: `Chapter ${chNum}: ${chTitle}`,
        concept_focus: concept,
        duration_mins: "10–15 min",
        mini_scenario: `Before starting hands-on work in "${mod.module_title}", a student team rushes through setup and skips the checklist covered in Chapter ${chNum} (${chTitle}).`,
        prompt: `Spot at least 3 safety risks a rushed team could miss during ${chTitle}, and write a short step-by-step safety check that enforces: ${rule}`,
        hints: [
          "Check the surrounding space, moving parts or hazards, and emergency stop steps before starting.",
          `Make sure your checklist clearly applies: ${rule}`
        ],
        rubric_criteria: [
          `Identifies realistic hazards linked to ${chTitle}.`,
          `Provides clear, actionable prevention steps enforcing: ${rule}`
        ]
      });
    } else {
      const stepNote = step ? ` Build on what you observed in: ${smartTruncate(step.instruction, 110)}.` : "";
      list.push({
        chapter_number: chNum,
        chapter_index: i,
        chapter_key: chKey,
        chapter_title: `Chapter ${chNum}: ${chTitle}`,
        concept_focus: concept,
        duration_mins: "10–15 min",
        mini_scenario: `In Chapter ${chNum} (${chTitle}), learners apply "${concept}" to a focused real-world situation connected to "${mod.problem_solving_scenario?.scenario_title || mod.module_title}".`,
        prompt: `Predict what would go wrong if someone ignored "${rule}" while working on "${chTitle}", and explain how to fix it using "${concept}".${stepNote}`,
        hints: [h1, `Refer back to the key rule for Chapter ${chNum}: ${rule}`],
        rubric_criteria: [
          `Accurately connects "${concept}" to "${rule}" in the context of ${chTitle}.`,
          `Satisfies quality check: ${c1}`
        ]
      });
    }
  }
  return list;
}

function renderChapterMiniChallenges(module) {
  const container = document.getElementById("chapter-mini-challenges");
  if (!container) return;
  ensureModuleChaptersInitialized(module);
  const numChapters = getSelectedChapterCount();
  const challenges = buildChapterMiniChallengesClientSide(module, numChapters);

  const subEl = document.getElementById("chapter-challenges-subtitle");
  if (subEl) {
    subEl.textContent = `${challenges.length} Weekly Mini Challenges (10–15 min each) — Drag by ⋮⋮ to rearrange chapters, regenerate a chapter challenge, print a handout, or delete unwanted chapters.`;
  }

  container.innerHTML = challenges
    .map(
      (ch, idx) => `
      <details class="citation-item expandable-details chapter-draggable" data-chapter-idx="${idx}" style="margin-bottom:0.85rem;">
        <summary class="uniform-card-header expandable-summary">
          <div class="chapter-title-with-handle">
            <span class="chapter-drag-handle" title="Drag to rearrange chapter" aria-hidden="true">⋮⋮</span>
            <h4 style="margin:0;">${escapeHtml(ch.chapter_title)}</h4>
          </div>
          <div class="uniform-right-actions">
            <div class="chapter-menu-wrap" onclick="event.stopPropagation();">
              <button type="button" class="chapter-menu-btn" onclick="toggleChapterActionMenu(this)">
                Actions ▾
              </button>
              <div class="chapter-menu-dropdown hidden">
                <span class="chapter-menu-group-label">Export</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportCurrentModulePdf('challenge_handout', ${
                  ch.chapter_number
                })">Printable Challenge (.pdf)</button>
                <div class="chapter-menu-divider"></div>
                <span class="chapter-menu-group-label">Manage Chapter</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openChapterManualEditor('challenge', ${idx})">Edit Challenge Manually</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openRegenSectionModal('problem_solving_scenario', ${
                  ch.chapter_number
                })">Regenerate Challenge with AI</button>
                <button type="button" class="chapter-menu-item danger" onclick="closeAllChapterMenus(); deleteChapterAtIndex(${idx})">Delete Chapter</button>
              </div>
            </div>
            <span class="chevron-badge">▾ Mini Challenge</span>
          </div>
        </summary>

        <div style="margin-top:0.85rem; padding-top:0.75rem; border-top:1px solid var(--border);">
          <p class="muted small" style="margin-bottom:0.5rem;"><strong>Estimated Class Time:</strong> ${escapeHtml(
            ch.duration_mins
          )} • <strong>Core Focus:</strong> ${escapeHtml(ch.concept_focus)}</p>
          <p style="font-size:0.88rem; margin-bottom:0.65rem;">${escapeHtml(
            ch.mini_scenario
          )}</p>
          <div class="challenge-callout" style="margin-bottom:0.75rem;">
            <strong style="font-size:0.84rem;">Student Challenge Prompt:</strong>
            <p style="margin-top:0.25rem; font-size:0.88rem;">${escapeHtml(
              ch.prompt
            )}</p>
          </div>
          <div class="two-col-meta" style="margin-bottom:0;">
            <div>
              <h4 style="font-size:0.84rem;">Hints</h4>
              <ul class="rule-list" style="font-size:0.82rem;">
                ${ch.hints.map((h) => `<li>${escapeHtml(h)}</li>`).join("")}
              </ul>
            </div>
            <div>
              <h4 style="font-size:0.84rem;">Evaluation Rubric</h4>
              <ul class="rule-list" style="font-size:0.82rem;">
                ${ch.rubric_criteria
                  .map((c) => `<li>${escapeHtml(c)}</li>`)
                  .join("")}
              </ul>
            </div>
          </div>
        </div>
      </details>`
    )
    .join("");

  bindExpandableDetailsArrows(container);
  bindChapterDragAndDrop(container);
  const toggleBtn = document.getElementById("btn-toggle-all-challenges");
  if (toggleBtn) toggleBtn.textContent = "Expand All";
}

function buildChapterMiniQuizzesClientSide(mod, numChapters = 12) {
  const rawNotes = mod.theory?.slide_breakdown_notes || [];
  const concepts = mod.theory?.foundational_concepts?.length
    ? mod.theory.foundational_concepts
    : ["Core Concept"];
  const rules = mod.theory?.core_syntax_or_rules?.length
    ? mod.theory.core_syntax_or_rules
    : ["Apply the core principle accurately."];
  const steps = mod.practical_application?.steps || [];
  const questions = mod.mini_assessment?.questions || [];

  const usedConcepts = new Set();
  const usedRules = new Set();
  const alignments = [];
  for (let i = 0; i < numChapters; i++) {
    alignments.push(
      _jsResolveChapterAlignment(i, rawNotes, concepts, rules, steps, mod.module_title, usedConcepts, usedRules)
    );
  }

  // Assign each base module question ONCE to its single best-matching chapter (never rotating across all 12)
  const assignedBaseQ = new Map();
  for (const q of questions) {
    const qText = `${q.prompt || ""} ${q.explanation || ""}`;
    let bestCh = -1;
    let bestSc = 0;
    for (let idx = 0; idx < alignments.length; idx++) {
      if (assignedBaseQ.has(idx)) continue;
      const al = alignments[idx];
      const sc = _jsSemanticOverlapScore(`${al.chTitle} ${al.concept} ${al.rule}`, qText);
      if (sc > bestSc) {
        bestSc = sc;
        bestCh = idx;
      }
    }
    if (bestCh >= 0 && bestSc >= 2) {
      assignedBaseQ.set(bestCh, q);
    }
  }

  const buildShuffledOptions = (correctText, distractors, shift) => {
    const cleanCorr = String(correctText || "").replace(/\*\*/g, "").trim();
    const uniqDist = [];
    const seen = new Set([cleanCorr.toLowerCase()]);
    for (const d of distractors || []) {
      const cd = String(d || "").replace(/\*\*/g, "").trim();
      if (cd && !seen.has(cd.toLowerCase())) {
        seen.add(cd.toLowerCase());
        uniqDist.push(cd);
      }
      if (uniqDist.length >= 3) break;
    }
    const fallbacks = [
      `Focus only on recording final outputs without checking ${mod.module_title} conditions first.`,
      `Skip verification steps once the initial setup in ${mod.module_title} looks complete.`,
      `Adjust multiple variables at the same time instead of testing one change carefully.`
    ];
    for (const fb of fallbacks) {
      if (uniqDist.length >= 3) break;
      if (!seen.has(fb.toLowerCase())) {
        seen.add(fb.toLowerCase());
        uniqDist.push(fb);
      }
    }
    const pool = [cleanCorr, ...uniqDist.slice(0, 3)];
    const pos = ((shift % 4) + 4) % 4;
    const ordered = [...pool.slice(1, pos + 1), pool[0], ...pool.slice(pos + 1)];
    const keys = ["A", "B", "C", "D"];
    return {
      options: keys.map((k, idx) => ({ key: k, text: ordered[idx] })),
      correct_answer: keys[pos]
    };
  };

  const allRulesClean = rules.map((r) => String(r || "").replace(/\*\*/g, "").trim()).filter(Boolean);
  const allConceptsClean = concepts.map((c) => String(c || "").replace(/\*\*/g, "").trim()).filter(Boolean);

  const quizzes = [];
  for (let i = 0; i < numChapters; i++) {
    const chNum = i + 1;
    const al = alignments[i];
    const { chTitle, chKey, concept, rule, step, isSafety } = al;

    const customQuiz = mod.theory?.chapter_overrides?.[chKey]?.quiz;
    if (Array.isArray(customQuiz) && customQuiz.length > 0) {
      quizzes.push({
        chapter_number: chNum,
        chapter_index: i,
        chapter_key: chKey,
        chapter_title: `Chapter ${chNum}: ${chTitle}`,
        concept_focus: concept,
        questions: customQuiz
      });
      continue;
    }

    const chQuestions = [];
    const baseQ = assignedBaseQ.get(i) || null;
    if (baseQ) {
      chQuestions.push({
        question_id: 1,
        question_type: baseQ.question_type,
        prompt: baseQ.prompt,
        options: baseQ.options || [],
        correct_answer: baseQ.correct_answer,
        explanation: baseQ.explanation
      });
    } else if (isSafety) {
      const built = buildShuffledOptions(
        "Inspect the equipment, clear the workspace, and confirm the emergency stop procedure before starting.",
        [
          "Test full-power operation immediately and check for loose parts afterward.",
          "Begin the practical task right away as long as at least one person watches nearby.",
          "Skip the pre-check whenever the equipment worked properly during the previous session."
        ],
        i
      );
      chQuestions.push({
        question_id: 1,
        question_type: "multiple_choice",
        prompt: `Before beginning any hands-on task in Chapter ${chNum} (${chTitle}), what is the most important first step?`,
        options: built.options,
        correct_answer: built.correct_answer,
        explanation: `In ${chTitle}, completing a pre-operation safety check prevents accidents and equipment damage before powering on.`
      });
    } else {
      const otherConcepts = allConceptsClean.filter((c) => c.toLowerCase() !== concept.toLowerCase());
      const stepOutcome =
        step && step.expected_outcome
          ? smartTruncate(step.expected_outcome, 120)
          : `Apply ${concept} accurately using the guiding rule for ${chTitle}.`;
      const built = buildShuffledOptions(
        stepOutcome,
        otherConcepts.slice(0, 3).map(
          (oc) => `Use ${oc} as the main rule even when the task specifically asks about ${chTitle}.`
        ),
        i
      );
      chQuestions.push({
        question_id: 1,
        question_type: "multiple_choice",
        prompt: `When applying "${concept}" in Chapter ${chNum} (${chTitle}), what outcome should learners verify?`,
        options: built.options,
        correct_answer: built.correct_answer,
        explanation: `Chapter ${chNum} (${chTitle}) centers on ${concept}: ${stepOutcome}`
      });
    }

    // Q2: Chapter-specific principle MCQ using REAL contrasting rules from other chapters
    const otherRules = allRulesClean.filter((r) => r.toLowerCase() !== rule.toLowerCase());
    const q2Distractors = isSafety
      ? [...otherRules.slice(0, 2), "Perform safety checks only after completing the main trial run to save class time."]
      : [
          ...otherRules.slice(0, 3),
          ...(otherRules.length < 3
            ? [`Rely on trial-and-error guesses rather than checking how ${concept} behaves in ${chTitle}.`]
            : [])
        ];
    const builtQ2 = buildShuffledOptions(rule, q2Distractors, i + 1);
    chQuestions.push({
      question_id: chQuestions.length + 1,
      question_type: "multiple_choice",
      prompt: `Which rule or guideline best governs Chapter ${chNum}: ${chTitle}?`,
      options: builtQ2.options,
      correct_answer: builtQ2.correct_answer,
      explanation: `Chapter ${chNum} (${chTitle}) focuses on "${concept}", which is governed by: ${rule}`
    });

    // Q3: Chapter-specific short-answer exit ticket
    if (isSafety) {
      chQuestions.push({
        question_id: chQuestions.length + 1,
        question_type: "fill_in_blank",
        prompt: `Short Answer: List two safety checks from Chapter ${chNum} (${chTitle}) that must happen before starting hands-on work, and explain why each matters.`,
        options: [],
        correct_answer: `Verify workspace/equipment safety and follow: ${rule}`,
        explanation: `Complete answers name concrete pre-operation checks from ${chTitle} and explain how they prevent injury or damage.`
      });
    } else {
      const targetCtx =
        step && step.instruction
          ? smartTruncate(step.instruction, 80)
          : mod.practical_application?.project_title || mod.module_title;
      chQuestions.push({
        question_id: chQuestions.length + 1,
        question_type: "fill_in_blank",
        prompt: `Short Answer: In your own words, explain how "${concept}" (Chapter ${chNum}: ${chTitle}) guides this step: "${targetCtx}".`,
        options: [],
        correct_answer: `${concept} guides this step through the principle: ${rule}`,
        explanation: `Strong answers connect "${concept}" directly to "${rule}" and explain what changes during "${targetCtx}".`
      });
    }

    quizzes.push({
      chapter_number: chNum,
      chapter_index: i,
      chapter_key: chKey,
      chapter_title: `Chapter ${chNum}: ${chTitle}`,
      concept_focus: concept,
      questions: chQuestions
    });
  }
  return quizzes;
}

function renderChapterMiniQuizzes(module) {
  const container = document.getElementById("chapter-mini-quizzes");
  if (!container) return;
  ensureModuleChaptersInitialized(module);
  const numChapters = getSelectedChapterCount();
  const quizzes = buildChapterMiniQuizzesClientSide(module, numChapters);

  const subEl = document.getElementById("chapter-quizzes-subtitle");
  if (subEl) {
    subEl.textContent = `${quizzes.length} Weekly Chapter Mini Quizzes (3 questions each) — Drag by ⋮⋮ to rearrange chapters, regenerate a chapter quiz, delete unwanted chapters, or export directly.`;
  }

  container.innerHTML = quizzes
    .map(
      (ch, idx) => `
      <details class="citation-item expandable-details chapter-draggable" data-chapter-idx="${idx}" style="margin-bottom:0.85rem;">
        <summary class="uniform-card-header expandable-summary">
          <div class="chapter-title-with-handle">
            <span class="chapter-drag-handle" title="Drag to rearrange chapter" aria-hidden="true">⋮⋮</span>
            <h4 style="margin:0;">${escapeHtml(ch.chapter_title)}</h4>
          </div>
          <div class="uniform-right-actions">
            <div class="chapter-menu-wrap" onclick="event.stopPropagation();">
              <button type="button" class="chapter-menu-btn" onclick="toggleChapterActionMenu(this)">
                Actions ▾
              </button>
              <div class="chapter-menu-dropdown hidden">
                <span class="chapter-menu-group-label">Export Mini Quiz</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openQuizExportModal(${
                  ch.chapter_number
                })">Choose Export Format...</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportQuizPptx(${
                  ch.chapter_number
                })">Quiz Slides (.pptx — Q&amp;A)</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportQuizBlackboard(${
                  ch.chapter_number
                })">Blackboard Quiz (.txt)</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportCurrentModulePdf('quiz_student', ${
                  ch.chapter_number
                })">Printable Student Quiz (.pdf)</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportCurrentModulePdf('quiz_answer_key', ${
                  ch.chapter_number
                })">Teacher Answer Key (.pdf)</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openGoogleFormsModal(${
                  ch.chapter_number
                })">Export to Google Forms (.gs)</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); exportQuizCsv(${
                  ch.chapter_number
                })">Export Spreadsheet (.csv)</button>
                <div class="chapter-menu-divider"></div>
                <span class="chapter-menu-group-label">Manage Chapter</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openChapterManualEditor('chapter_quiz', ${idx})">Edit Quiz Manually</button>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openRegenSectionModal('mini_assessment', ${
                  ch.chapter_number
                })">Regenerate Mini Quiz with AI</button>
                <button type="button" class="chapter-menu-item danger" onclick="closeAllChapterMenus(); deleteChapterAtIndex(${idx})">Delete Chapter</button>
              </div>
            </div>
            <span class="chevron-badge">▾ Mini Quiz</span>
          </div>
        </summary>

        <div style="margin-top:0.85rem; padding-top:0.75rem; border-top:1px solid var(--border);">
          ${ch.questions
            .map(
              (q, qIdx) => `
            <div class="quiz-card" style="margin-bottom:0.7rem; padding:0.85rem;">
              <div class="quiz-prompt" style="margin-bottom:0.45rem; font-size:0.88rem;">Q${
                qIdx + 1
              }. ${escapeHtml(q.prompt)}</div>
              ${
                q.options && q.options.length
                  ? `<ul class="rule-list" style="font-size:0.82rem; margin-bottom:0.45rem;">
                      ${q.options
                        .map((o) => {
                          const isCorr =
                            state.revealAllQuizAnswers &&
                            String(o.key).trim().toUpperCase() ===
                              String(q.correct_answer).trim().toUpperCase();
                          return `<li style="${
                            isCorr
                              ? "color:var(--emerald); font-weight:700;"
                              : ""
                          }">${escapeHtml(o.key)}. ${escapeHtml(o.text)}${
                            isCorr ? " [Correct]" : ""
                          }</li>`;
                        })
                        .join("")}
                    </ul>`
                  : `<p class="muted small" style="margin-bottom:0.4rem;"><em>[Short-answer response box on student handout]</em></p>`
              }
              <div class="quiz-rationale ${
                state.revealAllQuizAnswers ? "" : "hidden"
              }" style="margin-top:0.4rem; padding:0.55rem 0.7rem; font-size:0.8rem;">
                <strong>Answer Key (${escapeHtml(
                  q.correct_answer
                )}):</strong> ${escapeHtml(q.explanation)}
              </div>
            </div>`
            )
            .join("")}
        </div>
      </details>`
    )
    .join("");

  bindExpandableDetailsArrows(container);
  bindChapterDragAndDrop(container);
  const toggleBtn = document.getElementById("btn-toggle-all-quizzes");
  if (toggleBtn) toggleBtn.textContent = "Expand All";
}

function buildDefaultAssetsClientSide(mod) {
  const flashcards = (mod.theory?.foundational_concepts || [])
    .map(
      (c, idx) =>
        `### Flashcard #${idx + 1}: ${c}\n- **Front**: Define *${c}* and its role in \`${
          mod.module_title
        }\`.\n- **Back**: Governed by \`${
          mod.theory?.core_syntax_or_rules?.[idx] ||
          mod.theory?.core_syntax_or_rules?.[0] ||
          "Core invariant"
        }\`.`
    )
    .join("\n\n");

  const numChapters = getSelectedChapterCount();
  const slidesPerChapter = getSelectedSlidesPerChapter();
  const chSets = buildChapterSlideSetsClientSide(
    mod,
    numChapters,
    slidesPerChapter
  );
  const slides = chSets
    .map(
      (ch) =>
        `## ${ch.chapter_title} (${slidesPerChapter} Slides)\n\n` +
        ch.slides
          .map(
            (sl) =>
              `### Slide ${sl.slide_code}: ${sl.slide_title}\n` +
              sl.bullets.map((b) => `- ${b}`).join("\n")
          )
          .join("\n\n")
    )
    .join("\n\n---\n\n");

  const script = `# Instructor Lecture Script: ${mod.module_title}\n\n## 1. Theory Narrative\n${
    mod.theory?.detailed_explanation || ""
  }\n\n## 2. Guided Lab Checkpoints (${
    mod.practical_application?.project_title || ""
  })\n${(mod.practical_application?.steps || [])
    .map((st) => `- Step ${st.step_number}: ${st.instruction} -> *${st.expected_outcome}*`)
    .join("\n")}\n\n## 3. Problem-Solving Coaching (${
    mod.problem_solving_scenario?.scenario_title || ""
  })\n- Challenge: ${mod.problem_solving_scenario?.unguided_challenge || ""}`;

  return [
    {
      asset_type: "flashcard",
      generated_text: `# Active-Recall Study Flashcards: ${mod.module_title}\n\n${flashcards}`,
      file_type: "markdown"
    },
    {
      asset_type: "slides",
      generated_text: `# Presentation Slide Deck: ${mod.module_title}\n\n${slides}`,
      file_type: "markdown"
    },
    {
      asset_type: "lecture_script",
      generated_text: script,
      file_type: "markdown"
    }
  ];
}

function renderSupplementalAssetsSection(module) {
  const allAssets =
    module.supplemental_assets && module.supplemental_assets.length > 0
      ? module.supplemental_assets
      : buildDefaultAssetsClientSide(module);

  const opts = getSelectedMaterialOptions();
  const assets = allAssets.filter((a) => {
    if (a.asset_type === "slides") return opts.slides;
    if (a.asset_type === "lecture_script") return opts.script;
    if (a.asset_type === "flashcard") return opts.flashcards;
    return true;
  });

  state.currentSupplementalAssets = assets;
  const badgeEl = document.getElementById("assets-count-badge");
  if (badgeEl) badgeEl.textContent = assets.length;

  const listEl = document.getElementById("supplemental-assets-list");
  if (!listEl) return;

  if (assets.length === 0) {
    listEl.innerHTML = `
      <div class="citation-item muted">
        No optional materials selected on the <strong>Create Course</strong> tab. Tick Presentation Slides, Lecture Notes / Scripts, or Study Flashcards to generate them here.
      </div>`;
    return;
  }

  const typeLabels = {
    flashcard: "Active-Recall Study Flashcards",
    slides: `Presentation Slide Deck Markdown (${getSelectedSlidesPerChapter()} Slides per Topic)`,
    lecture_script: "Instructor Lecture Notes & Script"
  };

  listEl.innerHTML = assets
    .map(
      (a, idx) => `
      <div class="citation-item">
        <div class="uniform-card-header" style="margin-bottom:0.6rem;">
          <div>
            <h4 style="margin:0;">${escapeHtml(
              typeLabels[a.asset_type] || a.asset_type
            )}</h4>
          </div>
          <div class="uniform-right-actions">
            ${
              a.asset_type === "slides"
                ? `<button type="button" class="btn primary small-btn" onclick="exportCurrentModulePptx()">
                    Download PowerPoint (.pptx)
                  </button>`
                : a.asset_type === "flashcard"
                ? `<button type="button" class="btn primary small-btn" onclick="exportFlashcardsPptx()">
                    Download Flashcards (.pptx — Q&amp;A)
                  </button>`
                : ""
            }
            <button type="button" class="btn outline small-btn" onclick="exportCurrentModulePdf('${escapeHtml(
              a.asset_type
            )}')">
              Download PDF (.pdf)
            </button>
            <button type="button" class="btn secondary small-btn" onclick="downloadSupplementalAsset(${idx})">
              Download (.md)
            </button>
          </div>
        </div>
        <pre class="code-block" style="max-height:220px; overflow-y:auto; white-space:pre-wrap;"><code>${escapeHtml(
          a.generated_text
        )}</code></pre>
      </div>`
    )
    .join("");
}

window.downloadSupplementalAsset = function (idx) {
  const assets = state.currentSupplementalAssets || [];
  const a = assets[idx];
  if (!a) return;
  submitNativeDownloadForm("md", a.asset_type || "asset", a.generated_text || "");
};

function renderQuizSection(assessment) {
  document.getElementById("quiz-title").textContent =
    assessment.assessment_title;
  const container = document.getElementById("quiz-questions");
  container.innerHTML = "";

  (assessment.questions || []).forEach((q) => {
    const card = document.createElement("div");
    card.className = "quiz-card";

    const promptEl = document.createElement("div");
    promptEl.className = "quiz-prompt";
    promptEl.innerHTML = `Q${q.question_id}. ${formatInlineRichHtml(q.prompt)}`;
    card.appendChild(promptEl);

    const rationaleEl = document.createElement("div");
    rationaleEl.className = state.revealAllQuizAnswers
      ? "quiz-rationale"
      : "quiz-rationale hidden";
    rationaleEl.innerHTML = `<strong>Correct Answer (${escapeHtml(
      q.correct_answer
    )}):</strong> ${formatInlineRichHtml(q.explanation)}`;

    if (q.options && q.options.length > 0) {
      const optsWrap = document.createElement("div");
      optsWrap.className = "quiz-options";
      q.options.forEach((opt) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "quiz-option-btn";
        if (
          state.revealAllQuizAnswers &&
          opt.key.trim().toUpperCase() ===
            q.correct_answer.trim().toUpperCase()
        ) {
          btn.classList.add("correct");
        }
        btn.textContent = `${opt.key}. ${opt.text}`;
        btn.addEventListener("click", () => {
          const isRight =
            opt.key.trim().toUpperCase() ===
            q.correct_answer.trim().toUpperCase();
          optsWrap.querySelectorAll(".quiz-option-btn").forEach((b) => {
            b.classList.remove("correct", "wrong");
          });
          btn.classList.add(isRight ? "correct" : "wrong");
          rationaleEl.classList.remove("hidden");
        });
        optsWrap.appendChild(btn);
      });
      card.appendChild(optsWrap);
    } else {
      // Fill-in-the-blank input
      const fibRow = document.createElement("div");
      fibRow.className = "search-bar";
      fibRow.style.marginBottom = "0.6rem";
      const inp = document.createElement("input");
      inp.type = "text";
      inp.placeholder = "Type your answer...";
      const checkBtn = document.createElement("button");
      checkBtn.type = "button";
      checkBtn.className = "btn secondary small-btn";
      checkBtn.textContent = "Check Answer";
      checkBtn.addEventListener("click", () => {
        rationaleEl.classList.remove("hidden");
      });
      fibRow.appendChild(inp);
      fibRow.appendChild(checkBtn);
      card.appendChild(fibRow);
    }

    card.appendChild(rationaleEl);
    container.appendChild(card);
  });
}

// ============================================================================
// 5. MANUAL EDUCATOR OVERRIDE MODAL (<dialog>)
// ============================================================================
function bindOverrideModal() {
  const modal = document.getElementById("override-modal");
  const openBtn = document.getElementById("btn-open-override");
  const closeBtn = document.getElementById("btn-close-override");
  const cancelBtn = document.getElementById("btn-cancel-override");
  const form = document.getElementById("override-form");

  openBtn.addEventListener("click", () => {
    if (!state.currentModule) return;
    populateOverrideModal(state.currentModule);
    modal.showModal();
  });

  closeBtn.addEventListener("click", () => modal.close());
  cancelBtn.addEventListener("click", () => modal.close());

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await applyManualOverride();
  });
}

function populateOverrideModal(mod) {
  document
    .getElementById("override-validation-alert")
    .classList.add("hidden");
  document.getElementById("edit-module-title").value = mod.module_title;
  document.getElementById("edit-theory-concepts").value = (
    mod.theory.foundational_concepts || []
  ).join("\n");
  document.getElementById("edit-practical-prereqs").value = (
    mod.practical_application.prerequisites_covered || []
  ).join("\n");
  document.getElementById("edit-theory-explanation").value =
    mod.theory.detailed_explanation;
  document.getElementById("edit-practical-code").value =
    mod.practical_application.complete_solution_code || "";
  document.getElementById("edit-scenario-challenge").value =
    mod.problem_solving_scenario.unguided_challenge;
}

async function applyManualOverride() {
  const alertEl = document.getElementById("override-validation-alert");
  alertEl.classList.add("hidden");

  const updated = JSON.parse(JSON.stringify(state.currentModule));
  updated.module_title = document
    .getElementById("edit-module-title")
    .value.trim();
  updated.theory.foundational_concepts = document
    .getElementById("edit-theory-concepts")
    .value.split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
  updated.practical_application.prerequisites_covered = document
    .getElementById("edit-practical-prereqs")
    .value.split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
  updated.theory.detailed_explanation = document
    .getElementById("edit-theory-explanation")
    .value.trim();
  updated.practical_application.complete_solution_code = document.getElementById(
    "edit-practical-code"
  ).value;
  updated.problem_solving_scenario.unguided_challenge = document
    .getElementById("edit-scenario-challenge")
    .value.trim();

  // Validate against backend Stage 3A Pedagogical Validator
  const valRes = await fetch("/api/validate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updated)
  });
  const valData = await valRes.json();

  if (!valData.is_valid) {
    alertEl.textContent = `Pedagogical Validation Failed: ${(
      valData.errors || []
    ).join(" | ")}`;
    alertEl.classList.remove("hidden");
    return;
  }

  // If this module belongs to a persisted database course, also persist via PUT /api/courses/{cid}/modules/{mid}
  if (state.activeCourseId && state.activeModuleId) {
    await fetch(
      `/api/courses/${state.activeCourseId}/modules/${state.activeModuleId}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          module_title: updated.module_title,
          theory: updated.theory,
          practical_application: updated.practical_application,
          problem_solving_scenario: updated.problem_solving_scenario,
          mini_assessment: updated.mini_assessment,
          citations: updated.citations
        })
      }
    );
  }

  renderModuleIntoStudio(updated, {
    ...state.currentTelemetry,
    provider_used: `${
      state.currentTelemetry?.provider_used || "Synthesizer"
    } + Educator Override Verified`
  });
  document.getElementById("override-modal").close();
}

// ============================================================================
// 6. SINGLE-ACCOUNT AUTH GATE, PASSWORD CHECKLIST & SESSION ISOLATION (v1.1.3)
// ============================================================================
function getInitials(name) {
  if (!name) return "ED";
  const cleaned = name.replace(/\(.*?\)/g, "").replace(/^(Dr\.|Prof\.|Assoc\.)\s*/gi, "").trim();
  const parts = cleaned.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }
  return cleaned.slice(0, 2).toUpperCase() || "ED";
}

function evaluatePasswordRules(pwd = "") {
  return {
    length: pwd.length >= 8,
    upper: /[A-Z]/.test(pwd),
    lower: /[a-z]/.test(pwd),
    number: /[0-9]/.test(pwd),
    special: /[^A-Za-z0-9]/.test(pwd)
  };
}

function bindPasswordChecklist({
  inputId,
  checklistId,
  strengthFillId,
  strengthLabelId,
  confirmInputId = null,
  matchHintId = null
}) {
  const inputEl = document.getElementById(inputId);
  const listEl = document.getElementById(checklistId);
  const fillEl = document.getElementById(strengthFillId);
  const labelEl = document.getElementById(strengthLabelId);
  const confirmEl = confirmInputId ? document.getElementById(confirmInputId) : null;
  const matchEl = matchHintId ? document.getElementById(matchHintId) : null;

  if (!inputEl || !listEl) return () => ({ allMet: false, matches: true });

  const update = () => {
    const val = inputEl.value || "";
    const rules = evaluatePasswordRules(val);
    let score = 0;

    Object.entries(rules).forEach(([key, met]) => {
      if (met) score += 1;
      const li = listEl.querySelector(`[data-pwd-rule="${key}"]`);
      if (!li) return;
      li.classList.toggle("met", met);
      const icon = li.querySelector(".pwd-icon");
      if (icon) icon.textContent = met ? "✓" : "○";
    });

    if (fillEl && labelEl) {
      const pct = val.length === 0 ? 0 : Math.round((score / 5) * 100);
      fillEl.style.width = `${pct}%`;
      if (val.length === 0) {
        fillEl.style.background = "#ded6c9";
        labelEl.textContent = "Enter password";
        labelEl.style.color = "var(--muted)";
      } else if (score <= 2) {
        fillEl.style.background = "var(--danger)";
        labelEl.textContent = "Weak";
        labelEl.style.color = "var(--danger)";
      } else if (score === 3) {
        fillEl.style.background = "var(--amber)";
        labelEl.textContent = "Fair";
        labelEl.style.color = "var(--amber)";
      } else if (score === 4) {
        fillEl.style.background = "var(--primary)";
        labelEl.textContent = "Good";
        labelEl.style.color = "var(--primary)";
      } else {
        fillEl.style.background = "var(--emerald)";
        labelEl.textContent = "Strong ✓";
        labelEl.style.color = "var(--emerald)";
      }
    }

    let matches = true;
    if (confirmEl && matchEl) {
      const cval = confirmEl.value || "";
      if (!cval) {
        matchEl.classList.add("hidden");
        matches = false;
      } else if (cval === val) {
        matchEl.textContent = "✓ Passwords match";
        matchEl.style.color = "var(--emerald)";
        matchEl.classList.remove("hidden");
        matches = true;
      } else {
        matchEl.textContent = "Passwords do not match yet";
        matchEl.style.color = "var(--danger)";
        matchEl.classList.remove("hidden");
        matches = false;
      }
    }

    return { allMet: score === 5, matches };
  };

  inputEl.addEventListener("input", update);
  confirmEl?.addEventListener("input", update);
  update();
  return update;
}

function showAuthGateScreen(defaultTab = "login") {
  document.getElementById("auth-gate-screen")?.classList.remove("hidden");
  document.getElementById("app-topbar")?.classList.add("hidden");
  document.getElementById("app-workspace")?.classList.add("hidden");
  document.getElementById("profile-dropdown")?.classList.add("hidden");
  switchAuthGateTab(defaultTab);
}

function switchAuthGateTab(tabName) {
  const loginForm = document.getElementById("gate-login-form");
  const regForm = document.getElementById("gate-register-form");
  const alertEl = document.getElementById("gate-auth-alert");
  alertEl?.classList.add("hidden");
  document.querySelectorAll("[data-gate-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.gateTab === tabName);
  });
  loginForm?.classList.toggle("hidden", tabName !== "login");
  regForm?.classList.toggle("hidden", tabName !== "register");
}

function renderActiveUserHeader(user) {
  if (!user) return;
  const initials = getInitials(user.name);
  const headerAvatar = document.getElementById("header-avatar-initials");
  const dropAvatar = document.getElementById("dropdown-avatar-initials");
  const dropName = document.getElementById("dropdown-user-name");
  const dropEmail = document.getElementById("dropdown-user-email");
  if (headerAvatar) headerAvatar.textContent = initials;
  if (dropAvatar) dropAvatar.textContent = initials;
  if (dropName) dropName.textContent = user.name;
  if (dropEmail) dropEmail.textContent = user.email;
}

async function fetchUsers() {
  // Single-account mode: refreshes only the authenticated educator's profile via GET /api/users/me
  if (!state.authToken) return;
  try {
    const res = await fetch("/api/users/me", { headers: getAuthHeaders() });
    if (!res.ok) return;
    const me = await res.json();
    state.currentUserId = me.user_id;
    state.currentUserName = me.name;
    state.currentUserEmail = me.email;
    renderActiveUserHeader(me);
  } catch (err) {
    console.error("Failed to refresh active educator profile:", err);
  }
}

async function restoreWorkspaceSessionState() {
  const saved = readWorkspaceSessionState();
  const hashRaw = (window.location.hash || "").replace(/^#/, "").trim();
  let targetView = saved?.view || "studio";
  let targetCourseDetailId = saved?.courseDetailId || null;
  let targetTier = saved?.tier || "tier-1";

  if (hashRaw.startsWith("courses/")) {
    const parsedId = parseInt(hashRaw.split("/")[1], 10);
    if (!Number.isNaN(parsedId)) {
      targetView = "courses";
      targetCourseDetailId = parsedId;
    }
  } else if (["studio", "viewer", "courses", "library", "benchmarks"].includes(hashRaw)) {
    targetView = hashRaw;
  }

  if (targetView === "viewer") {
    if (saved?.activeCourseId && saved?.activeModuleId) {
      const ok = await window.openSavedModuleInStudio(saved.activeCourseId, saved.activeModuleId, {
        pushHistory: false
      });
      if (ok) {
        if (targetTier) activateLessonTierTab(targetTier, { pushHistory: false });
        try {
          window.history.replaceState({ view: "viewer", courseDetailId: null, tier: targetTier }, "", "#viewer");
        } catch (_) {}
        return true;
      }
    } else if (saved?.draftModule) {
      renderModuleIntoStudio(saved.draftModule, {
        provider_used: "Restored Session Draft",
        model_used: "Session Cache",
        validator_model_used: "Stage 3A Verified",
        latency_seconds: 0.01,
        retry_count: 0
      });
      switchWorkspaceView("viewer", { pushHistory: false });
      if (targetTier) activateLessonTierTab(targetTier, { pushHistory: false });
      try {
        window.history.replaceState({ view: "viewer", courseDetailId: null, tier: targetTier }, "", "#viewer");
      } catch (_) {}
      return true;
    }
    targetView = "courses";
  }

  if (targetView === "courses" && targetCourseDetailId) {
    switchWorkspaceView("courses", { pushHistory: false, skipResetStage: true });
    await window.inspectCourseDetail(targetCourseDetailId, { pushHistory: false });
    try {
      window.history.replaceState(
        { view: "courses", courseDetailId: targetCourseDetailId, tier: "tier-1" },
        "",
        `#courses/${targetCourseDetailId}`
      );
    } catch (_) {}
    return true;
  }

  if (["courses", "library", "benchmarks"].includes(targetView)) {
    switchWorkspaceView(targetView, { pushHistory: false });
    try {
      window.history.replaceState({ view: targetView, courseDetailId: null, tier: "tier-1" }, "", `#${targetView}`);
    } catch (_) {}
    return true;
  }

  return false;
}

async function enterAuthenticatedWorkspace(userObj, { restorePreviousState = false } = {}) {
  state.currentUserId = userObj.user_id;
  state.currentUserName = userObj.name;
  state.currentUserEmail = userObj.email;
  localStorage.setItem("scholar_active_user_id", String(userObj.user_id));
  localStorage.setItem("scholar_active_user_name", userObj.name);
  renderActiveUserHeader(userObj);

  document.getElementById("auth-gate-screen")?.classList.add("hidden");
  document.getElementById("app-topbar")?.classList.remove("hidden");
  document.getElementById("app-workspace")?.classList.remove("hidden");

  await Promise.all([
    fetchGatewayStatus(),
    fetchModelsAndPresets(),
    fetchEvaluationSummary(),
    fetchAiTestingDecisionLogs(),
    loadMyCourses(),
    loadCommunityLibrary()
  ]);

  if (restorePreviousState) {
    const restored = await restoreWorkspaceSessionState();
    if (restored) {
      checkDuplicateCourseTopic();
      return;
    }
  }

  try {
    window.history.replaceState({ view: "studio", courseDetailId: null, tier: "tier-1" }, "", "#studio");
  } catch (err) {}
  switchWorkspaceView("studio", { pushHistory: false });
  checkDuplicateCourseTopic();
}

function signOutToAuthGate() {
  state.authToken = "";
  state.currentUserId = null;
  state.currentUserName = "";
  state.currentUserEmail = "";
  state.activeCourseId = null;
  state.activeModuleId = null;
  state.currentModule = null;
  state.selectedCourseDetail = null;
  state.myCoursesCache = [];
  localStorage.removeItem("scholar_jwt_token");
  localStorage.removeItem("scholar_active_user_id");
  localStorage.removeItem("scholar_active_user_name");
  clearWorkspaceSessionState();

  const modal = document.getElementById("user-modal");
  if (modal && modal.open) modal.close();

  const loginPwd = document.getElementById("gate-login-password");
  if (loginPwd) loginPwd.value = "";
  showAuthGateScreen("login");
}

async function bootstrapAuthSession() {
  if (!state.authToken) {
    showAuthGateScreen("login");
    return;
  }
  try {
    const res = await withColdStartNotice(() =>
      fetch("/api/users/me", { headers: getAuthHeaders() })
    );
    if (!res.ok) {
      signOutToAuthGate();
      return;
    }
    const me = await res.json();
    await enterAuthenticatedWorkspace(me, { restorePreviousState: true });
  } catch (err) {
    showAuthGateScreen("login");
  }
}

function bindAuthGateScreen() {
  const loginForm = document.getElementById("gate-login-form");
  const regForm = document.getElementById("gate-register-form");
  const alertEl = document.getElementById("gate-auth-alert");

  document.querySelectorAll("[data-gate-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchAuthGateTab(btn.dataset.gateTab));
  });
  document.getElementById("btn-switch-to-register")?.addEventListener("click", () => switchAuthGateTab("register"));
  document.getElementById("btn-switch-to-login")?.addEventListener("click", () => switchAuthGateTab("login"));

  // Show/hide toggle for registration password
  const togglePwdBtn = document.getElementById("btn-toggle-reg-pwd");
  const regPwdInput = document.getElementById("gate-reg-password");
  togglePwdBtn?.addEventListener("click", () => {
    if (!regPwdInput) return;
    const isHidden = regPwdInput.type === "password";
    regPwdInput.type = isHidden ? "text" : "password";
    togglePwdBtn.textContent = isHidden ? "Hide" : "Show";
  });

  const checkRegPassword = bindPasswordChecklist({
    inputId: "gate-reg-password",
    checklistId: "password-checklist",
    strengthFillId: "reg-pwd-strength-fill",
    strengthLabelId: "reg-pwd-strength-label",
    confirmInputId: "gate-reg-password-confirm",
    matchHintId: "gate-reg-match-hint"
  });

  loginForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    alertEl?.classList.add("hidden");
    const email = document.getElementById("gate-login-email")?.value.trim() || "";
    const password = document.getElementById("gate-login-password")?.value || "";
    const btn = document.getElementById("btn-gate-login");
    if (btn) btn.disabled = true;

    try {
      const res = await withColdStartNotice(() =>
        fetch("/api/users/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, password })
        })
      );
      const data = await safeParseJsonResponse(res);
      if (!res.ok) throw new Error(data.detail || "Invalid email or password.");
      if (data.access_token) {
        state.authToken = data.access_token;
        localStorage.setItem("scholar_jwt_token", data.access_token);
      }
      await enterAuthenticatedWorkspace(data);
    } catch (err) {
      if (alertEl) {
        alertEl.textContent = err.message;
        alertEl.classList.remove("hidden");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  regForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    alertEl?.classList.add("hidden");
    const { allMet, matches } = checkRegPassword();
    if (!allMet) {
      if (alertEl) {
        alertEl.textContent = "Please complete all 5 items in the password checklist before creating your account.";
        alertEl.classList.remove("hidden");
      }
      return;
    }
    if (!matches) {
      if (alertEl) {
        alertEl.textContent = "Confirm Password must match Create Password.";
        alertEl.classList.remove("hidden");
      }
      return;
    }

    const name = document.getElementById("gate-reg-name")?.value.trim() || "";
    const email = document.getElementById("gate-reg-email")?.value.trim() || "";
    const password = document.getElementById("gate-reg-password")?.value || "";
    const btn = document.getElementById("btn-gate-register");
    if (btn) btn.disabled = true;

    try {
      const res = await withColdStartNotice(() =>
        fetch("/api/users/register", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, email, password })
        })
      );
      const data = await safeParseJsonResponse(res);
      if (!res.ok) throw new Error(data.detail || "Account registration failed.");
      if (data.access_token) {
        state.authToken = data.access_token;
        localStorage.setItem("scholar_jwt_token", data.access_token);
      }
      regForm.reset();
      checkRegPassword();
      await enterAuthenticatedWorkspace(data);
    } catch (err) {
      if (alertEl) {
        alertEl.textContent = err.message;
        alertEl.classList.remove("hidden");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  });
}

function bindUserControls() {
  const avatarBtn = document.getElementById("btn-profile-avatar");
  const dropdown = document.getElementById("profile-dropdown");
  const container = document.getElementById("profile-menu-container");

  if (avatarBtn && dropdown) {
    avatarBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const isHidden = dropdown.classList.toggle("hidden");
      avatarBtn.setAttribute("aria-expanded", String(!isHidden));
    });

    document.addEventListener("click", (e) => {
      if (container && !container.contains(e.target)) {
        dropdown.classList.add("hidden");
        avatarBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  document.getElementById("btn-header-signout")?.addEventListener("click", signOutToAuthGate);

  const modal = document.getElementById("user-modal");
  const openBtn = document.getElementById("btn-open-user-modal");
  const closeBtn = document.getElementById("btn-close-user-modal");
  const cancelBtn = document.getElementById("btn-cancel-user-modal");
  const vaultCloseBtn = document.getElementById("btn-close-vault-footer");
  const form = document.getElementById("user-auth-form");
  const vaultPanel = document.getElementById("user-vault-panel");
  const signoutBtn = document.getElementById("btn-jwt-signout");

  if (!modal || !openBtn) return;

  const checkChangePwd = bindPasswordChecklist({
    inputId: "change-new-password",
    checklistId: "change-password-checklist",
    strengthFillId: "chg-pwd-strength-fill",
    strengthLabelId: "chg-pwd-strength-label"
  });

  function updateJwtBanner() {
    const txtEl = document.getElementById("jwt-session-text");
    if (!txtEl) return;
    txtEl.textContent = `Signed in as ${state.currentUserName} (${state.currentUserEmail})`;
  }

  function switchAuthModalTab(tabName) {
    document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.authTab === tabName);
    });
    if (form) form.classList.toggle("hidden", tabName !== "account");
    if (vaultPanel) vaultPanel.classList.toggle("hidden", tabName !== "vault");
    if (tabName === "vault") loadVaultKeys();
  }

  document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchAuthModalTab(btn.dataset.authTab));
  });

  openBtn.addEventListener("click", () => {
    if (dropdown) dropdown.classList.add("hidden");
    document.getElementById("user-auth-alert")?.classList.add("hidden");
    document.getElementById("user-auth-success")?.classList.add("hidden");
    document.getElementById("vault-alert")?.classList.add("hidden");
    document.getElementById("vault-success")?.classList.add("hidden");
    updateJwtBanner();
    switchAuthModalTab("account");
    modal.showModal();
  });
  closeBtn?.addEventListener("click", () => modal.close());
  cancelBtn?.addEventListener("click", () => modal.close());
  vaultCloseBtn?.addEventListener("click", () => modal.close());
  signoutBtn?.addEventListener("click", signOutToAuthGate);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertEl = document.getElementById("user-auth-alert");
    const okEl = document.getElementById("user-auth-success");
    alertEl?.classList.add("hidden");
    okEl?.classList.add("hidden");

    const { allMet } = checkChangePwd();
    if (!allMet) {
      if (alertEl) {
        alertEl.textContent = "Please meet all 5 requirements in the new password checklist.";
        alertEl.classList.remove("hidden");
      }
      return;
    }

    const current_password = document.getElementById("change-current-password")?.value || "";
    const new_password = document.getElementById("change-new-password")?.value || "";

    try {
      const res = await fetch("/api/users/change-password", {
        method: "POST",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ current_password, new_password })
      });
      const data = await safeParseJsonResponse(res);
      if (!res.ok) throw new Error(data.detail || "Password update failed.");
      form.reset();
      checkChangePwd();
      if (okEl) {
        okEl.textContent = data.message || "Password updated securely.";
        okEl.classList.remove("hidden");
      }
    } catch (err) {
      if (alertEl) {
        alertEl.textContent = err.message;
        alertEl.classList.remove("hidden");
      }
    }
  });

  document.getElementById("btn-save-vault-key")?.addEventListener("click", saveVaultKey);
}

async function loadVaultKeys() {
  const listEl = document.getElementById("vault-keys-list");
  const alertEl = document.getElementById("vault-alert");
  if (!listEl) return;
  alertEl?.classList.add("hidden");

  if (!state.authToken) {
    listEl.innerHTML = `<p class="muted small">Sign in via the <strong>Account &amp; JWT Session</strong> tab first to manage your AES-256-GCM encrypted API keys.</p>`;
    return;
  }

  try {
    const res = await fetch("/api/users/vault/keys", {
      headers: getAuthHeaders()
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) throw new Error(data.detail || "Unable to load encrypted vault.");
    if (!data.length) {
      listEl.innerHTML = `<p class="muted small">No personal BYOK API keys saved yet. Platform default keys remain active.</p>`;
      return;
    }
    listEl.innerHTML = data
      .map(
        (k) => `
      <div class="vault-key-row">
        <div>
          <strong style="text-transform:uppercase; font-size:0.82rem;">${escapeHtml(k.provider)}</strong>
          <span class="badge accent" style="margin-left:0.4rem;">${escapeHtml(k.encryption_cipher)}</span>
          <div class="muted small">Hint: <code>${escapeHtml(k.key_hint)}</code></div>
        </div>
        <button type="button" class="btn danger-outline small-btn" onclick="deleteVaultKey('${escapeHtml(k.provider)}')">Remove</button>
      </div>`
      )
      .join("");
  } catch (err) {
    if (alertEl) {
      alertEl.textContent = err.message;
      alertEl.classList.remove("hidden");
    }
  }
}

async function saveVaultKey() {
  const alertEl = document.getElementById("vault-alert");
  const okEl = document.getElementById("vault-success");
  alertEl?.classList.add("hidden");
  okEl?.classList.add("hidden");

  if (!state.authToken) {
    if (alertEl) {
      alertEl.textContent = "Please sign in first (Account & JWT Session tab) to store encrypted API keys.";
      alertEl.classList.remove("hidden");
    }
    return;
  }

  const provider = document.getElementById("vault-provider-select")?.value || "gemini";
  const apiKeyEl = document.getElementById("vault-apikey-input");
  const apiKey = apiKeyEl?.value.trim() || "";
  if (apiKey.length < 8) {
    if (alertEl) {
      alertEl.textContent = "Please paste a valid API key (at least 8 characters).";
      alertEl.classList.remove("hidden");
    }
    return;
  }

  try {
    const res = await fetch("/api/users/vault/keys", {
      method: "POST",
      headers: getAuthHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ provider, api_key: apiKey })
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) throw new Error(data.detail || "Failed to encrypt API key.");
    if (apiKeyEl) apiKeyEl.value = "";
    if (okEl) {
      okEl.textContent = `Saved ${data.provider.toUpperCase()} key (${data.key_hint}) encrypted with ${data.encryption_cipher}.`;
      okEl.classList.remove("hidden");
    }
    await loadVaultKeys();
  } catch (err) {
    if (alertEl) {
      alertEl.textContent = err.message;
      alertEl.classList.remove("hidden");
    }
  }
}

window.deleteVaultKey = async function (provider) {
  if (!state.authToken) return;
  try {
    const res = await fetch(`/api/users/vault/keys/${encodeURIComponent(provider)}`, {
      method: "DELETE",
      headers: getAuthHeaders()
    });
    if (res.ok) await loadVaultKeys();
  } catch (err) {
    console.error("Failed to remove vault key:", err);
  }
};

function bindCoursesAndLibraryControls() {
  document
    .getElementById("btn-refresh-courses")
    ?.addEventListener("click", loadMyCourses);

  document
    .getElementById("btn-back-to-modules")
    ?.addEventListener("click", () => {
      showModulesListStage();
      loadMyCourses();
      pushAppHistoryState("courses", { courseDetailId: null });
    });

  document
    .getElementById("btn-goto-create-from-courses")
    ?.addEventListener("click", () => switchWorkspaceView("studio"));

  document
    .getElementById("btn-browse-community-from-courses")
    ?.addEventListener("click", () => switchWorkspaceView("library"));

  document
    .getElementById("btn-library-search")
    .addEventListener("click", () => {
      const q = document.getElementById("library-search-input").value.trim();
      loadCommunityLibrary(q);
    });

  document
    .getElementById("library-search-input")
    .addEventListener("keyup", (e) => {
      if (e.key === "Enter") {
        loadCommunityLibrary(e.target.value.trim());
      }
    });
}

function showModulesListStage() {
  document.getElementById("my-modules-list-stage")?.classList.remove("hidden");
  document.getElementById("course-detail-panel")?.classList.add("hidden");
}

function showSelectedModuleTopicsStage() {
  document.getElementById("my-modules-list-stage")?.classList.add("hidden");
  document.getElementById("course-detail-panel")?.classList.remove("hidden");
}

async function handleSaveCurrentCourse() {
  if (!state.currentModule || state.isSavingCourse) return;
  const saveBtn = document.getElementById("btn-save-course");
  state.isSavingCourse = true;
  if (saveBtn) {
    saveBtn.disabled = true;
    saveBtn.textContent = "Saving...";
  }

  try {
    // If this lesson is already saved in My Courses (e.g. auto-saved after generation or opened from My Courses),
    // update it IN-PLACE via PUT instead of creating a duplicate course!
    if (state.activeCourseId && state.activeModuleId) {
      const mod = state.currentModule;
      const putRes = await fetch(
        `/api/courses/${state.activeCourseId}/modules/${state.activeModuleId}`,
        {
          method: "PUT",
          headers: getAuthHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({
            module_title: mod.module_title,
            theory: mod.theory,
            practical_application: mod.practical_application,
            problem_solving_scenario: mod.problem_solving_scenario,
            mini_assessment: mod.mini_assessment,
            citations: mod.citations,
            change_summary: "Saved educator updates"
          })
        }
      );
      if (!putRes.ok) {
        const err = await putRes.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to save changes.");
      }
      await loadMyCourses();
      const ctxBadge = document.getElementById("mod-course-context-badge");
      if (ctxBadge) {
        ctxBadge.className = "badge published";
        ctxBadge.textContent = "Saved in My Courses ✓";
      }
      if (saveBtn) {
        saveBtn.textContent = "Saved ✓";
        setTimeout(() => {
          if (saveBtn) saveBtn.textContent = "Save Changes";
        }, 1600);
      }
      return;
    }

    // Unsaved draft only -> create a new course once
    const payload = {
      user_id: state.currentUserId,
      course_title: state.currentModule.module_title,
      target_complexity: state.currentModule.target_complexity || "Foundational",
      modules: [state.currentModule]
    };
    const res = await fetch("/api/courses/", {
      method: "POST",
      headers: getAuthHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to save course.");
    }
    const saved = await res.json();
    state.activeCourseId = saved.course_id;
    state.activeModuleId = saved.modules?.[0]?.module_id || null;
    await fetchUsers();
    await loadMyCourses();
    switchWorkspaceView("courses");
    await inspectCourseDetail(saved.course_id);
  } catch (err) {
    showError(err.message);
  } finally {
    state.isSavingCourse = false;
    if (saveBtn) {
      saveBtn.disabled = false;
      if (saveBtn.textContent === "Saving...") {
        saveBtn.textContent =
          state.activeCourseId && state.activeModuleId ? "Save Changes" : "Save Course";
      }
    }
  }
}

async function handleAppendCurrentModule() {
  if (!state.currentModule || state.isAppendingModule) return;
  const selectEl = document.getElementById("append-course-select");
  const appendBtn = document.getElementById("btn-append-module");
  const targetCourseId = parseInt(selectEl?.value || "0", 10);
  if (!targetCourseId) {
    showError(
      "Please select one of your existing courses in the dropdown first."
    );
    return;
  }

  state.isAppendingModule = true;
  const origLabel = appendBtn ? appendBtn.textContent : "+ Add to Selected Course";
  if (appendBtn) {
    appendBtn.disabled = true;
    appendBtn.textContent = "Adding...";
  }

  try {
    const res = await fetch(`/api/courses/${targetCourseId}/modules`, {
      method: "POST",
      headers: getAuthHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(state.currentModule)
    });
    const data = await safeParseJsonResponse(res);
    if (!res.ok) {
      throw new Error(data.detail || "Failed to add lesson to course.");
    }
    state.activeCourseId = data.course_id;
    const latestMod = data.modules?.[data.modules.length - 1];
    state.activeModuleId = latestMod?.module_id || null;
    window.closeAllChapterMenus();
    await fetchUsers();
    await loadMyCourses();
    switchWorkspaceView("courses", { pushHistory: false, skipResetStage: true });
    await window.inspectCourseDetail(data.course_id, { pushHistory: true });
  } catch (err) {
    showError(err.message);
  } finally {
    state.isAppendingModule = false;
    if (appendBtn) {
      appendBtn.disabled = false;
      appendBtn.textContent = origLabel;
    }
  }
}

async function loadMyCourses() {
  try {
    const headingEl = document.getElementById("my-courses-heading");
    if (headingEl) {
      headingEl.textContent = `My Modules — ${state.currentUserName}`;
    }
    const res = await fetch(`/api/courses/?user_id=${state.currentUserId}`, {
      headers: getAuthHeaders()
    });
    if (!res.ok) return;
    const courses = await res.json();
    state.myCoursesCache = courses;

    // Populate the Studio's 'Add to Existing Module' dropdown
    const appendSel = document.getElementById("append-course-select");
    if (appendSel) {
      appendSel.innerHTML =
        `<option value="">Add to Existing Module (${courses.length})...</option>` +
        courses
          .map(
            (c) =>
              `<option value="${c.course_id}">#${c.course_id}: ${escapeHtml(
                smartTruncate(c.course_title, 48)
              )} (${c.module_count} topics)</option>`
          )
          .join("");
    }

    const selfMade = courses.filter((c) => c.source_type !== "community_saved");
    const communitySaved = courses.filter((c) => c.source_type === "community_saved");

    const selfCountBadge = document.getElementById("self-made-count-badge");
    const commCountBadge = document.getElementById("community-saved-count-badge");
    if (selfCountBadge) selfCountBadge.textContent = String(selfMade.length);
    if (commCountBadge) commCountBadge.textContent = String(communitySaved.length);

    const renderModuleCards = (items, emptyHtml, isCommunitySaved) => {
      if (!items.length) return emptyHtml;
      return items
        .map(
          (c) => `
        <div class="course-row">
          <div>
            <span class="badge ${c.is_published ? "published" : "draft"}">${
            c.is_published ? "Published to Library" : "Private"
          }</span>
            <span class="badge accent">${escapeHtml(c.target_complexity)}</span>
            ${
              isCommunitySaved
                ? `<span class="badge published">Saved from Community</span>`
                : ""
            }
            <h4>${escapeHtml(c.course_title)}</h4>
            <p class="muted small">${c.module_count} Topic${
            c.module_count === 1 ? "" : "s"
          } • Owner: <strong>${escapeHtml(c.creator_name)}</strong></p>
          </div>
          <div class="uniform-right-actions">
            <button type="button" class="btn primary small-btn" onclick="inspectCourseDetail(${
              c.course_id
            })">Manage Topics →</button>
            <div class="chapter-menu-wrap" onclick="event.stopPropagation();">
              <button type="button" class="chapter-menu-btn" onclick="toggleChapterActionMenu(this)">
                Actions ▾
              </button>
              <div class="chapter-menu-dropdown hidden">
                <span class="chapter-menu-group-label">Module Actions</span>
                <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); toggleCoursePublish(${
                  c.course_id
                })">${c.is_published ? "Unpublish from Library" : "Publish to Community Library"}</button>
                <div class="chapter-menu-divider"></div>
                <button type="button" class="chapter-menu-item danger" onclick="closeAllChapterMenus(); deleteCourseById(${
                  c.course_id
                })">Delete Module</button>
              </div>
            </div>
          </div>
        </div>`
        )
        .join("");
    };

    const selfEl = document.getElementById("self-made-modules-list");
    const commEl = document.getElementById("community-saved-modules-list");
    if (selfEl) {
      selfEl.innerHTML = renderModuleCards(
        selfMade,
        `<p class="muted small">You haven't created any self-made modules yet. Click <strong>+ Create New Topic</strong> above to generate your first module.</p>`,
        false
      );
    }
    if (commEl) {
      commEl.innerHTML = renderModuleCards(
        communitySaved,
        `<p class="muted small">No modules saved from the Community Library yet. Click <strong>Browse Community Library</strong> to save a peer-reviewed module into your workspace.</p>`,
        true
      );
    }
  } catch (err) {
    console.error("Error loading courses:", err);
  }
}

window.deleteCourseById = async function (courseId) {
  if (!window.confirm("Delete this course and all of its modules? This action cannot be undone.")) {
    return;
  }
  try {
    const res = await fetch(`/api/courses/${courseId}`, {
      method: "DELETE",
      headers: getAuthHeaders()
    });
    if (!res.ok) return;
    if (state.activeCourseId === courseId) {
      state.activeCourseId = null;
      state.selectedCourseDetail = null;
      document.getElementById("selected-course-modules").innerHTML = "";
      document.getElementById("btn-open-add-topic-modal")?.classList.add("hidden");
      document.getElementById("course-export-menu-wrap")?.classList.add("hidden");
      showModulesListStage();
    }
    await fetchUsers();
    await loadMyCourses();
    await loadCommunityLibrary();
  } catch (err) {
    console.error("Failed to delete course:", err);
  }
};

window.deleteModuleById = async function (courseId, moduleId) {
  if (!window.confirm("Remove this module from the course?")) {
    return;
  }
  try {
    const res = await fetch(`/api/courses/${courseId}/modules/${moduleId}`, {
      method: "DELETE",
      headers: getAuthHeaders()
    });
    if (!res.ok) return;
    await fetchUsers();
    await loadMyCourses();
    await window.inspectCourseDetail(courseId);
  } catch (err) {
    console.error("Failed to delete module:", err);
  }
};

window.inspectCourseDetail = async function (courseId, { pushHistory = true } = {}) {
  const res = await fetch(`/api/courses/${courseId}`, {
    headers: getAuthHeaders()
  });
  if (!res.ok) return;
  const course = await res.json();
  state.activeCourseId = course.course_id;
  state.selectedCourseDetail = course;

  showSelectedModuleTopicsStage();
  if (pushHistory) {
    pushAppHistoryState("courses", { courseDetailId: course.course_id });
  }
  persistWorkspaceSessionState({ view: "courses", courseDetailId: course.course_id });

  const srcBadge = document.getElementById("selected-module-source-badge");
  if (srcBadge) {
    const isComm = course.source_type === "community_saved";
    srcBadge.className = `badge ${isComm ? "published" : "accent"}`;
    srcBadge.textContent = isComm ? "Saved from Community Library" : "Self-Made Module";
  }
  const lvlBadge = document.getElementById("selected-module-level-badge");
  if (lvlBadge) {
    lvlBadge.textContent = course.target_complexity || "Foundational";
  }

  const addTopicBtn = document.getElementById("btn-open-add-topic-modal");
  if (addTopicBtn) addTopicBtn.classList.remove("hidden");
  const exportWrap = document.getElementById("course-export-menu-wrap");
  if (exportWrap) exportWrap.classList.toggle("hidden", !(course.modules && course.modules.length > 0));

  document.getElementById("selected-course-title").textContent =
    course.course_title;
  document.getElementById("selected-course-meta").textContent = `Academic Level: ${
    course.target_complexity
  } • Status: ${
    course.is_published ? "Published" : "Draft"
  } • ${course.modules?.length || 0} Topic(s) — Drag cards by (⋮⋮) to reorder, or click Edit Lesson to open & edit.`;

  const modContainer = document.getElementById("selected-course-modules");
  const sortedMods = (course.modules || []).sort(
    (a, b) => a.sequence_order - b.sequence_order
  );

  if (!sortedMods.length) {
    modContainer.innerHTML = `<p class="muted small">No topics in this course yet. Click <strong>+ Add New Topic</strong> above to generate the first lesson.</p>`;
    return;
  }

  modContainer.innerHTML = sortedMods
    .map(
      (m, idx) => `
    <div class="reorder-item" data-module-id="${m.module_id}">
      <div class="reorder-left">
        <span class="drag-handle" title="Drag to reorder topic" aria-hidden="true">⋮⋮</span>
        <div>
          <span class="badge accent">Topic ${m.sequence_order}</span>
          <h4>${escapeHtml(m.module_title)}</h4>
          <p class="muted small">Theory: ${escapeHtml(
            m.theory.title
          )} • Lab: ${escapeHtml(m.practical_application.project_title)}</p>
        </div>
      </div>
      <div class="uniform-right-actions">
        <button type="button" class="btn primary small-btn" onclick="openSavedModuleInStudio(${
          course.course_id
        }, ${m.module_id})">Edit Lesson</button>
        <div class="chapter-menu-wrap" onclick="event.stopPropagation();">
          <button type="button" class="chapter-menu-btn" onclick="toggleChapterActionMenu(this)">
            Actions ▾
          </button>
          <div class="chapter-menu-dropdown hidden">
            <span class="chapter-menu-group-label">Topic Options</span>
            <button type="button" class="chapter-menu-item" onclick="closeAllChapterMenus(); openVersionHistoryModal(${
              course.course_id
            }, ${m.module_id})">Version History</button>
            <button type="button" class="chapter-menu-item" ${
              idx === 0 ? "disabled" : ""
            } onclick="closeAllChapterMenus(); moveModuleSequence(${course.course_id}, ${idx}, -1)">Move Up</button>
            <button type="button" class="chapter-menu-item" ${
              idx === sortedMods.length - 1 ? "disabled" : ""
            } onclick="closeAllChapterMenus(); moveModuleSequence(${course.course_id}, ${idx}, 1)">Move Down</button>
            <div class="chapter-menu-divider"></div>
            <button type="button" class="chapter-menu-item danger" onclick="closeAllChapterMenus(); deleteModuleById(${
              course.course_id
            }, ${m.module_id})">Delete Topic</button>
          </div>
        </div>
      </div>
    </div>`
    )
    .join("");

  bindDragAndDropModules(course.course_id);
};

function bindDragAndDropModules(courseId) {
  const container = document.getElementById("selected-course-modules");
  if (!container) return;
  const items = Array.from(container.querySelectorAll(".reorder-item"));
  let draggedEl = null;
  let dropTargetEl = null;
  let dropPos = "below";

  const clearIndicators = () => {
    items.forEach((el) => el.classList.remove("drag-over", "drop-above", "drop-below"));
  };

  items.forEach((item) => {
    item.draggable = false;
    const handle = item.querySelector(".drag-handle");
    if (handle) {
      const enable = () => { item.draggable = true; };
      const disable = () => { if (!draggedEl) item.draggable = false; };
      handle.addEventListener("pointerdown", enable);
      handle.addEventListener("mousedown", enable);
      handle.addEventListener("pointerup", disable);
      handle.addEventListener("mouseup", disable);
    }

    item.addEventListener("dragstart", (e) => {
      if (!item.draggable) {
        e.preventDefault();
        return;
      }
      draggedEl = item;
      item.classList.add("dragging");
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", item.dataset.moduleId || "");
      }
    });

    item.addEventListener("dragend", () => {
      item.classList.remove("dragging");
      item.draggable = false;
      clearIndicators();
      draggedEl = null;
      dropTargetEl = null;
    });
  });

  const computeSlot = (clientY) => {
    let bestEl = null;
    let bestPos = "below";
    let minDist = Infinity;
    items.forEach((el) => {
      const rect = el.getBoundingClientRect();
      const midY = rect.top + rect.height / 2;
      const dist = Math.abs(clientY - midY);
      if (dist < minDist) {
        minDist = dist;
        bestEl = el;
        bestPos = clientY < midY ? "above" : "below";
      }
    });
    return { bestEl, bestPos };
  };

  container.ondragover = (e) => {
    if (!draggedEl) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
    const { bestEl, bestPos } = computeSlot(e.clientY);
    clearIndicators();
    if (bestEl && bestEl !== draggedEl) {
      bestEl.classList.add(bestPos === "above" ? "drop-above" : "drop-below");
      dropTargetEl = bestEl;
      dropPos = bestPos;
    } else {
      dropTargetEl = null;
    }
  };

  container.ondragleave = (e) => {
    if (!container.contains(e.relatedTarget)) clearIndicators();
  };

  container.ondrop = async (e) => {
    if (!draggedEl) return;
    e.preventDefault();
    const { bestEl, bestPos } = computeSlot(e.clientY);
    clearIndicators();
    const target = dropTargetEl || bestEl;
    const pos = dropTargetEl ? dropPos : bestPos;
    const moving = draggedEl;
    draggedEl = null;
    dropTargetEl = null;
    if (!target || target === moving) return;

    if (pos === "above") {
      container.insertBefore(moving, target);
    } else {
      container.insertBefore(moving, target.nextSibling);
    }

    const reorderedEls = Array.from(container.querySelectorAll(".reorder-item"));
    const reorder_list = reorderedEls.map((el, idx) => ({
      module_id: parseInt(el.dataset.moduleId, 10),
      new_sequence_order: idx + 1
    }));

    try {
      const res = await fetch(`/api/courses/${courseId}/reorder`, {
        method: "PUT",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ reorder_list })
      });
      if (res.ok) {
        const statusEl = document.getElementById("reorder-status-msg");
        if (statusEl) {
          statusEl.textContent = "Topic order saved.";
          statusEl.classList.remove("hidden");
          setTimeout(() => statusEl.classList.add("hidden"), 2800);
        }
        await window.inspectCourseDetail(courseId, { pushHistory: false });
      }
    } catch (err) {
      console.error("Failed to save drag-and-drop reorder:", err);
    }
  };
}

function bindRegenSectionModal() {
  const modal = document.getElementById("regen-section-modal");
  const form = document.getElementById("regen-section-form");
  if (!modal || !form) return;

  const radioEntire = document.getElementById("regen-scope-entire");
  const radioChapters = document.getElementById("regen-scope-chapters");
  const pickerWrap = document.getElementById("regen-chapters-picker");

  const syncRegenScopeUI = () => {
    const isChapters = Boolean(radioChapters?.checked);
    pickerWrap?.classList.toggle("hidden", !isChapters);
    updateRegenSelectedCountLabel();
  };

  radioEntire?.addEventListener("change", syncRegenScopeUI);
  radioChapters?.addEventListener("change", syncRegenScopeUI);

  document.getElementById("btn-regen-select-all")?.addEventListener("click", () => {
    document
      .querySelectorAll("#regen-chapters-checklist input[type='checkbox']")
      .forEach((cb) => { cb.checked = true; });
    updateRegenSelectedCountLabel();
  });

  document.getElementById("btn-regen-clear-all")?.addEventListener("click", () => {
    document
      .querySelectorAll("#regen-chapters-checklist input[type='checkbox']")
      .forEach((cb) => { cb.checked = false; });
    updateRegenSelectedCountLabel();
  });

  document.getElementById("btn-close-regen")?.addEventListener("click", () => modal.close());
  document.getElementById("btn-cancel-regen")?.addEventListener("click", () => modal.close());

  document.querySelectorAll("#regen-quick-chips button").forEach((chip) => {
    chip.addEventListener("click", () => {
      const ta = document.getElementById("regen-feedback-input");
      if (ta) {
        ta.value = chip.dataset.feedback || "";
        ta.focus();
      }
    });
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.currentModule || !state.activeRegenSection) return;

    const feedback = document.getElementById("regen-feedback-input")?.value.trim() || "";
    const isSpecificChapters = Boolean(document.getElementById("regen-scope-chapters")?.checked);
    let chapterIndices = [];
    if (isSpecificChapters) {
      chapterIndices = Array.from(
        document.querySelectorAll("#regen-chapters-checklist input[type='checkbox']:checked")
      )
        .map((cb) => parseInt(cb.value, 10))
        .filter((n) => !Number.isNaN(n) && n >= 1)
        .sort((a, b) => a - b);

      if (chapterIndices.length === 0) {
        const alertEl = document.getElementById("regen-alert");
        if (alertEl) {
          alertEl.textContent = "Please tick at least one chapter to regenerate, or choose 'Entire Section'.";
          alertEl.classList.remove("hidden");
        }
        return;
      }
    }

    const notes = state.currentModule?.theory?.slide_breakdown_notes || [];
    const singleChIdx = chapterIndices.length === 1 ? chapterIndices[0] : null;
    const chapterKey =
      singleChIdx && singleChIdx >= 1 && singleChIdx <= notes.length
        ? notes[singleChIdx - 1]
        : null;
    const [provider, model] = (
      document.getElementById("regen-model-select")?.value || "groq|openai/gpt-oss-120b"
    ).split("|");

    const alertEl = document.getElementById("regen-alert");
    const loadingEl = document.getElementById("regen-loading");
    const submitBtn = document.getElementById("btn-submit-regen");

    alertEl?.classList.add("hidden");
    loadingEl?.classList.remove("hidden");
    if (submitBtn) submitBtn.disabled = true;

    try {
      const res = await fetch("/api/regenerate-section", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          module: state.currentModule,
          section_name: state.activeRegenSection,
          educator_feedback: feedback,
          chapter_index: singleChIdx,
          chapter_indices: chapterIndices.length > 0 ? chapterIndices : null,
          chapter_key: chapterKey,
          slides_per_chapter: getSelectedSlidesPerChapter(),
          provider,
          model,
          course_id: state.activeCourseId || null,
          module_id: state.activeModuleId || null,
          preview_only: true
        })
      });
      const data = await safeParseJsonResponse(res);
      if (!res.ok) {
        const msg =
          typeof data.detail === "string"
            ? data.detail
            : data.detail?.message || JSON.stringify(data.detail);
        throw new Error(msg);
      }

      modal.close();
      data.module._chaptersInitialized = true;
      // Show side-by-side comparison prompt (Old vs New) before committing changes!
      openRegenCompareModal({
        oldModule: JSON.parse(JSON.stringify(state.currentModule)),
        newModule: data.module,
        sectionName: state.activeRegenSection,
        chapterIndices,
        providerUsed: data.provider_used,
        modelUsed: data.model_used,
        latencySeconds: data.latency_seconds
      });
    } catch (err) {
      if (alertEl) {
        alertEl.textContent = err.message;
        alertEl.classList.remove("hidden");
      }
    } finally {
      loadingEl?.classList.add("hidden");
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  bindRegenCompareModal();
}

// Word-level LCS diff highlighter for side-by-side regeneration preview (XSS-safe)
function computeWordDiffHtml(oldText = "", newText = "") {
  const aStr = String(oldText || "").replace(/\*\*/g, "").trim();
  const bStr = String(newText || "").replace(/\*\*/g, "").trim();
  if (aStr === bStr) {
    const clean = formatInlineRichHtml(aStr);
    return { oldHtml: clean, newHtml: clean, changed: false };
  }
  const aTokens = aStr ? aStr.split(/\s+/) : [];
  const bTokens = bStr ? bStr.split(/\s+/) : [];
  const m = aTokens.length;
  const n = bTokens.length;

  // Guard against huge O(m*n) tables by falling back to sentence-level diff for very long texts
  if (m * n > 90000) {
    return {
      oldHtml: aStr ? `<mark class="diff-removed">${escapeHtml(aStr)}</mark>` : "",
      newHtml: bStr ? `<mark class="diff-added">${escapeHtml(bStr)}</mark>` : "",
      changed: true
    };
  }

  const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      if (aTokens[i] === bTokens[j]) {
        dp[i][j] = dp[i + 1][j + 1] + 1;
      } else {
        dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
      }
    }
  }

  const oldParts = [];
  const newParts = [];
  let remBuf = [];
  let addBuf = [];
  const flushRem = () => {
    if (remBuf.length) {
      oldParts.push(`<mark class="diff-removed">${escapeHtml(remBuf.join(" "))}</mark>`);
      remBuf = [];
    }
  };
  const flushAdd = () => {
    if (addBuf.length) {
      newParts.push(`<mark class="diff-added">${escapeHtml(addBuf.join(" "))}</mark>`);
      addBuf = [];
    }
  };

  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (aTokens[i] === bTokens[j]) {
      flushRem();
      flushAdd();
      const safeTok = escapeHtml(aTokens[i]);
      oldParts.push(safeTok);
      newParts.push(safeTok);
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      remBuf.push(aTokens[i++]);
    } else {
      addBuf.push(bTokens[j++]);
    }
  }
  while (i < m) remBuf.push(aTokens[i++]);
  while (j < n) addBuf.push(bTokens[j++]);
  flushRem();
  flushAdd();

  return {
    oldHtml: oldParts.join(" "),
    newHtml: newParts.join(" "),
    changed: true
  };
}

function renderListDiffPair(oldList = [], newList = []) {
  const maxLen = Math.max(oldList.length, newList.length);
  const oldItems = [];
  const newItems = [];
  let anyChanged = false;
  for (let i = 0; i < maxLen; i++) {
    const o = oldList[i] ?? "";
    const nw = newList[i] ?? "";
    const d = computeWordDiffHtml(o, nw);
    if (d.changed) anyChanged = true;
    if (o) oldItems.push(`<li>${d.oldHtml}</li>`);
    if (nw) newItems.push(`<li>${d.newHtml}</li>`);
  }
  return {
    oldHtml: oldItems.join(""),
    newHtml: newItems.join(""),
    changed: anyChanged
  };
}

function renderRegenComparisonPair(oldMod, newMod, sectionName, chapterIndices = []) {
  if (!oldMod || !newMod) {
    return { oldHtml: `<p class="muted">No content available.</p>`, newHtml: `<p class="muted">No content available.</p>` };
  }
  const numChapters = Math.max(
    (oldMod.theory?.slide_breakdown_notes || []).length,
    (newMod.theory?.slide_breakdown_notes || []).length,
    getSelectedChapterCount()
  );

  // Specific chapter(s) comparison with word-level change highlighting
  if (Array.isArray(chapterIndices) && chapterIndices.length > 0) {
    if (sectionName === "theory") {
      const oldSets = buildChapterSlideSetsClientSide(oldMod, numChapters, getSelectedSlidesPerChapter());
      const newSets = buildChapterSlideSetsClientSide(newMod, numChapters, getSelectedSlidesPerChapter());
      const oldCards = [];
      const newCards = [];
      chapterIndices.forEach((chNum) => {
        const oCh = oldSets[chNum - 1];
        const nCh = newSets[chNum - 1];
        if (!oCh && !nCh) return;
        const maxSl = Math.max(oCh?.slides?.length || 0, nCh?.slides?.length || 0);
        const oSlidesHtml = [];
        const nSlidesHtml = [];
        let chChanged = false;
        for (let si = 0; si < maxSl; si++) {
          const oSl = oCh?.slides?.[si];
          const nSl = nCh?.slides?.[si];
          const tDiff = computeWordDiffHtml(oSl?.slide_title || "", nSl?.slide_title || "");
          const bDiff = renderListDiffPair(oSl?.bullets || [], nSl?.bullets || []);
          if (tDiff.changed || bDiff.changed) chChanged = true;
          if (oSl) {
            oSlidesHtml.push(`<div style="margin-bottom:0.6rem;"><strong>Slide ${escapeHtml(oSl.slide_code)}: ${tDiff.oldHtml}</strong><ul class="rule-list" style="margin-top:0.2rem; font-size:0.82rem;">${bDiff.oldHtml}</ul></div>`);
          }
          if (nSl) {
            nSlidesHtml.push(`<div style="margin-bottom:0.6rem;"><strong>Slide ${escapeHtml(nSl.slide_code)}: ${tDiff.newHtml}</strong><ul class="rule-list" style="margin-top:0.2rem; font-size:0.82rem;">${bDiff.newHtml}</ul></div>`);
          }
        }
        const badge = chChanged ? `<span class="compare-changed-badge">Changed</span>` : "";
        oldCards.push(`<div class="compare-section-card ${chChanged ? "is-changed" : ""}"><h5>${escapeHtml(oCh?.chapter_title || `Chapter ${chNum}`)}</h5>${oSlidesHtml.join("")}</div>`);
        newCards.push(`<div class="compare-section-card ${chChanged ? "is-changed" : ""}"><h5>${escapeHtml(nCh?.chapter_title || `Chapter ${chNum}`)}${badge}</h5>${nSlidesHtml.join("")}</div>`);
      });
      return { oldHtml: oldCards.join(""), newHtml: newCards.join("") };
    }
    if (sectionName === "practical_application") {
      const oldLabs = buildChapterPracticalLabsClientSide(oldMod, numChapters);
      const newLabs = buildChapterPracticalLabsClientSide(newMod, numChapters);
      const oldCards = [];
      const newCards = [];
      chapterIndices.forEach((chNum) => {
        const oLab = oldLabs[chNum - 1];
        const nLab = newLabs[chNum - 1];
        const titleDiff = computeWordDiffHtml(oLab?.lab_title || "", nLab?.lab_title || "");
        const maxSt = Math.max(oLab?.steps?.length || 0, nLab?.steps?.length || 0);
        const oSteps = [];
        const nSteps = [];
        let changed = titleDiff.changed;
        for (let si = 0; si < maxSt; si++) {
          const os = oLab?.steps?.[si];
          const ns = nLab?.steps?.[si];
          const iDiff = computeWordDiffHtml(os?.instruction || "", ns?.instruction || "");
          const eDiff = computeWordDiffHtml(os?.expected_outcome || "", ns?.expected_outcome || "");
          if (iDiff.changed || eDiff.changed) changed = true;
          if (os) oSteps.push(`<p style="margin-bottom:0.45rem;"><strong>Step ${os.step_number}:</strong> ${iDiff.oldHtml}<br/><span class="muted small">Expected: ${eDiff.oldHtml}</span></p>`);
          if (ns) nSteps.push(`<p style="margin-bottom:0.45rem;"><strong>Step ${ns.step_number}:</strong> ${iDiff.newHtml}<br/><span class="muted small">Expected: ${eDiff.newHtml}</span></p>`);
        }
        const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
        oldCards.push(`<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${escapeHtml(oLab?.chapter_title || `Chapter ${chNum}`)} — ${titleDiff.oldHtml}</h5>${oSteps.join("")}</div>`);
        newCards.push(`<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${escapeHtml(nLab?.chapter_title || `Chapter ${chNum}`)} — ${titleDiff.newHtml}${badge}</h5>${nSteps.join("")}</div>`);
      });
      return { oldHtml: oldCards.join(""), newHtml: newCards.join("") };
    }
    if (sectionName === "problem_solving_scenario") {
      const oldChals = buildChapterMiniChallengesClientSide(oldMod, numChapters);
      const newChals = buildChapterMiniChallengesClientSide(newMod, numChapters);
      const oldCards = [];
      const newCards = [];
      chapterIndices.forEach((chNum) => {
        const oc = oldChals[chNum - 1];
        const nc = newChals[chNum - 1];
        const sDiff = computeWordDiffHtml(oc?.mini_scenario || "", nc?.mini_scenario || "");
        const pDiff = computeWordDiffHtml(oc?.prompt || "", nc?.prompt || "");
        const changed = sDiff.changed || pDiff.changed;
        const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
        oldCards.push(`<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${escapeHtml(oc?.chapter_title || `Chapter ${chNum}`)}</h5><p style="margin-bottom:0.4rem;">${sDiff.oldHtml}</p><p><strong>Prompt:</strong> ${pDiff.oldHtml}</p></div>`);
        newCards.push(`<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${escapeHtml(nc?.chapter_title || `Chapter ${chNum}`)}${badge}</h5><p style="margin-bottom:0.4rem;">${sDiff.newHtml}</p><p><strong>Prompt:</strong> ${pDiff.newHtml}</p></div>`);
      });
      return { oldHtml: oldCards.join(""), newHtml: newCards.join("") };
    }
    const oldQz = buildChapterMiniQuizzesClientSide(oldMod, numChapters);
    const newQz = buildChapterMiniQuizzesClientSide(newMod, numChapters);
    const oldCards = [];
    const newCards = [];
    chapterIndices.forEach((chNum) => {
      const oq = oldQz[chNum - 1];
      const nq = newQz[chNum - 1];
      const maxQ = Math.max(oq?.questions?.length || 0, nq?.questions?.length || 0);
      const oQHtml = [];
      const nQHtml = [];
      let changed = false;
      for (let qi = 0; qi < maxQ; qi++) {
        const qa = oq?.questions?.[qi];
        const qb = nq?.questions?.[qi];
        const pDiff = computeWordDiffHtml(qa?.prompt || "", qb?.prompt || "");
        const aDiff = computeWordDiffHtml(qa?.correct_answer || "", qb?.correct_answer || "");
        if (pDiff.changed || aDiff.changed) changed = true;
        if (qa) oQHtml.push(`<p style="margin-bottom:0.45rem;"><strong>Q${qi + 1}.</strong> ${pDiff.oldHtml}<br/><span class="muted small">Answer: ${aDiff.oldHtml}</span></p>`);
        if (qb) nQHtml.push(`<p style="margin-bottom:0.45rem;"><strong>Q${qi + 1}.</strong> ${pDiff.newHtml}<br/><span class="muted small">Answer: ${aDiff.newHtml}</span></p>`);
      }
      const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
      oldCards.push(`<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${escapeHtml(oq?.chapter_title || `Chapter ${chNum}`)}</h5>${oQHtml.join("")}</div>`);
      newCards.push(`<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${escapeHtml(nq?.chapter_title || `Chapter ${chNum}`)}${badge}</h5>${nQHtml.join("")}</div>`);
    });
    return { oldHtml: oldCards.join(""), newHtml: newCards.join("") };
  }

  // Entire section comparison with word-level change highlights
  if (sectionName === "theory") {
    const ot = oldMod.theory || {};
    const nt = newMod.theory || {};
    const titleDiff = computeWordDiffHtml(ot.title || "", nt.title || "");
    const expDiff = computeWordDiffHtml(ot.detailed_explanation || "", nt.detailed_explanation || "");
    const conDiff = renderListDiffPair(ot.foundational_concepts || [], nt.foundational_concepts || []);
    const ruleDiff = renderListDiffPair(ot.core_syntax_or_rules || [], nt.core_syntax_or_rules || []);
    const changed = titleDiff.changed || expDiff.changed || conDiff.changed || ruleDiff.changed;
    const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
    return {
      oldHtml: `
        <div class="compare-section-card ${changed ? "is-changed" : ""}">
          <h5>${titleDiff.oldHtml}</h5>
          <div class="prose-box" style="padding:0.75rem; margin-bottom:0.65rem; white-space:normal;">${expDiff.oldHtml}</div>
          <strong>Key Concepts:</strong>
          <ul class="rule-list" style="margin:0.2rem 0 0.55rem; font-size:0.82rem;">${conDiff.oldHtml}</ul>
          <strong>Key Rules &amp; Principles:</strong>
          <ul class="rule-list" style="margin-top:0.25rem; font-size:0.82rem;">${ruleDiff.oldHtml}</ul>
        </div>`,
      newHtml: `
        <div class="compare-section-card ${changed ? "is-changed" : ""}">
          <h5>${titleDiff.newHtml}${badge}</h5>
          <div class="prose-box" style="padding:0.75rem; margin-bottom:0.65rem; white-space:normal;">${expDiff.newHtml}</div>
          <strong>Key Concepts:</strong>
          <ul class="rule-list" style="margin:0.2rem 0 0.55rem; font-size:0.82rem;">${conDiff.newHtml}</ul>
          <strong>Key Rules &amp; Principles:</strong>
          <ul class="rule-list" style="margin-top:0.25rem; font-size:0.82rem;">${ruleDiff.newHtml}</ul>
        </div>`
    };
  }
  if (sectionName === "practical_application") {
    const op = oldMod.practical_application || {};
    const np = newMod.practical_application || {};
    const tDiff = computeWordDiffHtml(op.project_title || "", np.project_title || "");
    const maxSt = Math.max(op.steps?.length || 0, np.steps?.length || 0);
    const oSteps = [];
    const nSteps = [];
    let changed = tDiff.changed;
    for (let si = 0; si < maxSt; si++) {
      const os = op.steps?.[si];
      const ns = np.steps?.[si];
      const iDiff = computeWordDiffHtml(os?.instruction || "", ns?.instruction || "");
      const eDiff = computeWordDiffHtml(os?.expected_outcome || "", ns?.expected_outcome || "");
      if (iDiff.changed || eDiff.changed) changed = true;
      if (os) oSteps.push(`<div style="margin-bottom:0.65rem;"><strong>Step ${os.step_number}: ${iDiff.oldHtml}</strong>${os.code_or_command ? `<pre class="code-block" style="padding:0.6rem; font-size:0.76rem;"><code>${escapeHtml(os.code_or_command)}</code></pre>` : ""}<div class="muted small">Expected: ${eDiff.oldHtml}</div></div>`);
      if (ns) nSteps.push(`<div style="margin-bottom:0.65rem;"><strong>Step ${ns.step_number}: ${iDiff.newHtml}</strong>${ns.code_or_command ? `<pre class="code-block" style="padding:0.6rem; font-size:0.76rem;"><code>${escapeHtml(ns.code_or_command)}</code></pre>` : ""}<div class="muted small">Expected: ${eDiff.newHtml}</div></div>`);
    }
    const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
    return {
      oldHtml: `<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${tDiff.oldHtml}</h5>${oSteps.join("")}</div>`,
      newHtml: `<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${tDiff.newHtml}${badge}</h5>${nSteps.join("")}</div>`
    };
  }
  if (sectionName === "problem_solving_scenario") {
    const osc = oldMod.problem_solving_scenario || {};
    const nsc = newMod.problem_solving_scenario || {};
    const tDiff = computeWordDiffHtml(osc.scenario_title || "", nsc.scenario_title || "");
    const bDiff = computeWordDiffHtml(osc.background_context || "", nsc.background_context || "");
    const cDiff = computeWordDiffHtml(osc.unguided_challenge || "", nsc.unguided_challenge || "");
    const hDiff = renderListDiffPair(osc.hints || [], nsc.hints || []);
    const changed = tDiff.changed || bDiff.changed || cDiff.changed || hDiff.changed;
    const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
    return {
      oldHtml: `<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${tDiff.oldHtml}</h5><div class="prose-box" style="padding:0.75rem; margin-bottom:0.6rem; white-space:normal;">${bDiff.oldHtml}</div><p style="margin-bottom:0.55rem;"><strong>Challenge:</strong> ${cDiff.oldHtml}</p><strong>Hints:</strong><ul class="rule-list" style="margin-top:0.2rem; font-size:0.82rem;">${hDiff.oldHtml}</ul></div>`,
      newHtml: `<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${tDiff.newHtml}${badge}</h5><div class="prose-box" style="padding:0.75rem; margin-bottom:0.6rem; white-space:normal;">${bDiff.newHtml}</div><p style="margin-bottom:0.55rem;"><strong>Challenge:</strong> ${cDiff.newHtml}</p><strong>Hints:</strong><ul class="rule-list" style="margin-top:0.2rem; font-size:0.82rem;">${hDiff.newHtml}</ul></div>`
    };
  }
  const oq = oldMod.mini_assessment || {};
  const nq = newMod.mini_assessment || {};
  const tDiff = computeWordDiffHtml(oq.assessment_title || "", nq.assessment_title || "");
  const maxQ = Math.max(oq.questions?.length || 0, nq.questions?.length || 0);
  const oItems = [];
  const nItems = [];
  let changed = tDiff.changed;
  for (let qi = 0; qi < maxQ; qi++) {
    const qa = oq.questions?.[qi];
    const qb = nq.questions?.[qi];
    const pDiff = computeWordDiffHtml(qa?.prompt || "", qb?.prompt || "");
    const aDiff = computeWordDiffHtml(qa?.correct_answer || "", qb?.correct_answer || "");
    const eDiff = computeWordDiffHtml(qa?.explanation || "", qb?.explanation || "");
    if (pDiff.changed || aDiff.changed || eDiff.changed) changed = true;
    if (qa) oItems.push(`<div style="margin-bottom:0.65rem; padding-bottom:0.5rem; border-bottom:1px solid var(--border);"><strong>Q${qi + 1}. ${pDiff.oldHtml}</strong><div class="small" style="margin-top:0.25rem;"><strong>Answer:</strong> ${aDiff.oldHtml} — ${eDiff.oldHtml}</div></div>`);
    if (qb) nItems.push(`<div style="margin-bottom:0.65rem; padding-bottom:0.5rem; border-bottom:1px solid var(--border);"><strong>Q${qi + 1}. ${pDiff.newHtml}</strong><div class="small" style="margin-top:0.25rem; color:var(--emerald);"><strong>Answer:</strong> ${aDiff.newHtml} — ${eDiff.newHtml}</div></div>`);
  }
  const badge = changed ? `<span class="compare-changed-badge">Changed</span>` : "";
  return {
    oldHtml: `<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${tDiff.oldHtml}</h5>${oItems.join("")}</div>`,
    newHtml: `<div class="compare-section-card ${changed ? "is-changed" : ""}"><h5>${tDiff.newHtml}${badge}</h5>${nItems.join("")}</div>`
  };
}

function bindRegenCompareModal() {
  const modal = document.getElementById("regen-compare-modal");
  if (!modal || modal.dataset.bound === "true") return;
  modal.dataset.bound = "true";

  const discardAndClose = () => {
    state.pendingRegenComparison = null;
    modal.close();
  };

  document.getElementById("btn-close-regen-compare")?.addEventListener("click", discardAndClose);
  document.getElementById("btn-regen-keep-old")?.addEventListener("click", discardAndClose);

  document.getElementById("btn-regen-keep-new")?.addEventListener("click", async () => {
    const pending = state.pendingRegenComparison;
    if (!pending || !pending.newModule) {
      modal.close();
      return;
    }
    const applyBtn = document.getElementById("btn-regen-keep-new");
    if (applyBtn) {
      applyBtn.disabled = true;
      applyBtn.textContent = "Applying & Saving...";
    }
    try {
      pending.newModule._chaptersInitialized = true;
      renderModuleIntoStudio(pending.newModule, {
        ...state.currentTelemetry,
        provider_used: `${pending.providerUsed || "AI"} (${
          pending.chapterIndices?.length ? `Ch ${pending.chapterIndices.join(", ")}` : "Section"
        } Updated)`,
        model_used: pending.modelUsed,
        latency_seconds: pending.latencySeconds
      });
      const scopeDesc = pending.chapterIndices?.length
        ? `Ch ${pending.chapterIndices.join(", ")} ${pending.sectionName}`
        : pending.sectionName;
      await persistCurrentModuleIfSaved(`AI update accepted (${scopeDesc})`);
      if (state.activeCourseId) {
        await loadMyCourses();
      }
      state.pendingRegenComparison = null;
      modal.close();
    } finally {
      if (applyBtn) {
        applyBtn.disabled = false;
        applyBtn.textContent = "Keep New AI Version (Apply & Save)";
      }
    }
  });
}

function openRegenCompareModal(payload) {
  const modal = document.getElementById("regen-compare-modal");
  const oldEl = document.getElementById("regen-compare-old-content");
  const newEl = document.getElementById("regen-compare-new-content");
  const headingEl = document.getElementById("regen-compare-heading");
  const metaEl = document.getElementById("regen-compare-meta");
  if (!modal || !oldEl || !newEl) {
    // Fallback if modal element is absent
    renderModuleIntoStudio(payload.newModule, state.currentTelemetry || {});
    return;
  }

  state.pendingRegenComparison = payload;
  const sectionLabels = {
    theory: "Theory & Slides",
    practical_application: "Practical Lab",
    problem_solving_scenario: "Problem Challenge",
    mini_assessment: "Quiz"
  };
  const label = sectionLabels[payload.sectionName] || payload.sectionName;
  const scopeText = payload.chapterIndices?.length
    ? `Chapter${payload.chapterIndices.length > 1 ? "s" : ""} ${payload.chapterIndices.join(", ")} (${label})`
    : `Entire ${label} Section`;

  if (headingEl) headingEl.textContent = `Compare Changes: ${scopeText}`;
  if (metaEl) metaEl.textContent = `Generated in ${payload.latencySeconds ?? "—"}s. Nothing is saved until you click "Keep New AI Version".`;

  const diffPair = renderRegenComparisonPair(
    payload.oldModule,
    payload.newModule,
    payload.sectionName,
    payload.chapterIndices
  );
  oldEl.innerHTML = diffPair.oldHtml;
  newEl.innerHTML = diffPair.newHtml;
  modal.showModal();
}

function updateRegenSelectedCountLabel() {
  const labelEl = document.getElementById("regen-chapters-count-label");
  const submitBtn = document.getElementById("btn-submit-regen");
  const isChapters = Boolean(document.getElementById("regen-scope-chapters")?.checked);
  const checked = Array.from(
    document.querySelectorAll("#regen-chapters-checklist input[type='checkbox']:checked")
  ).map((cb) => cb.value);

  if (labelEl) {
    labelEl.textContent = checked.length
      ? `Selected: Chapter ${checked.join(", ")} (${checked.length} selected)`
      : "Tick one or more chapters to update:";
  }
  if (submitBtn) {
    if (!isChapters) {
      submitBtn.textContent = "Update Entire Section";
    } else if (checked.length > 0) {
      submitBtn.textContent = `Update Chapter${checked.length > 1 ? "s" : ""} ${checked.join(", ")}`;
    } else {
      submitBtn.textContent = "Update Selected Chapters";
    }
  }
}

window.openRegenSectionModal = function (sectionName, chapterNumber = "") {
  if (!state.currentModule) {
    showError("No course module loaded to regenerate.");
    return;
  }
  const modal = document.getElementById("regen-section-modal");
  if (!modal) return;
  state.activeRegenSection = sectionName;

  ensureModuleChaptersInitialized(state.currentModule);
  const notes = state.currentModule.theory?.slide_breakdown_notes || [];
  const preselectNum = chapterNumber ? parseInt(chapterNumber, 10) : null;

  // Populate multi-chapter checkbox grid
  const checklistEl = document.getElementById("regen-chapters-checklist");
  if (checklistEl) {
    checklistEl.innerHTML = notes
      .map((n, i) => {
        const chNum = i + 1;
        const clean = smartTruncate(
          n.replace(/^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*/i, "").trim(),
          72
        );
        const isChecked = preselectNum === chNum ? "checked" : "";
        return `
          <label class="regen-chapter-check-item">
            <input type="checkbox" value="${chNum}" ${isChecked} />
            <span><strong>Ch ${chNum}:</strong> ${escapeHtml(clean)}</span>
          </label>`;
      })
      .join("");
    checklistEl.querySelectorAll("input[type='checkbox']").forEach((cb) => {
      cb.addEventListener("change", updateRegenSelectedCountLabel);
    });
  }

  // Keep hidden compatibility select synced
  const scopeSel = document.getElementById("regen-chapter-select");
  if (scopeSel) {
    scopeSel.innerHTML =
      `<option value="">Entire Section (All ${notes.length} Chapters)</option>` +
      notes
        .map((n, i) => `<option value="${i + 1}">Chapter ${i + 1}</option>`)
        .join("");
    scopeSel.value = chapterNumber ? String(chapterNumber) : "";
  }

  const radioEntire = document.getElementById("regen-scope-entire");
  const radioChapters = document.getElementById("regen-scope-chapters");
  const pickerWrap = document.getElementById("regen-chapters-picker");
  if (preselectNum) {
    if (radioChapters) radioChapters.checked = true;
    if (radioEntire) radioEntire.checked = false;
    pickerWrap?.classList.remove("hidden");
  } else {
    if (radioEntire) radioEntire.checked = true;
    if (radioChapters) radioChapters.checked = false;
    pickerWrap?.classList.add("hidden");
  }

  const sectionLabels = {
    theory: "Theory & Slides",
    practical_application: "Practical Lab",
    problem_solving_scenario: "Problem Challenge",
    mini_assessment: "Quiz"
  };

  const headingEl = document.getElementById("regen-section-heading");
  const descEl = document.getElementById("regen-section-desc");
  const label = sectionLabels[sectionName] || sectionName;

  if (headingEl) {
    headingEl.textContent = `Improve ${label} with AI`;
  }
  if (descEl) {
    descEl.textContent =
      "Choose whether to update the whole section or tick specific chapters (e.g. Ch 1, 3, 7). Your manual edits will be preserved.";
  }

  updateRegenSelectedCountLabel();
  const ta = document.getElementById("regen-feedback-input");
  if (ta) ta.value = "";
  document.getElementById("regen-alert")?.classList.add("hidden");
  document.getElementById("regen-loading")?.classList.add("hidden");
  modal.showModal();
};

function bindAddTopicModal() {
  const modal = document.getElementById("add-topic-modal");
  const openBtn = document.getElementById("btn-open-add-topic-modal");
  const closeBtn = document.getElementById("btn-close-add-topic");
  const cancelBtn = document.getElementById("btn-cancel-add-topic");
  const form = document.getElementById("add-topic-form");
  const topicInput = document.getElementById("add-topic-input");

  if (!modal || !form) return;

  openBtn?.addEventListener("click", () => {
    if (state.selectedCourseDetail) {
      openAddTopicModal(state.selectedCourseDetail, "");
    }
  });
  closeBtn?.addEventListener("click", () => modal.close());
  cancelBtn?.addEventListener("click", () => modal.close());

  let intraCourseDupTimer = null;
  topicInput?.addEventListener("input", () => {
    if (intraCourseDupTimer) clearTimeout(intraCourseDupTimer);
    intraCourseDupTimer = setTimeout(async () => {
      const targetCourse = state.addTopicTargetCourse;
      const val = topicInput.value.trim();
      const dupBox = document.getElementById("add-topic-dup-warning");
      const dupMsg = document.getElementById("add-topic-dup-msg");
      if (!targetCourse || !dupBox || val.length < 3) {
        dupBox?.classList.add("hidden");
        return;
      }
      try {
        const res = await fetch(
          `/api/courses/check-duplicate?user_id=${encodeURIComponent(
            state.currentUserId
          )}&course_id=${encodeURIComponent(
            targetCourse.course_id
          )}&topic=${encodeURIComponent(val)}`,
          { headers: getAuthHeaders() }
        );
        if (!res.ok) return;
        const rep = await res.json();
        if (rep.has_duplicate) {
          if (dupMsg) dupMsg.textContent = rep.warning_message;
          dupBox.classList.remove("hidden");
        } else {
          dupBox.classList.add("hidden");
        }
      } catch (err) {
        dupBox.classList.add("hidden");
      }
    }, 350);
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const targetCourse = state.addTopicTargetCourse;
    if (!targetCourse) return;

    const topicVal = document.getElementById("add-topic-input").value.trim();
    const notesVal = document.getElementById("add-topic-notes").value.trim();
    const posRaw = document.getElementById("add-topic-position-select").value;
    const [provider, model] = document
      .getElementById("add-topic-model-select")
      .value.split("|");

    const alertEl = document.getElementById("add-topic-alert");
    const loadingEl = document.getElementById("add-topic-loading");
    const submitBtn = document.getElementById("btn-submit-add-topic");

    alertEl.classList.add("hidden");
    loadingEl.classList.remove("hidden");
    submitBtn.disabled = true;

    try {
      const body = {
        topic: topicVal,
        additional_notes: notesVal,
        insert_after_sequence: posRaw === "" ? null : parseInt(posRaw, 10),
        provider,
        model
      };
      const res = await fetch(
        `/api/courses/${targetCourse.course_id}/generate-module`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body)
        }
      );
      const data = await safeParseJsonResponse(res);
      if (!res.ok) {
        throw new Error(data.detail || "Failed to generate and add topic.");
      }

      modal.close();
      await fetchUsers();
      await loadMyCourses();
      await window.inspectCourseDetail(targetCourse.course_id);

      state.activeCourseId = targetCourse.course_id;
      state.activeModuleId = data.new_module.module_id;
      renderModuleIntoStudio(
        {
          ...data.new_module,
          target_complexity: data.course.target_complexity
        },
        data.generation_telemetry || {}
      );
      switchWorkspaceView("viewer");
    } catch (err) {
      alertEl.textContent = err.message;
      alertEl.classList.remove("hidden");
    } finally {
      loadingEl.classList.add("hidden");
      submitBtn.disabled = false;
    }
  });
}

function openAddTopicModal(course, prefillTopic = "") {
  const modal = document.getElementById("add-topic-modal");
  if (!modal || !course) return;
  state.addTopicTargetCourse = course;

  const mods = (course.modules || []).slice().sort((a, b) => a.sequence_order - b.sequence_order);
  const ctxEl = document.getElementById("add-topic-course-context");
  if (ctxEl) {
    ctxEl.textContent = `Parent Course: "${course.course_title}" (${course.target_complexity}) • ${mods.length} existing module(s) will be injected as prior knowledge so this topic builds smoothly without repetition.`;
  }

  const posSel = document.getElementById("add-topic-position-select");
  if (posSel) {
    posSel.innerHTML =
      `<option value="">Append at End (Module ${mods.length + 1})</option>` +
      `<option value="0">Insert at Beginning (Module 1)</option>` +
      mods
        .map(
          (m) =>
            `<option value="${m.sequence_order}">Insert after Module ${m.sequence_order}: ${escapeHtml(
              smartTruncate(m.module_title, 56)
            )}</option>`
        )
        .join("");
  }

  document.getElementById("add-topic-input").value = prefillTopic || "";
  document.getElementById("add-topic-notes").value = "";
  document.getElementById("add-topic-alert")?.classList.add("hidden");
  document.getElementById("add-topic-dup-warning")?.classList.add("hidden");
  document.getElementById("add-topic-loading")?.classList.add("hidden");
  modal.showModal();
  if (prefillTopic) {
    document.getElementById("add-topic-input").dispatchEvent(new Event("input"));
  }
}

window.moveModuleSequence = async function (courseId, index, direction) {
  const res = await fetch(`/api/courses/${courseId}`, {
    headers: getAuthHeaders()
  });
  if (!res.ok) return;
  const course = await res.json();
  const mods = (course.modules || []).sort(
    (a, b) => a.sequence_order - b.sequence_order
  );
  const targetIdx = index + direction;
  if (targetIdx < 0 || targetIdx >= mods.length) return;

  const temp = mods[index];
  mods[index] = mods[targetIdx];
  mods[targetIdx] = temp;

  const reorder_list = mods.map((m, i) => ({
    module_id: m.module_id,
    new_sequence_order: i + 1
  }));

  await fetch(`/api/courses/${courseId}/reorder`, {
    method: "PUT",
    headers: getAuthHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ reorder_list })
  });
  await window.inspectCourseDetail(courseId);
};

window.toggleCoursePublish = async function (courseId) {
  await fetch(`/api/courses/${courseId}/publish`, {
    method: "PUT",
    headers: getAuthHeaders()
  });
  await loadMyCourses();
  await loadCommunityLibrary();
  if (state.activeCourseId === courseId) {
    await window.inspectCourseDetail(courseId);
  }
};

window.openSavedModuleInStudio = async function (courseId, moduleId, { pushHistory = true } = {}) {
  const res = await fetch(`/api/courses/${courseId}`, {
    headers: getAuthHeaders()
  });
  if (!res.ok) return false;
  const course = await res.json();
  const mod = (course.modules || []).find((m) => m.module_id === moduleId);
  if (!mod) return false;

  state.activeCourseId = courseId;
  state.activeModuleId = moduleId;
  renderModuleIntoStudio(
    {
      ...mod,
      target_complexity: course.target_complexity
    },
    {
      provider_used: "Course Repository",
      model_used: `Course #${courseId} / Module #${moduleId}`,
      validator_model_used: "Stage 3A + 3B Verified",
      latency_seconds: 0.01,
      retry_count: 0
    }
  );
  switchWorkspaceView("viewer", { pushHistory });
  return true;
};

async function loadCommunityLibrary(searchQuery = "") {
  try {
    const qParam = searchQuery
      ? `&search=${encodeURIComponent(searchQuery)}`
      : "";
    const res = await fetch(`/api/courses/?published_only=true${qParam}`);
    const courses = await res.json();
    const grid = document.getElementById("library-courses-grid");

    if (!courses.length) {
      grid.innerHTML = `<p class="muted">No published modules matched your search. Publish one of your modules from My Courses to share it here!</p>`;
      return;
    }

    grid.innerHTML = courses
      .map((c) => {
        const previews = c.topic_previews || [];
        const topicListHtml = previews.length
          ? `<ul class="community-topic-preview-list">
              ${previews
                .map(
                  (t) => `
                <li class="community-topic-preview-row">
                  <span><strong>Topic ${t.sequence_order}:</strong> ${escapeHtml(t.module_title)}</span>
                  <button type="button" class="btn secondary small-btn" style="padding:0.2rem 0.55rem; font-size:0.74rem;" onclick="openSavedModuleInStudio(${c.course_id}, ${t.module_id})">Preview</button>
                </li>`
                )
                .join("")}
            </ul>`
          : `<p class="muted small" style="margin-top:0.45rem;">No topics listed in this module yet.</p>`;

        return `
      <div class="card">
        <div style="display:flex; align-items:center; gap:0.4rem; flex-wrap:wrap;">
          <span class="badge published">Community Module</span>
          <span class="badge accent">${escapeHtml(c.target_complexity)}</span>
          <span class="badge draft">${c.module_count} Topic${c.module_count === 1 ? "" : "s"}</span>
        </div>
        <h3 style="margin:0.5rem 0 0.25rem;">${escapeHtml(c.course_title)}</h3>
        <p class="muted small" style="margin-bottom:0.75rem;">Shared by <strong>${escapeHtml(
          c.creator_name
        )}</strong></p>

        <details class="expandable-details" style="margin-bottom:0.9rem;">
          <summary class="expandable-summary" style="font-size:0.82rem; padding:0.45rem 0.65rem;">
            <span>Preview Topics Included (${previews.length || c.module_count})</span>
            <span class="chevron-badge">▾ Show</span>
          </summary>
          ${topicListHtml}
        </details>

        <div class="action-buttons">
          <button type="button" class="btn primary small-btn" onclick="cloneCourseToMyWorkspace(${
            c.course_id
          })">
            Save Module to My Courses
          </button>
          <button type="button" class="btn outline small-btn" onclick="loadPublishedCourseFirstModule(${
            c.course_id
          })">
            Open First Topic
          </button>
        </div>
      </div>`;
      })
      .join("");
    bindExpandableDetailsArrows(grid);
  } catch (err) {
    console.error("Failed to load Community Library:", err);
  }
}

window.cloneCourseToMyWorkspace = async function (courseId) {
  try {
    const res = await fetch(
      `/api/courses/${courseId}/clone?target_user_id=${state.currentUserId}`,
      { method: "POST", headers: getAuthHeaders() }
    );
    if (!res.ok) return;
    const cloned = await res.json();
    await fetchUsers();
    await loadMyCourses();
    switchWorkspaceView("courses");
    await window.inspectCourseDetail(cloned.course_id);
  } catch (err) {
    console.error("Failed to clone course:", err);
  }
};

window.loadPublishedCourseFirstModule = async function (courseId) {
  const res = await fetch(`/api/courses/${courseId}`, {
    headers: getAuthHeaders()
  });
  if (!res.ok) return;
  const course = await res.json();
  if (course.modules && course.modules.length > 0) {
    await window.openSavedModuleInStudio(courseId, course.modules[0].module_id);
  }
};

// ============================================================================
// 7. 6-AI BENCHMARK & PROMPT EVOLUTION DASHBOARD
// ============================================================================
async function fetchEvaluationSummary() {
  try {
    const res = await fetch("/api/evaluation-summary");
    state.evaluationSummary = await res.json();
    renderBenchmarkAndEvolutionTables();
  } catch (err) {
    console.error("Failed to load evaluation summary:", err);
  }
}

function renderBenchmarkAndEvolutionTables() {
  if (!state.evaluationSummary) return;

  const tbody = document.getElementById("benchmark-tbody");
  const models = state.evaluationSummary.model_benchmarks || [];
  tbody.innerHTML = models
    .map((rec, idx) => {
      const m = rec.evaluation_metrics || {};
      return `
      <tr>
        <td>
          <strong>${escapeHtml(rec.model_label)}</strong>
          <div class="muted small"><code>${escapeHtml(rec.model_id)}</code></div>
        </td>
        <td><code>${escapeHtml(rec.validator_model_used || "peer-ai")}</code></td>
        <td>${rec.latency_seconds}s</td>
        <td><strong>${m.correctness_score}/5</strong></td>
        <td><strong>${m.description_score}/5</strong></td>
        <td><strong>${m.comprehensiveness_score}/5</strong></td>
        <td><span class="pass-text">${m.syllabus_keyword_coverage_pct}%</span></td>
        <td><strong>${m.total_word_count} words</strong></td>
        <td>${m.authoritative_citations_count}</td>
        <td><span class="badge published">${m.overall_weighted_score} / 5.0</span></td>
        <td>
          <button type="button" class="btn secondary small-btn" onclick="loadBenchmarkedModelIntoStudio(${idx})">
            Inspect in Viewer
          </button>
        </td>
      </tr>`;
    })
    .join("");

  const evoGrid = document.getElementById("evolution-grid");
  const evos = state.evaluationSummary.prompt_evolution || [];
  evoGrid.innerHTML = evos
    .map((ev) => {
      const m = ev.evaluation_metrics;
      return `
      <div class="card" style="background: var(--surface-alt);">
        <span class="badge ${ev.json_schema_enforced ? "published" : "draft"}">
          ${ev.json_schema_enforced ? "100% JSON Schema Enforced" : "Unstructured Markdown"}
        </span>
        <h3 style="margin:0.35rem 0;">${escapeHtml(ev.prototype_version)}</h3>
        <p class="muted small">Latency: ${ev.latency_seconds}s • Words: ${
        m ? m.total_word_count : "~250 (Flat Text)"
      } • Syllabus Coverage: ${
        m ? m.syllabus_keyword_coverage_pct + "%" : "N/A"
      }</p>
        <ul class="rule-list" style="margin-top:0.65rem;">
          ${(ev.limitations_observed || [])
            .map((l) => `<li>${escapeHtml(l)}</li>`)
            .join("")}
        </ul>
      </div>`;
    })
    .join("");
}

window.loadBenchmarkedModelIntoStudio = function (index, switchToViewer = true) {
  const models = state.evaluationSummary?.model_benchmarks || [];
  const rec = models[index];
  if (!rec || !rec.original_generated_module) return;

  state.activeCourseId = null;
  state.activeModuleId = null;
  renderModuleIntoStudio(rec.original_generated_module, {
    provider_used: rec.provider_used,
    model_used: rec.model_id,
    validator_model_used: rec.validator_model_used,
    peer_validation_report: rec.peer_validation_report,
    latency_seconds: rec.latency_seconds,
    retry_count: 0
  });
  if (switchToViewer) {
    switchWorkspaceView("viewer");
  }
};

// ============================================================================
// 8. AI TESTING & SYSTEM DESIGN DECISION LOG
// ============================================================================
async function fetchAiTestingDecisionLogs() {
  try {
    const res = await fetch("/api/ai-testing-logs");
    if (!res.ok) return;
    const data = await safeParseJsonResponse(res);

    const expTbody = document.getElementById("design-decisions-tbody");
    if (expTbody) {
      expTbody.innerHTML = (data.design_experiments || [])
        .map(
          (exp) => `
          <tr>
            <td><strong><code>${escapeHtml(exp.experiment_id)}</code></strong></td>
            <td>${escapeHtml(exp.pipeline_stage)}</td>
            <td>${escapeHtml(exp.design_question)}</td>
            <td>${(exp.models_tested || [])
              .map((m) => `<code>${escapeHtml(m)}</code>`)
              .join(", ")}</td>
            <td class="small">${escapeHtml(exp.empirical_observation)}</td>
            <td class="small"><strong>${escapeHtml(exp.system_design_decision)}</strong></td>
          </tr>`
        )
        .join("");
    }

    const runsTbody = document.getElementById("live-test-runs-tbody");
    if (runsTbody) {
      runsTbody.innerHTML = (data.live_test_runs || [])
        .slice()
        .reverse()
        .map(
          (r) => `
          <tr>
            <td><code>${escapeHtml(r.test_run_id)}</code></td>
            <td class="small muted">${escapeHtml(r.timestamp)}</td>
            <td><strong>${escapeHtml(r.topic)}</strong></td>
            <td class="small">${escapeHtml(r.stage1_retrieval_sources)} (${
            r.stage1_citations_count
          } refs)</td>
            <td><code>${escapeHtml(r.stage2_model)}</code></td>
            <td><code>${escapeHtml(r.stage3b_auditor_model)}</code> (${
            r.stage3b_confidence
          }/5)</td>
            <td>${r.total_latency_sec}s</td>
            <td>${r.word_count || "-"}</td>
            <td class="small">${escapeHtml(r.design_decision_note)}</td>
          </tr>`
        )
        .join("");
    }
  } catch (err) {
    console.error("Failed to load AI testing & design decision logs:", err);
  }
}

// ============================================================================
// 9. DECLUTTERED ACTION DROPDOWN MENUS & PER-CHAPTER / QUIZ MANUAL EDITOR
// ============================================================================
window.closeAllChapterMenus = function () {
  document.querySelectorAll(".chapter-menu-wrap.open").forEach((wrap) => {
    wrap.classList.remove("open");
    wrap.querySelector(".chapter-menu-dropdown")?.classList.add("hidden");
  });
};

window.toggleChapterActionMenu = function (btnEl) {
  const wrap = btnEl?.closest(".chapter-menu-wrap");
  if (!wrap) return;
  const dropdown = wrap.querySelector(".chapter-menu-dropdown");
  if (!dropdown) return;
  const wasOpen = wrap.classList.contains("open");
  window.closeAllChapterMenus();
  if (!wasOpen) {
    wrap.classList.add("open");
    dropdown.classList.remove("hidden");
  }
};

function bindChapterEditModal() {
  const modal = document.getElementById("chapter-edit-modal");
  const form = document.getElementById("chapter-edit-form");
  if (!modal || !form) return;

  document.getElementById("btn-close-chapter-edit")?.addEventListener("click", () => modal.close());
  document.getElementById("btn-cancel-chapter-edit")?.addEventListener("click", () => modal.close());

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await handleSaveChapterManualEdit();
  });
}

function _buildQuestionsEditorHtml(questions) {
  return (questions || [])
    .map((q, qIdx) => {
      const hasOpts = Array.isArray(q.options) && q.options.length > 0;
      return `
      <div class="edit-subcard" data-edit-q-idx="${qIdx}" data-has-opts="${hasOpts ? "1" : "0"}">
        <div class="edit-subcard-title">Question ${qIdx + 1} (${hasOpts ? "Multiple Choice" : "Short Answer"})</div>
        <div class="form-group">
          <label>Question Prompt</label>
          <textarea class="ce-q-prompt" rows="2" required>${escapeHtml(q.prompt || "")}</textarea>
        </div>
        ${
          hasOpts
            ? `<div class="two-col-meta" style="margin-bottom:0.65rem;">
                ${q.options
                  .map(
                    (o) => `
                  <div class="form-group" style="margin-bottom:0.45rem;">
                    <label>Option ${escapeHtml(o.key)}</label>
                    <input type="text" class="ce-q-opt" data-opt-key="${escapeHtml(o.key)}" value="${escapeHtml(o.text || "")}" required />
                  </div>`
                  )
                  .join("")}
              </div>`
            : ""
        }
        <div class="two-col-meta" style="margin-bottom:0;">
          <div class="form-group" style="margin-bottom:0;">
            <label>Correct Answer ${hasOpts ? "(A / B / C / D)" : "(Model Answer)"}</label>
            <input type="text" class="ce-q-answer" value="${escapeHtml(q.correct_answer || "")}" required />
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label>Explanation / Rationale</label>
            <textarea class="ce-q-explanation" rows="2" required>${escapeHtml(q.explanation || "")}</textarea>
          </div>
        </div>
      </div>`;
    })
    .join("");
}

window.openChapterManualEditor = function (mode, zeroIdx) {
  const mod = state.currentModule;
  if (!mod) return;
  ensureModuleChaptersInitialized(mod);

  const modal = document.getElementById("chapter-edit-modal");
  const fieldsEl = document.getElementById("chapter-edit-fields");
  const headingEl = document.getElementById("chapter-edit-heading");
  const alertEl = document.getElementById("chapter-edit-alert");
  if (!modal || !fieldsEl) return;

  alertEl?.classList.add("hidden");
  const numChapters = getSelectedChapterCount();
  const chNum = zeroIdx + 1;
  const rawNote = mod.theory.slide_breakdown_notes[zeroIdx] || `Chapter ${chNum}`;
  const cleanTitle = rawNote.replace(/^(Slide|Unit|Chapter|Week)\s*\d+\s*[:\-—]\s*/i, "").trim();

  state.activeChapterEdit = { mode, zeroIdx, originalKey: rawNote };

  if (mode === "slides") {
    const sets = buildChapterSlideSetsClientSide(mod, numChapters, getSelectedSlidesPerChapter());
    const ch = sets[zeroIdx];
    if (!ch) return;
    if (headingEl) headingEl.textContent = `Edit Chapter ${chNum} Slides (Full Screen)`;
    fieldsEl.innerHTML = `
      <div class="form-group" style="margin-bottom:1.15rem;">
        <label for="ce-chapter-title">Chapter ${chNum} Title (updates across all tabs)</label>
        <input type="text" id="ce-chapter-title" value="${escapeHtml(cleanTitle)}" required />
      </div>
      <div class="slide-editor-grid">
      ${ch.slides
        .map(
          (sl, sIdx) => `
        <div class="edit-subcard" data-edit-slide-idx="${sIdx}">
          <div class="edit-subcard-title">Slide ${escapeHtml(sl.slide_code)}</div>
          <div class="form-group">
            <label>Slide Title</label>
            <input type="text" class="ce-slide-title" value="${escapeHtml(sl.slide_title || "")}" required />
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label>Bullet Points (One bullet per line)</label>
            <textarea class="ce-slide-bullets" rows="7" required>${escapeHtml((sl.bullets || []).join("\n"))}</textarea>
          </div>
        </div>`
        )
        .join("")}
      </div>`;
  } else if (mode === "lab") {
    const labs = buildChapterPracticalLabsClientSide(mod, numChapters);
    const lab = labs[zeroIdx];
    if (!lab) return;
    if (headingEl) headingEl.textContent = `Edit Chapter ${chNum} Practical Lab Manually`;
    fieldsEl.innerHTML = `
      <div class="two-col-meta" style="margin-bottom:0.4rem;">
        <div class="form-group">
          <label for="ce-chapter-title">Chapter ${chNum} Title</label>
          <input type="text" id="ce-chapter-title" value="${escapeHtml(cleanTitle)}" required />
        </div>
        <div class="form-group">
          <label for="ce-lab-duration">Estimated Duration</label>
          <input type="text" id="ce-lab-duration" value="${escapeHtml(lab.duration_mins || "20–30 min")}" required />
        </div>
      </div>
      <div class="form-group">
        <label for="ce-lab-title">Lab Title</label>
        <input type="text" id="ce-lab-title" value="${escapeHtml(lab.lab_title || "")}" required />
      </div>
      ${(lab.steps || [])
        .map(
          (st, stIdx) => `
        <div class="edit-subcard" data-edit-step-idx="${stIdx}">
          <div class="edit-subcard-title">Step ${stIdx + 1}</div>
          <div class="form-group">
            <label>Instruction</label>
            <textarea class="ce-step-instruction" rows="2" required>${escapeHtml(st.instruction || "")}</textarea>
          </div>
          <div class="form-group">
            <label>Code / Command</label>
            <textarea class="ce-step-code mono-textarea" rows="3">${escapeHtml(st.code_or_command || "")}</textarea>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label>Expected Verification Outcome</label>
            <input type="text" class="ce-step-expected" value="${escapeHtml(st.expected_outcome || "")}" required />
          </div>
        </div>`
        )
        .join("")}`;
  } else if (mode === "challenge") {
    const challenges = buildChapterMiniChallengesClientSide(mod, numChapters);
    const ch = challenges[zeroIdx];
    if (!ch) return;
    if (headingEl) headingEl.textContent = `Edit Chapter ${chNum} Mini Challenge Manually`;
    fieldsEl.innerHTML = `
      <div class="two-col-meta" style="margin-bottom:0.4rem;">
        <div class="form-group">
          <label for="ce-chapter-title">Chapter ${chNum} Title</label>
          <input type="text" id="ce-chapter-title" value="${escapeHtml(cleanTitle)}" required />
        </div>
        <div class="form-group">
          <label for="ce-ch-duration">Estimated Duration</label>
          <input type="text" id="ce-ch-duration" value="${escapeHtml(ch.duration_mins || "10–15 min")}" required />
        </div>
      </div>
      <div class="form-group">
        <label for="ce-ch-scenario">Mini Scenario Context</label>
        <textarea id="ce-ch-scenario" rows="3" required>${escapeHtml(ch.mini_scenario || "")}</textarea>
      </div>
      <div class="form-group">
        <label for="ce-ch-prompt">Student Challenge Prompt</label>
        <textarea id="ce-ch-prompt" rows="3" required>${escapeHtml(ch.prompt || "")}</textarea>
      </div>
      <div class="two-col-meta" style="margin-bottom:0;">
        <div class="form-group" style="margin-bottom:0;">
          <label for="ce-ch-hints">Hints (One per line)</label>
          <textarea id="ce-ch-hints" rows="4">${escapeHtml((ch.hints || []).join("\n"))}</textarea>
        </div>
        <div class="form-group" style="margin-bottom:0;">
          <label for="ce-ch-rubric">Evaluation Rubric (One per line)</label>
          <textarea id="ce-ch-rubric" rows="4">${escapeHtml((ch.rubric_criteria || []).join("\n"))}</textarea>
        </div>
      </div>`;
  } else if (mode === "chapter_quiz") {
    const quizzes = buildChapterMiniQuizzesClientSide(mod, numChapters);
    const ch = quizzes[zeroIdx];
    if (!ch) return;
    if (headingEl) headingEl.textContent = `Edit Chapter ${chNum} Mini Quiz Manually`;
    fieldsEl.innerHTML = `
      <div class="form-group">
        <label for="ce-chapter-title">Chapter ${chNum} Title</label>
        <input type="text" id="ce-chapter-title" value="${escapeHtml(cleanTitle)}" required />
      </div>
      ${_buildQuestionsEditorHtml(ch.questions)}`;
  }

  modal.showModal();
};

window.openFullQuizManualEditor = function () {
  const mod = state.currentModule;
  if (!mod || !mod.mini_assessment) return;
  const modal = document.getElementById("chapter-edit-modal");
  const fieldsEl = document.getElementById("chapter-edit-fields");
  const headingEl = document.getElementById("chapter-edit-heading");
  const alertEl = document.getElementById("chapter-edit-alert");
  if (!modal || !fieldsEl) return;

  alertEl?.classList.add("hidden");
  state.activeChapterEdit = { mode: "full_quiz", zeroIdx: -1, originalKey: "" };
  if (headingEl) headingEl.textContent = "Edit Full Module Quiz Manually";
  fieldsEl.innerHTML = `
    <div class="form-group">
      <label for="ce-full-quiz-title">Quiz Title</label>
      <input type="text" id="ce-full-quiz-title" value="${escapeHtml(mod.mini_assessment.assessment_title || "")}" required />
    </div>
    ${_buildQuestionsEditorHtml(mod.mini_assessment.questions)}`;
  modal.showModal();
};

async function handleSaveChapterManualEdit() {
  const ctx = state.activeChapterEdit;
  const mod = state.currentModule;
  const modal = document.getElementById("chapter-edit-modal");
  const fieldsEl = document.getElementById("chapter-edit-fields");
  const alertEl = document.getElementById("chapter-edit-alert");
  if (!ctx || !mod || !fieldsEl) return;

  alertEl?.classList.add("hidden");

  const readQuestionsFromForm = () => {
    return Array.from(fieldsEl.querySelectorAll("[data-edit-q-idx]")).map((card, i) => {
      const hasOpts = card.dataset.hasOpts === "1";
      const opts = hasOpts
        ? Array.from(card.querySelectorAll(".ce-q-opt")).map((inp) => ({
            key: inp.dataset.optKey,
            text: inp.value.trim()
          }))
        : null;
      return {
        question_id: i + 1,
        question_type: hasOpts ? "multiple_choice" : "fill_in_the_blank",
        prompt: card.querySelector(".ce-q-prompt").value.trim(),
        options: opts,
        correct_answer: card.querySelector(".ce-q-answer").value.trim(),
        explanation: card.querySelector(".ce-q-explanation").value.trim()
      };
    });
  };

  if (ctx.mode === "full_quiz") {
    const updated = JSON.parse(JSON.stringify(mod));
    updated.mini_assessment.assessment_title =
      document.getElementById("ce-full-quiz-title")?.value.trim() || updated.mini_assessment.assessment_title;
    updated.mini_assessment.questions = readQuestionsFromForm();

    const valRes = await fetch("/api/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updated)
    });
    const valData = await valRes.json();
    if (!valData.is_valid) {
      if (alertEl) {
        alertEl.textContent = `Validation Failed: ${(valData.errors || []).join(" | ")}`;
        alertEl.classList.remove("hidden");
      }
      return;
    }

    updated._chaptersInitialized = true;
    state.currentModule = updated;
    renderQuizSection(updated.mini_assessment);
    renderSupplementalAssetsSection(updated);
    await persistCurrentModuleIfSaved();
    modal?.close();
    return;
  }

  // Per-chapter manual edit modes ('slides', 'lab', 'challenge', 'chapter_quiz')
  ensureModuleChaptersInitialized(mod);
  if (!mod.theory.chapter_overrides) mod.theory.chapter_overrides = {};

  const newTitle = document.getElementById("ce-chapter-title")?.value.trim();
  let chKey = ctx.originalKey;
  if (newTitle && newTitle !== ctx.originalKey) {
    // Migrate any existing overrides cleanly to the updated chapter key
    const existingOverrides = mod.theory.chapter_overrides[ctx.originalKey];
    mod.theory.slide_breakdown_notes[ctx.zeroIdx] = newTitle;
    if (existingOverrides) {
      mod.theory.chapter_overrides[newTitle] = existingOverrides;
      delete mod.theory.chapter_overrides[ctx.originalKey];
    }
    chKey = newTitle;
  }
  if (!mod.theory.chapter_overrides[chKey]) mod.theory.chapter_overrides[chKey] = {};

  if (ctx.mode === "slides") {
    const editedSlides = Array.from(fieldsEl.querySelectorAll("[data-edit-slide-idx]")).map((card) => ({
      slide_title: card.querySelector(".ce-slide-title").value.trim(),
      bullets: card
        .querySelector(".ce-slide-bullets")
        .value.split("\n")
        .map((s) => s.trim())
        .filter(Boolean),
      speaker_notes: ""
    }));
    mod.theory.chapter_overrides[chKey].slides = editedSlides;
  } else if (ctx.mode === "lab") {
    const editedSteps = Array.from(fieldsEl.querySelectorAll("[data-edit-step-idx]")).map((card, i) => ({
      step_number: i + 1,
      instruction: card.querySelector(".ce-step-instruction").value.trim(),
      code_or_command: card.querySelector(".ce-step-code").value,
      expected_outcome: card.querySelector(".ce-step-expected").value.trim()
    }));
    mod.theory.chapter_overrides[chKey].lab = {
      lab_title: document.getElementById("ce-lab-title")?.value.trim() || `Chapter ${ctx.zeroIdx + 1} Lab`,
      duration_mins: document.getElementById("ce-lab-duration")?.value.trim() || "20–30 min",
      prerequisites: [mod.theory.foundational_concepts?.[ctx.zeroIdx % (mod.theory.foundational_concepts?.length || 1)] || "Core Concept"],
      steps: editedSteps,
      reference_code: editedSteps[0]?.code_or_command || ""
    };
  } else if (ctx.mode === "challenge") {
    mod.theory.chapter_overrides[chKey].challenge = {
      duration_mins: document.getElementById("ce-ch-duration")?.value.trim() || "10–15 min",
      mini_scenario: document.getElementById("ce-ch-scenario")?.value.trim() || "",
      prompt: document.getElementById("ce-ch-prompt")?.value.trim() || "",
      hints: (document.getElementById("ce-ch-hints")?.value || "")
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean),
      rubric_criteria: (document.getElementById("ce-ch-rubric")?.value || "")
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean)
    };
  } else if (ctx.mode === "chapter_quiz") {
    mod.theory.chapter_overrides[chKey].quiz = readQuestionsFromForm().map((q) => ({
      ...q,
      options: q.options || []
    }));
  }

  renderAllChapterViews(mod);
  await persistCurrentModuleIfSaved(`Manual edit (${ctx.mode} — Ch ${ctx.zeroIdx + 1})`);
  modal?.close();
}

// ============================================================================
// v1.0.6: MULTI-MODULE COURSE COMBINED EXPORTS & MODULE VERSION HISTORY
// ============================================================================

window.exportFullCourse = async function (formatType = "zip") {
  const courseId = state.selectedCourseDetail?.course_id || state.activeCourseId;
  if (!courseId) return;
  const slidesPerCh = typeof getSelectedSlidesPerChapter === "function" ? getSelectedSlidesPerChapter() : 5;
  const tplParam = state.activeSlideTemplateId
    ? `&template_id=${encodeURIComponent(state.activeSlideTemplateId)}`
    : "";
  const url = `/api/courses/${courseId}/export?format_type=${encodeURIComponent(
    formatType
  )}&slides_per_chapter=${slidesPerCh}${tplParam}`;
  try {
    const res = await fetch(url, { headers: getAuthHeaders() });
    if (!res.ok) {
      const errData = await safeParseJsonResponse(res, "Could not export course.");
      showError(errData.detail || "Could not export course.");
      return;
    }
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="?([^"]+)"?/i);
    const filename = match ? match[1] : `course_${courseId}.${formatType}`;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(objUrl), 5000);
  } catch (err) {
    showError(err.message || "Course export failed.");
  }
};

function bindVersionHistoryModal() {
  const modal = document.getElementById("version-history-modal");
  const openBtn = document.getElementById("btn-open-version-history");
  if (!modal || !openBtn) return;

  openBtn.addEventListener("click", () => openVersionHistoryModal());
  document.getElementById("btn-close-version-history")?.addEventListener("click", () => modal.close());
  document.getElementById("btn-cancel-version-history")?.addEventListener("click", () => modal.close());
}

window.openVersionHistoryModal = async function (overrideCourseId = null, overrideModuleId = null) {
  const modal = document.getElementById("version-history-modal");
  const listEl = document.getElementById("version-history-list");
  const alertEl = document.getElementById("version-history-alert");
  if (!modal || !listEl) return;

  const targetCourseId = overrideCourseId || state.activeCourseId;
  const targetModuleId = overrideModuleId || state.activeModuleId;
  state.versionHistoryTarget = { courseId: targetCourseId, moduleId: targetModuleId };

  alertEl?.classList.add("hidden");

  if (!targetCourseId || !targetModuleId) {
    listEl.innerHTML = `
      <div class="citation-item" style="background:var(--surface-alt); text-align:left;">
        <h4 style="margin-bottom:0.35rem;">Not Saved to My Courses Yet</h4>
        <p class="muted small" style="margin-bottom:0.8rem;">
          This lesson is currently an unsaved draft. Save it to <strong>My Courses</strong> to create <strong>v1</strong> and automatically record a new version every time you edit or regenerate it.
        </p>
        <button type="button" class="btn primary small-btn" id="btn-save-for-history">
          Save Course Now &amp; Start Version History
        </button>
      </div>`;
    modal.showModal();
    document.getElementById("btn-save-for-history")?.addEventListener("click", async () => {
      modal.close();
      await handleSaveCurrentCourse();
    });
    return;
  }

  listEl.innerHTML = `<p class="muted small">Loading version snapshots...</p>`;
  modal.showModal();

  try {
    const res = await fetch(
      `/api/courses/${targetCourseId}/modules/${targetModuleId}/versions`,
      { headers: getAuthHeaders() }
    );
    const versions = await res.json();
    if (!res.ok) throw new Error(versions.detail || "Unable to load version history.");

    if (!versions.length) {
      listEl.innerHTML = `<p class="muted small">No saved version snapshots found for this lesson yet.</p>`;
      return;
    }

    listEl.innerHTML = versions
      .map((v, idx) => {
        const ts = v.created_at ? new Date(v.created_at + "Z").toLocaleString() : "";
        return `
        <div class="version-row ${idx === 0 ? "latest" : ""}">
          <div>
            <div style="display:flex; align-items:center; gap:0.45rem; flex-wrap:wrap;">
              <span class="badge ${idx === 0 ? "published" : "accent"}">v${v.version_number}${idx === 0 ? " (Current)" : ""}</span>
              <strong>${escapeHtml(v.change_summary)}</strong>
            </div>
            <div class="muted small" style="margin-top:0.2rem;">
              ${escapeHtml(v.module_title)} • ${v.chapter_count} Chapters • ${v.quiz_question_count} Quiz Qs
            </div>
            <div class="muted small">By ${escapeHtml(v.author_name)} • ${escapeHtml(ts)}</div>
          </div>
          <div>
            ${
              idx === 0
                ? `<span class="muted small" style="font-weight:600;">Active</span>`
                : `<button type="button" class="btn outline small-btn" onclick="restoreModuleVersionById(${v.version_id}, ${v.version_number})">Restore v${v.version_number}</button>`
            }
          </div>
        </div>`;
      })
      .join("");
  } catch (err) {
    if (alertEl) {
      alertEl.textContent = err.message;
      alertEl.classList.remove("hidden");
    }
  }
};

window.restoreModuleVersionById = async function (versionId, versionNumber) {
  const targetCourseId = state.versionHistoryTarget?.courseId || state.activeCourseId;
  const targetModuleId = state.versionHistoryTarget?.moduleId || state.activeModuleId;
  if (!targetCourseId || !targetModuleId) return;
  if (!window.confirm(`Restore this lesson to v${versionNumber}? Your current state remains preserved in Version History.`)) {
    return;
  }

  const alertEl = document.getElementById("version-history-alert");
  alertEl?.classList.add("hidden");

  try {
    const res = await fetch(
      `/api/courses/${targetCourseId}/modules/${targetModuleId}/versions/${versionId}/restore`,
      {
        method: "POST",
        headers: getAuthHeaders()
      }
    );
    const data = await safeParseJsonResponse(res);
    if (!res.ok) throw new Error(data.detail || "Failed to restore lesson version.");

    state.activeCourseId = targetCourseId;
    state.activeModuleId = targetModuleId;
    renderModuleIntoStudio(data, state.currentTelemetry || {});
    document.getElementById("version-history-modal")?.close();
    await loadMyCourses();
    switchWorkspaceView("viewer");
  } catch (err) {
    if (alertEl) {
      alertEl.textContent = err.message;
      alertEl.classList.remove("hidden");
    }
  }
};
