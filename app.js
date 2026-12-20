/* Viewer for data/chatsite-quote-feed.json. Linked sites are not fetched. */
(function () {
  var SORTS = [
    { key: "ingested_at", label: "新着順（取り込み順）" },
    { key: "posted_at", label: "引用投稿が新しい順" },
    { key: "impressions", label: "引用ポストのインプ順" },
    { key: "source_impressions", label: "引用元のインプ順" }
  ];
  var SIGNAL_LABEL = {
    promo_hashtag: "宣伝タグ",
    external_link: "外部リンク",
    repeat_quoter: "複数引用",
    promo_burst: "同時宣伝",
    promo_profile: "宣伝プロフ"
  };
  var state = {
    quotes: [],
    generatedAt: "",
    quoteCount: 0,
    sourceCount: 0,
    accountCount: 0,
    view: "grouped",
    sort: "ingested_at",
    q: "",
    account: "",
    hashtag: "",
    recent: false
  };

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

  function sourceOf(quote) {
    return quote && quote.source && typeof quote.source === "object" ? quote.source : {};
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
    if (state.recent && !isRecent(quote)) return false;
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
        map[sid] = { source: sourceOf(quote), quotes: [] };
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
      var qa = ga.quotes[0];
      var qb = gb.quotes[0];
      return compareQuotes(qa, qb);
    });
    return order.map(function (sid) { return map[sid]; });
  }

  function meta() {
    var box = document.getElementById("meta");
    box.textContent = "";
    [
      ["更新 ", state.generatedAt ? fmtWhen(state.generatedAt) + " JST" : "—"],
      ["引用 ", fmtNum(state.quoteCount)],
      ["引用元 ", fmtNum(state.sourceCount)],
      ["アカウント ", fmtNum(state.accountCount)]
    ].forEach(function (row) {
      var span = el("span");
      span.append(row[0]);
      var b = el("b");
      b.textContent = row[1];
      span.appendChild(b);
      box.appendChild(span);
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
    button.textContent = "新着（24時間以内）";
    button.className = state.recent ? "on" : "";
    button.setAttribute("aria-pressed", state.recent ? "true" : "false");
    button.addEventListener("click", function () {
      state.recent = !state.recent;
      render();
    });
    bar.appendChild(button);
    if (state.account || state.hashtag) {
      var clear = el("button");
      clear.type = "button";
      clear.textContent = "絞り込みを解除";
      clear.addEventListener("click", function () {
        state.account = "";
        state.hashtag = "";
        document.getElementById("account").value = "";
        document.getElementById("hashtag").value = "";
        render();
      });
      bar.appendChild(clear);
    }
  }

  function sortbar() {
    var bar = document.getElementById("sortbar");
    bar.textContent = "";
    SORTS.forEach(function (item) {
      var button = el("button");
      button.type = "button";
      button.textContent = item.label;
      button.className = state.sort === item.key ? "on" : "";
      button.setAttribute("aria-pressed", state.sort === item.key ? "true" : "false");
      button.addEventListener("click", function () {
        state.sort = item.key;
        render();
      });
      bar.appendChild(button);
    });
  }

  function fillLists() {
    var accounts = {};
    var tags = {};
    var counts = {};
    state.quotes.forEach(function (quote) {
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
    var box = el("div", compact ? "srcbox" : "");
    var kicker = el("p", "kicker");
    kicker.textContent = "引用元ポスト";
    var head = el("div", "head");
    head.append(avatar(src.name, src.handle), whoBlock(src.name, src.handle, src.posted_at));
    var mets = metrics([
      ["imp", "インプレッション", src.impressions],
      ["", "引用", src.quotes]
    ]);
    var body = el("div", "body");
    body.textContent = src.text || "";
    box.append(kicker, head, mets, body, sitesList(src.sites));
    var actions = el("div", "actions");
    var link = openLink(src.url, "引用元を開く");
    if (link) actions.appendChild(link);
    box.appendChild(actions);
    return box;
  }

  function quoteCard(quote, embedSource) {
    var art = el("article", embedSource ? "post" : "quote");
    var kicker = el("p", "kicker quote");
    kicker.textContent = "引用ポスト";
    var head = el("div", "head");
    head.append(avatar(quote.name, quote.handle), whoBlock(quote.name, quote.handle, quote.posted_at, function (handle) {
      state.account = handle || "";
      document.getElementById("account").value = state.account;
      render();
    }));
    var mets = metrics([
      ["imp", "インプレッション", quote.impressions],
      ["", "いいね", quote.likes]
    ]);
    var body = el("div", "body");
    body.textContent = quote.text || "";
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
    var link = openLink(quote.url, "引用ポストを開く");
    if (link) actions.appendChild(link);
    art.appendChild(actions);
    return art;
  }

  function render() {
    meta();
    views();
    quick();
    sortbar();
    fillLists();
    var rows = visibleQuotes();
    var shown = document.getElementById("shown");
    shown.textContent = "表示 " + fmtNum(rows.length) + " 件";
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
      return;
    }
    if (state.view === "grouped") {
      grouped(rows).forEach(function (group) {
        var wrap = el("section", "group");
        wrap.appendChild(sourceCard(group.source, false));
        var list = el("div", "quotes");
        group.quotes.forEach(function (quote) { list.appendChild(quoteCard(quote, false)); });
        wrap.appendChild(list);
        out.appendChild(wrap);
      });
    } else {
      rows.forEach(function (quote) { out.appendChild(quoteCard(quote, true)); });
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
    document.getElementById("top").style.display = window.scrollY > 600 ? "grid" : "";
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
      render();
    })
    .catch(function (e) {
      fail(e && e.message ? e.message : "不明なエラー");
    });
})();
