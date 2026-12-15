"""Offline, copy-only permalink repair for the collector's V2 workbook."""
import datetime as dt
import json
import os
import posixpath
import re
import sys
import tempfile
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET


MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RID = "{" + OFFICE + "}id"
POST = "https://www.xiaohongshu.com/explore/"
USER = re.compile(r"https://(?:(?:www\.)?xiaohongshu\.com/user/profile/|"
                  r"pgy\.xiaohongshu\.com/solar/pre-trade/blogger-detail/)([a-f0-9]{24})/?", re.I)
NOTE = re.compile(r"https://(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/([a-f0-9]{24})/?", re.I)
ISSUES = " 条笔记有质量提示，详见导出表「待核对」。"


class RepairError(Exception):
    pass


def identifier(raw):
    return raw.lower() if isinstance(raw, str) and re.fullmatch("[a-fA-F0-9]{24}", raw) else ""


def title(raw):
    if not isinstance(raw, str):
        return ""
    text = " ".join(unicodedata.normalize("NFKC", raw).split())
    if text in ("-", "—", "(未读到标题)", "无标题") or text.endswith(("..", "⋯")):
        return ""
    return text


def day(value):
    # The exporter stores local calendar dates as Excel serials, without a UTC conversion.
    try:
        if isinstance(value, float):
            return (dt.date(1899, 12, 30) + dt.timedelta(days=int(value))).isoformat()
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return dt.date.fromisoformat(value).isoformat()
    except (ValueError, OverflowError):
        pass
    return ""


def xml(data):
    if b"<!DOCTYPE" in data:
        raise RepairError("不支持此工作簿的 XML 格式")
    return ET.fromstring(data)


def encode(root):
    ET.register_namespace("", PKG[1:-1] if root.tag.startswith(PKG) else MAIN[1:-1])
    ET.register_namespace("r", OFFICE)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def text(node):
    return "".join(t.text or "" for t in node.iter(MAIN + "t"))


class Sheet:
    def __init__(self, book, path, strings):
        self.path = path
        self.relpath = posixpath.join(posixpath.dirname(path), "_rels", posixpath.basename(path) + ".rels")
        self.root = xml(book.read(path))
        self.rels = (xml(book.read(self.relpath)) if self.relpath in book.namelist()
                     else ET.Element(PKG + "Relationships"))
        self.targets = {r.get("Id"): r.get("Target", "") for r in self.rels}
        self.links = {}
        self.group = self.root.find(MAIN + "hyperlinks")
        if self.group is not None:
            for item in self.group:
                ref = item.get("ref")
                if ref in self.links or ":" in ref:
                    raise RepairError("表中有重叠或跨单元格的链接，请选择原始导出文件")
                self.links[ref] = self.targets.get(item.get(RID)) or "?"
        self.rows = [Row(self, row, strings) for row in self.root.find(MAIN + "sheetData")]
        self.changed = False

    def link(self, ref, url):
        if ref in self.links:
            return
        if len(self.links) >= 65530:
            raise RepairError("链接数量超出 Excel 限制，请分批导出")
        if self.group is None:
            self.group = ET.Element(MAIN + "hyperlinks")
            # OOXML requires hyperlinks after autoFilter and before pageMargins.
            before = {"printOptions", "pageMargins", "pageSetup", "headerFooter", "drawing", "extLst"}
            pos = next((i for i, el in enumerate(self.root) if el.tag.split("}")[-1] in before), len(self.root))
            self.root.insert(pos, self.group)
        index = len(self.targets) + 1
        while f"rId{index}" in self.targets:
            index += 1
        key = f"rId{index}"
        ET.SubElement(self.rels, PKG + "Relationship", Id=key, Type=OFFICE + "/hyperlink",
                      Target=url, TargetMode="External")
        ET.SubElement(self.group, MAIN + "hyperlink", {"ref": ref, RID: key})
        self.links[ref] = self.targets[key] = url
        self.changed = True


