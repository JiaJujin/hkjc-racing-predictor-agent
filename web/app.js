const jsonInput = document.querySelector("#jsonInput");
const oddsInput = document.querySelector("#oddsInput");
const report = document.querySelector("#report");
const summaryGrid = document.querySelector("#summaryGrid");
const statusEl = document.querySelector("#status");
const raceStrip = document.querySelector("#raceStrip");
const raceDate = document.querySelector("#raceDate");
const course = document.querySelector("#course");
const raceNo = document.querySelector("#raceNo");
const raceList = document.querySelector("#raceList");
const raceListStatus = document.querySelector("#raceListStatus");
const raceListTitle = document.querySelector("#raceListTitle");
const raceListSubtitle = document.querySelector("#raceListSubtitle");
const raceMeetingSelect = document.querySelector("#raceMeetingSelect");
const cacheStatus = document.querySelector("#cacheStatus");
const historyList = document.querySelector("#historyList");
const statsGrid = document.querySelector("#statsGrid");
const reviewsList = document.querySelector("#reviewsList");
const patternsList = document.querySelector("#patternsList");
const tuningList = document.querySelector("#tuningList");
const samplesGrid = document.querySelector("#samplesGrid");
const chatLog = document.querySelector("#chatLog");
const chatInput = document.querySelector("#chatInput");
const chatForm = document.querySelector("#chatForm");
let lastAnalysis = null;
let currentPredictionFilename = null;
let isSavingPrediction = false;
let cacheStatusTimer = null;
let currentMeeting = null;
let autoReviewTimer = null;

const text = {
  ready: "\u51c6\u5907\u5c31\u7eea",
  badFileUrl: "\u5730\u5740\u4e0d\u6b63\u786e",
  fileUrlMessage: "\u5f53\u524d\u662f file:// \u6253\u5f00\u7684\u9759\u6001\u6587\u4ef6\uff0c\u4e0d\u80fd\u8c03\u7528\u672c\u5730\u6293\u53d6\u63a5\u53e3\u3002\n\n\u8bf7\u6253\u5f00\uff1ahttp://127.0.0.1:8765",
  requestFailed: "\u8bf7\u6c42\u5931\u8d25",
  fetching: "\u6b63\u5728\u6293\u53d6 HKJC",
  fetched: "\u5b98\u65b9\u8d44\u6599\u5df2\u6293\u53d6",
  fetchFailed: "\u6293\u53d6\u5931\u8d25",
  raceListLoading: "\u6b63\u5728\u8bfb\u53d6\u6700\u65b0\u8d5b\u4e8b",
  raceListLoaded: "\u6700\u65b0\u8d5b\u4e8b\u5df2\u5237\u65b0",
  raceListFailed: "\u6700\u65b0\u8d5b\u4e8b\u8bfb\u53d6\u5931\u8d25",
  currentRefreshing: "正在强制刷新当前场最新资料",
  currentRefreshed: "当前场最新资料已刷新",
  analyzing: "\u6b63\u5728\u5206\u6790",
  analyzed: "\u5206\u6790\u5b8c\u6210",
  analyzeFailed: "\u5206\u6790\u5931\u8d25",
  oddsApplied: "\u624b\u52a8\u8d54\u7387\u5df2\u5957\u7528",
  oddsFetching: "\u6b63\u5728\u6293\u53d6\u8d54\u7387",
  oddsFetched: "\u8d54\u7387\u5df2\u5237\u65b0",
  oddsFetchFailed: "\u8d54\u7387\u6293\u53d6\u5931\u8d25",
  oddsTesting: "\u6b63\u5728\u6d4b\u8bd5\u8d54\u7387\u6765\u6e90",
  oddsTested: "\u8d54\u7387\u6765\u6e90\u6d4b\u8bd5\u5b8c\u6210",
  aiOddsFinding: "AI \u6b63\u5728\u7f51\u9875\u5bfb\u627e\u8d54\u7387",
  aiOddsFound: "AI \u8d54\u7387\u5bfb\u627e\u5b8c\u6210",
  aiOddsFailed: "AI \u8d54\u7387\u5bfb\u627e\u5931\u8d25",
  aiOddsSkipped: "未找到可用赔率，继续赛卡分析",
  aiConfigSaved: "AI \u8bbe\u7f6e\u5df2\u4fdd\u5b58",
  aiConfigFailed: "AI \u8bbe\u7f6e\u4fdd\u5b58\u5931\u8d25",
  oddsSourcesLoaded: "\u8d54\u7387\u6765\u6e90\u72b6\u6001\u5df2\u5237\u65b0",
  oddsCleared: "\u8d54\u7387\u5df2\u6e05\u7a7a",
  oddsFormatError: "\u8d54\u7387\u683c\u5f0f\u6709\u8bef",
  fetchingComments: "\u6b63\u5728\u6293\u8d5b\u540e\u8bc4\u8bed",
  commentsApplied: "\u8d5b\u540e\u8bc4\u8bed\u5df2\u5957\u7528",
  commentsFailed: "\u8d5b\u540e\u8bc4\u8bed\u6293\u53d6\u5931\u8d25",
  reviewing: "\u6b63\u5728\u6293\u8d5b\u679c\u590d\u76d8",
  reviewed: "\u590d\u76d8\u5b8c\u6210",
  reviewSaved: "\u590d\u76d8\u5df2\u4fdd\u5b58",
  reviewFailed: "\u590d\u76d8\u5931\u8d25",
  autoReviewing: "正在自动复盘",
  autoReviewed: "自动复盘完成",
  autoReviewFailed: "自动复盘失败",
  historyLoaded: "\u5386\u53f2\u9884\u6d4b\u5df2\u5237\u65b0",
  historyFailed: "\u5386\u53f2\u8bb0\u5f55\u8bfb\u53d6\u5931\u8d25",
  predictionLoaded: "\u5386\u53f2\u9884\u6d4b\u5df2\u8f7d\u5165",
  statsLoaded: "\u590d\u76d8\u7edf\u8ba1\u5df2\u5237\u65b0",
  statsFailed: "\u590d\u76d8\u7edf\u8ba1\u8bfb\u53d6\u5931\u8d25",
  reviewsLoaded: "\u590d\u76d8\u5217\u8868\u5df2\u5237\u65b0",
  reviewsFailed: "\u590d\u76d8\u5217\u8868\u8bfb\u53d6\u5931\u8d25",
  patternsLoaded: "\u5dee\u8ddd\u89c4\u5f8b\u5df2\u5237\u65b0",
  patternsFailed: "\u5dee\u8ddd\u89c4\u5f8b\u8bfb\u53d6\u5931\u8d25",
  tuningLoaded: "\u8c03\u53c2\u5efa\u8bae\u5df2\u5237\u65b0",
  tuningFailed: "\u8c03\u53c2\u5efa\u8bae\u8bfb\u53d6\u5931\u8d25",
  samplesLoaded: "\u8bad\u7ec3\u6837\u672c\u5df2\u5237\u65b0",
  samplesFailed: "\u8bad\u7ec3\u6837\u672c\u8bfb\u53d6\u5931\u8d25",
  chatAutoAnalyzing: "正在为聊天自动抓资料并分析",
  chatThinking: "分析副驾驶正在回答",
  chatFailed: "聊天回答失败",
  reportCopied: "\u62a5\u544a\u5df2\u590d\u5236",
  predictionSaved: "\u9884\u6d4b\u5df2\u81ea\u52a8\u4fdd\u5b58",
  predictionSaveFailed: "\u9884\u6d4b\u81ea\u52a8\u4fdd\u5b58\u5931\u8d25",
  unknownOdds: "\u8d54\u7387\u72b6\u6001\u672a\u77e5",
  noTags: "\u6682\u65e0\u6807\u7b7e",
  initFailed: "\u521d\u59cb\u5316\u5931\u8d25",
};

