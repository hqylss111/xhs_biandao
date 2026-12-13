"""Exercise cell mappings with synthetic local data only."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Resources'))
import store
from sync_rows import FIELDS, check_fallbacks, decode, encode, equivalent, key


class SyncRowsTest(unittest.TestCase):
    def setUp(self):
        self.draft = dict(选题与产品='产品甲', 项目编号='D-' + '1' * 20, 版本=2,
                          口播草稿='一行\n另一行', 参考案例='A01,B03', 创作目标='说明用法',
                          参考框架='先展示', 封面='封面\n第二行', 笔记标题='试用', 怎么拍='近景',
                          保存时间='2025-01-02T11:00:00+08:00', 笔记配文='旧配文')
        self.draft['BF 必讲内容'] = '按资料核对'
        self.ex = store.validate('体验', dict(产品='产品甲', 记录日期='2025-01-02',
                                         本人原话='易推开', 一句话体验='试用体验'))
        self.review = store.validate('复盘', dict(产品='产品甲', 作品='试用', 版本='V1',
            投流状态='未知', 统计时点='1天', 作品标识='demo', 观察='无评论', 下次验证='试新标题',
            点赞=0, 体验编号=self.ex['体验编号']))
        self.metric = dict(笔记标题='样例', 发布时间='2025-01-01', 快照ID='batch-1', 小红书ID='example',
                           阅读=0, 外溢原标签='旧表未区分', 原表外溢=7, 旧表=True, 是否跨域='待核实',
                           产品标签=['眼部', '试用'], 来源行=1, 案例编号='A01')
        self.case_ids = {'A01': 'recExample'}
        self.ex_ids = {self.ex['体验编号']: 'recExperience'}

    def roundtrip(self, kind, row):
        before = json.dumps(row, sort_keys=True)
        cells = encode(kind, row, self.case_ids, self.ex_ids)
        self.assertLessEqual(cells.keys(), set(FIELDS[kind]))
        received = dict(cells, record_id='recTest')
        if '产品体验' in received:
            received['体验编号'] = self.ex['体验编号']
        decoded = decode(kind, received)
        self.assertEqual(decoded['record_id'], 'recTest')
        self.assertEqual(key(kind, row), key(kind, decoded))
        self.assertTrue(equivalent(kind, row, decoded))
        self.assertEqual(before, json.dumps(row, sort_keys=True))
        return cells, decoded

    def test_draft_metadata_and_legacy(self):
        cells, decoded = self.roundtrip('drafts', self.draft)
        self.assertIn('封面｜封面\n第二行', cells['笔记配文'])
        self.assertIn('笔记标题｜试用', cells['笔记配文'])
        self.assertEqual(decoded['参考框架'], '先展示')
        self.assertFalse(equivalent('drafts', self.draft, dict(decoded, 创作目标='修改')))
        self.assertNotEqual(key('drafts', self.draft), key('drafts', dict(decoded, 版本=3)))
        with self.assertRaises(ValueError):
            decode('drafts', dict(cells, 笔记配文='被修改'))
        with self.assertRaises(ValueError):
            decode('drafts', dict(cells, 参考框架=cells['参考框架'][:-2]))
        legacy = dict(record_id='recDemo', 选题与产品='示例', 参考框架='原文', 进度=['完成'])
        decoded = decode('drafts', legacy)
        self.assertEqual(decoded['项目编号'], 'D-' + store.digest('recDemo'))
        self.assertEqual(decoded['版本'], 1)
        self.assertTrue(equivalent('drafts', legacy, decoded))

    def test_journal_links_and_counts(self):
        cells, _ = self.roundtrip('experiences', dict(self.ex, 脚本记录ID='recScript'))
        self.assertEqual(cells['我的脚本'], [{'id': 'recScript'}])
        cells, decoded = self.roundtrip('reviews', self.review)
        self.assertEqual(cells['产品体验'], [{'id': 'recExperience'}])
        self.assertEqual(decoded['统计时点'], '24h')
        self.assertEqual(decoded['点赞'], 0)
        self.assertNotIn('阅读', cells)
        self.assertFalse(equivalent('reviews', self.review, dict(decoded, 阅读=0)))
        with self.assertRaises(ValueError):
            encode('reviews', self.review, {}, {})
        with self.assertRaises(ValueError):
            decode('reviews', cells)
        with self.assertRaises(ValueError):
            encode('reviews', dict(self.review, 统计时点='72h'), {}, self.ex_ids)
        with self.assertRaises(ValueError):
            encode('experiences', dict(self.ex, 本人原话='不同原话'), {}, {})

    def test_snapshot_fallback_and_old_unit(self):
        cells, decoded = self.roundtrip('metrics', self.metric)
        expected = hashlib.sha256('["batch-1","example",["2025-01-01","样例"]]'.encode()).hexdigest()
        self.assertEqual(cells['快照作品键'], expected)
        self.assertEqual(cells['原案例'], [{'id': 'recExample'}])
        self.assertEqual(decoded['产品标签'], '眼部、试用')
        self.assertNotIn('外溢进店量', decoded)
        self.assertTrue(decoded['旧表'])
        self.assertEqual(decoded['是否跨域'], '待核实')
        self.assertTrue(equivalent('metrics', self.metric, dict(decoded, 来源行=4)))
        self.assertFalse(equivalent('metrics', self.metric, dict(decoded, 原表外溢=8)))
        self.assertFalse(equivalent('metrics', dict(self.metric, 关联记录ID='recOther'), decoded))
        first = dict(self.metric, 笔记ID='a' * 24)
        with self.assertRaises(ValueError):
            check_fallbacks([first, self.metric])
        check_fallbacks([first, dict(first, 笔记ID='b' * 24)])
        with self.assertRaises(ValueError):
            decode('metrics', dict(cells, 快照ID='batch-2'))

    def test_current_snapshot_and_url_normalization(self):
        profile = 'https://www.xiaohongshu.com/user/profile/' + 'a' * 24
        row = dict(笔记标题='示例', 快照ID='batch', 笔记ID='b' * 24, 博主主页=profile,
                   外溢进店人数=0, 人数相对倍数=1.025, 外溢原标签='未知', 阅读原文='近千')
        cells, decoded = self.roundtrip('metrics', row)
        self.assertNotIn('阅读', decoded)
        self.assertNotIn('阅读原文', cells)
        self.assertEqual(decoded['外溢原标签'], '未知')
        self.assertNotIn('原表外溢', decoded)
        cells['博主主页'] = '[主页](' + profile + ')'
        self.assertTrue(equivalent('metrics', row, decode('metrics', cells)))

    def test_rejected_values(self):
        for patch in [dict(原表外溢=True), dict(阅读=float('nan')), dict(阅读=-1), dict(阅读=0.25),
                      dict(外溢进店量=0), dict(匹配冲突='是'), dict(笔记标题='<at id="x">'),
                      dict(关联记录ID='recOther'), dict(博主主页='https://example.org/'),
                      dict(笔记链接='https://www.xiaohongshu.com/?secret=x')]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                encode('metrics', {**self.metric, **patch}, self.case_ids, {})
        with self.assertRaises(ValueError):
            encode('cases', {}, {}, {})


if __name__ == '__main__':
    unittest.main()
