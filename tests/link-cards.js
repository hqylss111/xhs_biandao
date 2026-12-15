"use strict";

// Run with node tests/link-cards.js. No browser, account, network, or downloaded fixtures.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../Resources/Collector.js"), "utf8");
const entry = "function noteCards() {";
assert.ok(source.includes(entry));
// Expose just the card reader for this test. Normal tab selection and the drawer never run.
const collect = vm.runInNewContext(
  source.replace(entry, "return cardFrom;\n  " + entry) + "\ncollectPgy", {
    URL, location: new URL("https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/fixture"),
    getComputedStyle: () => ({ visibility: "visible" })
  }
);

const id = "0123456789abcdef01234567";
const other = "abcdefabcdefabcdefabcdef";
const canonical = "https://www.xiaohongshu.com/explore/" + id;
const found = { id, link: canonical, idConflict: false };
const absent = { id: null, link: null, idConflict: false };
const conflict = { ...absent, idConflict: true };

// Tiny DOM for attributes, visible card text and selected children.
function element(attrs = {}, props = {}, children = []) {
  return {
    children, childElementCount: children.length, innerText: "",
    getAttribute: (name) => attrs[name] ?? null,
    getClientRects: () => attrs.hidden ? [] : [{}],
    matches: (selector) => Object.keys(attrs).some((name) => selector.includes("[" + name + "]")),
    querySelectorAll: (selector) => children.filter((part) => selector === "*" || part.matches(selector)),
    ...props
  };
}

(async () => {
  const read = await collect("notes");
  let checks = 0;
  function check(expected, attrs = {}, children = [], props = {}, cross = false) {
    const card = element(attrs, props, children);
    card.innerText = "合成笔记\n阅读 55\n点赞 3\n收藏 1\n发布时间 2026-11-04" +
      (cross ? "\n外溢进店量 0" : "");
    const { data } = read({ parentElement: card });
    assert.deepEqual({ id: data.id, link: data.link, idConflict: data.idConflict }, expected);
    assert.equal(data.title, "合成笔记");
    assert.equal(data.reads, "55");
    assert.equal(data.overflowCount, cross ? "0" : null);
    checks++;
  }
  check(absent);
  for (const href of [
    "/explore/" + id, "/discovery/item/" + id, "/user/profile/" + other + "/" + id,
    "https://xiaohongshu.com/discovery/item/" + id.toUpperCase() + "/?share=1#tail",
    "https://www.xiaohongshu.com/user/profile/" + other + "/" + id + "?xsec_token=discard",
    "//www.xiaohongshu.com/explore/" + id, "/solar/pre-trade/note/" + id,
    "https://pgy.xiaohongshu.com/solar/pre-trade/note-detail/" + id
  ]) check(found, {}, [element({ href })]);
  for (const name of ["data-noteid", "data-note-id", "data-note_id"]) {
    check(found, { [name]: id.toUpperCase() }, [], {}, true);
  }
  for (const name of ["data-note-link", "data-note-url", "data-notehref", "data-href", "data-url"]) {
    check(found, {}, [element({ [name]: canonical + "?tracking=discard" })]);
  }
  for (const href of [
    "http://www.xiaohongshu.com/explore/" + id, "https://www.xiaohongshu.com.evil.example/explore/" + id,
    "https://evil.example@www.xiaohongshu.com/explore/" + id,
    "https://www.xiaohongshu.com:8888/explore/" + id, "https://xhslink.com/explore/" + id,
    "/user/profile/" + id, "/solar/pre-trade/blogger-detail/" + id,
    "/redirect?noteId=" + id, "/other/explore/" + id, canonical + "/extra",
    canonical + "0", canonical.slice(0, -1), canonical.slice(0, -1) + "x", "javascript:" + canonical
  ]) check(absent, { href });
  check(absent, { "data-id": id, "data-note-id": "not-a-note", "data-user-id": id, src: canonical });
  check(found, { "data-note-id": id }, [element({ href: "/explore/" + other, hidden: true })]);
  check(found, { "data-note-id": id.toUpperCase(), href: canonical });
  check(conflict, { "data-note-id": other, href: canonical });
  check(conflict, {}, [element({ href: canonical }), element({ href: "/explore/" + other })]);
  check(conflict, { "data-note-id": id, "data-noteid": other });
  check(found, {}, [], { __vue__: { $options: { propsData: { note: { noteId: id } } } } });
  check(found, {}, [], { __vueParentComponent: { props: { noteInfo: { noteId: id } } } });
  check(found, {}, [], { __reactProps$fixture: { item: { noteId: id } } });
  check(found, {}, [element({}, {
    matches: (selector) => selector.split(",").includes("article"),
    __vnode: { props: { noteId: id } }
  })]);
  check(conflict, { href: canonical }, [], { __vnode: { props: { noteId: other } } });
  let accessed = false;
  check(absent, {}, [], {
    __reactProps$fixture: { id, item: { id }, get noteId() { accessed = true; return id; } },
    __vueParentComponent: { vnode: { el: {} }, props: { noteId: id } },
    __vnode: { props: { get secret() { accessed = true; return id; } } }
  });
  assert.equal(accessed, false);
  console.log("Card identity checks passed (" + checks + ")");
})().catch((error) => { console.error(error); process.exitCode = 1; });