const setStatus = (message) => {
  statusEl.textContent = message;
};

const setReport = (message) => {
  report.textContent = message;
};

const activateTab = (name) => {
  document.querySelectorAll(".tab-button").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === name);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.tabPanel === name);
  });
};

const fetchJson = async (url, options = {}, retryWithAccessCode = true) => {
  const requestOptions = { ...options };
  const headers = new Headers(requestOptions.headers || {});
  const accessCode = window.localStorage.getItem("hkjcAccessCode") || "";
  if (accessCode) {
    headers.set("X-Access-Code", accessCode);
  }
  requestOptions.headers = headers;
  const response = await fetch(url, requestOptions);
  if (response.status === 401 && retryWithAccessCode) {
    const nextCode = window.prompt("请输入访问码");
    if (nextCode) {
      window.localStorage.setItem("hkjcAccessCode", nextCode.trim());
      return fetchJson(url, options, false);
    }
  }
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || text.requestFailed);
  }
  return data;
};

const appendChat = (role, message) => {
  if (!chatLog) {
    return;
  }
  if (chatLog.dataset.empty !== "false") {
    chatLog.textContent = "";
    chatLog.dataset.empty = "false";
  }
  const item = document.createElement("article");
  item.className = `chat-message ${role}`;
  item.textContent = message;
  chatLog.appendChild(item);
  chatLog.scrollTop = chatLog.scrollHeight;
};

const collectChatHistory = () => {
  if (!chatLog) {
    return [];
  }
  return [...chatLog.querySelectorAll(".chat-message")]
    .slice(-8)
    .map((item) => ({
      role: item.classList.contains("user") ? "user" : "assistant",
      message: item.textContent || "",
    }));
};

const selectFirstReadyRaceForChat = async () => {
  const candidates = [...document.querySelectorAll(".race-card-option:not(.unavailable)")].filter((item) => !item.disabled);
  const target = candidates.find((item) => item.classList.contains("active")) || candidates[0];
  if (!target) {
    return false;
  }
  await selectRaceFromList(target);
  return true;
};

const ensureAnalysisForChat = async () => {
  let race = loadCurrentRace();
  if (!race.entries?.length) {
    setStatus(text.chatAutoAnalyzing);
    try {
      await fetchRacecard(false, { autoAnalyze: false });
    } catch (error) {
      const selectedFallbackRace = await selectFirstReadyRaceForChat();
      if (!selectedFallbackRace) {
        throw error;
      }
    }
    race = loadCurrentRace();
  }
  if (!lastAnalysis?.scores?.length) {
    setStatus(text.chatAutoAnalyzing);
    await analyzeWithAutoOdds();
  }
  if (!lastAnalysis?.scores?.length) {
    throw new Error(report.textContent || text.analyzeFailed);
  }
  return loadCurrentRace();
};

const askChat = async (message) => {
  const question = (message || chatInput?.value || "").trim();
  if (!question) {
    return;
  }
  appendChat("user", question);
  if (chatInput) {
    chatInput.value = "";
  }
  setStatus(text.chatThinking);
  try {
    const race = await ensureAnalysisForChat();
    const data = await fetchJson("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: question,
        context: {
          race,
          chat_history: collectChatHistory(),
          analysis: {
            report: report.textContent || "",
            scores: lastAnalysis?.scores || [],
            missing_fields: lastAnalysis?.missing_fields || [],
          },
        },
      }),
    });
    appendChat("assistant", data.answer || "暂时没有回答。");
    setStatus(data.source_status || text.ready);
  } catch (error) {
    appendChat("assistant", `${text.chatFailed}：${error.message}`);
    setStatus(text.chatFailed);
  }
};

if (window.location.protocol === "file:") {
  setStatus(text.badFileUrl);
  setReport(text.fileUrlMessage);
  throw new Error("Open http://127.0.0.1:8765 instead of file://");
}

const loadCurrentRace = () => JSON.parse(jsonInput.value || "{}");

const saveCurrentRace = (race) => {
  jsonInput.value = JSON.stringify(race, null, 2);
  renderRaceStrip(race);
};

const refreshHistory = async () => {
  try {
    const data = await fetchJson("/api/predictions?limit=20");
    renderHistory(data.predictions || []);
    setStatus(text.historyLoaded);
  } catch (error) {
    setStatus(text.historyFailed);
    historyList.textContent = `${text.historyFailed}\uff1a${error.message}`;
  }
};

const loadPrediction = async (filename) => {
  const record = await fetchJson(`/api/prediction?filename=${encodeURIComponent(filename)}`);
  const race = record.race || {};
  const analysis = record.analysis || {};
  currentPredictionFilename = filename;
  saveCurrentRace(race);
  lastAnalysis = {
    report: analysis.report || "",
    scores: analysis.scores || [],
    missing_fields: analysis.missing_fields || [],
  };
  renderSummary(lastAnalysis.scores);
  setReport(lastAnalysis.report || "\u8be5\u5386\u53f2\u8bb0\u5f55\u6ca1\u6709\u4fdd\u5b58\u62a5\u544a\u6587\u672c\u3002");
  setStatus(text.predictionLoaded);
};

const refreshStats = async () => {
  try {
    const stats = await fetchJson("/api/review-stats");
    renderStats(stats);
    setStatus(text.statsLoaded);
  } catch (error) {
    setStatus(text.statsFailed);
  }
};

const refreshReviews = async () => {
  try {
    const data = await fetchJson("/api/reviews?limit=20");
    renderReviews(data.reviews || []);
    setStatus(text.reviewsLoaded);
  } catch (error) {
    setStatus(text.reviewsFailed);
    reviewsList.textContent = `${text.reviewsFailed}\uff1a${error.message}`;
  }
};

const renderAutoReviewStatus = (state) => {
  const total = state.total || 0;
  const completed = state.completed || 0;
  const skipped = state.skipped || 0;
  const failed = state.failed || 0;
  const current = state.current ? `，当前 ${state.current}` : "";
  const lastError = state.last_error ? `，最近：${state.last_error}` : "";
  if (state.running) {
    setStatus(`${text.autoReviewing}：完成 ${completed}/${total}，跳过 ${skipped}，失败 ${failed}${current}${lastError}`);
    return;
  }
  setStatus(`${text.autoReviewed}：完成 ${completed}/${total}，跳过 ${skipped}，失败 ${failed}${lastError}`);
};

const refreshAutoReviewStatus = async () => {
  const data = await fetchJson("/api/auto-review-status");
  const state = data.auto_review || {};
  renderAutoReviewStatus(state);
  if (!state.running && autoReviewTimer) {
    clearInterval(autoReviewTimer);
    autoReviewTimer = null;
    await refreshStats();
    await refreshReviews();
    await refreshPatterns();
    await refreshTuning();
    await refreshSamples();
  }
  return state;
};

const startAutoReview = async () => {
  try {
    setStatus(text.autoReviewing);
    const data = await fetchJson("/api/auto-review?limit=100");
    renderAutoReviewStatus(data.auto_review || {});
    if (!autoReviewTimer) {
      autoReviewTimer = setInterval(() => {
        refreshAutoReviewStatus().catch(() => {});
      }, 3000);
    }
  } catch (error) {
    setStatus(`${text.autoReviewFailed}：${error.message}`);
  }
};

const refreshPatterns = async () => {
  try {
    const data = await fetchJson("/api/review-patterns");
    renderPatterns(data.patterns || [], data.total_reviews || 0);
    setStatus(text.patternsLoaded);
  } catch (error) {
    setStatus(text.patternsFailed);
    patternsList.textContent = `${text.patternsFailed}\uff1a${error.message}`;
  }
};

