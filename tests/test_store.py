"""Exercise the isolated CLI with disposable synthetic workspaces."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROGRAM = Path(__file__).resolve().parents[1] / 'Resources' / 'store.py'
V2 = Path('outputs/随手PO知识库V2')
V3 = Path('交付/蒲公英商业知识库V3')
V4 = Path('交付/个人创作库V4')
EX = dict(产品='示例产品', 一句话体验='体验摘要', 本人原话='示例原话', 记录日期='2024-01-02')
REVIEW = dict(作品='示例笔记', 产品=EX['产品'], 版本='V1', 作品标识='sample-post',
              统计时点='1天', 投流状态='未知', 观察='样本不足', 下次验证='换开头', 阅读=0)


class StoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'workspace'
        self.root.mkdir()

    def run_store(self, action='load', payload=None, error=False):
        result = subprocess.run([sys.executable, '-I', '-B', str(PROGRAM), str(self.root)],
                                input=json.dumps(dict(action=action, payload=payload or {})),
                                check=True, capture_output=True, text=True, timeout=10)
        data = json.loads(result.stdout)
        self.assertFalse(result.stderr)
        key = 'error' if error else 'result'
        self.assertEqual(set(data), {key}, data.get('error'))
        return data[key]

    def put(self, path, data):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(data), encoding='utf-8')
        return dest

    def test_empty_read_creates_nothing(self):
        rows = self.run_store()
        self.assertEqual(set(rows), set('cases decisions rules metrics drafts experiences reviews warnings'.split()))
        self.assertFalse(any(rows.values()))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_first_launch(self):
        self.root = self.root / 'local' / 'new'
        self.assertFalse(any(self.run_store().values()))
        self.assertFalse(self.root.exists())
        saved = self.run_store('draft', dict(选题与产品='测试'))
        self.assertEqual(saved['版本'], 1)
        self.assertEqual(self.run_store()['drafts'], [saved])

    def test_sources_and_privacy(self):
        code = 'a' * 24
        url = 'https://www.xiaohongshu.com/explore/' + code
        source = url + '?xsec_token=secret'
        row = dict(选题='T01 示例', 博主=['甲', '乙'], 笔记ID=code, 原帖='[题目](' + source + ')',
                   证据边界='https://example.invalid/secret', 旧库案例=[dict(id='secret')])
        self.put(V2 / '新版案例.json', [row])
        self.put(V2 / '创作增量/cases/new.json', dict(row, 选题='T02 示例', 笔记ID='b' * 24))
        self.put(V3 / '购买决策拆解.json', [dict(案例编号='T01', 想解决的问题='简化操作')])
        self.put(V3 / '增量/规律/new.json', dict(规律编号='G01', 方法='展示过程'))
        metric = dict(博主昵称='甲', 小红书ID='secret', 快照ID='first', 量排名=1, 笔记链接=source)
        self.put(V3 / '商业数据.json', [metric])
        self.put(V3 / '批次/new.json', [metric, dict(metric, 快照ID='second', 匹配冲突='是')])
        data = self.run_store()
        self.assertNotIn('secret', json.dumps(data))
        self.assertEqual([r['编号'] for r in data['cases']], ['T01', 'T02'])
        self.assertEqual(data['cases'][0]['博主'], '甲、乙')
        self.assertEqual(data['cases'][0]['原帖'], url)
        self.assertNotIn('原帖', data['cases'][1])
        self.assertEqual(data['decisions'][0]['案例编号'], 'T01')
        self.assertEqual(data['rules'][0]['方法'], '展示过程')
        self.assertEqual([r['批'] for r in data['metrics']], [1, 2])
        self.assertNotIn('原帖', data['metrics'][1])

    def test_drafts_append_under_concurrent_saves(self):
        old = self.put(V2 / '核对/我的脚本.ndjson', dict(选题与产品='旧稿', record_id='secret'))
        raw = old.read_bytes()
        draft = self.run_store()['drafts'][0]
        code = draft['项目编号']
        self.assertNotIn('secret', json.dumps(draft))
        self.assertEqual(self.run_store()['drafts'][0]['项目编号'], code)
        with ThreadPoolExecutor(max_workers=3) as pool:
            saved = list(pool.map(lambda i: self.run_store('draft',
                         dict(选题与产品='新稿', 项目编号=code, 口播草稿=str(i))), range(3)))
        self.assertEqual(sorted(d['版本'] for d in saved), [2, 3, 4])
        self.assertEqual([d['版本'] for d in self.run_store()['drafts']], [4, 3, 2, 1])
        self.assertEqual(old.read_bytes(), raw)
        self.assertEqual(len(list((self.root / V2 / '创作增量/drafts').glob('*.json'))), 3)

    def test_distinct_profiles_and_conflicting_snapshots(self):
        item = dict(博主主页='profile-a', 小红书ID='same', 快照ID='one', 阅读=100)
        self.put(V3 / '商业数据.json', [item])
        self.put(V3 / '批次/other.json', [dict(item, 博主主页='profile-b', 阅读=200)])
        self.put(V3 / '批次/copy.json', [dict(item, 来源行=12)])
        data = self.run_store()
        self.assertEqual([r['阅读'] for r in data['metrics']], [100, 200])
        self.assertFalse(data['warnings'])
        self.put(V3 / '批次/conflict.json', [dict(item, 阅读=300)])
        data = self.run_store()
        self.assertEqual([r['阅读'] for r in data['metrics']], [100, 200])
        self.assertTrue(data['warnings'])

    def test_journal_deduplication(self):
        entry = self.run_store('experience', EX)
        self.assertEqual(self.run_store('experience', EX), entry)
        self.run_store('experience', dict(EX, 不足='其他内容'), error=True)
        linked = dict(REVIEW, 体验编号=entry['体验编号'])
        snap = self.run_store('review', linked)
        self.assertEqual(snap['阅读'], 0)
        self.assertEqual(snap['统计时点'], '24h')
        self.assertEqual(snap, self.run_store('review', dict(linked, 统计时点='24小时')))
        self.run_store('review', dict(linked, 阅读=1), error=True)
        self.run_store('review', dict(linked, 产品='另一种产品', 统计时点='72h'), error=True)
        self.assertEqual(self.run_store()['reviews'], [snap])
        self.assertEqual(self.run_store()['experiences'], [entry])
        file = self.root / V4 / '复盘' / (snap['复盘编号'] + '.json')
        self.assertEqual(json.loads(file.read_text())['作品标识'], REVIEW['作品标识'])
        self.assertNotIn('作品标识', snap)

    def test_invalid_data(self):
        for changes in [dict(阅读=True), dict(阅读=-1), dict(阅读=1.2), dict(阅读=''),
                        dict(原表外溢=0, 外溢进店量=0), dict(统计时点='0h'),
                        dict(发布时间='2024-01-01T10:00', 采集时间='2024-01-01T08:00')]:
            self.run_store('review', dict(REVIEW, **changes), error=True)
        self.run_store('experience', dict(EX, 记录日期='2024-02-30'), error=True)
        self.run_store('draft', dict(选题与产品='测试', 项目编号='../../escape'), error=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_partial_load_and_symlinks(self):
        other = self.root.parent / 'other'
        other.mkdir()
        (self.root / '交付').symlink_to(other, target_is_directory=True)
        self.run_store('experience', EX, error=True)
        self.assertFalse(list(other.iterdir()))
        self.put(V2 / '新版案例.json', [dict(选题='T01 例子')])
        bad = self.put(V2 / '创作增量/cases/bad.json', {})
        bad.write_text('{')
        (bad.parent.parent / 'drafts').symlink_to(other, target_is_directory=True)
        self.run_store('draft', dict(选题与产品='测试'), error=True)
        self.assertFalse(list(other.iterdir()))
        data = self.run_store()
        self.assertTrue(data['warnings'])
        self.assertEqual(data['cases'][0]['编号'], 'T01')


if __name__ == '__main__':
    unittest.main()
