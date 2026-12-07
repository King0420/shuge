/* 书阁 · Z-Library 桌面客户端 — 前端逻辑（原生 JS，无构建步骤） */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const LANG_LABEL = {
  chinese: "中文", english: "英文", japanese: "日文", korean: "韩文",
  french: "法文", german: "德文", spanish: "西班牙文", russian: "俄文",
  italian: "意大利文", portuguese: "葡萄牙文", arabic: "阿拉伯文",
  dutch: "荷兰文", polish: "波兰文", turkish: "土耳其文", hindi: "印地文",
};

const VIEWS = {
  search: { title: "搜索图书", sub: "输入书名、作者或 ISBN，从 Z-Library 找到你要的那一本。" },
  favorites: { title: "我的收藏", sub: "你在 Z-Library 收藏的图书，点开即可下载。" },
  recommended: { title: "为你推荐", sub: "根据你的阅读记录推荐的书目。" },
  popular: { title: "热门榜单", sub: "Z-Library 上最近最多人下载的图书。" },
  history: { title: "下载历史", sub: "你在这台电脑上通过账号下载过的图书（云端记录）。" },
  settings: { title: "设置", sub: "下载位置、网络线路与账号管理。" },
};

const SUGGESTIONS = ["三体", "人类简史", "Dune", "Clean Code", "百年孤独", "Sapiens"];

const state = {
  boot: null,
  view: "search",
  query: "",
  page: 1,
  totalPages: 1,
  filters: { ext: [], lang: "", order: "popular", from: "", to: "", exact: false },
  books: [],
  loading: false,
  jobs: new Map(),
  selected: null,
  drawerBook: null,
  domain: "",
  lines: { current: "", items: [], best: "", healthy: 0 },
};

/* --------------------------------------------------------------- utilities */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

function stripTags(text) {
  return String(text || "").replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]+>/g, "").trim();
}

function toast(message, kind = "", sticky = false) {
  const el = document.createElement("div");
  el.className = "toast" + (kind ? " " + kind : "");
  // 错误提示统一过一遍人话转换，别把「错误码 5」这种东西直接甩给用户。
  const text = kind === "err" ? friendlyError(message) : message;
  el.innerHTML = `<span>${esc(text)}</span><button class="x" title="关闭">×</button>`;
  const close = () => el.remove();
  el.querySelector(".x").addEventListener("click", close);
  $("#toasts").appendChild(el);
  if (!sticky) setTimeout(close, kind === "err" ? 6500 : 3200);
  return { close };
}

async function api(path, { method = "GET", body = null } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (_) {
    const err = new Error("无法连接本机服务，请先退出软件后重新打开。");
    err.kind = "local";
    throw err;
  }
  let data = {};
  try { data = await res.json(); } catch (_) { data = {}; }
  if (!res.ok || data.error) {
    const err = new Error(data.error || "请求失败，请重试。");
    err.detail = data.detail || "";
    err.kind = data.kind || "error";
    throw err;
  }
  return data;
}

function coverUrl(book) {
  if (!book || !book.cover) return "";
  if (book.cover.startsWith("/demo/")) return book.cover;
  return "/api/cover?u=" + encodeURIComponent(book.cover) + "&ref=" + encodeURIComponent(book.id || "");
}

const PALETTES = [
  ["#3c5a4c", "#8fb3a0"], ["#5b4436", "#b79b7c"], ["#3f4a63", "#8d9ec1"],
  ["#6b3f3a", "#c08b7d"], ["#4a4a3c", "#a3a883"], ["#433f52", "#948fb0"],
];

function hashOf(text) {
  let hash = 0;
  for (let i = 0; i < text.length; i++) hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  return hash;
}

function placeholderCover(book, extraClass = "") {
  const palette = PALETTES[hashOf(book.name || "书") % PALETTES.length];
  const author = (book.authors && book.authors[0]) || "佚名";
  return `<div class="ph" style="background:linear-gradient(155deg,${palette[0]},${palette[1]})" ${extraClass}>
      <b>${esc(book.name || "未命名")}</b><i>${esc(author)}</i>
    </div>`;
}

function coverImage(url) {
  return `<img src="${esc(url)}" alt="" loading="lazy"
           onload="this.style.opacity=1" style="opacity:0;transition:opacity .3s;position:absolute;inset:0"
           onerror="this.remove()" />`;
}

function coverBlock(book, cls = "cover", extra = "") {
  const url = coverUrl(book);
  const image = url ? coverImage(url) : "";
  // 历史记录一开始没有封面（内核不返回），先占位并标记，等后台补到再替换。
  const tracking = !url && book && book.id && String(book.id).includes(":")
    ? ` data-cover-id="${esc(book.id)}" data-cover-state="pending"`
    : "";
  return `<div class="${cls}"${tracking}>
      ${placeholderCover(book)}${image}${extra}
    </div>`;
}

let coverTimer = 0;
let coverTries = 0;

function pendingCoverIds() {
  return [...document.querySelectorAll("#viewBody .cover[data-cover-state=pending]")]
    .map((el) => el.dataset.coverId)
    .filter(Boolean);
}

function applyCoverTo(el, url) {
  if (!el || el.dataset.coverState !== "pending") return;
  el.dataset.coverState = "loading";
  const img = document.createElement("img");
  img.alt = "";
  img.loading = "lazy";
  img.style.cssText = "opacity:0;transition:opacity .3s;position:absolute;inset:0";
  img.onload = () => {
    img.style.opacity = 1;
    el.dataset.coverState = "done";
  };
  img.onerror = () => {
    img.remove();
    el.dataset.coverState = "pending";
  };
  img.src = url;
  el.appendChild(img);
}

async function hydrateCovers() {
  clearTimeout(coverTimer);
  const ids = pendingCoverIds();
  if (!ids.length) { coverTries = 0; return; }
  try {
    const data = await api("/api/covers?ids=" + encodeURIComponent(ids.join(",")));
    Object.entries(data.covers || {}).forEach(([id, cover]) => {
      const el = document.querySelector(`#viewBody .cover[data-cover-id="${id.replace(/["\\]/g, "")}"]`);
      if (el) applyCoverTo(el, coverUrl({ cover, id }));
    });
  } catch (_) {
    /* 补封面失败不影响浏览，下次进页面再试 */
  }
  coverTries += 1;
  if (pendingCoverIds().length && coverTries < 180) coverTimer = setTimeout(hydrateCovers, 1400);
}