const refreshTuning = async () => {
  try {
    const data = await fetchJson("/api/tuning-suggestions");
    renderTuning(data.suggestions || []);
    setStatus(text.tuningLoaded);
  } catch (error) {
    setStatus(text.tuningFailed);
    tuningList.textContent = `${text.tuningFailed}\uff1a${error.message}`;
  }
};

const refreshSamples = async () => {
  try {
    const data = await fetchJson("/api/training-samples");
    renderSamples(data);
    setStatus(text.samplesLoaded);
  } catch (error) {
    setStatus(text.samplesFailed);
  }
};

const downloadSamples = () => {
  window.location.href = "/api/training-samples.csv";
};

const meetingQuery = (force = false) => {
  const params = new URLSearchParams();
  if (currentMeeting?.race_date && currentMeeting?.course) {
    params.set("date", currentMeeting.race_date);
    params.set("course", currentMeeting.course);
  }
  if (force) {
    params.set("refresh", "true");
  }
  return params.toString() ? `?${params.toString()}` : "";
};

const refreshRaceMeetings = async (force = false) => {
  if (!raceMeetingSelect) {
    return;
  }
  const data = await fetchJson(`/api/race-meetings${force ? "?refresh=true" : ""}`);
  const meetings = data.meetings || [];
  raceMeetingSelect.innerHTML = meetings
    .map((meeting) => {
      const value = `${meeting.race_date || ""}|${meeting.course || ""}`;
      const label = `${meeting.race_date || "-"} · ${meeting.venue || meeting.course || "-"} · 可分析 ${meeting.available_count || 0}/${meeting.races_count || 0} 场`;
      return `<option value="${value}">${label}</option>`;
    })
    .join("");
  if (meetings.length) {
    const selectedValue = raceMeetingSelect.value || `${meetings[0].race_date || ""}|${meetings[0].course || ""}`;
    const selected = meetings.find((meeting) => `${meeting.race_date || ""}|${meeting.course || ""}` === selectedValue) || meetings[0];
    currentMeeting = selected;
    raceMeetingSelect.value = `${selected.race_date || ""}|${selected.course || ""}`;
  }
};

const refreshRaceList = async (force = false) => {
  if (!raceList || !raceListStatus) {
    return;
  }
  try {
    raceListStatus.textContent = text.raceListLoading;
    const data = await fetchJson(`/api/race-list${meetingQuery(force)}`);
    renderRaceList(data.meetings || []);
    raceListStatus.textContent = data.cached ? "\u5df2\u8bfb\u53d6\u7f13\u5b58" : (data.source_status || text.raceListLoaded);
    setStatus(text.raceListLoaded);
  } catch (error) {
    raceListStatus.textContent = `${text.raceListFailed}\uff1a${error.message}`;
    raceList.textContent = "\u6682\u65f6\u672a\u80fd\u8bfb\u53d6\u6700\u65b0\u8d5b\u4e8b\uff0c\u53ef\u4ee5\u7ee7\u7eed\u7528\u4e0a\u65b9\u624b\u52a8\u9009\u573a\u3002";
    setStatus(text.raceListFailed);
  }
};

const renderCacheStatus = (payload) => {
  if (!cacheStatus) {
    return;
  }
  const cache = payload.cache || {};
  const backfill = payload.backfill || {};
  const oddsBackfill = payload.odds_backfill || {};
  const total = cache.total || 0;
  const available = cache.available || 0;
  const cached = cache.cached || 0;
  const missing = Math.max(0, total - available);
  const oddsAvailable = cache.odds_available || 0;
  const oddsTotal = cache.odds_total || available || 0;
  const oddsMatched = cache.odds_matched_horses || 0;
  const progress = backfill.running
    ? `后台补抓中：${backfill.completed || 0}/${backfill.total || 0} 成功，${backfill.failed || 0} 失败${backfill.current ? `，当前 ${backfill.current}` : ""}`
    : (backfill.finished_at ? `后台补抓完成：成功 ${backfill.completed || 0}，失败 ${backfill.failed || 0}` : "后台补抓未运行");
  const oddsProgress = oddsBackfill.running
    ? `后台补赔率中：${oddsBackfill.completed || 0}/${oddsBackfill.total || 0} 成功，跳过 ${oddsBackfill.skipped || 0}，失败 ${oddsBackfill.failed || 0}${oddsBackfill.current ? `，当前 ${oddsBackfill.current}` : ""}${oddsBackfill.last_error ? `，最近错误：${oddsBackfill.last_error}` : ""}`
    : (oddsBackfill.finished_at ? `后台补赔率完成：成功 ${oddsBackfill.completed || 0}，跳过 ${oddsBackfill.skipped || 0}，失败 ${oddsBackfill.failed || 0}${oddsBackfill.last_error ? `，最近错误：${oddsBackfill.last_error}` : ""}` : "后台补赔率未运行");
  cacheStatus.innerHTML = `
    <span>可分析 ${available}/${total} 场</span>
    <span>本地缓存 ${cached} 场</span>
    <span>待补齐 ${missing} 场</span>
    <span>赔率覆盖 ${oddsAvailable}/${oddsTotal} 场 · ${oddsMatched} 匹</span>
    <span>${progress}</span>
    <span>${oddsProgress}</span>
  `;
};

const refreshCacheStatus = async () => {
  const data = await fetchJson(`/api/cache-status${meetingQuery(false)}`);
  renderCacheStatus(data);
  if (!data.backfill?.running && !data.odds_backfill?.running && cacheStatusTimer) {
    clearInterval(cacheStatusTimer);
    cacheStatusTimer = null;
    await refreshRaceList(false);
  }
  return data;
};

const startBackfillRacecards = async () => {
  setStatus("正在启动后台补抓");
  const data = await fetchJson("/api/backfill-racecards");
  setStatus(data.backfill?.running ? "后台补抓已启动" : "后台补抓状态已更新");
  await refreshCacheStatus().catch(() => {});
  if (!cacheStatusTimer) {
    cacheStatusTimer = setInterval(() => {
      refreshCacheStatus().catch(() => {});
    }, 3000);
  }
};

const startBackfillOdds = async () => {
  setStatus("正在启动后台补赔率");
  const data = await fetchJson(`/api/backfill-odds${meetingQuery(false)}`);
  setStatus(data.odds_backfill?.running ? "后台补赔率已启动" : "后台补赔率状态已更新");
  await refreshCacheStatus().catch(() => {});
  if (!cacheStatusTimer) {
    cacheStatusTimer = setInterval(() => {
      refreshCacheStatus().catch(() => {});
    }, 3000);
  }
};