class Row:
    def __init__(self, sheet, node, strings):
        self.sheet, self.node, self.number = sheet, node, node.attrib["r"]
        self.cells, self.values = {}, {}
        for cell in node.findall(MAIN + "c"):
            col = cell.attrib["r"].rstrip("0123456789")
            if col in self.cells or cell.get("r") != col + self.number:
                raise RepairError("单元格地址重复或无效")
            self.cells[col] = cell
            kind = cell.get("t", "n")
            raw = cell.findtext(MAIN + "v") or ""
            if cell.find(MAIN + "f") is not None or kind == "e":
                value = None  # Never use or replace a cached formula.
            elif kind == "inlineStr":
                value = text(cell)
            elif kind == "s":
                value = strings[int(raw)]
            elif kind == "n" and raw:
                value = float(raw)
            else:
                value = raw
            self.values[col] = value

    def get(self, col):
        value = self.values.get(col, "")
        return value.strip() if isinstance(value, str) else ""

    def target(self, col):
        return self.sheet.links.get(col + self.number, "")

    def set(self, col, value, style="0"):
        if self.values.get(col, "") == value:
            return
        if self.values.get(col) is None and col in self.cells:
            raise RepairError("需要补链的单元格含公式或错误值，请选择原始导出文件")
        cell = self.cells.get(col)
        if cell is None:
            cell = ET.Element(MAIN + "c", r=col + self.number, s=style)
            position = sum((len(c), c) < (len(col), col) for c in self.cells)
            self.node.insert(position, cell)
            self.cells[col] = cell
        cell[:] = []
        cell.set("t", "inlineStr")
        ET.SubElement(ET.SubElement(cell, MAIN + "is"), MAIN + "t").text = value
        self.values[col] = value
        self.sheet.changed = True

    def link(self, col, url):
        self.sheet.link(col + self.number, url)
        self.cells[col].set("s", "6")  # Native hyperlink style in CaptureWorkbook.

    def key(self, snapshot, label, date):
        return snapshot, title(self.get(label)), day(self.values.get(date))

    def clear_flag(self, col):
        flags = self.get(col).split("；")
        if "缺笔记ID" in flags:
            self.set(col, "；".join(f for f in flags if f != "缺笔记ID"))


def extract(pattern, value):
    match = pattern.fullmatch(re.split(r"[?#]", value, 1)[0])
    return match.group(1).lower() if match else ""


def author(row, cols):
    if any(c in row.cells and not isinstance(row.values[c], str) for c in cols):
        return None
    values = [v for c in cols for v in (row.get(c), row.target(c)) if v]
    ids = {extract(USER, v) for v in values}
    if len(ids) != 1 or "" in ids:
        return None if values else ""
    return ids.pop()


def existing(row, cols):
    label, code, url = cols
    if any(c in row.cells and not isinstance(row.values[c], str) for c in cols):
        return None
    ids = {extract(NOTE, v) for v in (row.get(url), row.target(url), row.target(label), row.target(code)) if v}
    if row.get(code):
        ids.add(identifier(row.get(code)))
    if "" in ids or len(ids) > 1:
        return None
    return next(iter(ids), "")


def complete(row):
    return bool(row.get("D") and row.get("E") and row.target("C") and row.target("E"))


def load(book):
    if sum(i.file_size for i in book.infolist()) > 160 * 1024 ** 2 or len(set(book.namelist())) != len(book.namelist()):
        raise RepairError("工作簿过大或含重复文件")
    workbook = xml(book.read("xl/workbook.xml"))
    if any(p.get("date1904") in ("true", "1") for p in workbook.iter(MAIN + "workbookPr")):
        raise RepairError("不支持 1904 日期系统，请使用原始导出文件")
    targets = {r.get("Id"): r.get("Target") for r in xml(book.read("xl/_rels/workbook.xml.rels"))}
    paths = {s.get("name"): posixpath.normpath(posixpath.join("xl", targets[s.get(RID)])).lstrip("/")
             for s in workbook.iter(MAIN + "sheet")}
    strings = ([text(s) for s in xml(book.read("xl/sharedStrings.xml"))]
               if "xl/sharedStrings.xml" in book.namelist() else [])
    summary, detail, review = (Sheet(book, paths[name], strings) for name in ("蒲公英", "全部笔记明细", "待核对"))
    for sheet, cols, headers in (
        (detail, "ACDEFQRTY", "博主昵称 笔记标题 笔记ID 笔记链接 发布时间 博主主页 蒲公英链接 快照ID 质量标记"),
        (review, "CDEFGHNP", "核对范围 核对原因 笔记标题 笔记ID 笔记链接 发布时间 蒲公英链接 快照ID"),
    ):
        if not sheet.rows or [sheet.rows[0].get(c) for c in cols] != headers.split():
            raise RepairError("列位置与蒲公英 V2 不符，请选择原始导出文件")
    return summary, detail, review


def directory(data):
    candidates, by_id = defaultdict(list), Counter()
    for entry in data["authors"]:
        uid = identifier(entry.get("uid"))
        if not uid:
            continue
        for note in entry["notes"]:
            nid = identifier(note.get("id"))
            key = uid, title(note.get("title")), day(note.get("date"))
            if nid and all(key):
                candidates[key].append(nid)
                by_id[nid] += 1
    return candidates, by_id


def summary_rows(sheet):
    rows, counts, owners = defaultdict(list), {}, defaultdict(set)
    snapshot, active = "", False
    profiles = set()
    for row in sheet.rows:
        b = row.get("B")
        if not row.cells:
            active = False
        elif active:
            rows[row.key(snapshot, "B", "C")].append(row)
        elif b == "小红书 ID":
            profiles = set()
        elif b in ("小红书主页链接", "蒲公英链接") and row.target("C"):
            profiles.add(extract(USER, row.target("C")))
        elif b.startswith("快照ID "):
            snapshot = b[4:].strip()
            owners[snapshot].update(profiles)
        elif b == "笔记标题" and row.get("C") == "发布时间":
            active = True
        elif b.endswith(ISSUES) and b[:-len(ISSUES)].isdigit():
            counts[snapshot] = row
    return rows, counts, owners


