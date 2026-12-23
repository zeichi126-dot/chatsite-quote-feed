/* Viewer for data/chatsite-quote-feed.json. Linked sites are not fetched. */
(function () {
  var SORTS = [
    { key: "ingested_at", label: "新着順（取り込み順）" },
    { key: "posted_at", label: "引用投稿が新しい順" },
    { key: "impressions", label: "引用ポストのインプ順" },
    { key: "source_impressions", label: "引用元のインプ順" },
    { key: "quoting_accounts", label: "引用垢数が多い順" }
  ];
  var SIGNAL_LABEL = {
    promo_hashtag: "宣伝タグ",
    external_link: "外部リンク",
    repeat_quoter: "複数引用",
    promo_burst: "同時宣伝",
    promo_profile: "宣伝プロフ",
    promo_phrase: "宣伝フレーズ",
    bot_handle_jp: "botハンドル"
  };
  var X_STATUS_URL = /https?:\/\/(?:www\.)?(?:x|twitter)\.com\/[A-Za-z0-9_]+\/status\/\d+(?:\/(?:photo|video)\/\d+)?\/?/gi;
  var HIDDEN_KEY = "chatsite_quote_feed_hidden_v1";
  var TAB_KEY = "chatsite_quote_feed_tab_v1";
  var MEDIA_TABS = [
    { id: "text", label: "テキスト引用" },
    { id: "media", label: "画像引用" }
  ];
  var SELF_MEDIA_URL = /https?:\/\/(?:www\.)?(?:x|twitter)\.com\/[A-Za-z0-9_]+\/status\/(\d+)\/(photo|video)\/\d+/gi;
  var state = {
    quotes: [],
    generatedAt: "",
    quoteCount: 0,
    sourceCount: 0,
    accountCount: 0,
    view: "grouped",
    mediaTab: "text",
    sort: "ingested_at",
    q: "",
    account: "",
    hashtag: "",
    recent: false,
    multiAccount: false,
    sourceStats: {},
    focusSource: "",
    expandedSources: new Set(),
    hiddenQuotes: new Set(),
    hiddenAccounts: new Set(),
    hiddenPanelOpen: false,
    lastHide: null
  };
  var toastNode = null;
  var toastTimer = 0;
  var hiddenPanel = null;

  function el(tag, cls) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    return node;
  }

  function fmtNum(n) {
    var v = Number(n);
    return Number.isFinite(v) ? v.toLocaleString("ja-JP") : "—";
  }

  function fmtWhen(iso) {
    var m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?/.exec(iso || "");
    return m ? m[1] + " " + m[2] : (iso || "—");
  }

  function firstGlyph(text) {
    var chars = Array.from(String(text || "").trim());
    return chars.length ? chars[0] : "?";
  }

  function xHref(url) {
    return /^https:\/\/x\.com\/[A-Za-z0-9_]{1,15}\/status\/\d+$/.test(url || "") ? url : "";
  }

  function httpHref(url) {
    return /^https?:\/\/\S+$/i.test(url || "") ? url : "";
  }

  function cleanDisplayText(text) {
    return String(text || "")
      .replace(X_STATUS_URL, "")
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .replace(/[ \t]{2,}/g, " ")
      .trim();
  }

  function escapeRegExp(text) {
    return String(text || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function cleanQuoteBody(quote) {
    var text = cleanDisplayText(quote.text || "");
    (quote.hashtags || []).forEach(function (tag) {
      if (!tag) return;
      text = text.replace(new RegExp("[#＃]" + escapeRegExp(tag), "g"), "");
    });
    return text.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").replace(/[ \t]{2,}/g, " ").trim();
  }

  function normUrl(url) {
    return String(url || "").replace(/\/+(\?|#|$)/, "$1").replace(/\/$/, "");
  }

  function cleanSourceBody(src) {
    var siteNorms = {};
    (src.sites || []).forEach(function (site) {
      if (site && site.url) siteNorms[normUrl(site.url)] = true;
    });
    var kept = [];
    cleanDisplayText(src.text || "").split("\n").forEach(function (line) {
      var stripped = line.replace(/https?:\/\/\S+/gi, function (raw) {
        var trimmed = raw.replace(/[.,);:!?\"'」』、。>\]]+$/, "");
        return siteNorms[normUrl(trimmed)] ? "" : raw;
      }).replace(/[ \t]{2,}/g, " ").trim();
      if (stripped) kept.push(stripped);
    });
    return kept.join("\n");
  }

  function sourceOf(quote) {
    return quote && quote.source && typeof quote.source === "object" ? quote.source : {};
  }

  function sourceIdOf(quote) {
    return String(sourceOf(quote).id || "");
  }

  function handleKey(quote) {
    return String((quote && quote.handle) || "").replace(/^@/, "").toLowerCase();
  }

  function quoteIdOf(quote) {
    return String((quote && quote.id) || "");
  }

  function quoteMediaKind(quote) {
    var id = quoteIdOf(quote);
    var text = String((quote && quote.text) || "");
    if (!id || !text) return "";
    SELF_MEDIA_URL.lastIndex = 0;
    var match;
    var kind = "";
    while ((match = SELF_MEDIA_URL.exec(text))) {
      if (match[1] !== id) continue;
      if (String(match[2] || "").toLowerCase() === "video") return "video";
      kind = "photo";
    }
    return kind;
  }

  function quoteHasOwnMedia(quote) {
    return !!quoteMediaKind(quote);
  }

  function inCurrentTab(quote) {
    var media = quoteHasOwnMedia(quote);
    return state.mediaTab === "media" ? media : !media;
  }

  function isHiddenQuote(quote) {
    var id = quoteIdOf(quote);
    if (id && state.hiddenQuotes.has(id)) return true;
    var key = handleKey(quote);
    return !!(key && state.hiddenAccounts.has(key));
  }

  function activeQuotes() {
    return state.quotes.filter(function (quote) { return !isHiddenQuote(quote); });
  }

  function tabQuotes() {
    return activeQuotes().filter(inCurrentTab);
  }

  function tabCounts() {
    var counts = { text: 0, media: 0 };
    activeQuotes().forEach(function (quote) {
      if (quoteHasOwnMedia(quote)) counts.media += 1;
      else counts.text += 1;
    });
    return counts;
  }

  function loadTab() {
    state.mediaTab = "text";
    try {
      var raw = localStorage.getItem(TAB_KEY);
      if (raw === "media" || raw === "text") state.mediaTab = raw;
    } catch (e) {}
  }

  function saveTab() {
    try {
      localStorage.setItem(TAB_KEY, state.mediaTab === "media" ? "media" : "text");
    } catch (e) {}
  }

  function hiddenItemCount() {
    return state.hiddenQuotes.size + state.hiddenAccounts.size;
  }

  function loadHidden() {
    state.hiddenQuotes = new Set();
    state.hiddenAccounts = new Set();
    try {
      var raw = localStorage.getItem(HIDDEN_KEY);
      if (!raw) return;
      var data = JSON.parse(raw);
      (data && data.quotes ? data.quotes : []).forEach(function (id) {
        if (id) state.hiddenQuotes.add(String(id));
      });
      (data && data.accounts ? data.accounts : []).forEach(function (handle) {
        var key = String(handle || "").replace(/^@/, "").toLowerCase();
        if (key) state.hiddenAccounts.add(key);
      });
    } catch (e) {}
  }

  function saveHidden() {
    try {
      if (!state.hiddenQuotes.size && !state.hiddenAccounts.size) {
        localStorage.removeItem(HIDDEN_KEY);
        return;
      }
      localStorage.setItem(HIDDEN_KEY, JSON.stringify({
        quotes: Array.from(state.hiddenQuotes),
        accounts: Array.from(state.hiddenAccounts)
      }));
    } catch (e) {}
  }

  function liveCounts() {
    var quotes = tabQuotes();
    var sources = {};
    var accounts = {};
    quotes.forEach(function (quote) {
      var sid = sourceIdOf(quote);
      if (sid) sources[sid] = true;
      var key = handleKey(quote);
      if (key) accounts[key] = true;
    });
    return {
      quotes: quotes.length,
      sources: Object.keys(sources).length,
      accounts: Object.keys(accounts).length
    };
  }

  function hideToast() {
    if (toastTimer) {
      clearTimeout(toastTimer);
      toastTimer = 0;
    }
    if (toastNode) toastNode.className = "undo-toast";
  }

  function undoLastHide() {
    var last = state.lastHide;
    if (!last) return;
    if (last.type === "quote" && last.id) state.hiddenQuotes.delete(String(last.id));
    if (last.type === "account" && last.handle) state.hiddenAccounts.delete(String(last.handle).toLowerCase());
    state.lastHide = null;
    saveHidden();
    hideToast();
    rebuildSourceStats();
    render();
  }

  function showUndoToast(message) {
    if (!toastNode) {
      toastNode = el("div", "undo-toast");
      toastNode.setAttribute("role", "status");
      toastNode.setAttribute("aria-live", "polite");
      document.body.appendChild(toastNode);
    }
    toastNode.textContent = "";
    toastNode.className = "undo-toast show";
    var msg = el("span", "undo-toast-msg");
    msg.textContent = message;
    var undo = el("button", "undo-toast-btn");
    undo.type = "button";
    undo.textContent = "元に戻す";
    undo.addEventListener("click", function () { undoLastHide(); });
    toastNode.append(msg, undo);
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastNode.className = "undo-toast";
      toastTimer = 0;
    }, 6000);
  }

  function hideQuote(quote) {
    var id = quoteIdOf(quote);
    if (!id || state.hiddenQuotes.has(id)) return;
    state.hiddenQuotes.add(id);
    state.lastHide = { type: "quote", id: id };
    saveHidden();
    rebuildSourceStats();
    render();
    showUndoToast("非表示にしました");
  }

  function displayHandle(key) {
    var found = "";
    state.quotes.forEach(function (quote) {
      if (!found && handleKey(quote) === key) found = String(quote.handle || "").replace(/^@/, "");
    });
    return found || key;
  }

  function hideAccount(handle) {
    var raw = String(handle || "").replace(/^@/, "");
    var key = raw.toLowerCase();
    if (!key || state.hiddenAccounts.has(key)) return;
    state.hiddenAccounts.add(key);
    state.lastHide = { type: "account", handle: key };
    saveHidden();
    rebuildSourceStats();
    render();
    showUndoToast("@" + raw + " を非表示にしました");
  }

  function restoreAccount(handle) {
    var key = String(handle || "").replace(/^@/, "").toLowerCase();
    if (!key) return;
    state.hiddenAccounts.delete(key);
    if (state.lastHide && state.lastHide.type === "account" && state.lastHide.handle === key) {
      state.lastHide = null;
    }
    hideToast();
    saveHidden();
    rebuildSourceStats();
    render();
  }

  function restoreHiddenQuotes() {
    state.hiddenQuotes = new Set();
    if (state.lastHide && state.lastHide.type === "quote") {
      state.lastHide = null;
    }
    hideToast();
    saveHidden();
    rebuildSourceStats();
    render();
  }

  function restoreAllHidden() {
    state.hiddenQuotes = new Set();
    state.hiddenAccounts = new Set();
    state.lastHide = null;
    saveHidden();
    hideToast();
    rebuildSourceStats();
    render();
  }

  function hiddenSummaryText() {
    return JSON.stringify({
      accounts: Array.from(state.hiddenAccounts).sort(),
      quotes: Array.from(state.hiddenQuotes).sort()
    });
  }

  function copyHiddenList(button) {
    var text = hiddenSummaryText();
    function done() {
      if (!button) return;
      var prev = button.textContent;
      button.textContent = "コピーしました";
      setTimeout(function () { button.textContent = prev; }, 1600);
    }
    function fallback() {
      try {
        var area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "readonly");
        area.style.position = "fixed";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        if (area.select) area.select();
        if (document.execCommand) document.execCommand("copy");
        if (area.parentNode && area.parentNode.removeChild) area.parentNode.removeChild(area);
        done();
      } catch (e) {}
    }
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, fallback);
        return;
      }
    } catch (e) {}
    fallback();
  }

  function ensureHiddenPanel() {
    if (hiddenPanel) return hiddenPanel;
    hiddenPanel = el("div", "hidden-panel");
    hiddenPanel.setAttribute("id", "hidden-panel");
    var shown = document.getElementById("shown");
    if (shown && shown.parentNode && shown.parentNode.insertBefore) {
      shown.parentNode.insertBefore(hiddenPanel, shown.nextSibling);
    } else if (shown && shown.parentNode) {
      shown.parentNode.appendChild(hiddenPanel);
    } else {
      document.body.appendChild(hiddenPanel);
    }
    return hiddenPanel;
  }

  function renderHiddenPanel() {
    var panel = ensureHiddenPanel();
    panel.textContent = "";
    if (!state.hiddenPanelOpen || !hiddenItemCount()) {
      panel.className = "hidden-panel";
      return;
    }
    panel.className = "hidden-panel open";
    var title = el("p", "hidden-panel-title");
    title.textContent = "非表示にした項目";
    panel.appendChild(title);
    if (state.hiddenAccounts.size) {
      var acctLabel = el("p", "hidden-panel-label");
      acctLabel.textContent = "非表示のアカウント";
      var chips = el("div", "hidden-chips");
      Array.from(state.hiddenAccounts).sort().forEach(function (key) {
        var chip = el("button", "hidden-chip");
        chip.type = "button";
        chip.textContent = "@" + displayHandle(key) + " ✕";
        chip.setAttribute("aria-label", "@" + displayHandle(key) + " を再表示");
        chip.addEventListener("click", function () { restoreAccount(key); });
        chips.appendChild(chip);
      });
      panel.append(acctLabel, chips);
    }
    if (state.hiddenQuotes.size) {
      var quoteLabel = el("p", "hidden-panel-label");
      quoteLabel.textContent = "非表示の引用 " + fmtNum(state.hiddenQuotes.size) + "件";
      panel.appendChild(quoteLabel);
    }
    var actions = el("div", "hidden-panel-actions");
    if (state.hiddenQuotes.size) {
      var restoreQuotes = el("button", "hidden-restore-quotes");
      restoreQuotes.type = "button";
      restoreQuotes.textContent = "引用の非表示をすべて戻す";
      restoreQuotes.addEventListener("click", function () { restoreHiddenQuotes(); });
      actions.appendChild(restoreQuotes);
    }
    var restoreAll = el("button", "hidden-restore-all");
    restoreAll.type = "button";
    restoreAll.textContent = "すべて元に戻す";
    restoreAll.addEventListener("click", function () { restoreAllHidden(); });
    var copyBtn = el("button", "hidden-copy");
    copyBtn.type = "button";
    copyBtn.textContent = "除外リストをコピー";
    copyBtn.addEventListener("click", function () { copyHiddenList(copyBtn); });
    actions.append(restoreAll, copyBtn);
    panel.appendChild(actions);
  }

  function rebuildSourceStats() {
    var map = {};
    tabQuotes().forEach(function (quote) {
      var sid = sourceIdOf(quote);
      if (!sid) return;
      var stats = map[sid];
      if (!stats) {
        stats = { accounts: 0, total: 0, newest: 0, byHandle: {}, order: [] };
        map[sid] = stats;
      }
      stats.total += 1;
      var when = parseWhen(quote.posted_at) || parseWhen(quote.ingested_at);
      if (when > stats.newest) stats.newest = when;
      var handle = String(quote.handle || "");
      var key = handle.toLowerCase();
      if (!key) return;
      if (!stats.byHandle[key]) {
        stats.byHandle[key] = { handle: handle, count: 0 };
        stats.order.push(key);
      }
      stats.byHandle[key].count += 1;
    });
    Object.keys(map).forEach(function (sid) {
      var stats = map[sid];
      stats.accounts = stats.order.length;
      stats.order.sort(function (a, b) {
        var diff = stats.byHandle[b].count - stats.byHandle[a].count;
        if (diff) return diff;
        return a < b ? -1 : 1;
      });
    });
    state.sourceStats = map;
  }

  function statsOf(sid) {
    return (state.sourceStats && state.sourceStats[sid]) || {
      accounts: 0, total: 0, newest: 0, byHandle: {}, order: []
    };
  }

  function quotingBadgeText(stats) {
    var n = stats.accounts || 0;
    var total = stats.total || 0;
    if (total > n) return n + "垢・" + total + "件の引用";
    return n + "垢が引用";
  }

  function quotingBadgeClass(n) {
    if (n >= 5) return "acct-badge hot";
    if (n >= 2) return "acct-badge warm";
    return "acct-badge";
  }

  function quotingStrip(stats) {
    var row = el("div", "acct-strip");
    row.setAttribute("aria-label", "引用したアカウント");
    stats.order.forEach(function (key) {
      var item = stats.byHandle[key];
      var on = state.account.replace(/^@/, "").toLowerCase() === key;
      var button = el("button", "acct-pill" + (on ? " on" : ""));
      button.type = "button";
      button.textContent = "@" + item.handle + (item.count > 1 ? " ×" + item.count : "");
      button.addEventListener("click", function () {
        state.account = item.handle;
        document.getElementById("account").value = state.account;
        render();
      });
      row.appendChild(button);
    });
    return row;
  }

  function parseWhen(iso) {
    var t = Date.parse(iso || "");
    return Number.isFinite(t) ? t : 0;
  }

  function isRecent(quote) {
    var t = parseWhen(quote.posted_at) || parseWhen(quote.ingested_at);
    return t && (Date.now() - t) <= 24 * 3600 * 1000;
  }

  function matches(quote) {
    if (isHiddenQuote(quote)) return false;
    if (!inCurrentTab(quote)) return false;
    if (state.recent && !isRecent(quote)) return false;
    if (state.multiAccount && statsOf(sourceIdOf(quote)).accounts < 2) return false;
    var acct = state.account.trim().replace(/^@/, "").toLowerCase();
    if (acct && String(quote.handle || "").toLowerCase().indexOf(acct) === -1) return false;
    var tag = state.hashtag.trim().replace(/^#/, "").toLowerCase();
    if (tag) {
      var hit = (quote.hashtags || []).some(function (h) {
        return String(h || "").toLowerCase().indexOf(tag) !== -1;
      });
      if (!hit) return false;
    }
    var q = state.q.trim().toLowerCase();
    if (!q) return true;
    var src = sourceOf(quote);
    var blob = [
      quote.handle, quote.name, quote.text, quote.id,
      (quote.hashtags || []).join(" "),
      src.handle, src.name, src.text, src.id
    ].join("\n");
    (src.sites || []).forEach(function (s) {
      blob += "\n" + [s.label, s.title, s.url].join("\n");
    });
    return blob.toLowerCase().indexOf(q) !== -1;
  }

  function sortValue(quote, key) {
    if (key === "source_impressions") return Number(sourceOf(quote).impressions) || 0;
    if (key === "impressions") return Number(quote.impressions) || 0;
    return quote[key] || "";
  }

  function compareQuotes(a, b) {
    if (state.sort === "quoting_accounts") {
      var sa = statsOf(sourceIdOf(a));
      var sb = statsOf(sourceIdOf(b));
      if (sa.accounts !== sb.accounts) return sb.accounts - sa.accounts;
      if (sa.total !== sb.total) return sb.total - sa.total;
      var at = parseWhen(a.posted_at) || parseWhen(a.ingested_at);
      var bt = parseWhen(b.posted_at) || parseWhen(b.ingested_at);
      if (at !== bt) return bt - at;
      return (a.id || "") < (b.id || "") ? 1 : -1;
    }
    var av = sortValue(a, state.sort);
    var bv = sortValue(b, state.sort);
    if (av < bv) return 1;
    if (av > bv) return -1;
    return (a.id || "") < (b.id || "") ? 1 : -1;
  }

  function visibleQuotes() {
    return state.quotes.filter(matches).sort(compareQuotes);
  }

  function grouped(rows) {
    var map = {};
    var order = [];
    rows.forEach(function (quote) {
      var sid = String(sourceOf(quote).id || "");
      if (!map[sid]) {
        map[sid] = { id: sid, source: sourceOf(quote), quotes: [] };
        order.push(sid);
      }
      map[sid].quotes.push(quote);
    });
    order.sort(function (a, b) {
      var ga = map[a];
      var gb = map[b];
      if (state.sort === "source_impressions") {
        return (Number(gb.source.impressions) || 0) - (Number(ga.source.impressions) || 0);
      }
      if (state.sort === "quoting_accounts") {
        var sa = statsOf(a);
        var sb = statsOf(b);
        if (sa.accounts !== sb.accounts) return sb.accounts - sa.accounts;
        if (sa.total !== sb.total) return sb.total - sa.total;
        return (sb.newest || 0) - (sa.newest || 0);
      }
      var qa = ga.quotes[0];
      var qb = gb.quotes[0];
      return compareQuotes(qa, qb);
    });
    return order.map(function (sid) { return map[sid]; });
  }

  function meta() {
    var box = document.getElementById("meta");
    box.textContent = "";
    var counts = liveCounts();
    [
      ["更新 ", state.generatedAt ? fmtWhen(state.generatedAt) + " JST" : "—"],
      ["引用 ", fmtNum(counts.quotes)],
      ["引用元 ", fmtNum(counts.sources)],
      ["アカウント ", fmtNum(counts.accounts)]
    ].forEach(function (row) {
      var span = el("span");
      span.append(row[0]);
      var b = el("b");
      b.textContent = row[1];
      span.appendChild(b);
      box.appendChild(span);
    });
  }

  function mediaTabs() {
    var bar = document.getElementById("media");
    if (!bar) return;
    bar.textContent = "";
    var counts = tabCounts();
    MEDIA_TABS.forEach(function (item) {
      var button = el("button");
      button.type = "button";
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", state.mediaTab === item.id ? "true" : "false");
      button.textContent = item.label + " " + fmtNum(counts[item.id]);
      button.addEventListener("click", function () {
        if (state.mediaTab === item.id) return;
        state.mediaTab = item.id;
        saveTab();
        rebuildSourceStats();
        render();
      });
      bar.appendChild(button);
    });
  }

  function views() {
    var bar = document.getElementById("views");
    bar.textContent = "";
    [
      { id: "grouped", label: "引用元ごと" },
      { id: "flat", label: "引用ポスト一覧" }
    ].forEach(function (item) {
      var button = el("button");
      button.type = "button";
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", state.view === item.id ? "true" : "false");
      button.textContent = item.label;
      button.addEventListener("click", function () {
        state.view = item.id;
        render();
      });
      bar.appendChild(button);
    });
  }

  function quick() {
    var bar = document.getElementById("quick");
    bar.textContent = "";
    var button = el("button");
    button.type = "button";
    button.textContent = "24時間以内";
    button.className = state.recent ? "on" : "";
    button.setAttribute("aria-pressed", state.recent ? "true" : "false");
    button.addEventListener("click", function () {
      state.recent = !state.recent;
      render();
    });
    bar.appendChild(button);
    var multi = el("button");
    multi.type = "button";
    multi.textContent = "複数垢（2垢以上）";
    multi.className = state.multiAccount ? "on" : "";
    multi.setAttribute("aria-pressed", state.multiAccount ? "true" : "false");
    multi.addEventListener("click", function () {
      state.multiAccount = !state.multiAccount;
      render();
    });
    bar.appendChild(multi);
    if (state.account) {
      var acctChip = el("button", "on");
      acctChip.type = "button";
      acctChip.textContent = "@" + state.account.replace(/^@/, "");
      acctChip.setAttribute("aria-pressed", "true");
      acctChip.addEventListener("click", function () {
        state.account = "";
        document.getElementById("account").value = "";
        render();
      });
      bar.appendChild(acctChip);
    }
    if (state.account || state.hashtag || state.q || state.recent || state.multiAccount) {
      var clear = el("button");
      clear.type = "button";
      clear.textContent = "絞り込みを解除";
      clear.addEventListener("click", function () {
        state.account = "";
        state.hashtag = "";
        state.q = "";
        state.recent = false;
        state.multiAccount = false;
        document.getElementById("account").value = "";
        document.getElementById("hashtag").value = "";
        document.getElementById("q").value = "";
        render();
      });
      bar.appendChild(clear);
    }
  }

  function sortbar() {
    var sel = document.getElementById("sort");
    if (!sel.options.length) {
      SORTS.forEach(function (item) {
        var opt = el("option");
        opt.value = item.key;
        opt.textContent = item.label;
        sel.appendChild(opt);
      });
      sel.addEventListener("change", function () {
        state.sort = sel.value || "ingested_at";
        render();
      });
    }
    sel.value = state.sort;
  }

  function fillLists() {
    var accounts = {};
    var tags = {};
    var counts = {};
    tabQuotes().forEach(function (quote) {
      if (quote.handle) {
        accounts[quote.handle] = true;
        counts[quote.handle] = (counts[quote.handle] || 0) + 1;
      }
      (quote.hashtags || []).forEach(function (t) { if (t) tags[t] = true; });
    });
    var alist = document.getElementById("accounts");
    alist.textContent = "";
    Object.keys(accounts).sort().forEach(function (h) {
      var opt = el("option");
      opt.value = h;
      alist.appendChild(opt);
    });
    var tlist = document.getElementById("hashtags");
    tlist.textContent = "";
    Object.keys(tags).sort().forEach(function (t) {
      var opt = el("option");
      opt.value = t;
      tlist.appendChild(opt);
    });
    var box = document.getElementById("repeaters");
    box.textContent = "";
    Object.keys(counts).sort(function (a, b) {
      return counts[b] - counts[a] || (a < b ? -1 : 1);
    }).slice(0, 12).forEach(function (h) {
      var button = el("button", "acctbtn" + (state.account === h ? " on" : ""));
      button.type = "button";
      button.textContent = "@" + h + " " + counts[h];
      button.addEventListener("click", function () {
        state.account = state.account === h ? "" : h;
        document.getElementById("account").value = state.account;
        render();
      });
      box.appendChild(button);
    });
  }

  function avatar(name, handle) {
    var fallback = el("div", "avatar-fallback");
    fallback.textContent = firstGlyph(name || handle || "?");
    return fallback;
  }

  function whoBlock(name, handle, posted, onHandle) {
    var who = el("div", "who");
    var n = el("div", "name");
    n.textContent = name || "（名前なし）";
    var h = el(onHandle ? "button" : "div", onHandle ? "handle handlebtn" : "handle");
    if (onHandle) h.type = "button";
    h.textContent = handle ? "@" + handle : "";
    if (onHandle) {
      h.addEventListener("click", function () { onHandle(handle); });
    }
    var w = el("div", "when");
    w.textContent = fmtWhen(posted) + " JST";
    who.append(n, h, w);
    return who;
  }

  function metrics(rows) {
    var box = el("div", "metrics");
    rows.forEach(function (row) {
      var span = el("span", row[0] || "");
      span.append(row[1] + " ");
      var b = el("b");
      b.textContent = fmtNum(row[2]);
      span.appendChild(b);
      box.appendChild(span);
    });
    return box;
  }

  function sitesList(sites) {
    var list = el("ul", "sites");
    (sites || []).forEach(function (site) {
      if (!site || !site.url) return;
      var li = el("li", "site");
      if (site.label) {
        var label = el("div", "label");
        label.textContent = "【" + site.label + "】";
        li.appendChild(label);
      }
      if (site.title) {
        var title = el("div", "title");
        title.textContent = site.title;
        li.appendChild(title);
      }
      var line = el("div", "url");
      var href = httpHref(site.url);
      if (href) {
        var a = el("a");
        a.href = href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = site.url;
        line.appendChild(a);
      } else {
        line.textContent = site.url;
      }
      li.appendChild(line);
      list.appendChild(li);
    });
    return list;
  }

  function openLink(url, label) {
    var href = xHref(url);
    if (!href) return null;
    var a = el("a", "x");
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = label;
    return a;
  }

  function sourceCard(src, compact) {
    var box = el("div", compact ? "srcbox" : "srcpane");
    var kicker = el("p", "kicker");
    kicker.textContent = "引用元ポスト";
    box.appendChild(kicker);
    if (compact) {
      var stats = statsOf(String(src.id || ""));
      if (stats.accounts >= 2) {
        var pill = el("button", "src-multi " + quotingBadgeClass(stats.accounts));
        pill.type = "button";
        pill.textContent = "この引用元: " + quotingBadgeText(stats);
        pill.addEventListener("click", function () {
          state.view = "grouped";
          state.focusSource = String(src.id || "");
          render();
        });
        box.appendChild(pill);
      }
    }
    var head = el("div", "head");
    head.append(avatar(src.name, src.handle), whoBlock(src.name, src.handle, src.posted_at));
    var mets = metrics([
      ["imp", "インプ", src.impressions],
      ["", "引用", src.quotes]
    ]);
    var body = el("div", "body");
    body.textContent = cleanSourceBody(src);
    box.append(head, mets, body, sitesList(src.sites));
    var actions = el("div", "actions");
    var link = openLink(src.url, "Xで開く");
    if (link) actions.appendChild(link);
    box.appendChild(actions);
    return box;
  }

  function isGroupExpanded(sid, quoteCount) {
    return quoteCount < 2 || state.expandedSources.has(sid);
  }

  function foldButton(sid, expanded, remaining, extraClass) {
    var button = el("button", "fold-btn " + (expanded ? "fold-less" : "fold-more") + (extraClass ? " " + extraClass : ""));
    button.type = "button";
    button.setAttribute("aria-expanded", expanded ? "true" : "false");
    button.setAttribute("aria-controls", "quotes-" + sid);
    button.textContent = expanded ? "折りたたむ ▴" : ("残り " + remaining + "件をすべて表示 ▾");
    button.addEventListener("click", function () {
      var fromBottom = expanded && extraClass === "fold-less-foot";
      var cardBefore = fromBottom ? document.querySelector('[data-source-id="' + sid + '"]') : null;
      var topBefore = cardBefore && typeof cardBefore.getBoundingClientRect === "function"
        ? cardBefore.getBoundingClientRect().top
        : 0;
      if (expanded) state.expandedSources.delete(sid);
      else state.expandedSources.add(sid);
      render();
      if (fromBottom && topBefore < 0) {
        var card = document.querySelector('[data-source-id="' + sid + '"]');
        if (card && card.scrollIntoView) {
          card.scrollIntoView({ block: "nearest" });
          if (typeof card.getBoundingClientRect === "function" && card.getBoundingClientRect().top < 0) {
            card.scrollIntoView({ behavior: "smooth", block: "start" });
          }
        }
      }
    });
    return button;
  }

  function nextSourceButton(nextId) {
    var button = el("button", "next-source");
    button.type = "button";
    button.textContent = "次の引用元へ ↓";
    button.addEventListener("click", function () {
      if (!nextId) return;
      var target = document.querySelector('[data-source-id="' + nextId + '"]');
      if (target && target.scrollIntoView) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    return button;
  }

  function quoteCard(quote, embedSource) {
    var art = el("article", embedSource ? "post" : "quote");
    art.setAttribute("data-quote-id", quoteIdOf(quote));
    if (quote.handle) art.setAttribute("data-handle", String(quote.handle));
    var kicker = el("p", "kicker kicker-quote");
    kicker.textContent = "引用ポスト";
    var head = el("div", "head");
    head.append(avatar(quote.name, quote.handle), whoBlock(quote.name, quote.handle, quote.posted_at, function (handle) {
      state.account = handle || "";
      document.getElementById("account").value = state.account;
      render();
    }));
    var hideBtn = el("button", "hide-quote");
    hideBtn.type = "button";
    hideBtn.title = "この引用を非表示";
    hideBtn.setAttribute("aria-label", "この引用を非表示");
    hideBtn.textContent = "✕";
    hideBtn.addEventListener("click", function (ev) {
      if (ev && ev.stopPropagation) ev.stopPropagation();
      hideQuote(quote);
    });
    head.appendChild(hideBtn);
    var mets = metrics([
      ["imp", "インプ", quote.impressions],
      ["", "いいね", quote.likes],
      ["", "引用", quote.quotes]
    ]);
    var body = el("div", "body");
    body.textContent = cleanQuoteBody(quote);
    var badges = el("div", "badges");
    (quote.signals || []).forEach(function (sig) {
      var b = el("span", "badge");
      b.textContent = SIGNAL_LABEL[sig] || sig;
      badges.appendChild(b);
    });
    var tags = el("div", "tags");
    (quote.hashtags || []).forEach(function (tag) {
      var b = el("button", "tagbtn");
      b.type = "button";
      b.textContent = "#" + tag;
      b.addEventListener("click", function () {
        state.hashtag = tag;
        document.getElementById("hashtag").value = tag;
        render();
      });
      tags.appendChild(b);
    });
    art.append(kicker, head, mets, body, badges, tags);
    if (embedSource) art.appendChild(sourceCard(sourceOf(quote), true));
    var actions = el("div", "actions");
    var link = openLink(quote.url, "Xで開く");
    if (link) actions.appendChild(link);
    if (quote.handle) {
      var hideAcct = el("button", "hide-account");
      hideAcct.type = "button";
      hideAcct.textContent = "この垢を非表示";
      hideAcct.title = "@" + quote.handle + " を非表示";
      hideAcct.setAttribute("aria-label", "@" + quote.handle + " を非表示");
      hideAcct.addEventListener("click", function (ev) {
        if (ev && ev.stopPropagation) ev.stopPropagation();
        hideAccount(quote.handle);
      });
      actions.appendChild(hideAcct);
    }
    art.appendChild(actions);
    return art;
  }

  function renderShown(rows) {
    var shown = document.getElementById("shown");
    shown.textContent = "";
    var count = el("span", "shown-count");
    count.textContent = "表示 " + fmtNum(rows.length) + " 件";
    shown.appendChild(count);
    var n = hiddenItemCount();
    if (n) {
      var toggle = el("button", "hidden-toggle");
      toggle.type = "button";
      toggle.textContent = "非表示を管理 (" + n + ")";
      toggle.setAttribute("aria-expanded", state.hiddenPanelOpen ? "true" : "false");
      toggle.addEventListener("click", function () {
        state.hiddenPanelOpen = !state.hiddenPanelOpen;
        render();
      });
      shown.appendChild(toggle);
    } else {
      state.hiddenPanelOpen = false;
    }
    renderHiddenPanel();
  }

  function render() {
    var y = typeof window.scrollY === "number" ? window.scrollY : 0;
    meta();
    mediaTabs();
    views();
    quick();
    sortbar();
    fillLists();
    var rows = visibleQuotes();
    renderShown(rows);
    var out = document.getElementById("out");
    out.textContent = "";
    if (!rows.length) {
      var empty = el("div", "empty");
      var h = el("h2");
      h.textContent = state.quotes.length ? "条件に合う引用がありません" : "まだ引用がありません";
      var p = el("p");
      p.textContent = state.quotes.length ? "検索や絞り込みを外してください。" : "収集が始まると、ここに引用が並びます。";
      empty.append(h, p);
      out.appendChild(empty);
      if (!state.focusSource && typeof window.scrollTo === "function") {
        try { window.scrollTo(0, y); } catch (e) {}
      }
      return;
    }
    if (state.view === "grouped") {
      var groups = grouped(rows);
      groups.forEach(function (group, index) {
        var stats = statsOf(group.id);
        var burst = stats.accounts >= 5 ? " burst-hot" : (stats.accounts >= 2 ? " burst-warm" : "");
        var canFold = group.quotes.length >= 2;
        var expanded = isGroupExpanded(group.id, group.quotes.length);
        var wrap = el("section", "group split" + burst + (canFold ? (expanded ? " is-expanded" : " is-collapsed") : ""));
        wrap.setAttribute("data-source-id", group.id);
        var banner = el("div", "group-banner");
        var badge = el("div", quotingBadgeClass(stats.accounts));
        badge.textContent = quotingBadgeText(stats);
        banner.appendChild(badge);
        if (index < groups.length - 1) banner.appendChild(nextSourceButton(groups[index + 1].id));
        var left = el("div", "col-source");
        left.appendChild(sourceCard(group.source, false));
        var right = el("div", "col-quotes");
        var head = el("div", "quotes-head");
        var headLabel = el("p", "quotes-head-label");
        headLabel.textContent = "引用ポスト（" + fmtNum(group.quotes.length) + "件）";
        head.appendChild(headLabel);
        if (canFold && expanded) head.appendChild(foldButton(group.id, true, 0, "fold-less-head"));
        var list = el("div", "quotes");
        list.setAttribute("id", "quotes-" + group.id);
        var shownQuotes = expanded ? group.quotes : group.quotes.slice(0, 1);
        shownQuotes.forEach(function (quote) { list.appendChild(quoteCard(quote, false)); });
        right.append(quotingStrip(stats), head, list);
        if (canFold) {
          right.appendChild(expanded
            ? foldButton(group.id, true, 0, "fold-less-foot")
            : foldButton(group.id, false, group.quotes.length - 1));
        }
        var end = el("div", "quotes-end");
        end.textContent = "この引用元はここまで";
        right.appendChild(end);
        wrap.append(banner, left, right);
        out.appendChild(wrap);
      });
    } else {
      rows.forEach(function (quote) { out.appendChild(quoteCard(quote, true)); });
    }
    if (state.focusSource) {
      var sid = state.focusSource;
      state.focusSource = "";
      if (/^\d+$/.test(sid)) {
        var target = document.querySelector('[data-source-id="' + sid + '"]');
        if (target && target.scrollIntoView) target.scrollIntoView({ block: "start" });
      }
    } else if (typeof window.scrollTo === "function") {
      try { window.scrollTo(0, y); } catch (e) {}
    }
  }

  function fail(message) {
    var out = document.getElementById("out");
    out.textContent = "";
    var box = el("div", "error");
    var h = el("h2");
    h.textContent = "読み込めませんでした";
    var p = el("p");
    p.textContent = message;
    box.append(h, p);
    out.appendChild(box);
    document.getElementById("meta").textContent = "読み込みに失敗しました";
  }

  document.getElementById("q").addEventListener("input", function (ev) {
    state.q = ev.target.value || "";
    render();
  });
  document.getElementById("account").addEventListener("input", function (ev) {
    state.account = ev.target.value || "";
    render();
  });
  document.getElementById("hashtag").addEventListener("input", function (ev) {
    state.hashtag = ev.target.value || "";
    render();
  });
  document.getElementById("top").addEventListener("click", function () {
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
  window.addEventListener("scroll", function () {
    document.getElementById("top").classList.toggle("show", window.scrollY > 600);
  }, { passive: true });

  fetch("./data/chatsite-quote-feed.json", { cache: "no-store" })
    .then(function (res) {
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    })
    .then(function (data) {
      state.quotes = Array.isArray(data.quotes) ? data.quotes : [];
      state.generatedAt = data.generated_at || "";
      state.quoteCount = typeof data.quoteCount === "number" ? data.quoteCount : state.quotes.length;
      state.sourceCount = typeof data.sourceCount === "number" ? data.sourceCount : 0;
      state.accountCount = typeof data.accountCount === "number" ? data.accountCount : 0;
      loadHidden();
      loadTab();
      rebuildSourceStats();
      render();
    })
    .catch(function (e) {
      fail(e && e.message ? e.message : "不明なエラー");
    });
})();