/* --------------------------------------------------------------- boot / shell */
async function boot() {
  try {
    state.boot = await api("/api/state?refresh=1");
  } catch (err) {
    renderFatal(err.message);
    return;
  }
  applyState(state.boot);
  bindChrome();

  // 启动时若因原线路真连不上而自动换过线，明确告诉用户换到哪了、登录还在。
  const autoswitch = state.boot?.prefs?.last_autoswitch || {};
  if (autoswitch.to && Date.now() / 1000 - (autoswitch.at || 0) < 600) {
    toast(`原线路连不上，已自动切到 ${lineHost(autoswitch.to)}，登录状态已沿用。`, "ok");
  }

  const params = new URLSearchParams(location.search);
  const wantsLogin = params.get("login") === "1";

  if (!state.boot.loggedIn) {
    openOnboarding();
    if (wantsLogin) goStep(2);
    // 启动时的自动换线在后台线程里跑，可能刚换完就能登上了。复核一次，
    // 免得用户对着登录框再输入一遍密码。
    if (state.boot.prefs?.onboarded) recheckLoginSoon();
    return;
  }
  if (wantsLogin) {
    openOnboarding();
    goStep(2);
    return;
  }
  const deepView = params.get("view");
  const deepQuery = (params.get("q") || "").trim();
  if (deepQuery) {
    $("#searchInput").value = deepQuery;
    state.query = deepQuery;
    state.view = "search";
    $$("#nav .nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === "search"));
  } else if (deepView && VIEWS[deepView]) {
    state.view = deepView;
    $$("#nav .nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === deepView));
  }
  renderView();
  applyPeek(params.get("peek"));
  setTimeout(() => prefetchView("popular"), 1500);
}

/* 启动时后台在探当前线路，探不通会自动换线并沿用登录态。这里隔几秒复核，
   一旦已恢复登录就收掉引导层，避免重复要密码。 */
async function recheckLoginSoon() {
  for (const delay of [2500, 6000]) {
    await new Promise((resolve) => setTimeout(resolve, delay));
    try {
      const boot = await api("/api/state?refresh=1");
      if (boot.loggedIn) {
        applyState(boot);
        $("#onboarding").hidden = true;
        renderView();
        toast("已自动切到可用线路，登录状态沿用，无需重新输入密码。", "ok");
        return;
      }
      const moved = boot.prefs?.domain || "";
      if (moved && moved !== onboardingDomain) {
        onboardingDomain = moved;
        onboardingProxy = boot.prefs?.proxy || "";
        goStep(2);
      }
    } catch (_) {
      /* 复核失败就维持原样，让用户自己决定 */
    }
  }
}

function applyPeek(kind) {  if (!kind || !state.boot?.demo) return;
  if (kind === "detail") {
    setTimeout(() => { if (state.books.length) openDrawer(state.books[0]); }, 900);
  } else if (kind === "dock") {
    setTimeout(() => { toggleDock(true); pollJobs(); }, 800);
  }
}

function applyState(boot) {
  state.boot = boot;
  const profile = boot.profile || {};
  const prefs = boot.prefs || {};
  state.domain = prefs.domain || "";
  state.filters.order = prefs.order || "popular";
  if (Array.isArray(prefs.ext) && prefs.ext.length) state.filters.ext = prefs.ext.slice();
  state.filters.lang = (prefs.lang && prefs.lang[0]) || "";

  // account card
  const name = profile.name || profile.email || "未登录";
  $("#accountName").textContent = boot.loggedIn ? name : "未登录";
  $("#accountMail").textContent = boot.loggedIn ? (profile.email || "已登录") : "点击登录";
  $("#account").classList.toggle("is-guest", !boot.loggedIn);
  $("#avatar").textContent = boot.loggedIn ? name.slice(0, 1).toUpperCase() : "访";

  const allowed = profile.daily_allowed || 0;
  const used = profile.daily_amount || 0;
  $("#quotaText").textContent = boot.loggedIn
    ? (profile.quota_known === false ? "未知" : `${Math.max(allowed - used, 0)} / ${allowed}`)
    : "—";
  $("#quotaBar").style.width = allowed ? `${Math.min(100, (used / allowed) * 100)}%` : "0%";

  // selects
  fillSelects(boot.options || {});
  renderExtChips();
}

function fillSelects(options) {
  const langSelect = $("#langSelect");
  if (langSelect.options.length <= 1) {
    (options.languages || []).forEach(([value, label]) => {
      const opt = document.createElement("option");
      opt.value = value; opt.textContent = label;
      langSelect.appendChild(opt);
    });
  }
  langSelect.value = state.filters.lang || "";

  const orderSelect = $("#orderSelect");
  if (!orderSelect.options.length) {
    (options.orders || []).forEach(([value, label]) => {
      const opt = document.createElement("option");
      opt.value = value; opt.textContent = "排序：" + label;
      orderSelect.appendChild(opt);
    });
  }
  orderSelect.value = state.filters.order || "popular";
}

function renderExtChips() {
  $$("#extChips .chip").forEach((chip) => {
    const value = chip.dataset.ext;
    const on = value ? state.filters.ext.includes(value) : state.filters.ext.length === 0;
    chip.classList.toggle("is-on", on);
  });
}

function bindChrome() {
  $("#nav").addEventListener("click", (event) => {
    const button = event.target.closest(".nav-item");
    if (!button) return;
    if (button.dataset.view === state.view && state.view !== "settings") return;
    navigate(button.dataset.view);
  });

  // 左下角账号块：没登录时整块可点，点了直接进登录步骤。

  // 悬停即预热：真的点下去时通常已经拿到数据
  $("#nav").addEventListener("mouseover", (event) => {
    const button = event.target.closest(".nav-item");
    if (button) prefetchView(button.dataset.view);
  });

  $("#searchForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const query = $("#searchInput").value.trim();
    if (!query) { toast("请输入书名、作者或 ISBN。"); return; }
    state.query = query;
    state.page = 1;
    if (state.view !== "search") {
      state.view = "search";
      $$("#nav .nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === "search"));
    }
    renderView();
  });

  $("#extChips").addEventListener("click", (event) => {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    const value = chip.dataset.ext;
    if (!value) state.filters.ext = [];
    else if (state.filters.ext.includes(value)) state.filters.ext = state.filters.ext.filter((v) => v !== value);
    else state.filters.ext = [...state.filters.ext, value];
    renderExtChips();
    reload();
  });

  $("#langSelect").addEventListener("change", (event) => {
    state.filters.lang = event.target.value;
    reload();
  });

  $("#orderSelect").addEventListener("change", (event) => {
    state.filters.order = event.target.value;
    reload();
  });

  $("#moreBtn").addEventListener("click", () => {
    const panel = $("#morePanel");
    panel.hidden = !panel.hidden;
  });

  $("#applyFilters").addEventListener("click", () => {
    state.filters.from = $("#fromYear").value.trim();
    state.filters.to = $("#toYear").value.trim();
    state.filters.exact = $("#exactMatch").checked;
    $("#morePanel").hidden = true;
    reload();
  });

  $("#clearFilters").addEventListener("click", () => {
    state.filters = { ext: [], lang: "", order: "popular", from: "", to: "", exact: false };
    $("#fromYear").value = ""; $("#toYear").value = ""; $("#exactMatch").checked = false;
    $("#langSelect").value = ""; $("#orderSelect").value = "popular";
    renderExtChips();
    $("#morePanel").hidden = true;
    reload();
  });

  $("#refreshBtn").addEventListener("click", () => reload(true));
  $("#prevPage").addEventListener("click", () => { if (state.page > 1) { state.page--; load(); } });
  $("#nextPage").addEventListener("click", () => { if (state.page < state.totalPages) { state.page++; load(); } });

  $("#drawerClose").addEventListener("click", closeDrawer);
  $("#drawerScrim").addEventListener("click", closeDrawer);

  $("#dockToggle").addEventListener("click", toggleDock);
  $("#dockClose").addEventListener("click", () => toggleDock(false));
  $("#clearJobs").addEventListener("click", async () => {
    try {
      await api("/api/jobs/clear", { method: "POST", body: {} });
      state.jobs.clear();
      renderDock();
    } catch (err) { toast(err.message, "err"); }
  });

  $("#account").addEventListener("click", () => {
    if (!state.boot.loggedIn) { openOnboarding(true); return; }
    state.view = "settings";
    $$("#nav .nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === "settings"));
    renderView();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!$("#wereadModal").hidden) { closeWeread(true); return; }
      if (!$("#morePanel").hidden) { $("#morePanel").hidden = true; return; }
      if (!$("#drawer").hidden) { closeDrawer(); return; }
      if (!$("#dock").hidden) toggleDock(false);
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") {
      event.preventDefault();
      $("#searchInput").focus();
      $("#searchInput").select();
    }
  });

  pollJobsLoop();
}

// 下载中每 500ms 刷一次，空闲时放慢，避免无谓请求。
function pollJobsLoop() {
  const busy = Array.from(state.jobs.values()).some((job) => job.status === "running" || job.status === "queued");
  setTimeout(async () => {
    await pollJobs();
    pollJobsLoop();
  }, busy ? 500 : 1600);
}

function renderFatal(message) {
  $("#viewBody").innerHTML = `<div class="empty"><div class="art">!</div>
    <h3>客户端没能启动</h3><p>${esc(message)}</p></div>`;
}

/* ---------------------------------------------------------------- views */
function navigate(view) {
  if (Object.keys(pendingPatch).length) flushSettings();
  state.view = view;
  state.page = 1;
  if (view !== "search") state.query = "";
  $("#searchInput").value = state.query;
  $$("#nav .nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === view));
  renderView();
  $("#content").scrollTop = 0;
}

function renderView() {
  const meta = VIEWS[state.view] || VIEWS.search;
  $("#viewTitle").textContent = meta.title;
  $("#viewSub").textContent = meta.sub;
  $("#pager").hidden = true;
  $("#headExtra").textContent = "";
  $("#filterbar").style.display = state.view === "search" ? "" : "none";

  if (state.view === "settings") { renderSettings(); return; }
  if (state.view === "search" && !state.query) { renderWelcome(); return; }
  load();
}

function reload(force = false) {
  if (state.view === "settings") { renderSettings(); return; }
  if (state.view === "search" && !state.query) { renderWelcome(); return; }
  if (force) viewCache.delete(cacheKey());
  load(force);
}

function skeletons(count = 12) {
  return `<div class="grid">${Array.from({ length: count }).map(() => `
    <div class="card skeleton">
      <div class="cover"></div>
      <div class="bar"></div>
      <div class="bar short"></div>
    </div>`).join("")}</div>`;
}

function renderWelcome() {
  $("#viewTitle").textContent = "搜索图书";
  $("#viewSub").textContent = VIEWS.search.sub;
  $("#pager").hidden = true;
  $("#viewBody").innerHTML = `
    <div class="empty" style="padding-top:56px">
      <div class="art"><svg viewBox="0 0 24 24"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H19v3H6.5"/></svg></div>
      <h3>今天想读点什么？</h3>
      <p>在上方输入书名、作者或 ISBN。<br/>也可以试试下面这些关键词。</p>
      <div class="chips" style="justify-content:center;margin-top:6px">
        ${SUGGESTIONS.map((word) => `<button class="chip" data-suggest="${esc(word)}">${esc(word)}</button>`).join("")}
      </div>
    </div>`;
  $$("[data-suggest]").forEach((button) => {
    button.addEventListener("click", () => {
      $("#searchInput").value = button.dataset.suggest;
      state.query = button.dataset.suggest;
      state.page = 1;
      renderView();
    });
  });
}

const viewCache = new Map();
let reqToken = 0;

function filterSignature() {
  const f = state.filters;
  return [f.ext.join("+"), f.lang, f.order, f.from, f.to, f.exact ? 1 : 0].join("|");
}

function cacheKey(view = state.view) {
  return view === "search" ? `search|${state.query}|${state.page}|${filterSignature()}` : `${view}|${state.page}`;
}

function paintBooks(data) {
  state.books = data.books || [];
  state.totalPages = data.total_pages || 1;
  state.page = data.page || state.page;
  renderBooks();
  renderPager();
}

const prefetching = new Set();

async function prefetchView(view) {
  if (!state.boot?.loggedIn || !VIEWS[view] || view === "settings" || view === "search") return;
  const key = `${view}|1`;
  if (viewCache.has(key) || prefetching.has(key)) return;
  prefetching.add(key);
  try {
    const data = view === "history" || view === "favorites"
      ? await api(`/api/feed?kind=${view}&page=1`)
      : await api(`/api/feed?kind=${view}`);
    if (!viewCache.has(key)) viewCache.set(key, { data, at: Date.now() });
  } catch (_) {
    /* a failed warm-up must stay invisible */
  } finally {
    prefetching.delete(key);
  }
}

async function load(forceProfile = false) {
  const view = state.view;
  const body = $("#viewBody");
  $("#viewTitle").textContent = VIEWS[view].title;
  $("#viewSub").textContent = VIEWS[view].sub;

  const key = cacheKey(view);
  const cached = viewCache.get(key);
  const token = ++reqToken;

  if (cached) {
    // Show what we already have right away; only go back to the network when
    // the answer is old enough to be worth refreshing.
    paintBooks(cached.data);
    if (Date.now() - cached.at < 20000) return;
  } else {
    body.innerHTML = skeletons();
  }

  state.loading = true;
  try {
    let data;
    if (view === "search") {
      const params = new URLSearchParams({ q: state.query, page: String(state.page), count: "30" });
      if (state.filters.ext.length) params.set("ext", state.filters.ext.join(","));
      if (state.filters.lang) params.set("lang", state.filters.lang);
      if (state.filters.order) params.set("order", state.filters.order);
      if (state.filters.from) params.set("from", state.filters.from);
      if (state.filters.to) params.set("to", state.filters.to);
      if (state.filters.exact) params.set("exact", "1");
      data = await api("/api/search?" + params.toString());
    } else if (view === "history" || view === "favorites") {
      data = await api(`/api/feed?kind=${view}&page=${state.page}`);
    } else {
      data = await api(`/api/feed?kind=${view}`);
    }

    // A newer click already took over: drop this answer instead of painting it.
    if (token !== reqToken || state.view !== view) return;
    viewCache.set(key, { data, at: Date.now() });
    paintBooks(data);
    if (forceProfile) refreshProfile();
  } catch (err) {
    if (token !== reqToken || state.view !== view) return;
    if (cached) {
      toast(`没能刷新：${err.message}`, "err");
    } else {
      state.books = [];
      $("#pager").hidden = true;
      $("#headExtra").textContent = "";
      if (!state.boot?.loggedIn) {
        // 没登录时内核只会甩一句「操作失败（错误码 5）」，这不是故障，别拿它吓人。
        body.innerHTML = guestState();
        bindGuestState();
      } else {
        body.innerHTML = errorState(err);
        if (err.kind === "auth") openOnboarding(true, "登录状态已失效，请重新登录。");
      }
    }
  } finally {
    if (token === reqToken) state.loading = false;
  }
}

function refreshProfile() {
  api("/api/state?refresh=1").then((boot) => applyState(boot)).catch(() => {});
}

function friendlyError(message) {
  const text = String(message || "").trim();
  if (!text) return "请稍后重试。";
  // 内核爱把底层返回码直接抛上来，例如「操作失败（错误码 5）」，普通人看不懂。
  const code = text.match(/错误码\s*(-?\d+)/);
  if (code) {
    return `线路没有正常响应（代码 ${code[1]}），换一条线路或稍后再试。`;
  }
  return text;
}

function guestState() {
  const labels = { favorites: "我的收藏", recommended: "为你推荐", popular: "热门榜单", history: "下载历史" };
  const here = labels[state.view] || "这些内容";
  return `<div class="empty">
      <div class="art"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3.6"/><path d="M4.5 20c0-3.4 3.4-5.6 7.5-5.6s7.5 2.2 7.5 5.6"/></svg></div>
      <h3>登录后就能看到${esc(here)}</h3>
      <p>账号只保存在这台电脑上，登录一次，换线路也不用重新输密码。</p>
      <button class="btn btn-primary" id="guestLogin">去登录</button>
    </div>`;
}

function bindGuestState() {
  const btn = $("#guestLogin");
  if (btn) btn.addEventListener("click", () => openOnboarding(true));
}

function errorState(err) {
  const retry = `<button class="btn btn-ghost" id="retryBtn">重试</button>`;
  let detail = err.detail ? `<details style="max-width:520px;text-align:left"><summary style="cursor:pointer;font-size:11.5px">技术细节</summary><pre style="white-space:pre-wrap;font-size:11px;color:#8a8378">${esc(err.detail.slice(0, 500))}</pre></details>` : "";
  setTimeout(() => { const btn = $("#retryBtn"); if (btn) btn.addEventListener("click", () => reload()); }, 0);
  return `<div class="empty">
      <div class="art"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5"/><path d="M12 16.5v.01"/></svg></div>
      <h3>没能取到数据</h3>
      <p>${esc(friendlyError(err.message))}</p>${detail}${retry}
    </div>`;
}

function renderBooks() {
  const body = $("#viewBody");
  if (!state.books.length) {
    const empty = state.view === "search"
      ? { title: "没有找到匹配的书", text: `换个关键词，或者放宽格式与年份筛选后再试试。` }
      : { title: "这里还是空的", text: state.view === "history" ? "还没有下载记录，去搜索一本吧。" : "登录后同步账号数据，或去搜索页逛逛。" };
    body.innerHTML = `<div class="empty"><div class="art"><svg viewBox="0 0 24 24"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H19v3H6.5"/></svg></div>
      <h3>${empty.title}</h3><p>${empty.text}</p></div>`;
    return;
  }

  const cards = state.books.map((book, index) => {
    const year = book.year && book.year !== "0" ? book.year : "";
    const meta = [year, book.size, book.rating ? "" : ""].filter(Boolean);
    const rating = book.rating ? `<span class="star">★ ${esc(book.rating)}</span>` : "";
    const badge = book.extension ? `<span class="badge">${esc(book.extension)}</span>` : "";
    const quick = `<button class="quick" data-download="${index}" title="直接下载">
        <svg viewBox="0 0 24 24" style="width:15px;height:15px"><path d="M12 4v10"/><path d="M8 11l4 4 4-4"/><path d="M4 19h16"/></svg>
      </button>`;
    return `<article class="card" data-index="${index}" style="animation-delay:${Math.min(index * 18, 320)}ms">
      ${coverBlock(book, "cover", badge + quick)}
      <h3 title="${esc(book.name)}">${esc(book.name || "未命名")}</h3>
      <div class="author">${esc((book.authors || []).join("、") || "佚名")}</div>
      <div class="meta">${meta.map((m) => `<span>${esc(m)}</span>`).join("<i></i>")}${rating}</div>
    </article>`;
  }).join("");

  body.innerHTML = `<div class="grid">${cards}</div>`;
  coverTries = 0;
  hydrateCovers();
  $("#headExtra").textContent = state.books.length ? `本页 ${state.books.length} 本` : "";

  $$(".card[data-index]").forEach((card) => {
    card.addEventListener("click", (event) => {
      if (event.target.closest("[data-download]")) return;
      openDrawer(state.books[Number(card.dataset.index)]);
    });
  });
  $$("[data-download]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const book = state.books[Number(button.dataset.download)];
      startDownload(book, {});
    });
  });
}

