"use strict";

// node tests/profile-notes.js — synthetic pages only, no browser or network.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(path.resolve(__dirname, "../Resources/ProfileNotes.js"), "utf8");
const script = new vm.Script("(" + source + ")(uid)");
const uid = "abcd0123456789abcd012345";
const id = "1234567890abcdef12345678";
const second = "fedcba9876543210fedcba98";
const title = "合成标题";
const base = "https://www.xiaohongshu.com/user/profile/" + uid;
const time = Date.parse("2026-05-03T16:00:00Z");
const expected = { id, title, date: "2026-05-04" };
const blocked = { notes: [], end: false, blocked: true };

function element(selector, innerText = "", attrs = {}, children = []) {
  return {
    selector, innerText,
    getClientRects: () => attrs.hidden ? [] : [{}],
    getAttribute: (key) => attrs[key] ?? null,
    closest: () => null,
    querySelectorAll: (list) => children.filter((node) => list.split(/,\s*/u).includes(node.selector))
  };
}
function entry(extra = {}) {
  return { id, noteCard: { displayTitle: title, time, user: { userId: uid }, ...extra } };
}
function page(feed, children = [], url = base, requested = uid) {
  let reads = 0, scrolls = 0;
  const user = {
    get notes() { reads++; return feed; },
    get userPageData() { throw Error("unrelated profile data read"); }
  };
  const window = {
    __INITIAL_STATE__: { user, get account() { throw Error("account read"); } },
    scrollTo(x, y) { assert.deepEqual([x, y], [0, 900]); scrolls++; }
  };
  const document = element("document", "", {}, children);
  document.documentElement = { scrollHeight: 900 };
  const result = script.runInNewContext({
    uid: requested, URL, document, window, location: new URL(url),
    getComputedStyle: (node) => ({ visibility: "visible", overflowY: node.overflowY || "visible" })
  });
  return { result: JSON.parse(JSON.stringify(result)), reads, scrolls };
}

assert.deepEqual(page(undefined), { result: { notes: [], end: false, blocked: false }, reads: 1, scrolls: 1 });
const extra = entry({ noteId: second.toUpperCase(), displayTitle: " 第二篇 ", time: time - 1 });
Object.defineProperty(extra.noteCard, "xsecToken", { get() { throw Error("unrelated note data read"); } });
const ref = { __v_isRef: true, value: [[[entry(), entry(), null, extra]]] };
assert.deepEqual(page(ref).result.notes, [expected, { id: second, title: "第二篇", date: "2026-05-03" }]);
assert.deepEqual(page([entry(), entry({ noteId: second })]).result.notes, [expected, { ...expected, id: second }]);
assert.deepEqual(page([entry(), entry({ displayTitle: "冲突" })]).result.notes, []);
assert.deepEqual(page([entry(), entry({ user: { userId: second } })]).result.notes, []);
assert.deepEqual(page([
  entry({ user: null }), entry({ time: time / 1000 }), entry({ time: Infinity }),
  entry({ displayTitle: "省略…" }), entry({ displayTitle: "" }), entry({ noteId: "not-hex" })
]).result.notes, []);
for (const url of [base + "/" + id, base.replace(uid, id), base.replace("https:", "http:"),
  base.replace(".com/", ".com.invalid/"), "https://www.xiaohongshu.com/login"]) {
  assert.deepEqual(page([entry()], [], url), { result: blocked, reads: 0, scrolls: 0 });
}
for (const prompt of [element(".login-mask"), element(".verify-container"),
  element('[role="dialog"]', "请先登录"), element("h1", "安全验证")]) {
  assert.deepEqual(page([entry()], [prompt]), { result: blocked, reads: 0, scrolls: 0 });
}
for (const label of ["没有更多了", "THE END", "你已经看完了"]) {
  const end = page([entry()], [element(".end-container", label), element(".login-mask", "", { hidden: true })]);
  assert.deepEqual(end, { result: { notes: [expected], end: true, blocked: false }, reads: 1, scrolls: 0 });
}
const link = (href) => element("a[href]", "", { href });
const card = (links, date = element(".date", "2026年5月4日")) => element("section.note-item", "", {}, [
  ...links, element(".title", title), date
]);
const direct = link(base + "/" + id + "?xsec_token=discard");
const explore = link("/explore/" + id);
const item = card([direct]);
item.parentElement = { overflowY: "auto", scrollTop: 0, scrollHeight: 1100, clientHeight: 400 };
assert.deepEqual(page([], [item]), { result: { notes: [expected], end: false, blocked: false }, reads: 1, scrolls: 0 });
assert.equal(item.parentElement.scrollTop, 1100);
assert.deepEqual(page([], [card([link(base), explore],
  element("time", "", { datetime: "2026-05-03T16:00:00Z" }))]).result.notes, [expected]);
for (const bad of [card([explore]), card([explore, link("#")]), card([link(base.replace(uid, second)), explore]),
  card([direct, link("/explore/" + second)]), card([direct], element(".date", "昨天")),
  card([direct], element(".date", "2026-02-29")), card([direct], element(".date", "2026-05-04", { hidden: true }))]) {
  assert.deepEqual(page([], [bad]).result.notes, []);
}
console.log("Profile note extraction checks passed");