const renderRaceList = (meetings) => {
  if (!raceList) {
    return;
  }
  if (!meetings.length) {
    raceList.textContent = "\u6682\u65e0\u53ef\u9009\u8d5b\u4e8b\u3002";
    return;
  }
  const firstMeeting = meetings[0] || {};
  if (raceListTitle) {
    raceListTitle.textContent = `${firstMeeting.race_date || "\u6700\u8fd1\u8d5b\u4e8b"} \u00b7 ${firstMeeting.venue || firstMeeting.course || ""}`;
  }
  if (raceListSubtitle) {
    raceListSubtitle.textContent = `HKJC \u6700\u65b0\u53ef\u7528\u8d5b\u4e8b\uff0c\u5171 ${(firstMeeting.races || []).length}\u573a`;
  }
  raceList.innerHTML = meetings
    .map((meeting) => {
      const races = (meeting.races || [])
        .map((race) => {
          const needsDetail = Boolean(race.needs_detail_fetch || race.error);
          const detail = [
            race.class_level || "",
            race.distance ? `${race.distance}\u7c73` : "",
            race.race_time || "--:--",
          ].filter(Boolean).join(" | ");
          const track = [
            race.surface || "",
            race.rail_position || "",
          ].filter(Boolean).join(" \u00b7 ");
          const title = needsDetail ? `\u7b2c${race.race_no || "-"}\u573a` : (detail || `\u7b2c${race.race_no || "-"}\u573a`);
          const subtitle = needsDetail
            ? "\u70b9\u51fb\u8bfb\u53d6\u8be5\u573a\u8be6\u60c5"
            : `${race.race_name || "\u8d5b\u4e8b\u540d\u79f0\u6682\u7f3a"} | ${track || "\u573a\u5730\u6682\u7f3a"}`;
          const entriesText = needsDetail
            ? "\u6682\u672a\u8865\u9f50\uff0c\u70b9\u51fb\u6293\u53d6\u5206\u6790\u91cd\u8bd5"
            : [
                race.entries_count ? `${race.entries_count}\u5339\u53c2\u8d5b` : "\u53c2\u8d5b\u6570\u6682\u7f3a",
                race.cached ? "\u4f7f\u7528\u8be5\u573a\u7f13\u5b58" : "",
              ].filter(Boolean).join(" \u00b7 ");
          const oddsCount = Number(race.odds_matched_count || 0);
          const readinessBadges = [
            {
              label: race.racecard_available ? "\u8d5b\u5361\u5df2\u5c31\u7eea" : "\u8d5b\u5361\u5f85\u6293\u53d6",
              tone: race.racecard_available ? "good" : "warn",
            },
            {
              label: oddsCount > 0 ? `\u8d54\u7387\u8986\u76d6 ${oddsCount} \u5339` : "\u672a\u6709\u8d54\u7387",
              tone: oddsCount > 0 ? "good" : "muted",
            },
          ];
          const actionText = needsDetail ? "\u6293\u53d6\u5206\u6790" : "\u5206\u6790";
          return `
            <button class="race-card-option${race.is_available ? "" : " unavailable"}" type="button"
              data-date="${race.race_date || ""}"
              data-course="${race.course || ""}"
              data-race="${race.race_no || ""}"
              ${race.is_available ? "" : "disabled"}>
              <span class="race-number">${race.race_no || "-"}</span>
              <span class="race-card-body">
                <strong>${title}</strong>
                <span>${subtitle}</span>
                <em>${entriesText}</em>
                <span class="race-readiness">
                  ${readinessBadges.map((item) => `<b class="${item.tone}">${item.label}</b>`).join("")}
                </span>
              </span>
              <span class="race-card-action">${actionText}</span>
            </button>
          `;
        })
        .join("");
      return `
        <article class="race-meeting">
          <div class="race-meeting-head">
            <strong>${meeting.race_date || "-"} \u00b7 ${meeting.venue || meeting.course || "-"}</strong>
            <span>${(meeting.races || []).length}\u573a</span>
          </div>
          <div class="race-card-grid">${races}</div>
        </article>
      `;
    })
    .join("");
};

const selectRaceFromList = async (button) => {
  raceDate.value = button.dataset.date || raceDate.value;
  course.value = button.dataset.course || course.value;
  raceNo.value = button.dataset.race || raceNo.value;
  document.querySelectorAll(".race-card-option").forEach((item) => {
    item.classList.toggle("active", item === button);
  });
  await fetchRacecard(false, { autoAnalyze: false });
};

const ensureOddsSourceControl = () => {
  if (document.querySelector("#oddsSource")) {
    return;
  }
  const actions = document.querySelector("#applyOdds")?.closest(".actions");
  if (!actions) {
    return;
  }
  const label = document.createElement("label");
  label.className = "odds-source";
  label.innerHTML = `
    <span>\u8d54\u7387\u6765\u6e90</span>
    <select id="oddsSource">
      <option value="auto">\u81ea\u52a8</option>
      <option value="hkjc">HKJC \u5b98\u65b9</option>
      <option value="tipsme">Tipsme</option>
      <option value="oddspro">OddsPro</option>
    </select>
  `;
  actions.parentElement.insertBefore(label, actions);
  const status = document.createElement("div");
  status.className = "odds-source-status";
  status.id = "oddsSourceStatus";
  status.textContent = "\u6b63\u5728\u68c0\u67e5\u8d54\u7387\u6765\u6e90...";
  actions.parentElement.insertBefore(status, actions);
  const aiSettings = document.createElement("details");
  aiSettings.className = "ai-settings";
  aiSettings.innerHTML = `
    <summary>AI\u8bbe\u7f6e</summary>
    <div class="ai-settings-grid">
      <label>API Key <input id="aiApiKey" type="password" autocomplete="off" placeholder="\u4ec5\u4fdd\u5b58\u5728\u5f53\u524d\u672c\u5730\u670d\u52a1"></label>
      <label>Base URL <input id="aiBaseUrl" type="url" value="https://aifxo.com/v1"></label>
      <label>\u6a21\u578b <input id="aiModel" type="text" value="gpt-5.2"></label>
      <label>\u63a5\u53e3 <select id="aiApiMode"><option value="auto">auto</option><option value="responses">responses</option><option value="chat">chat</option></select></label>
      <label class="wide">\u5019\u9009\u8d54\u7387\u7f51\u9875 <textarea id="aiCandidateUrls" rows="3" placeholder="https://example.com/odds?date={date}&course={course}&race={race}"></textarea></label>
      <label>\u7f13\u5b58\u5206\u949f <input id="aiCacheMinutes" type="number" min="1" max="60" value="5"></label>
      <button id="saveAiSettings" type="button">\u4fdd\u5b58AI\u8bbe\u7f6e</button>
      <span id="aiConfigStatus">\u672a\u8bfb\u53d6</span>
    </div>
  `;
  actions.parentElement.insertBefore(aiSettings, actions);
  const testButton = document.createElement("button");
  testButton.id = "testOddsSource";
  testButton.type = "button";
  testButton.textContent = "\u6d4b\u8bd5\u6765\u6e90";
  const fetchButton = document.querySelector("#fetchOdds");
  if (fetchButton?.parentElement === actions) {
    actions.insertBefore(testButton, fetchButton);
  } else {
    actions.appendChild(testButton);
  }
  testButton.addEventListener("click", testOddsSource);
  const aiButton = document.createElement("button");
  aiButton.id = "findOddsAi";
  aiButton.type = "button";
  aiButton.textContent = "AI\u627e\u8d54\u7387";
  if (fetchButton?.parentElement === actions) {
    actions.insertBefore(aiButton, fetchButton.nextSibling);
  } else {
    actions.appendChild(aiButton);
  }
  aiButton.addEventListener("click", findOddsAi);
  document.querySelector("#saveAiSettings")?.addEventListener("click", saveAiSettings);
};

const refreshOddsSources = async () => {
  const target = document.querySelector("#oddsSourceStatus");
  if (!target) {
    return;
  }
  try {
    const data = await fetchJson("/api/odds-sources");
    renderOddsSources(data.sources || []);
  } catch (error) {
    target.textContent = `\u8d54\u7387\u6765\u6e90\u72b6\u6001\u8bfb\u53d6\u5931\u8d25\uff1a${error.message}`;
  }
};

const refreshAiConfig = async () => {
  const target = document.querySelector("#aiConfigStatus");
  if (!target) {
    return;
  }
  try {
    const data = await fetchJson("/api/ai-odds-config");
    renderAiConfig(data);
  } catch (error) {
    target.textContent = `AI\u8bbe\u7f6e\u8bfb\u53d6\u5931\u8d25\uff1a${error.message}`;
  }
};