function renderPager() {
  const pager = $("#pager");
  const paginated = ["search", "favorites", "history"].includes(state.view);
  if (!paginated || state.totalPages <= 1) { pager.hidden = true; return; }
  pager.hidden = false;
  $("#pageInfo").textContent = `第 ${state.page} / ${state.totalPages} 页`;
  $("#prevPage").disabled = state.page <= 1;
  $("#nextPage").disabled = state.page >= state.totalPages;
  $("#headExtra").textContent = `本页 ${state.books.length} 本 · 共 ${state.totalPages} 页`;
}

/* ---------------------------------------------------------------- drawer */
function openDrawer(book) {
  if (!book) return;
  state.drawerBook = book;
  const desc = stripTags(book.description);
  const specs = [
    ["出版年份", book.year],
    ["出版社", book.publisher],
    ["语言", LANG_LABEL[book.language] || book.language],
    ["页数", book.pages],
    ["格式", (book.extension || "").toUpperCase()],
    ["文件大小", book.size],
    ["评分", book.rating],
    ["ISBN", book.isbn],
  ].filter(([, value]) => value && value !== "0");

  $("#drawerBody").innerHTML = `
    <div class="detail-top">
      ${coverBlock(book)}
      <div style="min-width:0">
        <h2>${esc(book.name || "未命名")}</h2>
        <div class="byline">${esc((book.authors || []).join("、") || "佚名")}</div>
        <div class="detail-tags">
          ${book.extension ? `<span class="tag">${esc(book.extension.toUpperCase())}</span>` : ""}
          ${book.rating ? `<span class="tag">★ ${esc(book.rating)}</span>` : ""}
          ${book.language ? `<span class="tag muted">${esc(LANG_LABEL[book.language] || book.language)}</span>` : ""}
          ${book.year ? `<span class="tag muted">${esc(book.year)}</span>` : ""}
        </div>
      </div>
    </div>
    <div class="detail-body">
      ${desc ? `<h4>简介</h4><p class="desc clamped" id="desc">${esc(desc)}</p>${desc.length > 260 ? `<button class="more-text" id="moreText">展开全文</button>` : ""}` : `<p class="desc" style="color:var(--faint)">这本书没有提供简介。</p>`}
      ${specs.length ? `<h4>出版信息</h4><div class="specs">${specs.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div>` : ""}
    </div>
    <div class="detail-foot">
      <div class="primary">
        <button class="btn btn-primary" id="dlBtn">
          <svg viewBox="0 0 24 24"><path d="M12 4v10"/><path d="M8 11l4 4 4-4"/><path d="M4 19h16"/></svg>
          下载到电脑
        </button>
        ${book.url ? `<button class="btn btn-ghost" id="webBtn">网页查看</button>` : ""}
      </div>
      <div class="toggles">
        <label><input type="checkbox" id="wereadChk" ${state.boot?.prefs?.weread ? "checked" : ""}/> 同时导入微信读书</label>
      </div>
    </div>`;

  $("#drawer").hidden = false;
  $("#drawerScrim").hidden = false;

  const more = $("#moreText");
  if (more) {
    more.addEventListener("click", () => {
      const paragraph = $("#desc");
      const clamped = paragraph.classList.toggle("clamped");
      more.textContent = clamped ? "展开全文" : "收起";
    });
  }
  $("#dlBtn").addEventListener("click", () => {
    if ($("#wereadChk")?.checked && !state.boot?.weread) {
      toast("微信读书还没登录，可先在设置里扫码登录。", "err");
    }
    startDownload(book, { weread: $("#wereadChk")?.checked });
  });
  const web = $("#webBtn");
  if (web) web.addEventListener("click", () => api("/api/open-url", { method: "POST", body: { url: book.url } }).catch((e) => toast(e.message, "err")));
}

function closeDrawer() {
  $("#drawer").hidden = true;
  $("#drawerScrim").hidden = true;
  state.drawerBook = null;
}

/* -------------------------------------------------------------- downloads */
async function startDownload(book, options) {
  if (!book) return;
  try {
    const data = await api("/api/download", {
      method: "POST",
      body: {
        book,
        dir: state.boot?.downloadDir || "",
        weread: !!options.weread,
      },
    });
    state.jobs.set(data.job.id, data.job);
    renderDock();
    toggleDock(true);
    toast(`已加入下载队列：${book.name}`, "ok");
  } catch (err) {
    toast(err.message, "err");
  }
}

async function pollJobs() {
  if (!state.boot) return;
  try {
    const data = await api("/api/jobs");
    const jobs = data.jobs || [];
    state.jobs = new Map(jobs.map((job) => [job.id, job]));
    const active = jobs.some((job) => job.status === "running" || job.status === "queued");
    $("#dockDot").hidden = !active;
    if (!$("#dock").hidden) renderDock();
    if (active && $("#dock").hidden) return;
  } catch (_) { /* server may be shutting down */ }
}

const STATUS_TEXT = { queued: "排队中", running: "下载中", done: "已完成", failed: "下载失败", canceled: "已取消" };

function fmtSpeed(bytesPerSecond) {
  const speed = Number(bytesPerSecond) || 0;
  if (speed < 1024) return "";
  if (speed < 1048576) return `${Math.round(speed / 1024)} KB/s`;
  return `${(speed / 1048576).toFixed(1)} MB/s`;
}

function fmtEta(seconds) {
  const left = Number(seconds);
  if (!isFinite(left) || left <= 0) return "";
  if (left < 60) return `剩余 ${Math.max(1, Math.round(left))} 秒`;
  const minutes = Math.floor(left / 60);
  const rest = Math.round(left % 60);
  return `剩余 ${minutes} 分${rest ? ` ${rest} 秒` : ""}`;
}

function progressLine(job, pct) {
  const done = job.mb_done || "";
  if (!done) {
    const note = job.note || "";
    return note && note !== "正在下载" ? note : "正在连接下载服务器";
  }
  const percent = pct == null ? "" : `${pct < 10 ? pct.toFixed(1) : pct.toFixed(0)}%`;
  const amount = job.mb_total ? `${done}/${job.mb_total} MB` : `${done} MB`;
  return [percent, amount, fmtSpeed(job.speed), fmtEta(job.eta)].filter(Boolean).join(" · ");
}

function renderDock() {
  const jobs = Array.from(state.jobs.values());
  const list = $("#dockList");
  if (!jobs.length) {
    list.innerHTML = `<div class="empty" style="padding:26px 10px"><p>还没有下载任务</p></div>`;
    return;
  }
  list.innerHTML = jobs.map((job) => {
    const running = job.status === "running";
    const pct = job.percent == null ? null : Math.max(0, Math.min(100, job.percent));
    const statusLine = job.status === "done"
      ? (job.note || "已保存到下载文件夹")
      : job.status === "failed"
        ? (job.error || "下载失败")
        : running
          ? progressLine(job, pct)
          : STATUS_TEXT[job.status] || "";
    const hintLine = job.status === "failed" && job.note ? `<span class="hint-line">${esc(job.note)}</span>` : "";
    const thumb = job.cover
      ? `<div class="thumb"><img src="${esc(coverUrl({ cover: job.cover, id: job.book_id }))}" onerror="this.remove()"/></div>`
      : `<div class="thumb">${esc((job.title || "书").slice(0, 1))}</div>`;
    const actions = job.status === "done"
      ? `<button data-open="${esc(job.path)}">打开</button><button data-reveal="${esc(job.path)}">打开位置</button>`
      : job.status === "running" || job.status === "queued"
        ? `<button data-cancel="${esc(job.id)}">取消</button>`
        : `<button data-dismiss="${esc(job.id)}">移除</button>`;
    return `<div class="job is-${job.status}">
      ${thumb}
      <div class="info">
        <strong title="${esc(job.title)}">${esc(job.title)}</strong>
        <span title="${esc(job.detail || statusLine)}">${esc(statusLine)}</span>
        ${hintLine}
        ${job.status === "running" ? `<div class="bar ${pct == null ? "indet" : ""}"><i style="width:${pct == null ? 35 : pct}%"></i></div>` : ""}
      </div>
      <div class="act">${actions}</div>
    </div>`;
  }).join("");

  $$("[data-cancel]", list).forEach((btn) => btn.addEventListener("click", async () => {
    try { await api("/api/jobs/cancel", { method: "POST", body: { id: btn.dataset.cancel } }); }
    catch (err) { toast(err.message, "err"); }
  }));
  $$("[data-open]", list).forEach((btn) => btn.addEventListener("click", () => openPath(btn.dataset.open, false)));
  $$("[data-reveal]", list).forEach((btn) => btn.addEventListener("click", () => openPath(btn.dataset.reveal, true)));
  $$("[data-dismiss]", list).forEach((btn) => btn.addEventListener("click", () => {
    state.jobs.delete(btn.dataset.dismiss);
    renderDock();
  }));
}

function openPath(path, reveal) {
  api("/api/open", { method: "POST", body: { path, reveal } })
    .then((data) => { if (data && data.note) toast(data.note); })
    .catch((err) => toast(err.message, "err"));
}

function toggleDock(force) {
  const dock = $("#dock");
  const show = force === undefined ? dock.hidden : force;
  dock.hidden = !show;
  if (show) renderDock();
}

/* ------------------------------------------------------------- lines (线路) */
let onboardingDomain = "";
let onboardingProxy = "";
const lineBusy = new Set();
const LINE_SOURCE = { custom: "自定义", discovered: "官方镜像", manual: "当前", builtin: "" };

function lineHost(domain) {
  return String(domain || "").replace(/^https?:\/\//, "").replace(/\/+$/, "");
}

function normalizeLine(raw) {
  let text = String(raw || "").trim();
  if (!text) return "";
  text = text.split(/\s+/)[0];
  if (!/^https?:\/\//i.test(text)) text = "https://" + text;
  try {
    const url = new URL(text);
    if (!url.hostname.includes(".")) return "";
    return `${url.protocol}//${url.host}`.toLowerCase();
  } catch (_) {
    return "";
  }
}

function fmtMs(ms) {
  const value = Number(ms) || 0;
  return value >= 1000 ? (value / 1000).toFixed(1) + "s" : value + "ms";
}

function applyLines(data) {
  if (!data || !Array.isArray(data.domains)) return;
  state.lines = {
    current: data.current || "",
    items: data.domains,
    best: data.best || "",
    healthy: data.healthy || 0,
  };
  if (state.lines.current) state.domain = state.lines.current;
}

function lineBadge(item) {
  if (lineBusy.has(item.domain)) return `<span class="line-badge is-wait">测试中…</span>`;
  if (item.status === "ok") return `<span class="line-badge is-ok">可用 ${fmtMs(item.ms)}</span>`;
  if (item.status === "fail") {
    return `<span class="line-badge is-bad" title="${esc(item.error || "无法连接")}">${esc(item.error || "不可用")}</span>`;
  }
  return `<span class="line-badge">未测试</span>`;
}

function linesContainer(mode) {
  return mode === "onboarding" ? $("#domainList") : $("#lineList");
}

function linesProxy(mode) {
  if (mode === "onboarding") return onboardingProxy;
  const field = $("#prefProxy");
  return field ? field.value.trim() : "";
}

function renderLineList(el, mode, selected = null) {
  if (!el) return;
  const items = state.lines.items || [];
  if (!items.length) {
    el.innerHTML = `<div class="hint">还没有线路，点「测试全部」检查一遍，或在下面手动添加。</div>`;
    return;
  }
  const active = selected ?? (mode === "onboarding" ? onboardingDomain : state.lines.current);
  el.innerHTML = items.map((item) => {
    const on = item.domain === active;
    return `<div class="line-row ${on ? "is-on" : ""}" data-domain="${esc(item.domain)}" title="${esc(item.domain)}">
        <span class="pip ${item.status === "fail" ? "is-bad" : ""}"></span>
        <span class="line-name">${esc(lineHost(item.domain))}</span>
        ${LINE_SOURCE[item.source] ? `<span class="line-src">${LINE_SOURCE[item.source]}</span>` : ""}
        ${lineBadge(item)}
        <button class="link line-test" data-test="${esc(item.domain)}">测试</button>
        ${item.source === "custom" ? `<button class="link line-del" data-del="${esc(item.domain)}">移除</button>` : ""}
      </div>`;
  }).join("");

  $$(".line-row", el).forEach((row) => {
    row.addEventListener("click", (event) => {
      if (event.target.closest("[data-test],[data-del]")) return;
      if (mode === "onboarding") {
        onboardingDomain = row.dataset.domain;
        paintLines("onboarding");
      } else {
        selectLine(row.dataset.domain);
      }
    });
  });
  $$("[data-test]", el).forEach((btn) => {
    btn.addEventListener("click", (event) => { event.stopPropagation(); testLine(btn.dataset.test, mode); });
  });
  $$("[data-del]", el).forEach((btn) => {
    btn.addEventListener("click", (event) => { event.stopPropagation(); removeLine(btn.dataset.del, mode); });
  });
}

function paintLines(mode) {
  renderLineList(linesContainer(mode), mode);
  const active = mode === "onboarding" ? onboardingDomain || state.lines.current : state.lines.current;
  if (mode === "onboarding") {
    $("#pickedDomain").textContent = active ? lineHost(active) : "—";
  } else {
    const label = $("#currentLine");
    if (label) label.textContent = active ? lineHost(active) : "未选择";
  }
}

function setLineNote(mode, result) {
  const el = mode === "onboarding" ? $("#manualNote") : $("#lineNote");
  if (!el || !result) return;
  el.hidden = false;
  el.className = "line-note " + (result.ok ? "is-ok" : "is-bad");
  el.innerHTML = result.ok
    ? `<b>✓</b> ${esc(lineHost(result.domain))} 可以使用，响应 ${fmtMs(result.ms)}`
    : `<b>!</b> ${esc(lineHost(result.domain))} 连不上：${esc(result.error || "原因未知")}`;
}

async function loadLines() {
  try {
    applyLines(await api("/api/domains"));
  } catch (_) {
    /* 离线时沿用上一次的结果 */
  }
  if ($("#lineList")) paintLines("settings");
  if ($("#domainList") && !$("#onboarding").hidden) paintLines("onboarding");
}

async function scanLines(mode, { quiet = false } = {}) {
  const el = linesContainer(mode);
  const known = (state.lines.items || []).map((item) => item.domain);
  known.forEach((domain) => lineBusy.add(domain));
  if (!known.length && el) el.innerHTML = `<div class="hint">正在测试线路，通常几秒就好…</div>`;
  else paintLines(mode);
  try {
    const data = await api("/api/domains/scan", { method: "POST", body: { proxy: linesProxy(mode) } });
    known.forEach((domain) => lineBusy.delete(domain));
    applyLines(data);
    if (mode === "onboarding") {
      const usable = (data.domains || []).filter((item) => item.status === "ok");
      if (!usable.some((item) => item.domain === onboardingDomain)) {
        onboardingDomain = data.best || (usable[0] && usable[0].domain) || onboardingDomain;
      }
    }
    paintLines(mode);
    if (!quiet) {
      const healthy = (data.domains || []).filter((item) => item.status === "ok").length;
      const total = (data.domains || []).length;
      if (healthy) toast(`${total} 条线路中有 ${healthy} 条可用。`, "ok");
      else toast("所有线路都连不上，请检查网络或配置代理。", "err");
    }
    return data;
  } catch (err) {
    known.forEach((domain) => lineBusy.delete(domain));
    paintLines(mode);
    toast(err.message, "err");
    return null;
  }
}

async function autoLine(mode) {
  if (mode === "onboarding") {
    await scanLines(mode, { quiet: true });
    const best = state.lines.best;
    if (best) {
      onboardingDomain = best;
      paintLines("onboarding");
      toast(`已选择最快的线路 ${lineHost(best)}`, "ok");
    } else {
      toast("没有找到可用线路，请在下面手动添加一条。", "err");
    }
    return;
  }
  const btn = $("#autoLine");
  if (btn) { btn.disabled = true; btn.textContent = "挑选中…"; }
  try {
    const data = await api("/api/domains/auto", { method: "POST", body: { proxy: linesProxy("settings") } });
    applyLines(data);
    paintLines("settings");
    if (data.current) {
      toast(`已切换到最快的线路 ${lineHost(data.current)}`, "ok");
      refreshStateAfterLine();
    } else {
      toast("没有找到可用线路，请检查网络或代理。", "err");
    }
  } catch (err) {
    toast(err.message, "err");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "自动选择最快"; }
  }
}

async function testLine(domain, mode) {
  lineBusy.add(domain);
  paintLines(mode);
  try {
    const data = await api("/api/domains/test", { method: "POST", body: { domain, proxy: linesProxy(mode) } });
    lineBusy.delete(domain);
    applyLines(data);
    paintLines(mode);
    const result = data.result || {};
    const name = lineHost(domain);
    if (result.ok) toast(`${name} 可用，响应 ${fmtMs(result.ms)}`, "ok");
    else toast(`${name} 不可用：${result.error || "原因未知"}`, "err");
  } catch (err) {
    lineBusy.delete(domain);
    paintLines(mode);
    toast(err.message, "err");
  }
}

async function addLine(inputId, mode) {
  const input = $("#" + inputId);
  const raw = (input ? input.value : "").trim();
  if (!raw) {
    toast("先填一个线路地址，例如 https://zlib.bz", "err");
    if (input) input.focus();
    return;
  }
  const line = normalizeLine(raw);
  if (!line) {
    toast("线路地址格式不对，请填完整域名，例如 https://zlib.bz", "err");
    if (input) input.focus();
    return;
  }
  const btn = mode === "onboarding" ? $("#testManual") : $("#lineAdd");
  const label = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "测试中…"; }
  lineBusy.add(line);
  paintLines(mode);
  try {
    const data = await api("/api/domains/add", { method: "POST", body: { domain: line, proxy: linesProxy(mode) } });
    const result = data.result || {};
    lineBusy.delete(line);
    applyLines(data);
    if (result.ok && mode === "onboarding") onboardingDomain = result.domain || onboardingDomain;
    paintLines(mode);
    if (input) input.value = "";
    setLineNote(mode, result);
    toast(
      result.ok ? `已添加 ${lineHost(result.domain)}，可以正常使用` : `已添加，但目前连不上：${result.error || "原因未知"}`,
      result.ok ? "ok" : "err"
    );
  } catch (err) {
    lineBusy.delete(line);
    paintLines(mode);
    toast(err.message, "err");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = label; }
  }
}

