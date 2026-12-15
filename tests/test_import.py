"""Offline integration tests. Run python3 -I -B tests/test_import.py."""
import contextlib
import datetime as dt
import io
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZipFile

spec = importlib.util.spec_from_file_location("pgy_import", Path(__file__).resolve().parents[1] /
                                              "Resources" / "pgy_import.py")
pgy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pgy)

HOME = "https://www.xiaohongshu.com/user/profile/creator1"
POST = "https://www.xiaohongshu.com/explore/"
DAY = dt.date(2026, 8, 12)
SERIAL = (DAY - dt.date(1899, 12, 30)).days
NAMES = ("博主昵称 小红书ID 笔记标题 笔记ID 笔记链接 发布时间 阅读 点赞 收藏 是否跨域 外溢进店量 "
         "外溢进店人数 外溢原标签 推广标记 笔记类型 封面 博主主页 蒲公英链接 采集时间 快照ID "
         "普通列表完整 跨域列表完整 匹配方式 采集状态 质量标记 量排名 量对照数 量对照中位数 "
         "量相对倍数 人数排名 人数对照数 人数对照中位数 人数相对倍数 匹配冲突").split()


def nid(n):
    return f"{n:024x}"


def column(n):
    out = ""
    while n:
        n, pos = divmod(n - 1, 26)
        out = chr(65 + pos) + out
    return out


def write_table(filename, rows, *, legacy=False, links=None, old_dates=False):
    """Minimal XLSX with sparse cells, a real hyperlink relation and an optional cached formula."""
    xml = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    cells = []
    for i, row in enumerate(rows, 1):
        cells.append(f'<row r="{i}">')
        for j, value in enumerate(row, 1):
            ref = f"{column(j)}{i}"
            if value is None:
                continue
            if isinstance(value, tuple):
                cells.append(f'<c r="{ref}"><f>{value[0]}</f><v>{value[1]}</v></c>')
            elif isinstance(value, int):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        cells.append("</row>")
    targets = []
    refs = []
    for k, (addr, url) in enumerate((links or {}).items()):
        targets.append(f'<Relationship Id="n{k}" Type="{r}/hyperlink" Target={quoteattr(url)} TargetMode="External"/>')
        refs.append(f'<hyperlink ref="{addr}" r:id="n{k}"/>')
    main_name = "蒲公英" if legacy else "全部笔记明细"
    with ZipFile(filename, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{xml}" xmlns:r="{r}">'
                   f'<workbookPr date1904="{int(old_dates)}"/><sheets>'
                   f'<sheet name="{main_name}" sheetId="1" r:id="s1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{rel}">'
                   f'<Relationship Id="s1" Type="{r}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{xml}" xmlns:r="{r}">'
                   f'<sheetData>{"".join(cells)}</sheetData><hyperlinks>{"".join(refs)}</hyperlinks></worksheet>')
        z.writestr("xl/worksheets/_rels/sheet1.xml.rels", f'<Relationships xmlns="{rel}">'
                   f'{"".join(targets)}</Relationships>')


def note(n, **overrides):
    data = dict(博主昵称="测试甲", 小红书ID="0001", 笔记标题=f"标题{n}", 笔记ID=nid(n),
                发布时间=SERIAL, 阅读=1000, 点赞=33, 收藏=20, 是否跨域="是", 博主主页=HOME,
                外溢进店量=15, 外溢进店人数=5, 外溢原标签="外溢进店量|外溢进店人数",
                推广标记="未知", 笔记类型="视频笔记", 快照ID="snapshot1", 匹配冲突="否",
                普通列表完整="是", 跨域列表完整="是", 匹配方式="笔记ID", 采集状态="已采集")
    data.update(overrides)
    return [data.get(key) for key in NAMES]


class ImportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="pgy-import-fixture-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root / "fixture.xlsx"
        self.lib = self.root / "outputs/随手PO知识库V2"
        self.cases = [{"笔记ID": nid(i), "选题": f"A{i:03d} 测试", "产品标签": ["面膜"]} for i in range(1, 6)]
        pgy.store(self.lib / "新版案例.json", self.cases)
        (self.lib / "核对").mkdir()
        (self.lib / "核对/开头升级全列验收.ndjson").write_text(
            json.dumps({"笔记ID": nid(1), "record_id": "record-1"}), encoding="utf-8")
        # 00:30 in Shanghai must stay on the local publication date.
        milliseconds = int(dt.datetime(2026, 8, 11, 16, 30, tzinfo=dt.timezone.utc).timestamp() * 1000)
        directory_rows = []
        for i, title in enumerate(["标题1", "标题2", "同名", "同名", "标题5"], 1):
            directory_rows.append({"id": nid(i), "noteCard": {"displayTitle": title, "time": milliseconds,
                                  "user": {"userId": "creator1"}}})
        pgy.store(self.root / "博主分析/creator1/笔记目录.json", directory_rows)

    def v2(self, *rows):
        write_table(self.file, [NAMES, *rows])
        return pgy.analyze(self.file, self.root)

    def test_legacy_optional_link_title_join_and_unknown_unit(self):
        write_table(self.file, [
            [None, "测试甲"], [None, "小红书 ID", "0001"],
            [None, "小红书主页链接", "打开"], [None, "蒲公英链接", "打开"],
            [None, "笔记标题", "发布时间", "阅读", "点赞", "收藏", "是否跨域", "外溢进店量"],
            [None, "标题1", SERIAL, 112, 13, 7, "是", 0],
            [None, "标题已修改", SERIAL, 99, 22, 3, "是", 47],
            [None, "同名", SERIAL, 121, 11, 2, "否", None],
        ], legacy=True, links={"C3": HOME+"?tracking=unwanted", "B7": POST+nid(2)+"?secret=omit"})
        rows = pgy.analyze(self.file, self.root, "测试甲")
        first, second, ambiguous = rows
        self.assertEqual((first["来源行"], first["发布时间"], first["案例编号"], first["关联记录ID"]),
                         (6, str(DAY), "A001", "record-1"))
        self.assertEqual(first["原表外溢"], 0)
        self.assertIsNone(first["外溢进店量"])
        self.assertIsNone(first["外溢进店人数"])
        self.assertIn("旧表未区分口径", first["质量标记"])
        self.assertEqual(second["笔记链接"], POST+nid(2))
        self.assertEqual(second["案例编号"], "A002")
        self.assertEqual(second["原表排名"], 1)
        self.assertEqual(first["快照ID"], second["快照ID"])
        self.assertIsNone(ambiguous["笔记ID"])
        self.assertIn("目录重名", ambiguous["质量标记"])
        self.assertIsNone(ambiguous["原表外溢"])
        self.assertEqual(pgy.report(rows)["已配外溢"], 2)
        with self.assertRaises(ValueError):
            pgy.analyze(self.file, self.root, "测试乙")

    def test_independent_ranks_ties_and_peer_boundaries(self):
        rows = self.v2(note(1, 外溢进店量=99, 外溢进店人数=0, 量排名=888),
                       note(2, 阅读=800, 外溢进店量=10), note(3, 阅读=1200, 外溢进店量=20),
                       note(4, 外溢进店量=20), note(5, 外溢进店量=40), note(6, 外溢进店量=80),
                       note(7, 阅读=799, 外溢进店量=90), note(8, 阅读=1201, 外溢进店量=40))
        self.assertEqual([rows[0][k] for k in ("量排名", "量对照数", "量对照中位数", "量相对倍数")],
                         [1, 5, 20, 4.95])
        self.assertEqual(rows[0]["人数排名"], 8)
        self.assertEqual(rows[0]["人数相对倍数"], 0)
        self.assertEqual(rows[0]["量分组"], "优先复看")
        self.assertEqual(rows[0]["研究分组"], "优先复看")
        self.assertEqual(rows[2]["量排名"], rows[3]["量排名"])
        self.assertEqual(rows[1]["量排名"], 8)

    def test_identity_conflict_and_duplicate(self):
        rows = self.v2(note(1, 笔记链接=POST+nid(2)), note(2, 匹配冲突="是"),
                       note(3, 博主主页=HOME+"other"), note(4, 笔记标题="标题5"),
                       note(5), note(5, 笔记标题="改过标题"))
        for row in rows:
            self.assertEqual(row["匹配冲突"], "是")
            self.assertIsNone(row["案例编号"])
            self.assertIsNone(row["关联记录ID"])
            self.assertIsNone(row["量排名"])
        self.assertEqual({r["来源行"] for r in rows if "同批重复" in r["质量标记"]}, {6, 7})

    def test_distinct_authors_and_snapshots(self):
        rows = self.v2(note(1), note(1, 快照ID="snapshot2", 外溢进店量=90),
                       note(22, 博主昵称="测试乙", 小红书ID="0002", 博主主页=HOME+"other"))
        self.assertEqual(pgy.report(rows)["快照数"], 3)
        self.assertEqual([row["量样本数"] for row in rows], [1, 1, 1])
        self.assertEqual(rows[1]["案例编号"], "A001")

    def test_unknown_zero_partial_and_outlier(self):
        rows = self.v2(note(1, 外溢进店量=0, 外溢进店人数=None),
                       note(2, 外溢进店量="-", 外溢进店人数="1，001"),
                       note(3, 外溢进店量="1.2万+", 外溢进店人数=None),
                       note(4, 跨域列表完整="否"), note(5, 匹配方式="仅跨域列表"),
                       note(6, 是否跨域="待核实"), note(7, 是否跨域="否", 外溢进店量=None, 外溢进店人数=None),
                       note(8, 阅读=0), note(9, 外溢进店量=("1+1", 2)))
        self.assertEqual(rows[0]["外溢进店量"], 0)
        self.assertIsNone(rows[0]["外溢进店人数"])
        self.assertEqual(rows[1]["外溢进店人数"], 1001)
        self.assertIn("高于阅读", rows[1]["质量标记"])
        self.assertIsNone(rows[1]["人数相对倍数"])
        self.assertIsNone(rows[2]["外溢进店量"])
        self.assertEqual(rows[2]["外溢进店量原文"], "1.2万+")
        self.assertIn("未读到进店", rows[2]["质量标记"])
        for row in rows[3:7]:
            self.assertIsNone(row["量排名"])
            self.assertIsNone(row["人数排名"])
        self.assertIn("列表不完整", rows[3]["质量标记"])
        self.assertEqual(rows[6]["研究分组"], "非跨域")
        self.assertIsNone(rows[7]["量相对倍数"])
        self.assertIsNone(rows[8]["外溢进店量"])

    def test_zero_median_and_fewer_than_five_controls(self):
        rows = self.v2(*(note(i, 外溢进店量=0, 外溢进店人数=None if i > 4 else 3) for i in range(1, 7)))
        self.assertEqual(rows[0]["量分组"], "中位数为零")
        self.assertIsNone(rows[0]["量相对倍数"])
        self.assertEqual(rows[0]["人数分组"], "对照不足")

    def test_link_sanitization_and_missing_id(self):
        for link in ["http://xiaohongshu.com/explore/"+nid(1), "https://xiaohongshu.com.invalid/a",
                     "https://u:p@www.xiaohongshu.com/explore/"+nid(1), "file:///tmp/unused"]:
            self.assertFalse(pgy.link(link))
        rows = self.v2(note(1, 笔记ID=None, 笔记链接=POST+nid(1)+"?token=omit#hide",
                            封面="https://dummy.invalid/cover?signature=omit"),
                       note(2, 笔记ID="错号"), note(4, 笔记ID=None, 笔记标题="无目录匹配"))
        self.assertEqual(rows[0]["笔记链接"], POST+nid(1))
        self.assertNotIn("封面", rows[0])
        self.assertNotIn("omit", json.dumps(rows))
        self.assertIsNone(rows[1]["案例编号"])
        self.assertIsNone(rows[2]["案例编号"])

    def test_bad_schema_date_and_creator(self):
        for malformed in [[["笔记标题"], ["测试"]], [NAMES, note(1, 快照ID=None)],
                          [NAMES, note(1, 博主主页=None, 小红书ID=None)]]:
            write_table(self.file, malformed)
            with self.assertRaises(ValueError):
                pgy.analyze(self.file, self.root)
        write_table(self.file, [NAMES, note(1)], old_dates=True)
        with self.assertRaises(ValueError):
            pgy.analyze(self.file, self.root)

    def test_extra_columns_not_archived_and_ambiguous_headers_rejected(self):
        write_table(self.file, [NAMES + ["内部备注", "原表外溢", "量分组"],
                                note(1) + ["fixture-private", 12, "fixture-private"]])
        rows = pgy.analyze(self.file, self.root)
        self.assertNotIn("内部备注", rows[0])
        self.assertNotIn("fixture-private", json.dumps(rows))
        self.assertIsNone(rows[0]["原表外溢"])
        write_table(self.file, [NAMES + ["阅读"], note(1) + [22]])
        with self.assertRaises(ValueError):
            pgy.analyze(self.file, self.root)

    def test_no_partial_json_on_interruption(self):
        rows = self.v2(note(1))
        folder = self.root / "交付/蒲公英商业知识库V3/批次"
        with patch.object(pgy.os, "fsync", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                pgy.append_batches(self.root, rows)
        self.assertEqual(list(folder.iterdir()), [])
        self.assertEqual(pgy.append_batches(self.root, rows), 1)
        self.assertEqual(pgy.read(next(folder.glob("*.json"))), rows)

    def test_renamed_snapshots_use_profile_as_primary_identity(self):
        rows = self.v2(note(1), note(20, 博主主页=HOME + "other"))
        self.assertEqual(pgy.append_batches(self.root, rows), 2)
        folder = self.root / "交付/蒲公英商业知识库V3/批次"
        next(folder.glob("*.json")).rename(folder / "renamed.json")
        self.assertEqual(pgy.append_batches(self.root, rows), 0)
        self.assertEqual(len(list(folder.iterdir())), 2)

    def test_no_writes_through_symlinks(self):
        rows = self.v2(note(1))
        other = self.root / "separate"
        other.mkdir()
        (self.root / "交付").symlink_to(other, target_is_directory=True)
        with self.assertRaises((OSError, ValueError)):
            pgy.append_batches(self.root, rows)
        self.assertEqual(list(other.iterdir()), [])

    def test_pgy_and_public_note_ids_must_agree(self):
        pgy_note = "https://pgy.xiaohongshu.com/solar/pre-trade/note-detail/"
        pgy_detail = "https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/"
        self.assertIsNone(pgy.note_id(pgy_detail + nid(1)))
        write_table(self.file, [NAMES, note(1, 笔记链接=pgy_note+nid(2)),
                                note(2, 笔记链接=POST+nid(2)),
                                note(3, 笔记ID=None, 笔记链接=pgy_note+nid(3)+"?ignore=yes"),
                                note(4, 笔记ID=None, 笔记链接="打开原帖")],
                    links={"C3": pgy_note+nid(1), "E5": POST+nid(4)+"?ignore=yes"})
        rows = pgy.analyze(self.file, self.root)
        for row in rows[:2]:
            self.assertEqual(row["匹配冲突"], "是")
            self.assertIn("身份冲突", row["质量标记"])
            self.assertIsNone(row["量排名"])
            self.assertIsNone(row["关联记录ID"])
        self.assertEqual(rows[2]["笔记链接"], POST+nid(3))
        self.assertEqual(rows[2]["案例编号"], "A003")
        self.assertEqual(rows[3]["笔记链接"], POST+nid(4))
        self.assertEqual(rows[3]["案例编号"], "A004")

    def test_creator_profile_mismatch_but_handles_are_independent(self):
        base = "https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/"
        public = "https://www.xiaohongshu.com/user/profile/"
        rows = self.v2(note(20, 博主主页=public+nid(77), 蒲公英链接=base+nid(77), 小红书ID="0001"),
                       note(21, 博主主页=public+nid(77), 蒲公英链接=base+nid(78), 小红书ID="0001"))
        self.assertEqual(rows[0]["量排名"], 1)
        self.assertNotIn("身份冲突", rows[0]["质量标记"])
        self.assertIn("身份冲突", rows[1]["质量标记"])
        self.assertIsNone(rows[1]["笔记ID"])
        self.assertIsNone(rows[1]["量排名"])

    def test_cache_can_match_without_local_library(self):
        empty = self.root / "new-device"
        cache = empty / ".编导工作台/feishu.json"
        case = dict(笔记ID=nid(10).upper(), 选题="C10 合成测试", record_id="fixture-link",
                    产品标签=["标签甲"])
        pgy.store(cache, {"rows": {"cases": [case], "metrics": []}})
        write_table(self.file, [NAMES, note(10)])
        row, = pgy.analyze(self.file, empty)
        self.assertEqual(row["案例编号"], "C10")
        self.assertEqual(row["关联记录ID"], "fixture-link")
        self.assertEqual(row["产品标签"], ["标签甲"])
        self.assertFalse((empty / "outputs").exists())
        self.assertFalse((empty / "交付").exists())

    def test_cache_takes_priority_without_hiding_ambiguous_matches(self):
        cache = self.root / ".编导工作台/feishu.json"
        def cloud(n):
            return dict(笔记ID=nid(n), 选题=f"C{n} 合成测试", record_id=f"fixture-{n}")
        pgy.store(cache, {"rows": {"cases": [cloud(1), cloud(2), cloud(2), cloud(3)]}})
        pgy.store(self.lib / "创作增量/cases/extra.json", self.cases[2])
        first, duplicate_cloud, duplicate_local, local = self.v2(note(1), note(2), note(3), note(4))
        self.assertEqual((first["案例编号"], first["关联记录ID"]), ("C1", "fixture-1"))
        self.assertEqual(local["案例编号"], "A004")
        for row in (duplicate_cloud, duplicate_local):
            self.assertEqual(row["匹配冲突"], "是")
            self.assertIsNone(row["案例编号"])
            self.assertIsNone(row["关联记录ID"])

    def test_cache_missing_record_id_does_not_reuse_other_library_link(self):
        pgy.store(self.root / ".编导工作台/feishu.json", {"rows": {"cases": [
            dict(笔记ID=nid(1), 选题="C1 合成测试")]}})
        row, = self.v2(note(1))
        self.assertEqual(row["案例编号"], "C1")
        self.assertIsNone(row["关联记录ID"])

    def test_exact_metric_matches_excel_precision(self):
        self.assertEqual(pgy.number("999,999,999,999,999"), 999999999999999)
        for raw in ["1,000,000,000,000,000", 1000000000000000, False, "3.1万", "100+", "10,00"]:
            self.assertIsNone(pgy.number(raw))

    def test_history_reorders_source_rows_without_overwriting(self):
        first = self.v2(note(1), note(2))
        pgy.append_batches(self.root, first)
        folder = self.root / "交付/蒲公英商业知识库V3/批次"
        initial = next(folder.glob("*.json"))
        archived = initial.read_bytes(), initial.stat().st_mtime_ns
        self.assertEqual([r["来源行"] for r in pgy.read(initial)], [2, 3])
        # A new capture preceding an existing one must not be written when the old one was edited.
        conflict = self.v2(note(4, 快照ID="snapshot2"), note(2), note(1, 外溢进店人数=888))
        with self.assertRaises(ValueError):
            pgy.append_batches(self.root, conflict)
        self.assertEqual(list(folder.glob("*.json")), [initial])
        combined = self.v2(note(4, 快照ID="snapshot2"), note(2), note(1))
        pgy.append_batches(self.root, combined)
        pgy.append_batches(self.root, combined)
        self.assertEqual(len(list(folder.glob("*.json"))), 2)
        self.assertEqual((initial.read_bytes(), initial.stat().st_mtime_ns), archived)
        with self.assertRaises(ValueError):
            pgy.append_batches(self.root, first[:1])

    def test_legacy_order_agnostic_snapshot(self):
        head = [[None, "测试甲"], [None, "小红书 ID", "0001"],
                [None, "笔记标题", "发布时间", "阅读", "点赞", "收藏", "是否跨域", "外溢进店量"]]
        notes = [[None, "标题1", SERIAL, 112, 13, 7, "是", 0],
                 [None, "标题2", SERIAL, 99, 22, 3, "是", 47]]
        for rows in [head + notes, [[], []] + head + list(reversed(notes))]:
            write_table(self.file, rows, legacy=True)
            pgy.append_batches(self.root, pgy.analyze(self.file, self.root))
        self.assertEqual(len(list((self.root / "交付").rglob("*.json"))), 1)

    def test_reimport_initial_snapshot(self):
        initial = self.v2(note(1), note(2))
        base = self.root / "交付/蒲公英商业知识库V3"
        pgy.store(base / "商业数据.json", initial)
        self.assertEqual(pgy.append_batches(self.root, self.v2(note(2), note(1))), 0)
        edited = self.v2(note(1, 外溢进店量=80), note(2), note(3, 快照ID="next"))
        with self.assertRaises(ValueError):
            pgy.append_batches(self.root, edited)
        self.assertFalse((base / '批次').exists())
        self.assertEqual(pgy.append_batches(self.root, self.v2(note(3, 快照ID="next"))), 1)

    def test_reimport_only_adds_links_and_keeps_archived_snapshot(self):
        def cli():
            args = ["pgy_import.py", str(self.file), "--root", str(self.root), "--append"]
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()) as output:
                pgy.main()
            result = json.loads(output.getvalue())
            return result["本地新增快照"], result["本地补链条数"]

        base = self.root / "交付/蒲公英商业知识库V3"
        # The first ID was already resolved in the local directory. Only the second is new.
        old = self.v2(note(1, 笔记ID=None, 质量标记="缺笔记ID"),
                      note(9, 笔记ID=None, 质量标记="缺笔记ID；普通字段缺失", 收藏=None))
        self.assertEqual(cli(), (1, 0))
        archive, = (base / "批次").glob("*.json")
        original = archive.read_bytes(), archive.stat().st_mtime_ns
        self.v2(note(9, 笔记链接=POST+nid(9)+"?secret=ignore", 质量标记="普通字段缺失", 收藏=None), note(1))
        self.assertEqual(cli(), (0, 1))
        self.assertEqual(cli(), (0, 0))
        self.assertEqual(pgy.append_result(self.root, old), (0, 0))
        self.assertEqual((archive.read_bytes(), archive.stat().st_mtime_ns), original)
        sidecar, = (base / "补链").glob("*.json")
        self.assertEqual(list(pgy.read(sidecar).values()), [nid(9)])
        rows = pgy.Store(self.root).load()["metrics"]
        self.assertEqual([(r['批'], r['原帖']) for r in rows], [(1, POST+nid(1)), (1, POST+nid(9))])
        self.assertEqual(rows[1]["质量标记"], "普通字段缺失、待补案例、推广未知")
        self.assertEqual(rows[1]["量排名"], old[1]["量排名"])

    def test_repair_rejects_modified_observations_and_partial_conflicts(self):
        old = self.v2(note(9, 笔记ID=None, 阅读="1.2万+", 收藏=0), note(10, 笔记ID=None))
        pgy.append_batches(self.root, old)
        fixed = self.v2(note(9, 阅读="1.2万+", 收藏=0), note(10))
        base = self.root / "交付/蒲公英商业知识库V3"
        for changed in (dict(笔记标题="另一标题"), dict(发布时间="2025-01-01"), dict(阅读原文="1.3万+"),
                        dict(阅读=12000), dict(点赞=0), dict(收藏=None), dict(外溢进店量=0),
                        dict(外溢进店人数=1), dict(是否跨域='否'), dict(匹配冲突='是'),
                        dict(笔记链接=POST+nid(11)), dict(质量标记="其他提示"), dict(推广标记="是")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                pgy.append_result(self.root, [fixed[1], dict(fixed[0], **changed), dict(fixed[0], 快照ID="new")])
        self.assertEqual(len(list(base.rglob("*.json"))), 1)
        self.assertEqual(pgy.append_result(self.root, [fixed[0], old[1]]), (0, 1))
        for conflict in ([dict(fixed[0], 笔记ID=nid(11), 笔记链接=POST+nid(11)), fixed[1]],
                         [old[0], dict(fixed[1], 笔记ID=nid(9), 笔记链接=POST+nid(9))]):
            with self.assertRaises(ValueError):
                pgy.append_result(self.root, conflict)
        self.assertEqual(pgy.append_result(self.root, [old[0], fixed[1]]), (0, 1))
        self.assertEqual(pgy.append_result(self.root, fixed), (0, 0))
        self.assertEqual([r["原帖"] for r in pgy.Store(self.root).metrics()], [POST+nid(9), POST+nid(10)])

    def test_repair_requires_missing_identity_unique_full_title_and_date(self):
        cases = [dict(笔记ID=nid(7), 笔记链接=POST+nid(7)), dict(笔记ID=None, 匹配冲突="是"),
                 dict(笔记ID=None, 笔记标题="省略…"), dict(笔记ID=None, 发布时间=None),
                 dict(笔记ID=None, 笔记标题="同名"), dict(笔记ID=None, 笔记链接="https://xhslink.com/abc")]
        for i, opts in enumerate(cases):
            with self.subTest(opts=opts):
                root = self.root / str(i)
                old = self.v2(note(9, **opts))
                pgy.append_batches(root, old)
                fixed = self.v2(note(9, 笔记标题=old[0]["笔记标题"], 发布时间=opts.get("发布时间", SERIAL)))
                with self.assertRaises(ValueError):
                    pgy.append_result(root, fixed)
        first = self.v2(note(8, 笔记ID=None), note(10, 笔记标题="标题8"))
        pgy.append_batches(self.root, first)
        with self.assertRaises(ValueError):
            pgy.append_result(self.root, self.v2(note(8), note(10, 笔记标题="标题8")))

    def test_repair_base_file_is_bound_to_original_observation(self):
        old = self.v2(note(8, 笔记ID=None))
        base = self.root / "交付/蒲公英商业知识库V3"
        archive = base / "商业数据.json"
        pgy.store(archive, old)
        self.assertEqual(pgy.append_result(self.root, self.v2(note(8))), (0, 1))
        self.assertEqual(pgy.read(archive), old)
        self.assertEqual(pgy.Store(self.root).metrics()[0]["原帖"], POST+nid(8))
        archive.write_text(json.dumps([dict(old[0], 阅读=1)]), encoding="utf-8")
        self.assertNotIn("原帖", pgy.Store(self.root).metrics()[0])

    def test_repair_symlink_or_malformed_sidecar_cannot_replace_links(self):
        original = self.v2(note(8, 笔记ID=None))
        fixed = self.v2(note(8))
        pgy.append_batches(self.root, original)
        base = self.root / "交付/蒲公英商业知识库V3"
        other = self.root / "separate"
        other.mkdir()
        (base / "补链").symlink_to(other, target_is_directory=True)
        with self.assertRaises(ValueError):
            pgy.append_result(self.root, fixed)
        self.assertFalse(list(other.iterdir()))
        (base / "补链").unlink()
        pgy.append_result(self.root, fixed)
        sidecar, = (base / "补链").glob("*.json")
        sidecar.write_text(sidecar.read_text().replace(nid(8), nid(9)), encoding='utf-8')
        data = pgy.Store(self.root).load()
        self.assertTrue(data['warnings'])
        self.assertNotIn('原帖', data['metrics'][0])
        with self.assertRaises(ValueError):
            pgy.append_result(self.root, fixed)

    def test_preview_separates_metrics_and_creators(self):
        rows = self.v2(note(1, 外溢进店人数=0, 外溢进店量=1001), note(2, 匹配冲突="是"),
                       note(9, 博主昵称="测试乙", 博主主页=HOME+"other", 外溢进店量=None))
        preview = pgy.preview(rows)
        self.assertEqual(preview["快照数"], 2)
        a,b=preview["按博主"]
        self.assertEqual(a["冲突行"],1)
        self.assertEqual(a["缺笔记ID"],1)
        self.assertEqual(a["有数值的行数"]["外溢进店人数"],2)
        self.assertEqual(b["有数值的行数"]["外溢进店量"],0)
        self.assertEqual([r["来源行"] for r in a["待核对明细"]],[2,3])
    def test_preview_and_idempotent_reimport(self):
        self.v2(note(1))
        def cli(*options):
            args = ["pgy_import.py", str(self.file), "--root", str(self.root), *options]
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                pgy.main()
        cli()
        self.assertFalse((self.root / "交付").exists())
        cli("--append")
        def saved():
            return {f.name: (f.stat().st_mtime_ns, f.read_bytes()) for f in (self.root / "交付").rglob("*.json")}
        first = saved()
        self.assertEqual(len(first), 1)
        cli("--append")
        self.assertEqual(saved(), first)
        self.v2(note(1, 外溢进店量=999))
        with self.assertRaises(ValueError):
            cli("--append")
        self.assertEqual(saved(), first)
        self.v2(note(1, 快照ID="new"))
        cli("--append")
        self.assertEqual(len(saved()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