const renderAiConfig = (data) => {
  const target = document.querySelector("#aiConfigStatus");
  if (!target) {
    return;
  }
  const baseUrl = document.querySelector("#aiBaseUrl");
  const model = document.querySelector("#aiModel");
  const apiMode = document.querySelector("#aiApiMode");
  const cacheMinutes = document.querySelector("#aiCacheMinutes");
  const candidateUrls = document.querySelector("#aiCandidateUrls");
  if (baseUrl && data.base_url) baseUrl.value = data.base_url;
  if (model && data.model) model.value = data.model;
  if (apiMode && data.api_mode) apiMode.value = data.api_mode;
  if (cacheMinutes && data.cache_minutes) cacheMinutes.value = data.cache_minutes;
  if (candidateUrls && Array.isArray(data.candidate_urls) && !candidateUrls.value.trim()) {
    candidateUrls.value = data.candidate_urls.join("\n");
  }
  const urlState = data.using_default_candidate_urls
    ? `\u4f7f\u7528\u9ed8\u8ba4\u5019\u9009\u7f51\u9875 ${data.candidate_url_count || 0}\u4e2a`
    : data.has_candidate_urls
      ? `\u5df2\u914d\u5019\u9009\u7f51\u9875 ${data.candidate_url_count || 0}\u4e2a`
      : "\u672a\u914d\u5019\u9009\u7f51\u9875";
  target.textContent = `${data.has_api_key ? "key\u5df2\u914d" : "\u7f3akey"} \u00b7 ${urlState}`;
};

const saveAiSettings = async () => {
  try {
    const payload = {
      api_key: document.querySelector("#aiApiKey")?.value || "",
      base_url: document.querySelector("#aiBaseUrl")?.value || "",
      model: document.querySelector("#aiModel")?.value || "",
      api_mode: document.querySelector("#aiApiMode")?.value || "auto",
      candidate_urls: document.querySelector("#aiCandidateUrls")?.value || "",
      cache_minutes: document.querySelector("#aiCacheMinutes")?.value || "5",
    };
    const data = await fetchJson("/api/ai-odds-config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const keyInput = document.querySelector("#aiApiKey");
    if (keyInput) keyInput.value = "";
    renderAiConfig(data);
    setStatus(text.aiConfigSaved);
  } catch (error) {
    setStatus(text.aiConfigFailed);
    const target = document.querySelector("#aiConfigStatus");
    if (target) {
      target.textContent = `${text.aiConfigFailed}\uff1a${error.message}`;
    }
  }
};

const renderOddsSources = (sources) => {
  const target = document.querySelector("#oddsSourceStatus");
  if (!target) {
    return;
  }
  target.innerHTML = sources
    .map((item) => {
      const state = item.configured ? "\u5df2\u914d\u7f6e" : "\u672a\u914d\u7f6e";
      return `<span>${item.label}\uff1a${state}</span>`;
    })
    .join("");
};

const friendlyFetchError = (error) => {
  const message = error?.message || String(error || "");
  if (message.includes("WinError 10054") || message.includes("URLError") || message.includes("\u8fde\u63a5\u88ab\u91cd\u7f6e")) {
    return "\u5b98\u65b9\u7f51\u9875\u8fde\u63a5\u4e0d\u7a33\u5b9a\uff0c\u4e14\u8be5\u573a\u6682\u65e0\u672c\u5730\u7f13\u5b58\u3002\u8bf7\u7a0d\u540e\u70b9\u5237\u65b0\u5168\u90e8\uff0c\u6216\u5148\u5206\u6790\u5df2\u6709\u7f13\u5b58\u7684\u573a\u6b21\u3002";
  }
  return message;
};

const fetchRacecard = async (useLatest = false, { refresh = false, autoAnalyze = true } = {}) => {
  setStatus(text.fetching);
  currentPredictionFilename = null;
  const params = new URLSearchParams();
  if (!useLatest) {
    params.set("date", raceDate.value);
    params.set("course", course.value);
    params.set("race", raceNo.value);
  }
  if (refresh) {
    params.set("refresh", "true");
  }
  const query = params.toString() ? `?${params.toString()}` : "";
  const data = await fetchJson(`/api/fetch-racecard${query}`);
  lastAnalysis = null;
  renderSummary([]);
  setReport("赛卡已读取，等待分析。");
  saveCurrentRace(data);
  setStatus(text.fetched);
  if (autoAnalyze) {
    await analyzeWithAutoOdds();
  }
};

const testOddsSource = async () => {
  try {
    setStatus(text.oddsTesting);
    const race = loadCurrentRace();
    const venueCode = course.value || (race.venue === "\u8dd1\u9a6c\u5730" ? "HV" : "ST");
    const date = race.race_date || raceDate.value;
    const no = race.race_no || raceNo.value;
    const source = document.querySelector("#oddsSource")?.value || "auto";
    const data = await fetchJson(`/api/test-odds-source?date=${encodeURIComponent(date)}&course=${encodeURIComponent(venueCode)}&race=${encodeURIComponent(no)}&source=${encodeURIComponent(source)}`);
    const target = document.querySelector("#oddsSourceStatus");
    if (target) {
      const sample = (data.sample || [])
        .map((item) => `${item.horse_no}\u53f7 ${item.win_odds ?? "-"} / ${item.place_odds ?? "-"}`)
        .join("\uff1b");
      target.innerHTML = `
        <span>${data.provider_label}\uff1a${data.source_status}</span>
        <span>\u547d\u4e2d ${data.matched_count || 0}\u5339</span>
        <span>${sample || "\u6682\u65e0\u6837\u672c"}</span>
      `;
    }
    setStatus(text.oddsTested);
  } catch (error) {
    setStatus(text.oddsFetchFailed);
    const target = document.querySelector("#oddsSourceStatus");
    if (target) {
      target.textContent = `${text.oddsFetchFailed}\uff1a${error.message}`;
    }
  }
};

const applyOddsPayload = async (race, data, label, { reanalyze = true } = {}) => {
  const win = data.win || {};
  const place = data.place || {};
  let applied = 0;
  for (const entry of race.entries || []) {
    const horseNo = String(entry.horse_no);
    const winOdds = win[horseNo] ?? win[entry.horse_no];
    const placeOdds = place[horseNo] ?? place[entry.horse_no];
    if (winOdds !== undefined || placeOdds !== undefined) {
      entry.win_odds = winOdds ?? entry.win_odds ?? null;
      entry.place_odds = placeOdds ?? entry.place_odds ?? null;
      applied += 1;
    }
  }
  race.odds_status = `${label}${data.source_status || text.oddsFetched}\uff1a${applied}\u5339`;
  currentPredictionFilename = null;
  saveCurrentRace(race);
  if (applied > 0) {
    await saveOddsCache(race, win, place, data.provider || "EXTERNAL", data.provider_label || label.replace("\uff1a", ""), data.source_status || text.oddsFetched);
  }
  if (applied > 0 && reanalyze) {
    await analyze();
  }
  return applied;
};

const hasUsableOdds = (race) => {
  return Boolean((race.entries || []).some((entry) => entry.win_odds !== null && entry.win_odds !== undefined));
};

const raceKey = (race) => {
  const venueCode = course.value || (race.venue === "\u8dd1\u9a6c\u5730" ? "HV" : "ST");
  return {
    venueCode,
    date: race.race_date || raceDate.value,
    no: race.race_no || raceNo.value,
  };
};

const tryAutoAiOdds = async () => {
  const race = loadCurrentRace();
  if (!race.entries?.length || hasUsableOdds(race)) {
    return 0;
  }
  const config = await fetchJson("/api/ai-odds-config");
  if (!config.has_api_key) {
    setStatus(text.aiOddsSkipped);
    return 0;
  }
  try {
    setStatus(text.aiOddsFinding);
    const { venueCode, date, no } = raceKey(race);
    const data = await fetchJson(`/api/find-odds-ai?date=${encodeURIComponent(date)}&course=${encodeURIComponent(venueCode)}&race=${encodeURIComponent(no)}`);
    const applied = await applyOddsPayload(race, data, "AI\u7f51\u9875\uff1a", { reanalyze: false });
    const target = document.querySelector("#oddsSourceStatus");
    if (target) {
      target.innerHTML = `
        <span>${data.source_status}</span>
        <span>\u81ea\u52a8\u8865\u8d54\u7387 ${applied}\u5339</span>
        <span>${data.cached ? "\u4f7f\u7528\u7f13\u5b58" : "\u65b0\u6293\u53d6"}</span>
        <span>tokens ${data.tokens_used || 0}</span>
      `;
    }
    setStatus(applied > 0 ? `${text.aiOddsFound}\uff1a${applied}\u5339` : text.aiOddsSkipped);
    return applied;
  } catch (error) {
    const target = document.querySelector("#oddsSourceStatus");
    if (target) {
      target.textContent = `${text.aiOddsFailed}\uff1a${error.message}`;
    }
    setStatus(text.aiOddsSkipped);
    return 0;
  }
};

const findOddsAi = async () => {
  try {
    setStatus(text.aiOddsFinding);
    const race = loadCurrentRace();
    const venueCode = course.value || (race.venue === "\u8dd1\u9a6c\u5730" ? "HV" : "ST");
    const date = race.race_date || raceDate.value;
    const no = race.race_no || raceNo.value;
    const data = await fetchJson(`/api/find-odds-ai?date=${encodeURIComponent(date)}&course=${encodeURIComponent(venueCode)}&race=${encodeURIComponent(no)}`);
    const applied = await applyOddsPayload(race, data, "AI\u7f51\u9875\uff1a");
    const target = document.querySelector("#oddsSourceStatus");
    if (target) {
      target.innerHTML = `
        <span>${data.source_status}</span>
        <span>\u547d\u4e2d ${data.matched_count || 0}\u5339</span>
        <span>${data.cached ? "\u4f7f\u7528\u7f13\u5b58" : "\u65b0\u6293\u53d6"}</span>
        <span>tokens ${data.tokens_used || 0}</span>
      `;
    }
    setStatus(`${text.aiOddsFound}\uff1a${applied}\u5339`);
  } catch (error) {
    setStatus(text.aiOddsFailed);
    setReport(`${text.aiOddsFailed}\uff1a${error.message}`);
  }
};

const applyManualOdds = async () => {
  try {
    const race = loadCurrentRace();
    const oddsByHorse = parseManualOdds(oddsInput.value);
    for (const entry of race.entries || []) {
      const odds = oddsByHorse.get(Number(entry.horse_no));
      if (odds) {
        entry.win_odds = odds.win;
        entry.place_odds = odds.place;
      }
    }
    race.odds_status = `\u624b\u52a8\u8d54\u7387\u5df2\u5957\u7528\uff1a${oddsByHorse.size}\u5339`;
    currentPredictionFilename = null;
    saveCurrentRace(race);
    await saveOddsCache(
      race,
      Object.fromEntries([...oddsByHorse.entries()].map(([horseNo, odds]) => [horseNo, odds.win])),
      Object.fromEntries([...oddsByHorse.entries()].filter(([, odds]) => odds.place !== null).map(([horseNo, odds]) => [horseNo, odds.place])),
      "MANUAL",
      "\u624b\u52a8\u8d54\u7387",
      "\u624b\u52a8\u8d54\u7387\u5df2\u4fdd\u5b58\u5230\u672c\u5730\u7f13\u5b58",
    );
    setStatus(text.oddsApplied);
    await analyze();
  } catch (error) {
    setStatus(text.oddsFormatError);
    setReport(`${text.oddsFormatError}\uff1a${error.message}`);
  }
};

const saveOddsCache = async (race, win, place, provider, providerLabel, sourceStatus) => {
  const venueCode = course.value || (race.venue === "\u8dd1\u9a6c\u5730" ? "HV" : "ST");
  const date = race.race_date || raceDate.value;
  const no = race.race_no || raceNo.value;
  if (!date || !venueCode || !no) {
    return null;
  }
  return fetchJson("/api/save-odds", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      race_date: date,
      course: venueCode,
      race_no: Number(no),
      win,
      place,
      provider,
      provider_label: providerLabel,
      source_status: sourceStatus,
    }),
  });
};