async function selectLine(domain) {
  if (!domain || domain === state.lines.current) {
    paintLines("settings");
    return;
  }
  const item = (state.lines.items || []).find((entry) => entry.domain === domain);
  if (item && item.status === "fail") {
    toast(`${lineHost(domain)} 当前不可用${item.error ? "：" + item.error : ""}，没有切换。`, "err");
    paintLines("settings");
    return;
  }
  try {
    const data = await api("/api/domains/select", { method: "POST", body: { domain } });
    applyLines(data);
    paintLines("settings");
    toast(`已切换到 ${lineHost(domain)}`, "ok");
    refreshStateAfterLine();
  } catch (err) {
    toast(err.message, "err");
  }
}

async function removeLine(domain, mode) {
  try {
    const data = await api("/api/domains/remove", { method: "POST", body: { domain } });
    const previous = state.lines.current;
    applyLines(data);
    if (mode === "onboarding" && onboardingDomain === domain) onboardingDomain = data.current || "";
    paintLines(mode);
    toast(`已移除 ${lineHost(domain)}`, "ok");
    if (previous !== data.current) refreshStateAfterLine();
  } catch (err) {
    toast(err.message, "err");
  }
}

async function refreshStateAfterLine() {
  viewCache.clear();
  try {
    const boot = await api("/api/state?refresh=1");
    applyState(boot);
    if (!boot.loggedIn) {
      // 正常情况下服务端已经把原线路的 cookie 搬到新线路上了，走到这里说明
      // 那对 cookie 对这条线路不生效（比如换了账号）。只在这时才要求重新登录。
      onboardingDomain = boot.prefs?.domain || state.lines.current;
      onboardingProxy = boot.prefs?.proxy || "";
      $("#onboarding").hidden = false;
      goStep(2);
      toast("这条线路上的登录失效了，请重新登录；切回原线路会自动恢复。", "err");
    }
  } catch (_) {
    /* 刷新失败不影响当前操作 */
  }
}

