/* 书阁 · 手机端应用
 *
 * 只做三件事：搜索 → 下载 → 打开。
 * 页面结构由字符串模板生成，事件统一委托到 document，所有可变成分都经过 esc()。
 */
(function () {
  "use strict";

  var B = window.ShugeBridge;
  var api = B.api;

  /* ------------------------------------------------------------------ 工具 */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(v) {
    return String(v === undefined || v === null ? "" : v).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function enc(v) { return encodeURIComponent(v === undefined || v === null ? "" : String(v)); }
  function firstChar(s) { var t = String(s || "").trim(); return t ? t.charAt(0) : "书"; }

  var ICON = {
    close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    chevron: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>',
    check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    search: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.8-3.8"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13"/><path d="M12 5.5l6.5 6.5-6.5 6.5"/></svg>',
    clear: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M9.2 9.2l5.6 5.6M14.8 9.2l-5.6 5.6"/></svg>',
    eye: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/></svg>',
    eyeOff: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4l16 16"/><path d="M9.8 6.2A9.9 9.9 0 0 1 12 5.8c6 0 9.5 6.2 9.5 6.2a17 17 0 0 1-3.3 4.1"/><path d="M6.3 8.1A17 17 0 0 0 2.5 12s3.5 6.2 9.5 6.2c1.2 0 2.3-.2 3.3-.6"/><path d="M10 10a2.8 2.8 0 0 0 4 4"/></svg>',
    alert: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.4v.2"/></svg>',
    cloud: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 18h10a4 4 0 0 0 .6-8A5.5 5.5 0 0 0 7 9.4 4.3 4.3 0 0 0 7 18z"/><path d="M12 11v5"/><path d="M9.5 13.5L12 11l2.5 2.5"/></svg>',
    wifi: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 9.5a13 13 0 0 1 17 0"/><path d="M6.5 13a8.5 8.5 0 0 1 11 0"/><path d="M9.5 16.4a4 4 0 0 1 5 0"/><path d="M12 19.6v.2"/></svg>',
    folder: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.2h7a2 2 0 0 1 2 2v7.8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg>',
    info: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.6v.2"/></svg>',
    star: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.6l2.6 5.3 5.9.8-4.3 4.1 1 5.8-5.2-2.8-5.2 2.8 1-5.8L3.5 9.7l5.9-.8z"/></svg>',
    book: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h6a3 3 0 0 1 3 3V20a2.4 2.4 0 0 0-2.4-2.4H5z"/><path d="M19 4.5h-5V20h5z" opacity=".35"/></svg>',
    logout: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 5H6.5A1.5 1.5 0 0 0 5 6.5v11A1.5 1.5 0 0 0 6.5 19H10"/><path d="M14 8l4 4-4 4"/><path d="M18 12H9.5"/></svg>'
  };

  /* ------------------------------------------------------------------ 状态 */
  var S = {
    boot: null,
    bootError: "",
    needLogin: false,
    tab: "search",

    domain: "",
    lines: null,
    lineBusy: false,      // 正在测试全部 / 自动选线 / 添加
    lineError: "",

    authBusy: false,
    authEmail: "",

    query: "",
    searchedQuery: "",
    books: [],
    bookMap: {},
    page: 1,
    totalPages: 1,
    searching: false,
    loadingMore: false,
    moreError: "",
    searched: false,
    searchError: "",
    searchDetail: "",
    searchSeq: 0,
    searchScroll: 0,

    jobs: [],
    jobsKey: "",
    jobsTimer: null,

    sheet: null,          // { kind: "book" | "lines", context: "me" | "auth" }
    sheetBook: null,

    recent: loadRecent()
  };

  /* -------------------------------------------------------------- 本地记录 */
  var RECENT_KEY = "shuge.recent";
  function loadRecent() {
    try {
      var raw = window.localStorage.getItem(RECENT_KEY);
      var list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list.slice(0, 6) : [];
    } catch (e) { return []; }
  }
  function addRecent(q) {
    q = String(q || "").trim();
    if (!q) return;
    S.recent = [q].concat(S.recent.filter(function (x) { return x !== q; })).slice(0, 6);
    try { window.localStorage.setItem(RECENT_KEY, JSON.stringify(S.recent)); } catch (e) { /* 无痕模式 */ }
  }

  /* ------------------------------------------------------------------ 提示 */
  var toastTimer = null;
  function toast(msg, kind, sticky) {
    var el = $("#toast");
    if (!el || !msg) return;
    el.textContent = msg;
    el.className = "toast" + (kind === "err" ? " is-err" : kind === "ok" ? " is-ok" : "");
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.add("is-out");
      setTimeout(function () { el.hidden = true; el.classList.remove("is-out"); }, 220);
    }, sticky ? 5200 : 2600);
  }
  window.toast = toast;

  /* -------------------------------------------------------------- 格式化 */
  function hostOf(domain) {
    return String(domain || "").replace(/^https?:\/\//i, "").replace(/\/.*$/, "");
  }
  function dirShort(path) {
    var parts = String(path || "").replace(/\\/g, "/").split("/").filter(Boolean);
    return parts.slice(-2).join("/") || String(path || "");
  }
  function authorLine(book) {
    var list = book && book.authors;
    if (Array.isArray(list) && list.length) return list.join(" / ");
    if (typeof list === "string" && list) return list;
    return "佚名";
  }
  function extOf(book) { return String((book && book.extension) || "").toLowerCase(); }
  var LANGS = {
    chinese: "中文", english: "英文", japanese: "日文", korean: "韩文", french: "法文",
    german: "德文", spanish: "西班牙文", russian: "俄文", italian: "意大利文",
    portuguese: "葡萄牙文", other: "其他"
  };
  function langLabel(code) {
    var key = String(code || "").trim().toLowerCase();
    return LANGS[key] || code || "";
  }
  function sizeText(job) {
    var n = Number(job.size || 0);
    if (!n) return "";
    if (n > 1048576) return (n / 1048576).toFixed(1) + " MB";
    return Math.max(1, Math.round(n / 1024)) + " KB";
  }
  function timeAgo(ts) {
    if (!ts) return "";
    var diff = Date.now() / 1000 - Number(ts);
    if (diff < 60) return "刚刚";
    if (diff < 3600) return Math.floor(diff / 60) + " 分钟前";
    if (diff < 86400) return Math.floor(diff / 3600) + " 小时前";
    if (diff < 86400 * 7) return Math.floor(diff / 86400) + " 天前";
    var d = new Date(Number(ts) * 1000);
    return (d.getMonth() + 1) + " 月 " + d.getDate() + " 日";
  }

  /* ------------------------------------------------------------------ 封面 */
  function coverQuery(book) {
    return "u=" + enc(book.cover || "") + "&ref=" + enc(book.id || "");
  }
  function coverSrc(book) {
    if (!book || !book.cover) return "";
    if (String(book.cover).indexOf("/demo/") === 0) return book.cover;
    return "/api/cover?" + coverQuery(book);
  }
  function coverHtml(book, withLazy) {
    var src = coverSrc(book);
    var cls = "cover" + (src ? "" : " no-cover");
    var img = src
      ? '<img data-cover src="' + esc(src) + '" data-q="' + esc(coverQuery(book)) + '" alt=""' +
        (withLazy ? ' loading="lazy"' : "") + ">"
      : "";
    return '<div class="' + cls + '" data-initial="' + esc(firstChar(book && book.name)) + '">' + img + "</div>";
  }
  function fallbackCover(img) {
    if (img && img.parentElement) img.parentElement.classList.add("no-cover");
  }
  /* WebView 偶尔不把 file:///api/cover 交给原生拦截，图片就一直空着：
     等一会儿还没出来，改走接口取字节画成 data URI。 */
  function rescueCover(img) {
    if (img.dataset.rescuing) return;
    img.dataset.rescuing = "1";
    var q = img.dataset.q || "";
    if (!q) { fallbackCover(img); return; }
    api("/api/cover-b64?" + q, { timeout: 20000 }).then(function (data) {
      if (data && data.data) img.src = "data:image/jpeg;base64," + data.data;
      else fallbackCover(img);
    }).catch(function () { fallbackCover(img); });
  }
  function hookCovers(root) {
    $$("img[data-cover]", root).forEach(function (img) {
      if (img.dataset.hooked) return;
      img.dataset.hooked = "1";
      img.addEventListener("error", function () { rescueCover(img); });
      setTimeout(function () {
        if (!img.complete || img.naturalWidth === 0) rescueCover(img);
      }, 3000);
    });
  }

  /* ------------------------------------------------------------ 任务与按钮 */
  function hasRunning() {
    return S.jobs.some(function (j) { return j.status === "running" || j.status === "queued"; });
  }
  function jobFor(bookId) {
    var running = null, latest = null;
    for (var i = 0; i < S.jobs.length; i++) {
      var j = S.jobs[i];
      if (j.book_id !== bookId) continue;
      if (j.status === "running" || j.status === "queued") { running = j; continue; }
      if (!latest || (j.finished || j.created || 0) >= (latest.finished || latest.created || 0)) latest = j;
    }
    return running || latest;
  }
  function jobStatusText(job) {
    if (job.status === "running") {
      if (job.percent === null || job.percent === undefined) return job.note || "正在下载";
      var mb = job.mb_total ? job.mb_done + " / " + job.mb_total + " MB" : "";
      return Math.round(job.percent) + "%" + (mb ? " · " + mb : "");
    }
    if (job.status === "queued") return "排队中";
    if (job.status === "done") {
      var t = timeAgo(job.finished);
      return "已完成" + (job.size ? " · " + job.size : "") + (t ? " · " + t : "");
    }
    if (job.status === "failed") return job.error || "下载失败";
    if (job.status === "canceled") return "已取消";
    return job.note || job.status;
  }
  /* 同一个 book 在列表、详情弹层里可能有多个按钮，统一按任务状态刷新 */
  function refreshDlButtons() {
    $$('[data-act="dl"]').forEach(function (btn) {
      var job = jobFor(btn.dataset.id);
      var state = "idle", label = btn.dataset.idle || "下载", pct = 0;
      if (job) {
        if (job.status === "running" || job.status === "queued") {
          state = job.status;
          pct = Math.max(0, Math.min(100, Number(job.percent) || 0));
          label = job.status === "queued" ? "等待" : (btn.dataset.run || "") + Math.round(pct) + "%";
        } else if (job.status === "done") {
          state = "done"; label = btn.dataset.done || "打开";
        } else if (job.status === "failed") {
          state = "failed"; label = btn.dataset.failed || "重试";
        }
      }
      btn.dataset.state = state;
      btn.setAttribute("aria-busy", state === "running" || state === "queued" ? "true" : "false");
      var span = btn.querySelector("span");
      if (span) span.textContent = label;
      var fill = btn.querySelector(".fill");
      if (fill) fill.style.width = state === "running" ? pct + "%" : "0";
    });
  }

  /* ------------------------------------------------------------------ 轮询 */
  function ensurePoll() {
    if (S.jobsTimer) return;
    S.jobsTimer = setTimeout(pollJobs, 500);
  }
  function pollJobs() {
    S.jobsTimer = null;
    api("/api/jobs", { timeout: 20000 }).then(function (res) {
      S.jobs = (res && res.jobs) || [];
      afterJobs();
      if (hasRunning()) ensurePoll();
    }).catch(function () {
      if (hasRunning() || S.tab === "downloads") ensurePoll();
    });
  }
  function afterJobs() {
    refreshDlButtons();
    syncJobsDom();
    updateTabDot();
  }
  function updateTabDot() {
    var dot = $("#tabDot");
    if (dot) dot.hidden = !hasRunning();
  }

  /* ================================================================ 搜索页 */
  function searchHtml() {
    return (
      '<div class="page">' +
        '<header class="page-head">' +
          '<div class="brand" id="brand"' + (S.searched ? " hidden" : "") + ">书阁</div>" +
          '<form class="searchbar" id="searchForm" role="search">' +
            ICON.search +
            '<input id="q" type="search" enterkeyhint="search" placeholder="搜索书名、作者或 ISBN"' +
              ' value="' + esc(S.query) + '" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="搜索书名" />' +
            '<button type="button" class="icon-btn" id="qClear" aria-label="清空"' + (S.query ? "" : " hidden") + ">" + ICON.clear + "</button>" +
            '<button type="submit" class="icon-btn is-go" aria-label="搜索">' + ICON.arrow + "</button>" +
          "</form>" +
        "</header>" +
        '<div class="scroll" id="searchBody"></div>' +
      "</div>"
    );
  }

  function paintSearchBody(keepScroll) {
    var box = $("#searchBody");
    if (!box) return;
    var y = keepScroll && S.searchScroll ? S.searchScroll : 0;
    if (!S.books.length) S.bookMap = {};
    box.innerHTML = searchBodyHtml();
    hookCovers(box);
    hookMore();
    refreshDlButtons();
    var brand = $("#brand");
    if (brand) brand.hidden = !!S.searched;
    box.classList.toggle("is-welcome", !S.books.length && !S.searching && !S.searchError && !S.searched);
    box.classList.toggle("is-center", !S.books.length && !S.searching && (!!S.searchError || S.searched));
    if (keepScroll && y) box.scrollTop = y;
  }

  var SUGGESTIONS = ["三体", "活着", "百年孤独", "人类简史", "小王子", "围城", "明朝那些事儿", "月亮与六便士"];

  function searchBodyHtml() {
    if (S.searching) return skeletonHtml(6);
    if (S.searchError) return noticeHtml(ICON.wifi, "搜索没有成功", S.searchError, "重试", 'data-act="retry-search"');
    if (S.searched && !S.books.length) {
      return noticeHtml(ICON.search, "没有找到「" + esc(S.searchedQuery) + "」",
        "换一个关键词试试：书名少打几个字，或者只填作者名。", "再试一次", 'data-act="focus-search"');
    }
    if (S.books.length) return resultsHtml();
    return welcomeHtml();
  }

  function welcomeHtml() {
    var recent = S.recent.length
      ? '<p class="chips-label">最近搜索</p><div class="chips">' +
        S.recent.map(function (w) { return '<button class="chip chip-ghost" type="button" data-act="suggest" data-q="' + esc(w) + '">' + esc(w) + "</button>"; }).join("") +
        "</div>"
      : "";
    return (
      '<section class="welcome">' +
        "<h2>今天想读点什么？</h2>" +
        "<p>输入书名、作者或 ISBN，找到就可以直接下载。</p>" +
        recent +
        '<p class="chips-label">大家都在找</p>' +
        '<div class="chips">' +
          SUGGESTIONS.map(function (w) { return '<button class="chip" type="button" data-act="suggest" data-q="' + esc(w) + '">' + esc(w) + "</button>"; }).join("") +
        "</div>" +
      "</section>"
    );
  }

  function skeletonHtml(n) {
    var rows = "";
    for (var i = 0; i < n; i++) {
      rows += '<div class="sk-row"><div class="sk sk-cover"></div><div class="sk-lines"><div class="sk"></div><div class="sk"></div><div class="sk"></div></div><div class="sk sk-btn"></div></div>';
    }
    return '<div class="list" aria-busy="true" aria-label="正在搜索">' + rows + "</div>";
  }

  function noticeHtml(icon, title, text, actionLabel, actionAttr) {
    return (
      '<div class="notice">' + icon +
        "<h3>" + title + "</h3>" +
        "<p>" + text + "</p>" +
        (actionLabel ? '<button class="btn btn-ghost" type="button" ' + actionAttr + ">" + actionLabel + "</button>" : "") +
      "</div>"
    );
  }

  function metaBits(book) {
    var bits = [];
    if (extOf(book)) bits.push('<span class="tag">' + esc(extOf(book)) + "</span>");
    if (book.year) bits.push(esc(book.year));
    if (book.size) bits.push(esc(book.size));
    if (book.rating) bits.push("★ " + esc(book.rating));
    return bits.join("<i></i>");
  }

  function bookRow(book) {
    return (
      '<article class="book">' +
        '<button class="book-hit" type="button" data-act="open-book" data-id="' + esc(book.id) + '" aria-label="查看《' + esc(book.name || "未命名") + "\">" +
          coverHtml(book, true) +
          '<span class="book-main">' +
            '<span class="book-title">' + esc(book.name || "未命名") + "</span>" +
            '<span class="book-author">' + esc(authorLine(book)) + "</span>" +
            '<span class="book-meta">' + metaBits(book) + "</span>" +
          "</span>" +
        "</button>" +
        '<button class="dl" type="button" data-act="dl" data-id="' + esc(book.id) + '" data-idle="下载" data-done="打开" data-failed="重试" aria-label="下载《' + esc(book.name || "未命名") + "\">" +
          '<i class="fill"></i><span>下载</span>' +
        "</button>" +
      "</article>"
    );
  }

  function resultLineHtml() {
    var many = S.totalPages > 1;
    var done = S.page >= S.totalPages;
    return (
      '<span>共 <b>' + S.books.length + "</b> 本" + (many && !done ? "，往下滑还有" : "") + "</span>" +
      (many ? "<span>第 " + S.page + " / " + S.totalPages + " 页</span>" : "")
    );
  }

  function updateResultLine() {
    var el = $("#resultLine");
    if (el) el.innerHTML = resultLineHtml();
  }

  function resultsHtml() {
    S.bookMap = {};
    S.books.forEach(function (b) { S.bookMap[b.id] = b; });
    var many = S.totalPages > 1;
    return (
      '<div class="result-line" id="resultLine">' + resultLineHtml() + "</div>" +
      '<div class="list" id="bookList">' + S.books.map(bookRow).join("") + "</div>" +
      (many ? '<div class="more" id="moreSentinel">' + moreText() + "</div>" : "")
    );
  }

  function moreText() {
    if (S.moreError) return "加载失败 · 点击重试";
    if (S.loadingMore) return '<span class="spinner"></span>正在加载';
    if (S.page >= S.totalPages) return "没有更多了";
    return "继续加载";
  }

  function updateMore() {
    var el = $("#moreSentinel");
    if (!el) return;
    el.innerHTML = moreText();
    if (!S.io) hookMore();
  }

  function hookMore() {
    var sentinel = $("#moreSentinel");
    if (!sentinel) return;
    if (S.io) { S.io.disconnect(); S.io = null; }
    if (!("IntersectionObserver" in window)) { sentinel.addEventListener("click", loadMore); return; }
    S.io = new IntersectionObserver(function (entries) {
      if (entries.some(function (e) { return e.isIntersecting; })) loadMore();
    }, { root: $("#searchBody"), rootMargin: "360px 0px" });
    S.io.observe(sentinel);
  }

  function bindSearch() {
    var form = $("#searchForm");
    var input = $("#q");
    if (!form || !input) return;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var q = input.value.trim();
      if (!q) { input.focus(); return; }
      doSearch(q);
    });
    input.addEventListener("input", function () {
      S.query = input.value;
      var clear = $("#qClear");
      if (clear) clear.hidden = !input.value;
    });
    var clear = $("#qClear");
    if (clear) clear.addEventListener("click", function () {
      input.value = "";
      S.query = "";
      clear.hidden = true;
      S.searched = false; S.searchedQuery = ""; S.books = []; S.searchError = ""; S.page = 1; S.totalPages = 1;
      S.searchSeq++;
      paintSearchBody();
      input.focus();
    });
    var body = $("#searchBody");
    if (body) {
      var raf = 0;
      body.addEventListener("scroll", function () {
        if (raf) return;
        raf = requestAnimationFrame(function () { raf = 0; S.searchScroll = body.scrollTop; });
      }, { passive: true });
    }
  }

  function doSearch(raw) {
    var q = String(raw || "").trim();
    if (!q) return;
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    S.query = q;
    S.searchedQuery = q;
    var input = $("#q");
    if (input) { input.value = q; var c = $("#qClear"); if (c) c.hidden = false; }
    addRecent(q);

    S.searchSeq++;
    var seq = S.searchSeq;
    S.searched = true;
    S.searching = true;
    S.loadingMore = false;
    S.moreError = "";
    S.searchError = "";
    S.searchDetail = "";
    S.books = [];
    S.page = 1;
    S.totalPages = 1;
    paintSearchBody();

    api("/api/search?q=" + enc(q) + "&page=1&count=30", { timeout: 120000 }).then(function (data) {
      if (seq !== S.searchSeq) return;
      S.searching = false;
      S.books = (data && data.books) || [];
      S.totalPages = Math.max(1, (data && data.total_pages) || 1);
      S.page = 1;
      paintSearchBody();
      var body = $("#searchBody");
      if (body) body.scrollTop = 0;
    }).catch(function (err) {
      if (seq !== S.searchSeq) return;
      S.searching = false;
      S.searchError = err.message || "搜索失败";
      S.searchDetail = err.detail || "";
      paintSearchBody();
    });
  }

  function loadMore() {
    if (S.loadingMore || S.searching || S.searchError || S.page >= S.totalPages) return;
    if (!S.books.length) return;
    var seq = S.searchSeq;
    S.loadingMore = true;
    S.moreError = "";
    updateMore();
    api("/api/search?q=" + enc(S.searchedQuery) + "&page=" + (S.page + 1) + "&count=30", { timeout: 120000 }).then(function (data) {
      if (seq !== S.searchSeq) return;
      var more = (data && data.books) || [];
      S.loadingMore = false;
      S.books = S.books.concat(more);
      S.page += 1;
      S.totalPages = Math.max(S.page, (data && data.total_pages) || S.totalPages);
      var list = $("#bookList");
      if (list) {
        list.insertAdjacentHTML("beforeend", more.map(bookRow).join(""));
        S.books.forEach(function (b) { S.bookMap[b.id] = b; });
        hookCovers(list);
      } else {
        paintSearchBody();
      }
      refreshDlButtons();
      updateResultLine();
      updateMore();
      if (S.io && $("#moreSentinel")) { S.io.unobserve($("#moreSentinel")); S.io.observe($("#moreSentinel")); }
    }).catch(function (err) {
      if (seq !== S.searchSeq) return;
      S.loadingMore = false;
      S.moreError = err.message || "加载失败";
      updateMore();
    });
  }

  /* ================================================================ 下载页 */
  function sortedJobs() {
    function rank(j) {
      if (j.status === "running" || j.status === "queued") return 0;
      return 1;
    }
    return S.jobs.slice().sort(function (a, b) {
      var ra = rank(a), rb = rank(b);
      if (ra !== rb) return ra - rb;
      return (b.created || 0) - (a.created || 0);
    });
  }

  function downloadsHtml() {
    var finished = S.jobs.filter(function (j) { return j.status !== "running" && j.status !== "queued"; }).length;
    return (
      '<div class="page">' +
        '<header class="page-head" style="display:flex;align-items:flex-end;justify-content:space-between;gap:12px">' +
          "<div>" +
            '<h1 class="page-title">下载</h1>' +
            '<p class="page-sub">保存在 ' + esc(dirShort(S.boot && S.boot.downloadDir)) + "</p>" +
          "</div>" +
          (finished ? '<button class="btn-text" type="button" data-act="clear-jobs">清除记录</button>' : "") +
        "</header>" +
        '<div class="scroll" id="jobsBody">' + jobsListHtml() + "</div>" +
      "</div>"
    );
  }

  function jobsListHtml() {
    if (!S.jobs.length) {
      return noticeHtml(ICON.cloud, "还没有下载任务", "在上面搜索一本书，点「下载」就会出现在这里。", "去搜索", 'data-act="go-search"');
    }
    var list = sortedJobs();
    S.jobsKey = list.map(function (j) { return j.id + ":" + j.status; }).join("|");
    return '<div id="jobs" data-key="' + esc(S.jobsKey) + '">' + list.map(jobRow).join("") + "</div>";
  }

  function jobRow(job) {
    var pct = Math.max(0, Math.min(100, Number(job.percent) || 0));
    var running = job.status === "running" || job.status === "queued";
    var actions = "";
    if (running) {
      actions = '<button class="mini mini-ghost" type="button" data-act="cancel-job" data-id="' + esc(job.id) + '">取消</button>';
    } else if (job.status === "done") {
      actions = '<button class="mini mini-primary" type="button" data-act="open-job" data-id="' + esc(job.id) + '">打开</button>';
    } else if (job.status === "failed") {
      actions = '<button class="mini mini-primary" type="button" data-act="retry-job" data-id="' + esc(job.id) + '">重试</button>';
    }
    return (
      '<div class="job is-' + esc(job.status) + '" id="job-' + esc(job.id) + '">' +
        coverHtml({ cover: job.cover, id: job.book_id, name: job.title }) +
        '<div class="job-main">' +
          '<p class="job-title">' + esc(job.title || "未命名") + "</p>" +
          '<p class="job-status">' + esc(jobStatusText(job)) + "</p>" +
          '<div class="bar"><i style="width:' + (running ? pct : 100) + '%"></i></div>' +
        "</div>" +
        '<div class="job-actions">' + actions + "</div>" +
      "</div>"
    );
  }

  function syncJobsDom() {
    var host = $("#jobs");
    if (!host) return;
    var list = sortedJobs();
    var key = list.map(function (j) { return j.id + ":" + j.status; }).join("|");
    if (host.dataset.key !== key) {
      var scroller = host.parentElement;
      var y = scroller ? scroller.scrollTop : 0;
      host.innerHTML = list.map(jobRow).join("");
      host.dataset.key = key;
      if (scroller) scroller.scrollTop = y;
      hookCovers(host);
      return;
    }
    list.forEach(function (job) {
      var node = document.getElementById("job-" + job.id);
      if (!node) return;
      var pct = Math.max(0, Math.min(100, Number(job.percent) || 0));
      var bar = node.querySelector(".bar > i");
      if (bar) bar.style.width = pct + "%";
      var st = node.querySelector(".job-status");
      if (st) st.textContent = jobStatusText(job);
    });
  }

  function openJob(job) {
    if (!job || !job.path) return;
    api("/api/open", { method: "POST", body: { path: job.path } }).catch(function (err) {
      toast(err.message || "打不开这个文件", "err");
    });
  }

  /* ================================================================ 我的页 */
  function quotaHtml(profile) {
    if (!profile || profile.quota_known === false) return "";
    var allowed = Number(profile.daily_allowed || 0);
    var used = Number(profile.daily_amount || 0);
    if (!allowed) return "";
    var left = Math.max(allowed - used, 0);
    var pct = Math.min(100, Math.round((used / allowed) * 100));
    return (
      '<div class="quota">' +
        '<div class="quota-line"><span>今日下载额度</span><span>还可下 <b>' + left + "</b> / " + allowed + " 本</span></div>" +
        '<div class="bar"><i style="width:' + pct + '%"></i></div>' +
      "</div>"
    );
  }

  function meHtml() {
    var boot = S.boot || {};
    var p = boot.profile || {};
    var name = p.name || p.email || "已登录";
    var email = p.email || "";
    var version = (boot.app && boot.app.appVersion) || "1.0";
    var lines = S.lines || {};
    var lineHost = hostOf(S.domain) || "未选择";
    var lineTip = lines.healthy ? "已测 " + lines.healthy + " 条可用" : "点此测试或更换线路";
    return (
      '<div class="page">' +
        '<header class="page-head"><h1 class="page-title">我的</h1></header>' +
        '<div class="scroll">' +
          '<section class="me-card">' +
            '<div class="avatar" aria-hidden="true">' + esc(firstChar(name)) + "</div>" +
            '<div class="me-id"><strong>' + esc(name) + "</strong><span>" + esc(email || "Z-Library 账号") + "</span></div>" +
          "</section>" +
          quotaHtml(p) +
          '<p class="group-label" style="margin-top:20px">设置</p>' +
          '<div class="group">' +
            '<button class="row" type="button" data-act="open-lines">' +
              '<span class="row-ico">' + ICON.wifi + "</span>" +
              '<span class="row-main"><strong>线路</strong><small>' + esc(lineHost) + " · " + esc(lineTip) + "</small></span>" +
              ICON.chevron +
            "</button>" +
            '<div class="row">' +
              '<span class="row-ico">' + ICON.folder + "</span>" +
              '<span class="row-main"><strong>下载位置</strong><small>' + esc((boot.downloadDir || "")) + "</small></span>" +
            "</div>" +
            '<div class="row">' +
              '<span class="row-ico">' + ICON.info + "</span>" +
              '<span class="row-main"><strong>关于书阁</strong><small>版本 ' + esc(version) + " · Android</small></span>" +
            "</div>" +
          "</div>" +
          '<div class="group" style="margin-top:14px">' +
            '<button class="row row-danger" type="button" data-act="logout">' +
              '<span class="row-ico">' + ICON.logout + "</span>" +
              '<span class="row-main"><strong>退出登录</strong><small>清除本机保存的登录凭据</small></span>' +
            "</button>" +
          "</div>" +
          '<p class="me-foot">书阁只做界面，书籍来自你登录的 Z-Library 账号。<br>下载的文件在「' + esc(dirShort(boot.downloadDir)) + "」里，可用文件管理器取走。</p>" +
        "</div>" +
      "</div>"
    );
  }

  /* ================================================================ 登录页 */
  function dotClass(status) {
    return status === "ok" ? "ok" : status === "fail" ? "fail" : "unknown";
  }

  function authHtml() {
    var d = S.domain;
    return (
      '<div class="auth">' +
        '<div class="auth-hero">' +
          '<div class="glyph" aria-hidden="true">书</div>' +
          "<h1>书阁</h1>" +
          "<p>输入书名，找到就下载。</p>" +
        "</div>" +
        '<div class="field">' +
          '<span class="field-label">线路</span>' +
          '<button class="pick" id="authLine" type="button" data-act="open-lines">' +
            '<span class="dot ' + dotClass(S.lines && S.lines.current === d ? "ok" : "") + '"></span>' +
            '<span class="pick-main"><strong>' + esc(d ? hostOf(d) : "自动选择最快线路") + "</strong>" +
            "<small>" + esc(d ? "当前线路 · 点此更换" : "登录前会先测一遍可用线路") + "</small></span>" +
            ICON.chevron +
          "</button>" +
        "</div>" +
        '<form id="loginForm" novalidate>' +
          '<label class="field"><span class="field-label">邮箱</span>' +
            '<span class="input-wrap"><input id="email" type="email" inputmode="email" autocomplete="username" placeholder="name@example.com" value="' + esc(S.authEmail) + '"></span>' +
          "</label>" +
          '<label class="field"><span class="field-label">密码</span>' +
            '<span class="input-wrap"><input id="password" type="password" autocomplete="current-password" placeholder="Z-Library 登录密码">' +
              '<button class="eye" type="button" data-act="toggle-pwd" aria-label="显示密码">' + ICON.eye + "</button>" +
            "</span>" +
          "</label>" +
          '<div class="form-error" id="authError" role="alert" hidden>' + ICON.alert + "<span></span></div>" +
          '<button class="btn btn-primary btn-block" id="loginBtn" type="submit"><span id="loginText">登录</span></button>' +
        "</form>" +
        '<p class="auth-foot">账号只保存在这台手机上。<br>密码仅用于换取一次登录凭据，书阁不会留存。</p>' +
      "</div>"
    );
  }

  function refreshAuthLine() {
    var row = $("#authLine");
    if (!row) return;
    row.querySelector(".dot").className = "dot " + dotClass(S.lines && S.lines.current === S.domain ? "ok" : "");
    row.querySelector("strong").textContent = S.domain ? hostOf(S.domain) : "自动选择最快线路";
    row.querySelector("small").textContent = S.domain ? "当前线路 · 点此更换" : "登录前会先测一遍可用线路";
  }

  function setAuthBusy(busy, text) {
    S.authBusy = busy;
    var btn = $("#loginBtn");
    if (btn) {
      btn.disabled = busy;
      btn.innerHTML = busy ? '<span class="spinner"></span><span id="loginText">' + esc(text || "请稍候…") + "</span>" : '<span id="loginText">登录</span>';
    }
  }
  function showAuthError(msg) {
    var box = $("#authError");
    if (!box) return;
    box.hidden = !msg;
    var span = box.querySelector("span");
    if (span) span.textContent = msg || "";
  }

  function submitLogin(e) {
    if (e) e.preventDefault();
    if (S.authBusy) return;
    var email = ($("#email") && $("#email").value || "").trim();
    var pwd = ($("#password") && $("#password").value) || "";
    if (!email || !pwd) { showAuthError("请填写邮箱和密码。"); return; }
    S.authEmail = email;
    showAuthError("");
    setAuthBusy(true, S.domain ? "登录中…" : "寻找线路…");

    var chain = Promise.resolve();
    if (!S.domain) {
      chain = api("/api/domains/auto", { method: "POST", body: {}, timeout: 90000 }).then(function (payload) {
        S.lines = payload || null;
        var best = payload && payload.current;
        if (!best) throw new Error("没有测到可用线路，请检查网络后重试，或手动添加一条。");
        S.domain = best;
        refreshAuthLine();
        setAuthBusy(true, "登录中…");
      });
    }
    chain.then(function () {
      return api("/api/login", { method: "POST", body: { domain: S.domain, email: email, password: pwd }, timeout: 120000 });
    }).then(function (res) {
      S.boot = (res && res.state) || S.boot || {};
      S.boot.loggedIn = true;
      S.needLogin = false;
      setAuthBusy(false);
      enterApp();
    }).catch(function (err) {
      setAuthBusy(false);
      showAuthError(err.message || "登录失败，请重试。");
    });
  }

  /* ============================================================== 线路弹层 */
  function sourceLabel(src) {
    return src === "custom" ? "自定义" : src === "mirror" ? "自动发现" : "内置";
  }
  function lineStatusText(line) {
    if (line.status === "ok") return (line.ms ? line.ms + " ms" : "可用");
    if (line.status === "fail") return "不可用";
    return "未测试";
  }

  function linesSheetHtml() {
    var payload = S.lines;
    var list = (payload && payload.domains) || [];
    var rows = list.map(function (line) {
      var cur = line.current || line.domain === S.domain;
      var note = line.status === "ok" ? sourceLabel(line.source) : (line.error || sourceLabel(line.source));
      return (
        '<button class="line' + (cur ? " is-current" : "") + '" type="button" data-act="pick-line" data-domain="' + esc(line.domain) + '"' + (cur ? ' aria-current="true"' : "") + ">" +
          '<span class="dot ' + dotClass(line.status) + '"></span>' +
          '<span class="line-main"><strong>' + esc(line.host || hostOf(line.domain)) + "</strong><small>" + esc(note) + "</small></span>" +
          '<span class="state ' + esc(line.status) + '">' + esc(lineStatusText(line)) + "</span>" +
          (cur ? '<span class="check">' + ICON.check + "</span>" : "") +
        "</button>"
      );
    }).join("");

    return (
      '<div class="sheet-head"><h2 class="sheet-title">线路</h2>' +
        '<button class="icon-btn" type="button" data-act="close-sheet" aria-label="关闭">' + ICON.close + "</button></div>" +
      '<div class="line-actions">' +
        '<button class="btn btn-ghost" type="button" data-act="scan-lines"' + (S.lineBusy ? " disabled" : "") + ">测试全部</button>" +
        '<button class="btn btn-primary" type="button" data-act="auto-line"' + (S.lineBusy ? " disabled" : "") + ">自动选最快</button>" +
      "</div>" +
      '<div class="sheet-body">' +
        (S.lineBusy ? '<p class="scan-note"><span class="spinner"></span>正在测试线路，通常几秒到十几秒…</p>' : "") +
        (S.lineError ? '<div class="form-error" role="alert">' + ICON.alert + "<span>" + esc(S.lineError) + "</span></div>" : "") +
        '<div class="line-list">' + (rows || '<p class="scan-note">还没有线路，手动添加一条试试。</p>') + "</div>" +
        '<div class="line-add">' +
          '<input id="lineInput" type="url" inputmode="url" autocomplete="off" placeholder="添加线路，如 https://zlib.bz" aria-label="添加线路" />' +
          '<button class="btn btn-ghost" type="button" data-act="add-line"' + (S.lineBusy ? " disabled" : "") + ">添加</button>" +
        "</div>" +
      "</div>"
    );
  }

  function detailSheetHtml(book) {
    var ext = extOf(book);
    var facts = [];
    if (book.publisher) facts.push(["出版社", book.publisher]);
    if (book.year) facts.push(["出版年份", book.year]);
    if (book.pages) facts.push(["页数", book.pages]);
    if (book.language) facts.push(["语言", langLabel(book.language)]);
    if (ext) facts.push(["格式", ext.toUpperCase()]);
    if (book.size) facts.push(["大小", book.size]);
    if (book.isbn) facts.push(["ISBN", book.isbn]);
    var desc = String(book.description || "").trim();
    var badges =
      (ext ? '<span class="badge badge-accent">' + esc(ext.toUpperCase()) + "</span>" : "") +
      (book.rating ? '<span class="badge">' + ICON.star + esc(book.rating) + "</span>" : "") +
      (book.year ? '<span class="badge">' + esc(book.year) + "</span>" : "") +
      (book.size ? '<span class="badge">' + esc(book.size) + "</span>" : "");
    return (
      '<div class="sheet-head">' +
        '<button class="icon-btn" type="button" data-act="close-sheet" aria-label="关闭">' + ICON.close + "</button>" +
      "</div>" +
      '<div class="sheet-body">' +
        '<div class="detail-top">' +
          coverHtml(book, false) +
          '<div class="detail-info">' +
            "<h2>" + esc(book.name || "未命名") + "</h2>" +
            '<p class="author">' + esc(authorLine(book)) + "</p>" +
            '<div class="badges">' + badges + "</div>" +
          "</div>" +
        "</div>" +
        '<div class="detail-section">' +
          "<h3>简介</h3>" +
          (desc
            ? '<p class="detail-desc is-clamped" id="descText">' + esc(desc) + "</p>" +
              (desc.length > 140 ? '<button class="btn-text detail-more" type="button" data-act="toggle-desc">展开全部</button>' : "")
            : '<p class="detail-desc">这本书没有简介。</p>') +
        "</div>" +
        (facts.length
          ? '<div class="detail-section"><h3>出版信息</h3><dl class="facts">' +
            facts.map(function (f) { return "<dt>" + esc(f[0]) + "</dt><dd>" + esc(f[1]) + "</dd>"; }).join("") +
            "</dl></div>"
          : "") +
      "</div>" +
      '<div class="sheet-foot">' +
        '<button class="btn btn-primary btn-block" type="button" data-act="dl" data-id="' + esc(book.id) + '"' +
          ' data-idle="下载到手机" data-done="打开文件" data-failed="重新下载" data-run="下载中 ">' +
          '<span>下载到手机</span></button>' +
      "</div>"
    );
  }

  function renderSheet() {
    var root = $("#sheetRoot");
    if (!root) return;
    if (!S.sheet) { root.innerHTML = ""; return; }
    var label = S.sheet.kind === "lines" ? "线路" : "书籍详情";
    var body = S.sheet.kind === "lines" ? linesSheetHtml() : detailSheetHtml(S.sheetBook || {});
    root.innerHTML =
      '<div class="sheet" role="dialog" aria-modal="true" aria-label="' + label + '">' +
        '<div class="sheet-scrim" data-act="close-sheet"></div>' +
        '<div class="sheet-card" tabindex="-1">' +
          '<div class="sheet-grip" aria-hidden="true"></div>' +
          body +
        "</div>" +
      "</div>";
    hookCovers(root);
    refreshDlButtons();
  }

  function openBookSheet(book) {
    if (!book) return;
    S.sheet = { kind: "book", context: "main" };
    S.sheetBook = book;
    renderSheet();
  }

  function openLinesSheet(context) {
    S.sheet = { kind: "lines", context: context || "me" };
    S.lineError = "";
    renderSheet();
    loadLines();
  }

  function closeSheet() {
    if (!S.sheet) return;
    S.sheet = null;
    S.sheetBook = null;
    renderSheet();
    if (S.needLogin) { refreshAuthLine(); return; }
    if (S.tab === "me") { S.lines = S.lines; paint(); }
    else refreshDlButtons();
  }

  function loadLines() {
    api("/api/domains", { timeout: 30000 }).then(function (payload) {
      S.lines = payload;
      if (S.sheet && S.sheet.kind === "lines") renderSheet();
      if (S.tab === "me" && !S.sheet) paint();
    }).catch(function (err) {
      S.lineError = err.message || "线路列表加载失败";
      if (S.sheet && S.sheet.kind === "lines") renderSheet();
    });
  }

  function runLineTask(promise, okText) {
    if (S.lineBusy) return;
    S.lineBusy = true;
    S.lineError = "";
    renderSheet();
    promise().then(function (payload) {
      S.lineBusy = false;
      S.lines = payload || S.lines;
      S.domain = (payload && payload.current) || S.domain;
      if (S.boot && S.boot.prefs) S.boot.prefs.domain = S.domain;
      renderSheet();
      if (S.needLogin) refreshAuthLine();
      if (okText) toast(typeof okText === "function" ? okText() : okText, "ok");
    }).catch(function (err) {
      S.lineBusy = false;
      S.lineError = err.message || "操作失败";
      renderSheet();
      if (S.needLogin) refreshAuthLine();
    });
  }

  /* ================================================================ 应用壳 */
  function syncTabbar() {
    $$("#tabbar .tab").forEach(function (btn) {
      var on = btn.dataset.tab === S.tab;
      btn.classList.toggle("is-on", on);
      if (on) btn.setAttribute("aria-current", "page"); else btn.removeAttribute("aria-current");
    });
    var bar = $("#tabbar");
    if (bar) bar.hidden = !(S.boot && !S.needLogin && !S.bootError);
  }

  function paint() {
    var screen = $("#screen");
    if (!screen) return;

    syncTabbar();

    if (S.bootError) {
      screen.innerHTML =
        '<div class="auth" style="justify-content:center;text-align:center">' +
          '<div class="glyph" style="margin:0 auto" aria-hidden="true">书</div>' +
          '<h1 style="margin-top:22px;font-size:20px">未能启动内置组件</h1>' +
          '<p style="color:var(--ink-3);font-size:13.5px;line-height:1.7;margin:10px 0 22px">' + esc(S.bootError) + "</p>" +
          '<button class="btn btn-primary btn-block" type="button" data-act="reload">重新加载</button>' +
        "</div>";
      return;
    }
    if (!S.boot) {
      screen.innerHTML = '<div class="splash"><div class="glyph" aria-hidden="true">书</div><span>正在准备…</span></div>';
      return;
    }
    if (S.needLogin) {
      screen.innerHTML = authHtml();
      var form = $("#loginForm");
      if (form) form.addEventListener("submit", submitLogin);
      return;
    }
    if (S.tab === "downloads") {
      screen.innerHTML = downloadsHtml();
      hookCovers(screen);
      return;
    }
    if (S.tab === "me") {
      screen.innerHTML = meHtml();
      return;
    }
    screen.innerHTML = searchHtml();
    bindSearch();
    paintSearchBody(true);
  }

  function switchTab(tab) {
    if (S.needLogin || !S.boot) return;
    if (S.tab === "search" && tab !== "search") {
      var body = $("#searchBody");
      S.searchScroll = body ? body.scrollTop : 0;
    }
    if (S.tab === tab) {
      var box = (tab === "search" ? $("#searchBody") : null) || $(".scroll");
      if (box) box.scrollTop = 0;
      return;
    }
    S.tab = tab;
    paint();
    if (tab === "downloads") pollJobs();
    if (tab === "search" && S.books.length) { /* 结果还在内存里，已由 paint 渲染 */ }
  }

  function enterApp() {
    S.tab = "search";
    paint();
    pollJobs();
    if (!S.lines) loadLines();
  }

  /* ------------------------------------------------------------ 下载动作 */
  function slimBook(book) {
    return {
      id: book.id,
      name: book.name || "",
      authors: book.authors || [],
      cover: book.cover || "",
      extension: book.extension || "",
      size: book.size || ""
    };
  }

  function startDownload(book) {
    if (!book || !book.id) { toast("这本书缺少下载信息，刷新列表后再试", "err"); return; }
    B.ensureStorage();
    api("/api/download", { method: "POST", body: { book: slimBook(book) } }).then(function (res) {
      if (res && res.job) {
        S.jobs.push(res.job);
        afterJobs();
        ensurePoll();
      }
    }).catch(function (err) {
      toast(err.message || "没能开始下载", "err");
    });
  }

  function onDlClick(id) {
    var job = jobFor(id);
    if (job && (job.status === "running" || job.status === "queued")) {
      if (!S.sheet) switchTab("downloads");
      return;
    }
    if (job && job.status === "done") {
      openJob(job);
      return;
    }
    var book = S.bookMap[id] || (S.sheetBook && S.sheetBook.id === id ? S.sheetBook : null);
    if (!book) { toast("这本书的信息已过期，请重新搜索", "err"); return; }
    startDownload(book);
  }

  /* ------------------------------------------------------------ 事件委托 */
  function onAction(act, el, event) {
    switch (act) {
      case "suggest": {
        var q = el.dataset.q || "";
        var input = $("#q");
        if (input) { input.value = q; var c = $("#qClear"); if (c) c.hidden = false; }
        doSearch(q);
        break;
      }
      case "retry-search":
        doSearch(S.searchedQuery);
        break;
      case "focus-search":
        if ($("#q")) $("#q").focus();
        break;
      case "open-book": {
        var book = S.bookMap[el.dataset.id];
        if (book) openBookSheet(book);
        break;
      }
      case "dl":
        onDlClick(el.dataset.id);
        break;
      case "close-sheet":
        closeSheet();
        break;
      case "toggle-desc": {
        var desc = $("#descText");
        if (desc) {
          var clamped = desc.classList.toggle("is-clamped");
          el.textContent = clamped ? "展开全部" : "收起";
        }
        break;
      }
      case "toggle-pwd": {
        var pwd = $("#password");
        if (pwd) {
          var show = pwd.type === "password";
          pwd.type = show ? "text" : "password";
          el.innerHTML = show ? ICON.eyeOff : ICON.eye;
          el.setAttribute("aria-label", show ? "隐藏密码" : "显示密码");
        }
        break;
      }
      case "open-lines":
        openLinesSheet(S.needLogin ? "auth" : "me");
        break;
      case "pick-line": {
        var domain = el.dataset.domain || "";
        var line = ((S.lines && S.lines.domains) || []).filter(function (l) { return l.domain === domain; })[0];
        if (line && line.status === "fail") { toast("这条线路现在连不上，换一条试试", "err"); return; }
        if (S.lineBusy) return;
        S.lineBusy = true;
        api("/api/domains/select", { method: "POST", body: { domain: domain } }).then(function (payload) {
          S.lineBusy = false;
          S.lines = payload || S.lines;
          S.domain = (payload && payload.current) || domain;
          if (S.boot && S.boot.prefs) S.boot.prefs.domain = S.domain;
          if (S.sheet && S.sheet.context === "auth") { closeSheet(); refreshAuthLine(); }
          else { renderSheet(); paint(); }
          toast("已切换到 " + hostOf(S.domain), "ok");
        }).catch(function (err) {
          S.lineBusy = false;
          S.lineError = err.message || "切换失败";
          renderSheet();
        });
        break;
      }
      case "scan-lines":
        runLineTask(function () { return api("/api/domains/scan", { method: "POST", body: {}, timeout: 90000 }); }, "测试完成");
        break;
      case "auto-line":
        runLineTask(function () { return api("/api/domains/auto", { method: "POST", body: {}, timeout: 90000 }); },
          function () { return "已选最快线路 " + hostOf(S.domain); });
        break;
      case "add-line": {
        var field = $("#lineInput");
        var value = field ? field.value.trim() : "";
        if (!value) { if (field) field.focus(); return; }
        runLineTask(function () { return api("/api/domains/add", { method: "POST", body: { domain: value }, timeout: 60000 }); }, "已添加并测试");
        break;
      }
      case "clear-jobs":
        api("/api/jobs/clear", { method: "POST", body: {} }).then(function () { pollJobs(); }).catch(function (err) { toast(err.message || "操作失败", "err"); });
        break;
      case "cancel-job":
        api("/api/jobs/cancel", { method: "POST", body: { id: el.dataset.id } }).then(function () { ensurePoll(); }).catch(function (err) { toast(err.message || "取消失败", "err"); });
        break;
      case "open-job": {
        var j = S.jobs.filter(function (x) { return x.id === el.dataset.id; })[0];
        openJob(j);
        break;
      }
      case "retry-job": {
        var old = S.jobs.filter(function (x) { return x.id === el.dataset.id; })[0];
        if (old) startDownload({ id: old.book_id, name: old.title, authors: old.authors, cover: old.cover, extension: old.extension, size: old.size });
        break;
      }
      case "go-search":
        switchTab("search");
        break;
      case "logout": {
        api("/api/logout", { method: "POST", body: {} }).then(function () {
          S.boot.loggedIn = false;
          S.needLogin = true;
          S.authEmail = "";
          S.jobs = [];
          closeSheet();
          paint();
          toast("已退出登录");
        }).catch(function (err) { toast(err.message || "退出失败", "err"); });
        break;
      }
      case "reload":
        window.location.reload();
        break;
      default:
        break;
    }
  }

  document.addEventListener("click", function (event) {
    var tabBtn = event.target.closest && event.target.closest("[data-tab]");
    if (tabBtn) { switchTab(tabBtn.dataset.tab); return; }
    var el = event.target.closest && event.target.closest("[data-act]");
    if (!el) return;
    if (el.tagName === "A") event.preventDefault();
    onAction(el.dataset.act, el, event);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && S.sheet) closeSheet();
    var el = event.target;
    if ((event.key === "Enter" || event.key === " ") && el && el.dataset && el.dataset.act === "open-book") {
      event.preventDefault();
      onAction("open-book", el, event);
    }
  });

  /* ---------------------------------------------------------- 系统返回键 */
  window.ShugeGoBack = function () {
    if (S.sheet) { closeSheet(); return true; }
    if (S.boot && !S.needLogin && S.tab !== "search") { switchTab("search"); return true; }
    return false;
  };

  /* ------------------------------------------------------------ 深浅色 */
  function applyTheme() {
    var dark = false;
    try {
      dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    } catch (e) { dark = false; }
    B.setTheme(dark);
  }
  try {
    if (window.matchMedia) {
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      if (mq.addEventListener) mq.addEventListener("change", applyTheme);
      else if (mq.addListener) mq.addListener(applyTheme);
    }
  } catch (e) { /* 老 WebView */ }

  /* ------------------------------------------------------------------ 启动 */
  function boot() {
    applyTheme();
    paint();
    api("/api/state").then(function (state) {
      S.boot = state || {};
      S.domain = (S.boot.prefs && S.boot.prefs.domain) || "";
      S.needLogin = !S.boot.loggedIn || !S.domain;
      paint();
      if (!S.needLogin) {
        pollJobs();
        loadLines();
      }
    }).catch(function (err) {
      S.bootError = (err.message || "无法读取应用状态") + (err.detail ? "\n" + err.detail : "");
      paint();
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