const fetchOdds = async () => {
  try {
    setStatus(text.oddsFetching);
    const race = loadCurrentRace();
    const venueCode = course.value || (race.venue === "\u8dd1\u9a6c\u5730" ? "HV" : "ST");
    const date = race.race_date || raceDate.value;
    const no = race.race_no || raceNo.value;
    const source = document.querySelector("#oddsSource")?.value || "auto";
    const data = await fetchJson(`/api/fetch-odds?date=${encodeURIComponent(date)}&course=${encodeURIComponent(venueCode)}&race=${encodeURIComponent(no)}&source=${encodeURIComponent(source)}`);
    const provider = data.provider_label ? `${data.provider_label}\uff1a` : "";
    const applied = await applyOddsPayload(race, data, provider);
    setStatus(`${text.oddsFetched}\uff1a${applied}\u5339`);
  } catch (error) {
    setStatus(text.oddsFetchFailed);
    setReport(`${text.oddsFetchFailed}\uff1a${error.message}`);
  }
};

const fetchComments = async () => {
  try {
    setStatus(text.fetchingComments);
    const race = loadCurrentRace();
    const date = race.race_date || raceDate.value;
    const no = race.race_no || raceNo.value;
    const data = await fetchJson(`/api/fetch-comments?date=${encodeURIComponent(date)}&race=${encodeURIComponent(no)}`);
    const comments = data.comments || {};
    let applied = 0;
    for (const entry of race.entries || []) {
      const tags = comments[String(entry.horse_no)] || comments[entry.horse_no];
      if (tags && tags.length) {
        entry.last_race_incidents = Array.from(new Set([...(entry.last_race_incidents || []), ...tags]));
        applied += 1;
      }
    }
    race.comments_status = `\u8d5b\u540e\u8bc4\u8bed\u5df2\u5957\u7528\uff1a${applied}\u5339`;
    currentPredictionFilename = null;
    saveCurrentRace(race);
    setStatus(text.commentsApplied);
    await analyze();
  } catch (error) {
    setStatus(text.commentsFailed);
    setReport(`${text.commentsFailed}\uff1a${error.message}`);
  }
};

const clearManualOdds = async () => {
  const race = loadCurrentRace();
  for (const entry of race.entries || []) {
    entry.win_odds = null;
    entry.place_odds = null;
  }
  race.odds_status = text.oddsCleared;
  oddsInput.value = "";
  currentPredictionFilename = null;
  saveCurrentRace(race);
  setStatus(text.oddsCleared);
  await analyze();
};

