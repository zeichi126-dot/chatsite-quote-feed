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
  append(...nodes) { nodes.forEach((n) => this.appendChild(n)); }
  addEventListener(type, fn) {
    (this.listeners[type] || (this.listeners[type] = [])).push(fn);
  }
  dispatch(type, ev) {
    (this.listeners[type] || []).forEach((fn) => fn(ev || { target: this }));
  }
  click() { this.dispatch("click", { target: this }); }
  scrollIntoView() { this.scrolled = true; }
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
  ["meta", "views", "quick", "sort", "q", "account", "hashtag", "accounts", "hashtags", "repeaters", "shown", "out", "top"].forEach((id) => {
    const tag = id === "sort" ? "select" : (id === "q" || id === "account" || id === "hashtag" ? "input" : "div");
    const node = new FakeNode(tag);
    node.attrs.id = id;
    ids[id] = node;
    document.body.appendChild(node);
  });
  return { document, ids };
}

function loadViewer() {
  const { document, ids } = makeDom();
  const window = {
    scrollY: 0,
    scrollTo() {},
    addEventListener() {}
  };
  const context = {
    document,
    window,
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
    RegExp
  };
  context.window.document = document;
  vm.runInNewContext(appJs, context);
  return new Promise((resolve, reject) => {
    const start = Date.now();
    const tick = () => {
      if (ids.out.children.length) return resolve({ document, ids });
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
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