/* -------------------------------------------------------------- onboarding */
function openOnboarding(wantsLogin = false, message = "") {
  $("#onboarding").hidden = false;
  onboardingDomain = state.lines.current || state.boot?.prefs?.domain || "";
  onboardingProxy = state.boot?.prefs?.proxy || "";
  const canLogin = !!(state.lines.current || onboardingDomain);
  // 线路已经选定就直接停在登录这一步；还没线路才从第 1 步开始。
  goStep(wantsLogin && canLogin ? 2 : 1);
  loadLines();
  scanLines("onboarding", { quiet: true });
  if (message) toast(message, "err");
}

function goStep(step) {
  $("#step1").hidden = step !== 1;
  $("#step2").hidden = step !== 2;
  $("#stepDot1").className = "step" + (step === 1 ? " is-active" : " is-done");
  $("#stepDot2").className = "step" + (step === 2 ? " is-active" : "");
  if (step === 2) $("#pickedDomain").textContent = onboardingDomain ? lineHost(onboardingDomain) : "—";
}

function bindOnboarding() {
  $("#scanDomains").addEventListener("click", () => scanLines("onboarding"));
  $("#autoDomain").addEventListener("click", () => autoLine("onboarding"));
  $("#testManual").addEventListener("click", () => addLine("manualDomain", "onboarding"));
  $("#manualDomain").addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); addLine("manualDomain", "onboarding"); }
  });
  $("#toStep2").addEventListener("click", () => {
    const manual = ($("#manualDomain").value || "").trim();
    if (manual) {
      const line = normalizeLine(manual);
      if (!line) { toast("线路地址格式不对，例如 https://zlib.bz", "err"); return; }
      onboardingDomain = line;
    }
    if (!onboardingDomain) { toast("请选择或填写一条线路。"); return; }
    goStep(2);
  });
  $("#backStep1").addEventListener("click", () => goStep(1));
  $("#doLogin").addEventListener("click", doLogin);
  $("#loginPassword").addEventListener("keydown", (event) => { if (event.key === "Enter") doLogin(); });
  $("#importCookies").addEventListener("click", async () => {
    try {
      const picked = await api("/api/pick-file", { method: "POST", body: {} });
      if (!picked.path) return;
      const domain = onboardingDomain || normalizeLine($("#manualDomain").value);
      if (!domain) { toast("请先选择线路。"); return; }
      const btn = $("#importCookies");
      btn.textContent = "正在导入…";
      await api("/api/login-cookies", { method: "POST", body: { domain, path: picked.path } });
      btn.textContent = "导入 cookies.txt";
      finishLogin(await api("/api/state"));
    } catch (err) {
      $("#importCookies").textContent = "导入 cookies.txt";
      toast(err.message, "err");
    }
  });
}