const reviewRace = async () => {
  try {
    if (!lastAnalysis) {
      await analyze();
    }
    setStatus(text.reviewing);
    const race = loadCurrentRace();
    const venueCode = course.value || (race.venue === "\u8dd1\u9a6c\u5730" ? "HV" : "ST");
    const data = await fetchJson(`/api/fetch-results?date=${encodeURIComponent(race.race_date || raceDate.value)}&course=${encodeURIComponent(venueCode)}&race=${encodeURIComponent(race.race_no || raceNo.value)}`);
    const review = await fetchJson("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        scores: lastAnalysis?.scores || [],
        results: data.results || [],
      }),
    });
    const saved = await fetchJson("/api/save-review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prediction_filename: currentPredictionFilename,
        race,
        analysis: {
          scores: lastAnalysis?.scores || [],
          missing_fields: lastAnalysis?.missing_fields || [],
        },
        results: data.results || [],
        review,
      }),
    });
    setStatus(`${text.reviewSaved}\uff1a${saved.filename}`);
    setReport(`${report.textContent}\n\n\u3010\u8d5b\u540e\u590d\u76d8\u3011\n${review.summary}\n\u9996\u9009\uff1a${review.predicted_first || "-"}\n\u5b9e\u9645\u5934\u9a6c\uff1a${review.actual_winner || "-"}\n\u9884\u6d4b\u524d\u56db\uff1a${(review.predicted_top4 || []).join(", ") || "-"}\n\u5b9e\u9645\u524d\u56db\uff1a${(review.actual_top4 || []).join(", ") || "-"}\n\u590d\u76d8\u6587\u4ef6\uff1a${saved.filename}`);
    await refreshStats();
    await refreshReviews();
    await refreshPatterns();
    await refreshTuning();
    await refreshSamples();
  } catch (error) {
    setStatus(text.reviewFailed);
    setReport(`${text.reviewFailed}\uff1a${error.message}`);
  }
};

const parseManualOdds = (value) => {
  const result = new Map();
  for (const rawLine of value.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    const parts = line.split(/[\s,\uFF0C\t]+/).filter(Boolean);
    if (parts.length < 2) {
      throw new Error(`\u65e0\u6cd5\u8bc6\u522b\uff1a${line}`);
    }
    const horseNo = Number(parts[0]);
    const win = Number(parts[1]);
    const place = parts[2] === undefined ? null : Number(parts[2]);
    if (!Number.isFinite(horseNo) || !Number.isFinite(win) || (parts[2] !== undefined && !Number.isFinite(place))) {
      throw new Error(`\u8d54\u7387\u4e0d\u662f\u6570\u5b57\uff1a${line}`);
    }
    result.set(horseNo, { win, place });
  }
  return result;
};

const persistPrediction = async ({ silent = false } = {}) => {
  if (isSavingPrediction || !lastAnalysis) {
    return null;
  }
  const race = loadCurrentRace();
  if (!race.entries?.length) {
    return null;
  }
  isSavingPrediction = true;
  try {
    const result = await fetchJson("/api/save-prediction", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        race,
        analysis: {
          report: report.textContent,
          scores: lastAnalysis?.scores || [],
          missing_fields: lastAnalysis?.missing_fields || [],
        },
      }),
    });
    currentPredictionFilename = result.filename;
    await refreshHistory();
    if (!silent) {
      setStatus(`${text.predictionSaved}\uff1a${result.filename}`);
    }
    return result;
  } finally {
    isSavingPrediction = false;
  }
};