def process(sheets, data=None):
    summary, detail, review = sheets
    records = []
    authors, keys = {}, Counter()
    for row in detail.rows[1:]:
        if not row.cells:
            continue
        uid = author(row, "QR")
        snapshot, label, date = row.key(row.get("T"), "C", "F")
        key = uid, label, date
        keys[key] += 1
        old = existing(row, "CDE")
        records.append((row, snapshot, key, old))
        if uid and not complete(row) and old is not None and row.get("AH") != "是":
            authors.setdefault(uid, dict(uid=uid, name=row.get("A"), count=0))["count"] += 1
    if data is None:
        return {"authors": list(authors.values())}
    candidates, by_id = directory(data)
    existing_ids = Counter(old for _, _, _, old in records if old)
    overview, counts, owners = summary_rows(summary)
    checks = defaultdict(list)
    for row in review.rows[1:]:
        if row.get("C") == "笔记":
            checks[row.key(row.get("P"), "E", "H")].append(row)
    added = linked = conflicts = 0
    cleared = Counter()
    for row, snapshot, key, old in records:
        uid, label, date = key
        matches = candidates[key]
        if uid is None or old is None or row.get("AH") == "是":
            conflicts += 1
            continue
        if old and complete(row):
            linked += 1
            continue
        if not snapshot or not all(key):
            continue
        if keys[key] > 1 or len(matches) > 1 or (matches and by_id[matches[0]] > 1):
            conflicts += 1
            continue
        if not matches:
            continue
        nid = matches[0]
        ref = snapshot, label, date
        titles, flagged = overview[ref], checks[ref]
        if ((old and old != nid) or existing_ids[nid] > int(old == nid)
                or (owners[snapshot] and owners[snapshot] != {uid})
                or len(titles) > 1 or len(flagged) > 1
                or any(r.target("B") and extract(NOTE, r.target("B")) != nid for r in titles)
                or any(author(r, "N") not in ("", uid) or existing(r, "EFG") not in ("", nid) for r in flagged)):
            conflicts += 1
            continue
        url = POST + nid
        if row.get("Y") == "缺笔记ID":
            cleared[snapshot] += 1
        row.clear_flag("Y")
        for target, cols in [(row, "CDE")] + [(r, "EFG") for r in flagged]:
            name, code, link = cols
            target.set(code, nid)
            target.set(link, url, "6")
            target.link(name, url)
            target.link(link, url)
        for r in flagged:
            r.clear_flag("D")
        for r in titles:
            r.link("B", url)
        linked += 1
        added += 1
    for snapshot, delta in cleared.items():
        if snapshot in counts:
            row = counts[snapshot]
            prior = int(row.get("B")[:-len(ISSUES)])
            if prior >= delta:
                row.set("B", str(prior - delta) + ISSUES if prior > delta else "")
    return dict(total=len(records), added=added, linked=linked, missing=len(records)-linked, conflicts=conflicts)


def save(book, sheets, dest):
    if dest.suffix.lower() != ".xlsx":
        raise RepairError("请另存为新的 .xlsx 文件")
    if os.path.lexists(dest):
        raise RepairError("目标文件已存在，请换一个文件名")
    parts = {}
    for sheet in sheets:
        if sheet.changed:
            parts[sheet.path] = encode(sheet.root)
            parts[sheet.relpath] = encode(sheet.rels)
    with tempfile.NamedTemporaryFile(dir=dest.parent) as temp:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as out:
            for info in book.infolist():
                name = info.filename
                out.writestr(name, parts.pop(name) if name in parts else book.read(info))
            for name, content in parts.items():
                out.writestr(name, content)
        temp.flush()
        os.fsync(temp.fileno())
        with zipfile.ZipFile(temp) as result:
            if result.testzip() is not None:
                raise RepairError("副本校验未通过")
        os.link(temp.name, dest)  # Atomic publish, never replace an existing file or symlink.


def main(args):
    if len(args) not in (2, 3) or args[0] != ("list" if len(args) == 2 else "repair"):
        raise RepairError("请指定列出博主或另存补链副本")
    with zipfile.ZipFile(args[1]) as book:
        sheets = load(book)
        if args[0] == "list":
            return process(sheets)
        data = json.load(sys.stdin)
        if not isinstance(data, dict) or not isinstance(data.get("authors"), list):
            raise RepairError("主页目录格式无效")
        result = process(sheets, data)
        save(book, sheets, Path(args[2]))
        return result


if __name__ == "__main__":
    try:
        response = main(sys.argv[1:])
    except RepairError as e:
        response = {"error": str(e)}
    except OSError:
        response = {"error": "无法读取原表或另存副本，请检查文件权限和目标文件名"}
    except Exception:
        response = {"error": "无法读取采集表或主页目录，请选择蒲公英 V2 原始导出的 .xlsx 文件"}
    print(json.dumps(response, ensure_ascii=False))
    sys.exit(int("error" in response))