function clearLoginError() {
  const box = $("#loginError");
  if (!box) return;
  box.hidden = true;
  box.innerHTML = "";
}

function showLoginError(message, detail) {
  const box = $("#loginError");
  if (!box) return;
  const extra = detail
    ? `<details><summary>技术细节</summary><pre>${esc(String(detail).slice(0, 400))}</pre></details>`
    : "";
  box.innerHTML = `<span class="mark">!</span><span class="body">${esc(message)}${extra}</span>`;
  box.hidden = false;
}

async function doLogin() {
  const email = $("#loginEmail").value.trim();
  const password = $("#loginPassword").value;
  clearLoginError();
  if (!email || !password) {
    showLoginError("请填写邮箱和密码。");
    (!email ? $("#loginEmail") : $("#loginPassword")).focus();
    return;
  }
  const btn = $("#doLogin");
  btn.disabled = true;
  btn.textContent = "正在登录…";
  try {
    const data = await api("/api/login", { method: "POST", body: { domain: onboardingDomain, email, password } });
    const boot = data.state || (await api("/api/state"));
    if (!boot.loggedIn) {
      throw Object.assign(new Error("登录没有成功，请确认账号密码，或换一条线路再试。"), { kind: "auth" });
    }
    $("#loginPassword").value = "";
    finishLogin(boot);
  } catch (err) {
    showLoginError(err.message, err.detail);
    toast(err.message, "err");
    const field = err.kind === "auth" ? $("#loginPassword") : null;
    if (field) { field.focus(); field.select(); }
  } finally {
    btn.textContent = "登录";
    btn.disabled = false;
  }
}