const analyze = async ({ autoSave = true } = {}) => {
  try {
    setStatus(text.analyzing);
    const payload = loadCurrentRace();
    const data = await fetchJson("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    renderSummary(data.scores || []);
    setReport(data.report);
    lastAnalysis = data;
    setStatus(text.analyzed);
    if (autoSave) {
      try {
        await persistPrediction({ silent: true });
        setStatus(`${text.analyzed} \u00b7 ${text.predictionSaved}`);
      } catch (error) {
        setStatus(`${text.analyzed} \u00b7 ${text.predictionSaveFailed}`);
      }
    }
  } catch (error) {
    setStatus(text.analyzeFailed);
    setReport(`${text.analyzeFailed}\uff1a${error.message}`);
  }
};

const analyzeWithAutoOdds = async () => {
  await tryAutoAiOdds();
  await analyze();
  refreshRaceList(false).catch(() => {});
  refreshCacheStatus().catch(() => {});
};

const renderSummary = (scores) => {
  const top = [...scores].sort((a, b) => b.win_score - a.win_score).slice(0, 4);
  summaryGrid.innerHTML = top
    .map((item) => {
      const tags = [...(item.positive_tags || []).slice(0, 2), ...(item.risk_tags || []).slice(0, 1)];
      return `
        <article class="score-card">
          <strong>${item.horse_no}\u53f7 ${item.horse_name}</strong>
          <span class="metric">\u80dc\u51fa ${item.win_score} \u00b7 \u4f4d\u7f6e ${item.place_score} \u00b7 \u503c\u535a ${item.value_score}</span>
          <span>${tags.join(" / ") || text.noTags}</span>
        </article>
      `;
    })
    .join("");
};

const renderRaceStrip = (race) => {
  const venue = race.venue || "-";
  const raceName = race.race_name || "-";
  const entries = race.entries?.length || 0;
  const odds = race.odds_status || text.unknownOdds;
  const comments = race.comments_status ? ` \u00b7 ${race.comments_status}` : "";
  raceStrip.textContent = `${race.race_date || "-"} \u00b7 \u7b2c${race.race_no || "-"}\u573a \u00b7 ${venue} \u00b7 ${race.surface || "-"} ${race.rail_position || ""} \u00b7 ${race.distance || "-"}\u7c73 \u00b7 ${race.class_level || "-"} \u00b7 ${raceName} \u00b7 ${entries}\u5339 \u00b7 ${odds}${comments}`;
};

const renderHistory = (items) => {
  if (!items.length) {
    historyList.textContent = "\u6682\u65e0\u5386\u53f2\u9884\u6d4b\u3002";
    return;
  }
  historyList.innerHTML = items
    .map((item) => {
      const title = `${item.race_date || "-"} \u7b2c${item.race_no || "-"}\u573a ${item.venue || ""}`;
      const top = item.top_horse_no ? `${item.top_horse_no}\u53f7 ${item.top_horse_name || ""}` : "-";
      return `
        <button class="history-item" type="button" data-filename="${item.filename}">
          <strong>${title}</strong>
          <span>${item.race_name || "-"} \u00b7 \u9996\u9009 ${top}</span>
          <small>${item.saved_at || item.filename}</small>
        </button>
      `;
    })
    .join("");
};

const renderStats = (stats) => {
  const items = [
    [stats.total_reviews || 0, "\u5df2\u590d\u76d8"],
    [`${stats.first_win_rate || 0}%`, "\u9996\u9009\u80dc\u7387"],
    [`${stats.first_place_rate || 0}%`, "\u9996\u9009\u5165\u4f4d\u7387"],
    [stats.avg_top4_hit_count || 0, "\u524d\u56db\u5e73\u5747\u547d\u4e2d"],
    [`${stats.perfect_top4_rate || 0}%`, "\u524d\u56db\u5168\u4e2d\u7387"],
  ];
  statsGrid.innerHTML = items
    .map(([value, label]) => `
      <article>
        <strong>${value}</strong>
        <span>${label}</span>
      </article>
    `)
    .join("");
};

const renderReviews = (items) => {
  if (!items.length) {
    reviewsList.textContent = "\u6682\u65e0\u590d\u76d8\u8bb0\u5f55\u3002";
    return;
  }
  reviewsList.innerHTML = items
    .map((item) => {
      const title = `${item.race_date || "-"} \u7b2c${item.race_no || "-"}\u573a ${item.venue || ""}`;
      const result = item.first_won
        ? "\u9996\u9009\u80dc\u51fa"
        : item.first_placed
          ? "\u9996\u9009\u5165\u4f4d"
          : item.first_top4
            ? "\u9996\u9009\u524d\u56db"
            : "\u9996\u9009\u5931\u624b";
      const tags = (item.diagnosis || []).join(" / ") || "-";
      return `
        <article class="review-item">
          <strong>${title}</strong>
          <span>${result} \u00b7 \u524d\u56db\u547d\u4e2d ${item.top4_hit_count || 0}\u5339 \u00b7 \u5934\u9a6c ${item.actual_winner || "-"}</span>
          <small>${tags}</small>
        </article>
      `;
    })
    .join("");
};

const renderPatterns = (items, total) => {
  if (!items.length) {
    patternsList.textContent = total ? "\u6682\u65e0\u660e\u663e\u5dee\u8ddd\u89c4\u5f8b\u3002" : "\u6682\u65e0\u5dee\u8ddd\u89c4\u5f8b\u3002";
    return;
  }
  patternsList.innerHTML = items
    .slice(0, 6)
    .map((item) => `
      <article class="pattern-item">
        <strong>${item.label}</strong>
        <span>${item.count}\u6b21 \u00b7 ${item.rate}%</span>
        <small>${item.advice}</small>
      </article>
    `)
    .join("");
};

const renderTuning = (items) => {
  if (!items.length) {
    tuningList.textContent = "\u6682\u65e0\u8c03\u53c2\u5efa\u8bae\u3002";
    return;
  }
  tuningList.innerHTML = items
    .map((item) => `
      <article class="tuning-item">
        <strong>${item.priority} \u00b7 ${item.title}</strong>
        <small>${item.detail}</small>
      </article>
    `)
    .join("");
};

const renderSamples = (data) => {
  const items = [
    [data.total_samples || 0, "\u6837\u672c\u884c"],
    [data.winner_samples || 0, "\u80dc\u51fa\u6837\u672c"],
    [data.top4_samples || 0, "\u524d\u56db\u6837\u672c"],
    [`${data.top4_rate || 0}%`, "\u524d\u56db\u5360\u6bd4"],
    [`${data.odds_coverage_rate || 0}%`, "\u8d54\u7387\u8986\u76d6"],
  ];
  samplesGrid.innerHTML = items
    .map(([value, label]) => `
      <article>
        <strong>${value}</strong>
        <span>${label}</span>
      </article>
    `)
    .join("");
};

const copyReport = async () => {
  await navigator.clipboard.writeText(report.textContent);
  setStatus(text.reportCopied);
};

const savePrediction = async () => {
  try {
    if (!lastAnalysis) {
      await analyze({ autoSave: false });
    }
    await persistPrediction();
  } catch (error) {
    setStatus(text.predictionSaveFailed);
    setReport(`${text.predictionSaveFailed}\uff1a${error.message}`);
  }
};

const analyzeCurrentRace = async () => {
  const race = loadCurrentRace();
  if (race.entries?.length) {
    await analyzeWithAutoOdds();
    return;
  }
  await fetchRacecard(false);
};

const refreshCurrentData = async () => {
  try {
    setStatus(text.currentRefreshing);
    await fetchRacecard(false, { refresh: true, autoAnalyze: false });
    const race = loadCurrentRace();
    const { venueCode, date, no } = raceKey(race);
    const odds = await fetchJson(`/api/find-odds-ai?date=${encodeURIComponent(date)}&course=${encodeURIComponent(venueCode)}&race=${encodeURIComponent(no)}&refresh=true`);
    const applied = await applyOddsPayload(race, odds, "强制刷新赔率：", { reanalyze: false });
    const target = document.querySelector("#oddsSourceStatus");
    if (target) {
      target.innerHTML = `
        <span>${odds.source_status}</span>
        <span>强制刷新命中 ${applied}匹</span>
        <span>${odds.cached ? "使用缓存" : "实时读取"}</span>
        <span>tokens ${odds.tokens_used || 0}</span>
      `;
    }
    await analyze();
    refreshRaceList(false).catch(() => {});
    refreshCacheStatus().catch(() => {});
    setStatus(`${text.currentRefreshed} · 赔率${applied > 0 ? `已更新${applied}匹` : "未取得最新数据"}`);
  } catch (error) {
    setStatus(`${text.fetchFailed}：${friendlyFetchError(error)}`);
    setReport(`${text.fetchFailed}：${friendlyFetchError(error)}`);
  }
};

document.querySelector("#refreshAll")?.addEventListener("click", async () => {
  try {
    await refreshRaceMeetings(true);
    await refreshRaceList(true);
    await startBackfillRacecards();
    await startBackfillOdds();
  } catch (error) {
    setStatus(`${text.fetchFailed}\uff1a${friendlyFetchError(error)}`);
  }
});

raceMeetingSelect?.addEventListener("change", async () => {
  const [raceDateValue, courseValue] = raceMeetingSelect.value.split("|");
  currentMeeting = { race_date: raceDateValue, course: courseValue };
  await refreshRaceList(false);
  await refreshCacheStatus();
});

raceList?.addEventListener("click", (event) => {
  const item = event.target.closest(".race-card-option");
  if (item && !item.disabled) {
    selectRaceFromList(item).catch((error) => {
      setStatus(`${text.fetchFailed}\uff1a${friendlyFetchError(error)}`);
    });
  }
});

document.querySelector("#refreshHistory").addEventListener("click", refreshHistory);
document.querySelector("#refreshStats").addEventListener("click", refreshStats);
document.querySelector("#refreshReviews").addEventListener("click", refreshReviews);
document.querySelector("#autoReview")?.addEventListener("click", startAutoReview);
document.querySelector("#refreshPatterns").addEventListener("click", refreshPatterns);
document.querySelector("#refreshTuning").addEventListener("click", refreshTuning);
document.querySelector("#refreshSamples").addEventListener("click", refreshSamples);
document.querySelector("#downloadSamples").addEventListener("click", downloadSamples);
chatForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  askChat().catch(() => {});
});
document.querySelectorAll("[data-chat-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    askChat(button.dataset.chatPrompt || "").catch(() => {});
  });
});
document.querySelectorAll(".tab-button").forEach((button) => {
  button.addEventListener("click", () => activateTab(button.dataset.tab));
});
historyList.addEventListener("click", (event) => {
  const item = event.target.closest(".history-item");
  if (item) {
    loadPrediction(item.dataset.filename).catch((error) => {
      setStatus(text.historyFailed);
      setReport(`${text.historyFailed}\uff1a${error.message}`);
    });
  }
});
document.querySelector("#analyze")?.addEventListener("click", () => {
  analyzeCurrentRace().catch((error) => {
    setStatus(`${text.fetchFailed}\uff1a${friendlyFetchError(error)}`);
  });
});
document.querySelector("#refreshCurrent")?.addEventListener("click", refreshCurrentData);
document.querySelector("#applyOdds").addEventListener("click", applyManualOdds);
document.querySelector("#fetchOdds").addEventListener("click", fetchOdds);
document.querySelector("#clearOdds").addEventListener("click", clearManualOdds);
document.querySelector("#copyReport").addEventListener("click", copyReport);
document.querySelector("#savePrediction").addEventListener("click", savePrediction);

ensureOddsSourceControl();
refreshRaceMeetings()
  .then(() => refreshRaceList())
  .then(() => {
    setStatus("正在后台检查最新赛日");
    return refreshRaceMeetings(true);
  })
  .then(() => refreshRaceList(false))
  .catch(() => {});
refreshCacheStatus().catch(() => {});
refreshOddsSources().catch(() => {});
refreshAiConfig().catch(() => {});

refreshHistory().catch(() => {});
refreshStats().catch(() => {});
refreshReviews().catch(() => {});
refreshPatterns().catch(() => {});
refreshTuning().catch(() => {});
refreshSamples().catch(() => {});
