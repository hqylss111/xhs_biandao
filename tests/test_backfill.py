"""Offline V2 permalink repair tests with disposable, synthetic XLSX fixtures."""
import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[1] / "Resources" / "backfill.py"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
UID, OTHER = "a" * 24, "b" * 24
HOME = "https://www.xiaohongshu.com/user/profile/"
PGY = "https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/"
POST = "https://www.xiaohongshu.com/explore/"
DAY = "2026-03-20"
SERIAL = (dt.date.fromisoformat(DAY) - dt.date(1899, 12, 30)).days
ISSUES = " 条笔记有质量提示，详见导出表「待核对」。"
WARNING = "按日期+标题关联，建议复核"


def note(title, number=1, day=DAY):
    return {"title": title, "id": f"{number:024x}", "date": day}


def fixture(path, entries, targets=None):
    summary = [{}, {"B": "快照ID  test"}, {"B": str(len(entries)) + ISSUES},
               {}, {"B": "笔记标题", "C": "发布时间"}]
    detail = [dict(zip("ACDEFQRTY", "博主昵称 笔记标题 笔记ID 笔记链接 发布时间 博主主页 蒲公英链接 快照ID 质量标记".split()))]
    review = [dict(zip("CDEFGHNP", "核对范围 核对原因 笔记标题 笔记ID 笔记链接 发布时间 蒲公英链接 快照ID".split())),
              dict(C="博主", D="主页提示")]
    for record in entries:
        row = dict(A="测试作者", B=OTHER, F=SERIAL, Q=HOME + UID, R=PGY + UID, T="test",
                   G=0, Y="缺笔记ID", AH="否")
        row.update(record)
        detail.append(row)
        summary.append(dict(B=row["C"], C=row["F"]))
        review.append(dict(C="笔记", D=row["Y"], E=row["C"], H=row["F"], N=row["R"], P=row["T"]))
    with ZipFile(path, "w") as archive:
        sheets, rels = "", ""
        for index, (name, rows) in enumerate(zip(("蒲公英", "全部笔记明细", "待核对"),
                                                 (summary, detail, review)), 1):
            sheets += f'<sheet name="{name}" sheetId="{index}" r:id="s{index}"/>'
            rels += f'<Relationship Id="s{index}" Type="{OFFICE}/worksheet" Target="worksheets/sheet{index}.xml"/>'
            data = ""
            for i, row in enumerate(rows, 1):
                data += f'<row r="{i}">'
                for col in sorted(row, key=lambda c: (len(c), c)):
                    value = row[col]
                    if isinstance(value, int):
                        data += f'<c r="{col}{i}"><v>{value}</v></c>'
                    elif value is not None:
                        data += f'<c r="{col}{i}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
                data += "</row>"
            links = ""
            if index == 2 and targets:
                values = ""
                for i, (ref, url) in enumerate(targets.items(), 1):
                    links += f'<hyperlink ref="{ref}" r:id="rId{i}"/>'
                    values += f'<Relationship Id="rId{i}" Type="{OFFICE}/hyperlink" Target="{url}" TargetMode="External"/>'
                links = f"<hyperlinks>{links}</hyperlinks>"
                archive.writestr("xl/worksheets/_rels/sheet2.xml.rels", f'<Relationships xmlns="{PKG}">{values}</Relationships>')
            archive.writestr(f"xl/worksheets/sheet{index}.xml", f'<worksheet xmlns="{MAIN}" xmlns:r="{OFFICE}">'
                             f'<sheetData>{data}</sheetData><autoFilter ref="A1:AH2"/>{links}<pageMargins/></worksheet>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><sheets>{sheets}</sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PKG}">{rels}</Relationships>')
        archive.writestr("xl/styles.xml", f'<styleSheet xmlns="{MAIN}"/>')