function finishLogin(boot) {
  viewCache.clear();
  applyState(boot);
  $("#onboarding").hidden = true;
  state.view = "search";
  state.query = "";
  $$("#nav .nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === "search"));
  renderView();
  toast("登录成功，开始找书吧。", "ok");
}

/* --------------------------------------------------------------- settings */
function renderSettings() {
  $("#pager").hidden = true;
  const prefs = state.boot?.prefs || {};
  const profile = state.boot?.profile || {};
  const downloads = state.boot?.downloadDir || "";
  const version = state.boot?.app?.version || "";
  $("#viewBody").innerHTML = `
    <div class="settings">
      <section class="section">
        <h3>下载</h3>
        <p class="sub">所有下载都会保存到这个文件夹，可在下载队列里直接打开。</p>
        <div class="field">
          <label>下载到</label>
          <input class="input" id="dlDir" value="${esc(downloads)}" />
          <button class="btn btn-ghost small" id="pickDir">浏览…</button>
        </div>
        <div class="field">
          <label>默认格式</label>
          <div class="formats" id="fmtPicker">
            ${(state.boot?.options?.extensions || []).map((ext) => `<button class="chip ${(prefs.ext || []).includes(ext) ? "is-on" : ""}" data-fmt="${esc(ext)}">${esc(ext.toUpperCase())}</button>`).join("")}
          </div>
        </div>
        <div class="field">
          <label>下载后</label>
          <div class="formats">
            <label class="check" style="display:flex;align-items:center;gap:6px;font-size:12px;color:var(--ink-2)">
              <input type="checkbox" id="prefWeread" ${prefs.weread ? "checked" : ""}/> 自动导入微信读书
            </label>
          </div>
        </div>
      </section>

      <section class="section">
        <h3>网络</h3>
        <p class="sub">线路是访问 Z-Library 的入口地址。下载失败、页面打不开时，换一条线路通常就能解决。</p>
        <div class="field">
          <label>当前线路</label>
          <span class="unit"><span class="state-pill is-on"><span class="pip"></span><b id="currentLine">${esc(lineHost(prefs.domain || "")) || "未选择"}</b></span></span>
          <button class="btn btn-ghost small" id="autoLine">自动选择最快</button>
          <button class="btn btn-ghost small" id="testLines">测试全部</button>
        </div>
        <div class="line-list" id="lineList"><div class="hint">正在读取线路…</div></div>
        <div class="line-add">
          <input class="input" id="lineInput" placeholder="手动添加线路，例如 https://zlib.bz" />
          <button class="btn btn-ghost small" id="lineAdd">添加并测试</button>
        </div>
        <div class="line-note" id="lineNote" hidden></div>
        <div class="field" style="margin-top:14px">
          <label>代理</label>
          <input class="input" id="prefProxy" value="${esc(prefs.proxy || "")}" placeholder="例如 http://127.0.0.1:7890" />
        </div>
      </section>

      <section class="section">
        <h3>账号</h3>
        <p class="sub">${state.boot?.loggedIn ? esc(profile.email || profile.name || "已登录") : "尚未登录"}</p>
        <div class="field">
          <label>今日额度</label>
          <span class="unit">${profile.quota_known === false ? "未知" : `已用 ${profile.daily_amount || 0} / 共 ${profile.daily_allowed || 0} 本`}</span>
        </div>
        <div class="field">
          <label>微信读书</label>
          <span class="unit">
            <span class="state-pill ${state.boot?.weread ? "is-on" : ""}"><span class="pip"></span>${state.boot?.weread ? esc(state.boot.weread) : "未登录"}</span>
          </span>
          <button class="btn btn-ghost small" id="wereadLogin">${state.boot?.weread ? "重新扫码" : "扫码登录"}</button>
          ${state.boot?.weread ? `<button class="btn btn-ghost small" id="wereadImport">导入本地书籍</button>` : ""}
          ${state.boot?.weread ? `<button class="btn btn-ghost small" id="wereadLogout">退出</button>` : ""}
        </div>
        <div class="settings-foot">
          <button class="btn btn-ghost" id="logoutBtn">退出登录</button>
        </div>
      </section>

      <section class="section">
        <h3>关于</h3>
        <p class="sub">书阁 ${esc(state.boot?.app?.appVersion || "")}，内核 zlib ${esc(version)}。请遵守所在地区版权法规，仅下载你有权获取的内容。</p>
      </section>
    </div>`;

  $("#pickDir").addEventListener("click", async () => {
    try {
      const data = await api("/api/pick-folder", { method: "POST", body: { initial: $("#dlDir").value } });
      if (!data.path) return;
      $("#dlDir").value = data.path;
      await saveSettings({ download_dir: data.path.trim() }, true);
      toast("下载位置已保存", "ok");
    } catch (err) { toast(err.message, "err"); }
  });

  $$("#fmtPicker .chip").forEach((chip) => chip.addEventListener("click", () => {
    chip.classList.toggle("is-on");
    saveSettings({ ext: $$("#fmtPicker .chip.is-on").map((item) => item.dataset.fmt) });
  }));

  $("#prefWeread").addEventListener("change", (event) => {
    saveSettings({ weread: event.target.checked });
  });

  $("#wereadLogin").addEventListener("click", openWeread);
  const wereadImport = $("#wereadImport");
  if (wereadImport) {
    wereadImport.addEventListener("click", async () => {
      try {
        const picked = await api("/api/pick-file", { method: "POST", body: { kind: "ebook" } });
        if (!picked.path) return;
        wereadImport.disabled = true;
        wereadImport.textContent = "导入中…";
        const data = await api("/api/weread/import", { method: "POST", body: { path: picked.path } });
        toast(data.message || "已导入微信读书。", "ok");
      } catch (err) {
        toast(err.message, "err");
      } finally {
        wereadImport.disabled = false;
        wereadImport.textContent = "导入本地书籍";
      }
    });
  }
  const wereadLogout = $("#wereadLogout");
  if (wereadLogout) {
    wereadLogout.addEventListener("click", async () => {
      try {
        await api("/api/weread/logout", { method: "POST", body: {} });
        state.boot = await api("/api/state?refresh=1");
        applyState(state.boot);
        renderSettings();
        toast("已退出微信读书。", "ok");
      } catch (err) { toast(err.message, "err"); }
    });
  }

  bindSettingField("dlDir", "download_dir");
  bindSettingField("prefProxy", "proxy");

  $("#autoLine").addEventListener("click", () => autoLine("settings"));
  $("#testLines").addEventListener("click", () => scanLines("settings"));
  $("#lineAdd").addEventListener("click", () => addLine("lineInput", "settings"));
  $("#lineInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); addLine("lineInput", "settings"); }
  });
  loadLines();

  $("#logoutBtn").addEventListener("click", async () => {
    try {
      await api("/api/logout", { method: "POST", body: {} });
      state.boot = await api("/api/state");
      applyState(state.boot);
      openOnboarding();
    } catch (err) { toast(err.message, "err"); }
  });
}

