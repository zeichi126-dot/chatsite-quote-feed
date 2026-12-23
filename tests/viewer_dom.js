/* Headless checks for quoting-account badges, strips, sort, and filters. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.dirname(__dirname);
const feed = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", "viewer-feed.json"), "utf8"));
const appJs = fs.readFileSync(path.join(ROOT, "app.js"), "utf8");

function matchesSel(node, sel) {
  if (!node || node.nodeType !== 1) return false;
  const attr = /^\[([^=\]]+)="([^"]*)"\]$/.exec(sel);
  if (attr) return node.getAttribute(attr[1]) === attr[2];
  if (sel.startsWith(".")) return (" " + node.className + " ").indexOf(" " + sel.slice(1) + " ") !== -1;
  return node.tagName === sel.toUpperCase();
}

class FakeNode {
  constructor(tag) {
    this.nodeType = 1;
    this.tagName = String(tag || "div").toUpperCase();
    this.children = [];
    this.attrs = {};
    this.listeners = {};
    this.className = "";
    this._text = "";
    this.value = "";
    this.type = "";
    this.parentNode = null;
    this.style = {};
    const self = this;
    this.classList = {
      toggle(name, force) {
        const parts = self.className.split(/\s+/).filter(Boolean);
        const has = parts.indexOf(name) !== -1;
        const on = force === undefined ? !has : !!force;
        self.className = (on ? parts.concat(has ? [] : [name]) : parts.filter((p) => p !== name)).join(" ");
        return on;
      }
    };
  }
  get textContent() {
    if (!this.children.length) return this._text;
    return this.children.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    this._text = v == null ? "" : String(v);
    this.children = [];
  }
  get options() {
    return this.children.filter((c) => c.tagName === "OPTION");
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  get nextSibling() {
    if (!this.parentNode) return null;
    const i = this.parentNode.children.indexOf(this);
    return i >= 0 ? this.parentNode.children[i + 1] || null : null;
  }
  appendChild(child) {
    if (typeof child === "string" || typeof child === "number") {
      const text = new FakeNode("#text");
      text._text = String(child);
      child = text;
    }
    child.parentNode = this;
    this.children.push(child);
    this._text = "";
    return child;
  }
  insertBefore(child, ref) {
    if (typeof child === "string" || typeof child === "number") {
      const text = new FakeNode("#text");
      text._text = String(child);
      child = text;
    }
    child.parentNode = this;
    const i = this.children.indexOf(ref);
    if (i === -1) this.children.push(child);
    else this.children.splice(i, 0, child);
    this._text = "";
    return child;
  }
  removeChild(child) {
    this.children = this.children.filter((c) => c !== child);
    child.parentNode = null;
    return child;
  }
  append(...nodes) { nodes.forEach((n) => this.appendChild(n)); }
  select() {}
  addEventListener(type, fn) {
    (this.listeners[type] || (this.listeners[type] = [])).push(fn);
  }
  dispatch(type, ev) {
    (this.listeners[type] || []).forEach((fn) => fn(ev || { target: this }));
  }
  click() { this.dispatch("click", { target: this }); }
  scrollIntoView(opts) {
    this.scrolled = true;
    this.scrollOpts = opts || null;
  }
  getBoundingClientRect() {
    return this.rect || { top: 0, bottom: 100, left: 0, right: 100, width: 100, height: 100 };
  }
  querySelector(sel) {
    const all = this.querySelectorAll(sel);
    return all.length ? all[0] : null;
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = (node) => {
      node.children.forEach((child) => {
        if (matchesSel(child, sel)) out.push(child);
        walk(child);
      });
    };
    walk(this);
    return out;
  }
}

function makeDom() {
  const ids = {};
  const document = {
    body: new FakeNode("body"),
    createElement(tag) { return new FakeNode(tag); },
    getElementById(id) { return ids[id] || null; },
    querySelector(sel) { return document.body.querySelector(sel); }
  };
  ["meta", "media", "views", "quick", "sort", "q", "account", "hashtag", "accounts", "hashtags", "repeaters", "shown", "out", "top"].forEach((id) => {
    const tag = id === "sort" ? "select" : (id === "q" || id === "account" || id === "hashtag" ? "input" : "div");
    const node = new FakeNode(tag);
    node.attrs.id = id;
    ids[id] = node;
    document.body.appendChild(node);
  });
  return { document, ids };
}

function makeStorage() {
  const store = {};
  return {
    store,
    getItem(key) {
      return Object.prototype.hasOwnProperty.call(store, key) ? store[key] : null;
    },
    setItem(key, value) { store[key] = String(value); },
    removeItem(key) { delete store[key]; }
  };
}

function loadViewer(storage) {
  const { document, ids } = makeDom();
  const localStorage = storage || makeStorage();
  const window = {
    scrollY: 0,
    scrollTo() {},
    addEventListener() {}
  };
  const context = {
    document,
    window,
    localStorage,
    navigator: {
      clipboard: {
        writeText() { return Promise.resolve(); }
      }
    },
    fetch() {
      return Promise.resolve({
        ok: true,
        json() { return Promise.resolve(feed); }
      });
    },
    Date,
    Promise,
    Array,
    Number,
    String,
    Object,
    RegExp,
    Set,
    JSON,
    setTimeout,
    clearTimeout
  };
  context.window.document = document;
  vm.runInNewContext(appJs, context);
  return new Promise((resolve, reject) => {
    const start = Date.now();
    const tick = () => {
      if (ids.out.children.length) return resolve({ document, ids, localStorage });
      if (Date.now() - start > 2000) return reject(new Error("viewer did not render"));
      setTimeout(tick, 10);
    };
    tick();
  });
}

function groups(ids) {
  return ids.out.querySelectorAll(".group");
}

function badges(ids) {
  return ids.out.querySelectorAll(".acct-badge").map((n) => ({ text: n.textContent, cls: n.className }));
}

function fail(msg) {
  throw new Error(msg);
}

function assert(cond, msg) {
  if (!cond) fail(msg);
}

async function main() {
  const { ids } = await loadViewer();
  const mediaLabels = ids.media.children.map((n) => n.textContent);
  assert(mediaLabels[0] === "テキスト引用 12", "default text tab label/count was " + mediaLabels.join(","));
  assert(mediaLabels[1] === "画像引用 4", "media tab label/count was " + mediaLabels.join(","));
  assert(ids.media.children[0].getAttribute("aria-selected") === "true", "text tab should be selected by default");
  assert(ids.media.children[1].getAttribute("aria-selected") === "false", "media tab should start unselected");
  const quickLabels = ids.quick.children.map((n) => n.textContent);
  assert(quickLabels.indexOf("24時間以内") !== -1, "missing 24h toggle");
  assert(quickLabels.indexOf("複数垢（2垢以上）") !== -1, "missing multi-account toggle");
  assert(quickLabels.indexOf("24時間以内") < quickLabels.indexOf("複数垢（2垢以上）"), "multi toggle should sit beside 24h");

  const sortLabels = ids.sort.options.map((n) => n.textContent);
  assert(sortLabels.indexOf("引用垢数が多い順") !== -1, "missing quoting-account sort");

  const initial = groups(ids);
  assert(initial.length === 4, "expected 4 source groups, got " + initial.length);
  const initialBadges = badges(ids);
  assert(initialBadges.some((b) => b.text === "5垢・6件の引用" && /\bhot\b/.test(b.cls)), "missing hot 5-account badge");
  assert(initialBadges.some((b) => b.text === "3垢が引用" && /\bwarm\b/.test(b.cls)), "missing warm 3-account badge");
  assert(initialBadges.some((b) => b.text === "1垢が引用" && !/\bwarm\b|\bhot\b/.test(b.cls)), "missing neutral 1-account badge");
  assert(initialBadges.some((b) => b.text === "1垢・2件の引用"), "missing 1 account / 2 quotes badge");

  const hot = initial.find((g) => g.getAttribute("data-source-id") === "100");
  assert(hot && /\bburst-hot\b/.test(hot.className), "5-account group should be burst-hot");
  const strip = hot.querySelector(".acct-strip");
  assert(strip, "missing quoting accounts strip");
  const pills = strip.querySelectorAll(".acct-pill").map((n) => n.textContent);
  assert(pills.indexOf("@acctA ×2") !== -1, "repeat quoter should show ×2, got " + pills.join(","));
  ["@acctB", "@acctC", "@acctD", "@acctE"].forEach((h) => {
    assert(pills.indexOf(h) !== -1, "missing strip pill " + h);
  });

  function quoteCount(group) {
    return group.querySelectorAll(".quote").length;
  }
  function foldMore(group) {
    return group.querySelector(".fold-more");
  }
  function foldLess(group) {
    return group.querySelectorAll(".fold-less");
  }
  function nextBtn(group) {
    return group.querySelector(".next-source");
  }

  assert(quoteCount(hot) === 1, "collapsed 6-quote group should show only the first quote, got " + quoteCount(hot));
  const hotMore = foldMore(hot);
  assert(hotMore, "2+ quote group should show expand button");
  assert(hotMore.textContent === "残り 5件をすべて表示 ▾", "expand label was " + hotMore.textContent);
  assert(hotMore.getAttribute("aria-expanded") === "false", "collapsed expand button should be aria-expanded=false");
  assert(foldLess(hot).length === 0, "collapsed group should not show collapse buttons");
  assert(hot.querySelector(".acct-strip"), "account strip should stay visible while collapsed");
  assert(hot.querySelector(".quotes-end"), "group should show a quotes-end boundary");

  const warm = initial.find((g) => g.getAttribute("data-source-id") === "200");
  assert(warm && quoteCount(warm) === 1, "collapsed 3-quote group should show 1 quote");
  assert(foldMore(warm) && foldMore(warm).textContent === "残り 2件をすべて表示 ▾", "3-quote expand label mismatch");

  const pair = initial.find((g) => g.getAttribute("data-source-id") === "400");
  assert(pair && quoteCount(pair) === 1, "collapsed 2-quote group should show 1 quote");
  assert(foldMore(pair) && foldMore(pair).textContent === "残り 1件をすべて表示 ▾", "2-quote expand label mismatch");

  const single = initial.find((g) => g.getAttribute("data-source-id") === "300");
  assert(single && quoteCount(single) === 1, "1-quote group should show its quote");
  assert(!foldMore(single) && foldLess(single).length === 0, "1-quote source should not show a fold button");

  initial.forEach((g, i) => {
    const btn = nextBtn(g);
    if (i < initial.length - 1) {
      assert(btn && btn.textContent === "次の引用元へ ↓", "non-last group missing next-source button");
    } else {
      assert(!btn, "last group should omit next-source button");
    }
  });

  hotMore.click();
  const hotOpen = groups(ids).find((g) => g.getAttribute("data-source-id") === "100");
  assert(quoteCount(hotOpen) === 6, "expanded group should show all quotes, got " + quoteCount(hotOpen));
  assert(!foldMore(hotOpen), "expanded group should hide expand button");
  const openLess = foldLess(hotOpen);
  assert(openLess.length >= 2, "expanded group should show collapse buttons at both ends");
  assert(openLess.every((n) => n.textContent === "折りたたむ ▴"), "collapse label mismatch");
  assert(openLess.every((n) => n.getAttribute("aria-expanded") === "true"), "expanded collapse buttons should be aria-expanded=true");

  ids.sort.value = "quoting_accounts";
  ids.sort.dispatch("change");
  const hotAfterSort = groups(ids).find((g) => g.getAttribute("data-source-id") === "100");
  assert(quoteCount(hotAfterSort) === 6, "expanded state should survive sorting");

  const foot = foldLess(hotAfterSort).find((n) => (" " + n.className + " ").indexOf(" fold-less-foot ") !== -1);
  assert(foot, "expanded group missing bottom collapse button");
  hotAfterSort.rect = { top: -40, bottom: 800, left: 0, right: 100, width: 100, height: 840 };
  foot.click();
  const hotClosed = groups(ids).find((g) => g.getAttribute("data-source-id") === "100");
  assert(quoteCount(hotClosed) === 1, "collapsing should return to 1 quote");
  assert(foldMore(hotClosed), "collapsed group should restore expand button");
  assert(hotClosed.scrolled, "bottom collapse should bring an offscreen card top back into view");
  assert(hotClosed.scrollOpts && (hotClosed.scrollOpts.block === "nearest" || hotClosed.scrollOpts.block === "start"), "bottom collapse should scroll the card back into view");

  const skip = nextBtn(groups(ids)[0]);
  skip.click();
  const skipped = groups(ids)[1];
  assert(skipped.scrolled, "next-source button should scroll the following group into view");
  assert(skipped.scrollOpts && skipped.scrollOpts.block === "start", "next-source should scroll with block start");

  ids.account.value = "acctB";
  ids.account.dispatch("input", { target: ids.account });
  const narrowed = groups(ids);
  assert(narrowed.length === 1 && narrowed[0].getAttribute("data-source-id") === "100", "acctB filter should leave source 100");
  assert(quoteCount(narrowed[0]) === 1, "narrowed group should show its remaining quote");
  assert(!foldMore(narrowed[0]) && foldLess(narrowed[0]).length === 0, "filter down to 1 quote should hide fold button");
  ids.account.value = "";
  ids.account.dispatch("input", { target: ids.account });

  ids.sort.value = "quoting_accounts";
  ids.sort.dispatch("change");
  const sortedIds = groups(ids).map((g) => g.getAttribute("data-source-id"));
  assert(sortedIds.join(",") === "100,200,400,300", "quoting_accounts sort order was " + sortedIds.join(","));

  const multiBtn = ids.quick.children.find((n) => n.textContent === "複数垢（2垢以上）");
  multiBtn.click();
  const multiIds = groups(ids).map((g) => g.getAttribute("data-source-id")).sort();
  assert(multiIds.join(",") === "100,200", "multi-account filter was " + multiIds.join(","));

  const clear = ids.quick.children.find((n) => n.textContent === "絞り込みを解除");
  clear.click();
  const acctPill = groups(ids)[0].querySelector(".acct-pill");
  const handle = acctPill.textContent.replace(/^@/, "").replace(/ ×\d+$/, "");
  acctPill.click();
  assert(ids.account.value === handle, "pill click should fill account filter");
  assert(ids.quick.children.some((n) => n.textContent === "@" + handle), "active account chip should appear in quick bar");
  assert(ids.shown.textContent.indexOf("表示 ") === 0, "shown count missing");

  ids.quick.children.find((n) => n.textContent === "絞り込みを解除").click();
  const flatTab = ids.views.children.find((n) => n.textContent === "引用ポスト一覧");
  flatTab.click();
  const multiPills = ids.out.querySelectorAll(".src-multi").map((n) => n.textContent);
  assert(multiPills.some((t) => t === "この引用元: 5垢・6件の引用"), "flat view missing multi-account source pill");
  assert(multiPills.every((t) => t.indexOf("この引用元: 1垢") === -1), "flat view should hide 1-account source pills");

  const jump = ids.out.querySelectorAll(".src-multi").find((n) => n.textContent.indexOf("5垢") !== -1);
  jump.click();
  const jumped = groups(ids).find((g) => g.getAttribute("data-source-id") === "100");
  assert(jumped, "flat pill should jump back to grouped source card");
  assert(jumped.scrolled, "jumped group should scroll into view");

  console.log("viewer quoting-account checks OK");

  const hiddenView = await loadViewer();
  const hids = hiddenView.ids;
  const storage = hiddenView.localStorage;
  const hiddenKey = "chatsite_quote_feed_hidden_v1";
  function quoteById(id) {
    return hids.out.querySelector('[data-quote-id="' + id + '"]');
  }
  function hideButtons() {
    return hids.out.querySelectorAll(".hide-quote");
  }
  function accountHideButtons() {
    return hids.out.querySelectorAll(".hide-account");
  }
  function metaText() {
    return hids.meta.textContent;
  }
  function storedHidden() {
    const raw = storage.getItem(hiddenKey);
    return raw ? JSON.parse(raw) : { quotes: [], accounts: [] };
  }
  function toast() {
    return hiddenView.document.body.querySelector(".undo-toast");
  }
  function undoBtn() {
    const box = toast();
    return box ? box.querySelector(".undo-toast-btn") : null;
  }

  assert(hideButtons().length > 0, "grouped view should show per-quote hide buttons");
  hideButtons().forEach((btn) => {
    assert(btn.getAttribute("aria-label") === "この引用を非表示", "hide button aria-label mismatch");
    assert(btn.title === "この引用を非表示", "hide button title mismatch");
    assert(btn.textContent === "✕", "hide button should show ✕");
  });
  assert(accountHideButtons().length > 0, "grouped view should show account hide buttons");
  assert(accountHideButtons()[0].textContent === "この垢を非表示", "account hide label mismatch");

  const firstGroup = groups(hids).find((g) => g.getAttribute("data-source-id") === "100");
  assert(firstGroup, "source 100 missing before hide");
  const firstQuote = firstGroup.querySelector(".quote");
  const firstId = firstQuote.getAttribute("data-quote-id");
  assert(firstId, "first visible quote should expose data-quote-id");
  firstQuote.querySelector(".hide-quote").click();

  assert(!quoteById(firstId), "hidden quote " + firstId + " should disappear");
  assert(hids.shown.textContent.indexOf("表示 11 件") === 0, "shown count should drop after hiding a quote, got " + hids.shown.textContent);
  assert(metaText().indexOf("引用 11") !== -1, "quote count should update after hide, got " + metaText());
  const afterQuoteHide = groups(hids).find((g) => g.getAttribute("data-source-id") === "100");
  const afterBadge = afterQuoteHide.querySelector(".acct-badge");
  assert(afterBadge && afterBadge.textContent === "5垢が引用", "source badge should drop hidden quote, got " + (afterBadge && afterBadge.textContent));
  assert(afterQuoteHide.querySelector(".fold-more").textContent === "残り 4件をすべて表示 ▾", "fold count should ignore hidden quotes");
  const storedAfterQuote = storedHidden();
  assert(storedAfterQuote.quotes.indexOf(firstId) !== -1, "hidden quote id should persist to localStorage");
  const manageBtn = hids.shown.querySelector(".hidden-toggle");
  assert(manageBtn && manageBtn.textContent === "非表示を管理 (1)", "hidden manager toggle missing after hide");
  assert(toast() && toast().textContent.indexOf("非表示にしました") !== -1, "undo toast missing after hiding a quote");
  assert(undoBtn() && undoBtn().textContent === "元に戻す", "undo toast missing restore button");

  undoBtn().click();
  assert(quoteById(firstId), "undo should restore the hidden quote");
  assert(hids.shown.textContent.indexOf("表示 12 件") === 0, "shown count should recover after undo");
  assert(!storage.getItem(hiddenKey), "undo should clear localStorage when nothing remains hidden");

  const group100BeforeAcct = groups(hids).find((g) => g.getAttribute("data-source-id") === "100");
  if (group100BeforeAcct.querySelector(".fold-more")) group100BeforeAcct.querySelector(".fold-more").click();
  const acctAQuote = quoteById("1001") || quoteById("1006");
  assert(acctAQuote, "an acctA quote should be visible before account hide");
  acctAQuote.querySelector(".hide-account").click();
  assert(!quoteById("1001") && !quoteById("1006"), "hiding acctA should hide every quote by that handle");
  const afterAcct = groups(hids).find((g) => g.getAttribute("data-source-id") === "100");
  const acctBadge = afterAcct.querySelector(".acct-badge");
  assert(acctBadge && acctBadge.textContent === "4垢が引用", "account hide should update source badge, got " + (acctBadge && acctBadge.textContent));
  const pillsAfter = afterAcct.querySelector(".acct-strip").querySelectorAll(".acct-pill").map((n) => n.textContent);
  assert(pillsAfter.every((t) => t.indexOf("@acctA") === -1), "hidden account should leave the handle strip");
  assert(metaText().indexOf("アカウント 9") !== -1, "account count should drop after hiding a handle, got " + metaText());
  assert(storedHidden().accounts.indexOf("accta") !== -1, "hidden handle should persist lowercased");
  assert(toast() && toast().textContent.indexOf("@acctA を非表示にしました") !== -1, "account hide toast mismatch");

  undoBtn().click();
  assert(quoteById("1001") && quoteById("1006"), "undo should restore quotes from the hidden account");

  const source200 = groups(hids).find((g) => g.getAttribute("data-source-id") === "200");
  source200.querySelector(".fold-more").click();
  const source200Open = groups(hids).find((g) => g.getAttribute("data-source-id") === "200");
  assert(source200Open.querySelectorAll(".quote").length === 3, "source 200 should stay expandable before hiding another group");

  const solo = groups(hids).find((g) => g.getAttribute("data-source-id") === "300");
  solo.querySelector(".hide-account").click();
  assert(!groups(hids).some((g) => g.getAttribute("data-source-id") === "300"), "source group should disappear when all of its quotes are hidden");
  const stillOpen = groups(hids).find((g) => g.getAttribute("data-source-id") === "200");
  assert(stillOpen && stillOpen.querySelectorAll(".quote").length === 3, "other expanded groups should stay open after a hide");
  assert(metaText().indexOf("引用元 3") !== -1, "source count should drop when a group disappears, got " + metaText());

  hids.shown.querySelector(".hidden-toggle").click();
  const panel = hiddenView.document.body.querySelector(".hidden-panel");
  assert(panel && (" " + panel.className + " ").indexOf(" open ") !== -1, "hidden manager panel should open");
  const chip = panel.querySelector(".hidden-chip");
  assert(chip && chip.textContent.indexOf("@acctI") !== -1, "hidden account chip missing");
  assert(panel.textContent.indexOf("引用の非表示をすべて戻す") === -1, "quote restore button should stay hidden when only accounts are hidden");
  assert(panel.querySelector(".hidden-restore-all"), "restore-all button missing");
  assert(panel.querySelector(".hidden-copy") && panel.querySelector(".hidden-copy").textContent === "除外リストをコピー", "copy exclude list button missing");

  const group100 = groups(hids).find((g) => g.getAttribute("data-source-id") === "100");
  if (group100.querySelector(".fold-more")) group100.querySelector(".fold-more").click();
  quoteById("1002").querySelector(".hide-quote").click();
  hids.shown.querySelector(".hidden-toggle").click();
  const panel2 = hiddenView.document.body.querySelector(".hidden-panel");
  if (!((" " + panel2.className + " ").indexOf(" open ") !== -1)) {
    hids.shown.querySelector(".hidden-toggle").click();
  }
  const openPanel = hiddenView.document.body.querySelector(".hidden-panel");
  assert((" " + openPanel.className + " ").indexOf(" open ") !== -1, "manager should reopen after hiding a quote");
  assert(openPanel.textContent.indexOf("非表示の引用 1件") !== -1, "hidden quote count missing in manager");
  openPanel.querySelector(".hidden-restore-quotes").click();
  assert(quoteById("1002"), "restoring hidden quotes should bring the quote back");
  assert(storedHidden().quotes.length === 0, "quote restore should clear hidden quote ids");
  assert(storedHidden().accounts.indexOf("accti") !== -1, "quote restore should keep hidden accounts");

  hiddenView.document.body.querySelector(".hidden-restore-all").click();
  assert(groups(hids).length === 4, "restore all should bring every source group back");
  assert(hids.shown.textContent.indexOf("表示 12 件") === 0, "restore all should recover the shown count");
  assert(!storage.getItem(hiddenKey), "restore all should clear localStorage");
  assert(!hids.shown.querySelector(".hidden-toggle"), "manager toggle should hide when nothing is hidden");

  const flat = hids.views.children.find((n) => n.textContent === "引用ポスト一覧");
  flat.click();
  assert(hids.out.querySelectorAll(".hide-quote").length === 12, "flat view should show a hide button on every quote");
  assert(hids.out.querySelectorAll(".hide-account").length === 12, "flat view should show an account hide button on every quote");
  hids.out.querySelector('[data-quote-id="4001"]').querySelector(".hide-quote").click();
  assert(!hids.out.querySelector('[data-quote-id="4001"]'), "flat view hide should remove the quote");
  assert(hids.out.querySelector('[data-quote-id="4002"]'), "flat view should keep the other quote by the same account");

  const persisted = await loadViewer(storage);
  persisted.ids.views.children.find((n) => n.textContent === "引用ポスト一覧").click();
  assert(!persisted.ids.out.querySelector('[data-quote-id="4001"]'), "hidden quote should stay hidden after reload");
  persisted.ids.shown.querySelector(".hidden-toggle").click();
  persisted.document.body.querySelector(".hidden-restore-all").click();
  persisted.ids.views.children.find((n) => n.textContent === "引用ポスト一覧").click();
  assert(persisted.ids.out.querySelector('[data-quote-id="4001"]'), "manager restore after reload should show the quote again");
  assert(!storage.getItem(hiddenKey), "manager restore should clear persisted hidden state");

  console.log("viewer hide checks OK");

  const mediaView = await loadViewer();
  const mids = mediaView.ids;
  function mediaTab(label) {
    return mids.media.children.find((n) => n.textContent.indexOf(label) === 0);
  }
  function textTab() { return mediaTab("テキスト引用"); }
  function imageTab() { return mediaTab("画像引用"); }

  assert(groups(mids).length === 4, "text tab should keep the 4 text-quote sources, got " + groups(mids).length);
  assert(!groups(mids).some((g) => g.getAttribute("data-source-id") === "500"), "image-only source should stay off the text tab");
  const textSource100 = groups(mids).find((g) => g.getAttribute("data-source-id") === "100");
  assert(textSource100.querySelector(".acct-badge").textContent === "5垢・6件の引用", "text tab badge should ignore image quotes");
  assert(textSource100.querySelector(".fold-more").textContent === "残り 5件をすべて表示 ▾", "text tab fold count should ignore image quotes");
  const source300 = groups(mids).find((g) => g.getAttribute("data-source-id") === "300");
  assert(source300 && source300.querySelector('[data-quote-id="3001"]'), "quote whose only media URL belongs to the source should stay in テキスト引用");

  imageTab().click();
  assert(imageTab().getAttribute("aria-selected") === "true", "image tab should become selected");
  assert(textTab().textContent === "テキスト引用 12", "text tab count should stay 12");
  assert(imageTab().textContent === "画像引用 4", "image tab count should stay 4");
  const imageGroups = groups(mids);
  const imageIds = imageGroups.map((g) => g.getAttribute("data-source-id")).sort();
  assert(imageIds.join(",") === "100,500", "image tab sources were " + imageIds.join(","));
  assert(!imageGroups.some((g) => g.getAttribute("data-source-id") === "200"), "text-only source 200 should hide on the image tab");
  assert(!imageGroups.some((g) => g.getAttribute("data-source-id") === "300"), "source-media-only quote should not put source 300 on the image tab");
  const imageSource100 = imageGroups.find((g) => g.getAttribute("data-source-id") === "100");
  assert(imageSource100.querySelector(".acct-badge").textContent === "3垢が引用", "image tab badge should count only image quotes, got " + imageSource100.querySelector(".acct-badge").textContent);
  assert(imageSource100.querySelectorAll(".quote").length === 1, "collapsed image group should show the first image quote");
  assert(imageSource100.querySelector(".fold-more").textContent === "残り 2件をすべて表示 ▾", "image tab fold count mismatch");
  imageSource100.querySelector(".fold-more").click();
  const imageSource100Open = groups(mids).find((g) => g.getAttribute("data-source-id") === "100");
  const imageQuoteIds = imageSource100Open.querySelectorAll(".quote").map((n) => n.getAttribute("data-quote-id")).sort();
  assert(imageQuoteIds.join(",") === "1007,1008,1009", "image tab should show only image/video quotes, got " + imageQuoteIds.join(","));
  assert(imageSource100Open.querySelector('[data-quote-id="1008"]'), "video quote should land in 画像引用");
  assert(mids.shown.textContent.indexOf("表示 4 件") === 0, "image tab shown count mismatch: " + mids.shown.textContent);
  assert(mids.meta.textContent.indexOf("引用 4") !== -1, "image tab header quote count mismatch: " + mids.meta.textContent);

  const persistedTab = await loadViewer(mediaView.localStorage);
  assert(persistedTab.ids.media.children[1].getAttribute("aria-selected") === "true", "selected image tab should survive reload");
  assert(groups(persistedTab.ids).map((g) => g.getAttribute("data-source-id")).sort().join(",") === "100,500", "reloaded image tab should keep image sources");

  textTab().click();
  const textGroup100 = groups(mids).find((g) => g.getAttribute("data-source-id") === "100");
  if (textGroup100.querySelector(".fold-more")) textGroup100.querySelector(".fold-more").click();
  mids.out.querySelector('[data-quote-id="1002"]').querySelector(".hide-quote").click();
  assert(textTab().textContent === "テキスト引用 11", "hiding a text quote should drop the text tab count");
  assert(imageTab().textContent === "画像引用 4", "hiding a text quote should leave the image tab count");
  imageTab().click();
  const imageAfterTextHide = groups(mids).find((g) => g.getAttribute("data-source-id") === "100");
  if (imageAfterTextHide.querySelector(".fold-more")) imageAfterTextHide.querySelector(".fold-more").click();
  const imageAfterOpen = groups(mids).find((g) => g.getAttribute("data-source-id") === "100");
  imageAfterOpen.querySelector('[data-quote-id="1009"]').querySelector(".hide-account").click();
  assert(!mids.out.querySelector('[data-quote-id="1009"]'), "hiding acctA on the image tab should hide its image quote");
  assert(imageTab().textContent === "画像引用 3", "account hide should drop image quotes by that handle");
  textTab().click();
  assert(!mids.out.querySelector('[data-quote-id="1002"]'), "hidden text quote should stay hidden after switching tabs");
  assert(!mids.out.querySelector('[data-quote-id="1001"]') && !mids.out.querySelector('[data-quote-id="1006"]'), "hiding acctA should also hide that account's text quotes");
  assert(textTab().textContent === "テキスト引用 9", "account hide plus one text hide should leave 9 text quotes, got " + textTab().textContent);

  console.log("viewer media-tab checks OK");
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