def read(path, number):
    with ZipFile(path) as archive:
        xml = ET.fromstring(archive.read(f"xl/worksheets/sheet{number}.xml"))
        cells = {c.get("r"): "".join(c.itertext()) for c in xml.findall(".//{*}c")}
        group = xml.find("{*}hyperlinks")
        if group is None:
            return cells, {}
        assert list(xml).index(xml.find("{*}autoFilter")) < list(xml).index(group) < list(xml).index(xml.find("{*}pageMargins"))
        rels = ET.fromstring(archive.read(f"xl/worksheets/_rels/sheet{number}.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels if r.get("TargetMode") == "External"}
        links = {r.get("ref"): targets[r.attrib["{" + OFFICE + "}id"]] for r in group}
        assert len(links) == len(group) and len(targets) == len(rels)
        return cells, links


class BackfillTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "旧版.xlsx"
        self.dest = self.source.with_name("副本.xlsx")

    def call(self, *args, notes=None, uid=UID):
        data = {"authors": [{"uid": uid, "name": "其他昵称", "notes": notes or []}]}
        run = subprocess.run([sys.executable, "-I", "-B", SCRIPT, *args], input=json.dumps(data),
                             capture_output=True, text=True)
        self.assertEqual(run.stderr, "")
        self.assertEqual(len(run.stdout.splitlines()), 1)
        result = json.loads(run.stdout)
        self.assertEqual(run.returncode, int("error" in result))
        return result

    def test_native_links_flags_preservation_and_round_trip(self):
        fixture(self.source, [dict(C="一  Ａ", Y="缺笔记ID；" + WARNING), dict(C="二", Q=None)],
                {"Q2": HOME + UID, "R2": PGY + UID})
        original = self.source.read_bytes()
        self.assertEqual(self.call("list", self.source), {"authors": [{"uid": UID, "name": "测试作者", "count": 2}]})
        a, b = note("一 A"), note("二", 2)
        result = self.call("repair", self.source, self.dest, notes=[b, a])
        self.assertEqual(result, dict(total=2, added=2, linked=2, missing=0, conflicts=0))
        self.assertEqual(self.source.read_bytes(), original)
        overview, summary_links = read(self.dest, 1)
        detail, detail_links = read(self.dest, 2)
        review, review_links = read(self.dest, 3)
        self.assertEqual(overview["B3"], "1" + ISSUES)
        self.assertEqual(detail["Y2"], WARNING)
        self.assertEqual(review["D3"], WARNING)
        self.assertEqual(review["D2"], "主页提示")
        self.assertEqual(detail["Y3"], "")
        self.assertEqual(review["D4"], "")
        self.assertEqual(detail["G2"], "0")
        self.assertEqual(detail["C2"], "一  Ａ")
        self.assertEqual(detail_links["Q2"], HOME + UID)
        for i, entry in enumerate([a, b], 2):
            url = POST + entry["id"]
            self.assertEqual(summary_links["B" + str(i + 4)], url)
            self.assertEqual(detail["D" + str(i)], entry["id"])
            self.assertEqual(detail["E" + str(i)], url)
            self.assertEqual(review["F" + str(i+1)], entry["id"])
            self.assertEqual(review["G" + str(i+1)], url)
            for c in "CE":
                self.assertEqual(detail_links[c + str(i)], url)
            for c in "EG":
                self.assertEqual(review_links[c + str(i + 1)], url)
        second = self.source.with_name("再次.xlsx")
        self.assertEqual(self.call("repair", self.dest, second), dict(result, added=0))
        for i in range(1, 4):
            self.assertEqual(read(self.dest, i), read(second, i))

    def test_ambiguous_wrong_identity_and_incomplete_evidence(self):
        fixture(self.source, [
            dict(C="重名"), dict(C="重名"), dict(C="目录重名"), dict(C="身份冲突", R=PGY + OTHER),
            dict(C="截断…"), dict(C="异日"), dict(C="冒名"), dict(C="显式冲突", AH="是"),
            dict(C="无用户", Q=None, R=None), dict(C="坏日期", F="2026-02-30"),
            dict(C="错链"), dict(C="重复ID甲"), dict(C="重复ID乙"), dict(C="无效ID"),
        ], {"Q8": HOME + OTHER, "C12": POST + "c" * 24})
        notes = [note("重名"), note("目录重名", 2), note("目录重名", 3), note("身份冲突", 4),
                 note("截断…", 5), note("异日", 6, "2026-03-19"), note("冒名", 7), note("显式冲突", 8),
                 note("无用户", 9), note("坏日期", 10, "2026-02-30"), note("错链", 11),
                 note("重复ID甲", 12), note("重复ID乙", 12), dict(note("无效ID"), id=UID + "/")]
        result = self.call("repair", self.source, self.dest, notes=notes)
        self.assertEqual(result, dict(total=14, added=0, linked=0, missing=14, conflicts=9))
        for index in range(1, 4):
            self.assertEqual(read(self.source, index), read(self.dest, index))

    def test_no_guess_from_display_handle(self):
        fixture(self.source, [dict(C="唯一", R=None)])
        result = self.call("repair", self.source, self.dest, notes=[note("唯一")], uid=OTHER)
        self.assertEqual(result["added"], 0)

    def test_preserve_existing_and_reject_reused_note_ids(self):
        prior = note("已有")
        url = POST + prior["id"]
        fixture(self.source, [dict(C="已有", D=prior["id"], E=url, Y=WARNING), dict(C="误用"),
                              dict(C="完整", R=None, D=note("完整", 2)["id"], F=DAY)],
                {"C2": url, "E2": url})
        result = self.call("repair", self.source, self.dest, notes=[note("误用"), note("完整", 2)])
        self.assertEqual(result, dict(total=3, added=1, linked=2, missing=1, conflicts=1))
        cells, links = read(self.dest, 2)
        self.assertEqual(links["C2"], url)
        self.assertNotIn("E3", cells)
        self.assertEqual(links["E4"], POST + note("完整", 2)["id"])

    def test_batch_with_partial_coverage(self):
        entries = [dict(C=f"模拟标题 {n}", F=SERIAL + n) for n in range(108)]
        entries[1]["C"] += "。。。"
        fixture(self.source, entries)
        notes = [note(e["C"], n + 1, str(dt.date.fromisoformat(DAY) + dt.timedelta(days=n)))
                 for n, e in enumerate(entries) if n % 4]
        result = self.call("repair", self.source, self.dest, notes=list(reversed(notes)))
        self.assertEqual(result, dict(total=108, added=81, linked=81, missing=27, conflicts=0))
        self.assertEqual(len(read(self.dest, 1)[1]), 81)
        self.assertEqual(len(read(self.dest, 2)[1]), 162)
        self.assertEqual(len(read(self.dest, 3)[1]), 162)
        self.assertEqual(self.call("list", self.dest)["authors"][0]["count"], 27)

    def test_refuse_overwrite_symlink_and_invalid_workbook(self):
        fixture(self.source, [dict(C="新")])
        original = self.source.read_bytes()
        self.dest.symlink_to(self.source)
        for path in (self.dest, self.source):
            self.assertIn("error", self.call("repair", self.source, path, notes=[note("新")]))
        self.assertEqual(self.source.read_bytes(), original)
        self.assertTrue(self.dest.is_symlink())
        bad = self.source.with_name("无效.xlsx")
        bad.write_bytes(b"invalid")
        self.assertIn("error", self.call("list", bad))
        self.assertIn("error", self.call("repair", self.source, bad))
        self.assertEqual(bad.read_bytes(), b"invalid")


if __name__ == "__main__":
    unittest.main()