function bindSettingField(id, key) {
  const field = $("#" + id);
  if (!field) return;
  const commit = () => saveSettings({ [key]: field.value.trim() });
  field.addEventListener("change", commit);
  field.addEventListener("blur", commit);
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { commit(); field.blur(); }
  });
}

let saveTimer = null;
let pendingPatch = {};

function saveSettings(patch, immediate = false) {
  if (patch && typeof patch === "object" && !(patch instanceof Event)) {
    Object.assign(pendingPatch, patch);
  }
  clearTimeout(saveTimer);
  if (immediate) return flushSettings();
  saveTimer = setTimeout(flushSettings, 300);
  return Promise.resolve();
}

async function flushSettings() {
  clearTimeout(saveTimer);
  const patch = pendingPatch;
  pendingPatch = {};
  if (!Object.keys(patch).length) return;
  try {
    const data = await api("/api/settings", { method: "POST", body: { patch } });
    state.boot = data.state;
    state.domain = data.state.prefs?.domain || "";
    if ("domain" in patch || "proxy" in patch) viewCache.clear();
    if ("ext" in patch) {
      state.filters.ext = (data.state.prefs?.ext || []).slice();
      renderExtChips();
    }
  } catch (err) {
    toast("设置没能保存：" + err.message, "err");
  }
}

/* ---------------------------------------------------------- we-read login */
let wereadTimer = null;
let wereadSig = "";

function qrSvg(rows) {
  const height = rows.length;
  const width = Math.max(...rows.map((row) => row.length));
  const cells = [];
  for (let y = 0; y < rows.length; y++) {
    const row = rows[y];
    for (let x = 0; x < row.length; x++) {
      if (row[x] === "1") cells.push(`<rect x="${x}" y="${y}" width="1" height="1"/>`);
    }
  }
  // Integer pixels per module: fractional scaling blurs modules into each other.
  const scale = Math.max(3, Math.floor(258 / Math.max(width, height)));
  return `<svg viewBox="0 0 ${width} ${height}" width="${width * scale}" height="${height * scale}"
      style="width:${width * scale}px;height:${height * scale}px;stroke:none"
      shape-rendering="crispEdges" preserveAspectRatio="xMidYMid meet">
      <rect width="${width}" height="${height}" fill="#ffffff"/>
      <g fill="#15130f">${cells.join("")}</g>
    </svg>`;
}

function setWereadStatus(text, kind) {
  const el = $("#wereadStatus");
  el.textContent = text;
  el.className = "qr-status" + (kind ? " is-" + kind : "");
}

function openWeread() {
  if (!state.boot?.loggedIn) { toast("请先登录 Z-Library 账号。", "err"); return; }
  $("#wereadModal").hidden = false;
  $("#wereadQr").innerHTML = `<div class="qr-spinner"></div>`;
  wereadSig = "";
  setWereadStatus("正在获取二维码…");
  startWeread(false);
}

async function startWeread(restart) {
  clearInterval(wereadTimer);
  try {
    const data = await api("/api/weread/login", { method: "POST", body: { restart } });
    applyWeread(data);
    wereadTimer = setInterval(pollWeread, 1400);
  } catch (err) {
    setWereadStatus(err.message, "err");
    $("#wereadQr").innerHTML = `<div class="hint">没能获取二维码</div>`;
  }
}

async function pollWeread() {
  let data;
  try {
    data = await api("/api/weread/login");
  } catch (_) {
    return;
  }
  applyWeread(data);
}

function applyWeread(data) {
  if (!data) return;
  const rows = data.qr?.rows || [];
  if (rows.length) {
    const signature = rows.length + "x" + rows[0].length;
    if (signature !== wereadSig) {
      $("#wereadQr").innerHTML = qrSvg(rows);
      wereadSig = signature;
    }
  }

  if (data.state === "waiting") {
    setWereadStatus("请用手机微信扫描二维码");
  } else if (data.state === "scanned") {
    setWereadStatus("已扫码，请在手机上确认登录", "ok");
  } else if (data.state === "starting") {
    setWereadStatus("正在获取二维码…");
  } else if (data.state === "done") {
    clearInterval(wereadTimer);
    setWereadStatus("登录成功", "ok");
    closeWeread();
    api("/api/state?refresh=1").then((boot) => {
      applyState(boot);
      if (state.view === "settings") renderSettings();
    }).catch(() => {});
    toast(`微信读书已登录${data.account ? "：" + data.account : ""}`, "ok");
  } else if (data.state === "failed") {
    clearInterval(wereadTimer);
    setWereadStatus(data.error || "登录失败，请刷新二维码重试。", "err");
    $("#wereadQr").innerHTML = `<div class="hint">二维码已失效</div>`;
    wereadSig = "";
  }
}

function closeWeread(cancel = true) {
  clearInterval(wereadTimer);
  wereadTimer = null;
  $("#wereadModal").hidden = true;
  if (cancel) api("/api/weread/cancel", { method: "POST", body: {} }).catch(() => {});
}

/* ------------------------------------------------------------------- init */
bindOnboarding();
$("#wereadClose").addEventListener("click", () => closeWeread(true));
$("#wereadRefresh").addEventListener("click", () => {
  $("#wereadQr").innerHTML = `<div class="qr-spinner"></div>`;
  wereadSig = "";
  setWereadStatus("正在获取二维码…");
  startWeread(true);
});
boot();
