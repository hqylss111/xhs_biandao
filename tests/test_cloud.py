"""End-to-end sync using an in-memory Base and temporary local computers."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Resources'))
import cloud
import pgy_import
import store
import sync_rows


class FakeClient:
    title = '示例工作区'
    url = 'https://example.feishu.cn/wiki/sample'
    fingerprint = 'a' * 64

    def __init__(self):
        self.data = {k: [] for k in cloud.SOURCES}
        self.data['cases'] = [dict(record_id='rec1', 选题='A01 示例案例')]
        self.data['decisions'] = [dict(record_id='rec2', 案例编号='A01', 需求场景='测试场景')]
        self.data['rules'] = [dict(record_id='rec3', 规律编号='L01', 方法='先观察')]
        self.data['drafts'] = [dict(record_id='rec4', 选题与产品='产品甲', 口播草稿='第一版')]
        self.calls = []
        self.writes = []
        self.fail = ''
        self.serial = 10

    def __call__(self, url):
        if url != self.url:
            raise AssertionError('连接地址错误或没有清理参数')
        self.calls.append(url)
        return self

    def rows(self, kind):
        if self.fail == 'offline':
            raise OSError('模拟断网')
        rows = deepcopy(self.data[kind])
        if self.fail == 'bad_readback' and kind == 'drafts' and self.writes:
            rows[-1]['口播草稿'] = '返回了不同的口播'
        return rows

    def append(self, kind, rows):
        if kind not in cloud.OUTBOX or not rows:
            raise AssertionError('意外的追加操作')
        self.writes.append(kind)
        ids = []
        for row in rows:
            if not row.keys() <= set(sync_rows.FIELDS[kind]):
                raise AssertionError('包含不支持的字段')
            self.serial += 1
            rid = 'rec' + str(self.serial)
            self.data[kind].append(dict(deepcopy(row), record_id=rid))
            ids.append(rid)
            if self.fail == 'lost_receipt':
                raise RuntimeError('写入成功，但未收到回执')
        return ids


class CloudTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / 'new-computer'
        self.client = FakeClient()
        self.ex = dict(产品='产品甲', 一句话体验='体验摘要', 本人原话='记录原话', 记录日期='2025-01-01')
        self.cache_file = self.root / cloud.CACHE / cloud.FILE
        # A regression that tries to spawn a real CLI must not contact any service.
        forbid = patch('feishu.subprocess.run', side_effect=AssertionError('测试不能调用真实 CLI'))
        forbid.start()
        self.addCleanup(forbid.stop)

    def local(self, action, **payload):
        return cloud.dispatch(self.root, dict(action=action, payload=payload))

    def sync(self, action='connect', **payload):
        if action == 'connect':
            payload['url'] = self.client.url + '?view=dummy#ignored'
        return cloud.sync(self.root, action, payload, factory=self.client)

    def edit(self, words='第二版'):
        old = self.local('load')['drafts'][0]
        return self.local('draft', 项目编号=old['项目编号'], 选题与产品='产品甲',
                          口播草稿=words, 参考案例='A01', 封面='封面', 笔记标题='标题')

    def test_new_computer_offline_edit_and_verified_push(self):
        self.assertFalse(self.local('status')['connected'])
        initial = self.sync()
        self.assertEqual(initial['url'], self.client.url)
        self.assertEqual(initial['pending'], {})
        self.assertEqual(initial['counts']['cases'], 1)
        original = self.cache_file.read_bytes()
        self.client.fail = 'offline'
        with self.assertRaises(OSError):
            self.sync('pull')
        self.assertEqual(self.cache_file.read_bytes(), original)
        calls = len(self.client.calls)
        local = self.local('load')
        self.assertEqual(local['cases'][0]['编号'], 'A01')
        self.assertEqual(local['decisions'][0]['需求场景'], '测试场景')
        self.assertEqual(local['rules'][0]['方法'], '先观察')
        self.assertEqual(local['drafts'][0]['口播草稿'], '第一版')
        edited = self.edit()
        self.assertEqual(edited['版本'], 2)
        self.assertEqual(edited['项目编号'], local['drafts'][0]['项目编号'])
        experience = self.local('experience', **self.ex)
        self.local('review', 作品='标题', 版本='V2', 产品=self.ex['产品'], 作品标识='example',
                   投流状态='未知', 统计时点='24h', 观察='样本小', 下次验证='换开头', 点赞=0,
                   体验编号=experience['体验编号'])
        batch = self.root / cloud.OUTBOX['metrics']
        batch.mkdir(parents=True)
        metric = dict(笔记标题='示例案例', 快照ID='batch-1', 小红书ID='example', 发布时间='2025-01-01',
                      是否跨域='待核实', 外溢原标签='旧表未区分', 原表外溢=0)
        (batch / 'sample.json').write_text(json.dumps([metric]), encoding='utf-8')
        preview = self.local('status')
        self.assertEqual(preview['pending'], {k: 1 for k in cloud.OUTBOX})
        self.assertEqual(len(self.client.calls), calls)
        self.assertEqual(self.client.writes, [])

        self.client.fail = ''
        after = self.sync('push', revision=preview['revision'])
        self.assertEqual(after['pending'], {})
        self.assertEqual(after['conflicts'], [])
        self.assertCountEqual(self.client.writes, list(cloud.OUTBOX))
        self.assertEqual(self.client.data['reviews'][0]['产品体验'],
                         [{'id': self.client.data['experiences'][0]['record_id']}])
        self.assertEqual(self.client.data['drafts'][0]['口播草稿'], '第一版')
        self.assertEqual(self.client.data['drafts'][1]['口播草稿'], '第二版')
        self.sync('pull')
        self.sync('push', revision=after['revision'])
        self.assertEqual(len(self.client.writes), len(cloud.OUTBOX))
        # A second computer should see the same logical records without local outbox files.
        for root in (self.root, self.root.parent / 'another-computer'):
            self.root = root
            self.sync()
            local = self.local('load')
            self.assertEqual(sorted(d['版本'] for d in local['drafts']), [1, 2])
            self.assertEqual(next(d for d in local['drafts'] if d['版本'] == 2)['笔记标题'], '标题')
            for kind in ('experiences', 'reviews', 'metrics'):
                self.assertEqual(len(local[kind]), 1)
            self.assertEqual(local['reviews'][0]['点赞'], 0)
            self.assertEqual(local['metrics'][0]['原表外溢'], 0)
            self.assertNotIn('外溢进店量', local['metrics'][0])

    def test_changed_pending_set_or_fingerprint_blocks_push(self):
        self.sync()
        self.edit()
        stale = self.local('status')['revision']
        self.local('experience', **self.ex)
        for revision in [stale, None, 'forged']:
            with self.assertRaises(ValueError):
                self.sync('push', revision=revision)
        old = self.cache_file.read_bytes()
        self.client.fingerprint = 'b' * 64
        for action in ('pull', 'connect', 'push'):
            with self.assertRaises(ValueError):
                self.sync(action, revision=self.local('status')['revision'])
        self.assertEqual(old, self.cache_file.read_bytes())
        self.assertFalse(self.client.writes)

    def test_same_version_conflict_and_duplicate_remote_rows(self):
        self.sync()
        edited = self.edit()
        self.local('experience', **self.ex)
        cloud_version = sync_rows.encode('drafts', dict(edited, 口播草稿='另一台电脑的修改'), {}, {})
        self.client.data['drafts'].append(dict(cloud_version, record_id='rec5'))
        fresh = self.sync('pull')
        self.assertTrue(fresh['conflicts'])
        with self.assertRaises(ValueError):
            self.sync('push', revision=fresh['revision'])
        self.assertEqual(self.client.writes, [])
        old = self.cache_file.read_bytes()
        self.client.data['drafts'].append(dict(cloud_version, record_id='rec6'))
        with self.assertRaises(ValueError):
            self.sync('pull')
        self.assertEqual(self.cache_file.read_bytes(), old)

    def test_cross_table_link_conflict_preserves_cache(self):
        self.sync()
        old = self.cache_file.read_bytes()
        metric = dict(笔记标题='示例案例', 采集时间='2025-01-01', 快照ID='batch-2', 小红书ID='example',
                      发布时间='2025-01-01', 是否跨域='是', 案例编号='A01', 外溢进店人数=3)
        wrong = sync_rows.encode('metrics', metric, {'A01': 'recWrong'}, {})
        self.client.data['metrics'] = [dict(wrong, record_id='rec5')]
        with self.assertRaises(ValueError):
            self.sync('pull')
        self.assertEqual(self.cache_file.read_bytes(), old)
        self.assertEqual(self.client.writes, [])
        self.client.data['metrics'][0]['原案例'] = [{'id': 'rec1'}]
        self.assertEqual(self.sync('pull')['counts']['metrics'], 1)

    def test_missing_note_id_later_resolved_is_not_reappended(self):
        metric = dict(笔记标题='同题', 快照ID='batch-3', 小红书ID='example',
                      发布时间='2025-01-01', 是否跨域='待核实')
        cells = sync_rows.encode('metrics', metric, {}, {})
        self.client.data['metrics'] = [dict(cells, record_id='rec5')]
        self.sync()
        batch = self.root / cloud.OUTBOX['metrics']
        batch.mkdir(parents=True)
        (batch / 'sample.json').write_text(json.dumps([dict(metric, 笔记ID='b' * 24)]), encoding='utf-8')
        self.assertFalse(self.local('status')['pending'])
        self.assertTrue(self.local('status')['conflicts'])
        with self.assertRaises(ValueError):
            self.sync('push', revision=self.local('status')['revision'])
        self.assertFalse(self.client.writes)

    def test_link_overlay_keeps_synced_rows_local_and_repairs_only_pending(self):
        def metric(i):
            return dict(笔记标题=f'合成标题{i}', 快照ID='same-batch', 小红书ID='example',
                        发布时间='2025-01-01', 是否跨域='待核实', 阅读=i, 匹配方式='待核对',
                        笔记ID=None, 笔记链接='', 质量标记='缺笔记ID、未确认笔记ID、待补案例')
        old = [metric(1), metric(2)]
        fixed = [dict(row, 笔记ID=code, 笔记链接='https://www.xiaohongshu.com/explore/' + code,
                      匹配方式='笔记ID', 质量标记='待补案例')
                 for row, code in zip(old, ('a' * 24, 'b' * 24))]
        pgy_import.append_batches(self.root, old)
        cells = sync_rows.encode('metrics', old[0], {}, {})
        self.client.data['metrics'] = [dict(cells, record_id='rec5')]
        before = self.sync()
        previous = self.cache_file.read_bytes()
        calls = list(self.client.calls)
        self.assertEqual(pgy_import.append_result(self.root, fixed), (0, 2))
        result = self.local('load')
        status = result['cloud']
        self.assertNotEqual(status['revision'], before['revision'])
        self.assertEqual(status['pending'], {'metrics': 1})
        self.assertFalse(status['conflicts'])
        self.assertEqual([(r['批'], r['原帖']) for r in result['metrics']],
                         [(1, row['笔记链接']) for row in fixed])
        cache = cloud.cache(self.root)['rows']
        self.assertNotIn('笔记ID', cache['metrics'][0])
        pending, _ = cloud.plan(self.root, cache)
        item, = pending['metrics'].values()
        self.assertEqual(item, fixed[1])
        self.assertEqual(previous, self.cache_file.read_bytes())
        self.assertEqual(calls, self.client.calls)
        self.assertFalse(self.client.writes)
        # Simulate a later pull that already contains the one previously pending link.
        cells = sync_rows.encode('metrics', item, {}, {})
        self.client.data['metrics'].append(dict(cells, record_id='rec6'))
        self.assertFalse(self.sync('pull')['pending'])
        self.assertEqual(len(self.local('load')['metrics']), 2)
        self.assertFalse(self.client.writes)

    def test_lost_receipt_resynchronized_before_next_push(self):
        self.sync()
        self.edit()
        self.local('experience', **self.ex)
        old = self.cache_file.read_bytes()
        token = self.local('status')['revision']
        self.client.fail = 'lost_receipt'
        with self.assertRaises(RuntimeError):
            self.sync('push', revision=token)
        self.assertEqual(self.client.writes, ['drafts'])
        self.assertEqual(self.cache_file.read_bytes(), old)
        self.client.fail = ''
        with self.assertRaises(ValueError):
            self.sync('push', revision=token)
        pending = self.sync('pull')
        self.assertEqual(pending['pending'], {'experiences': 1})
        self.sync('push', revision=pending['revision'])
        self.assertEqual(self.client.writes, ['drafts', 'experiences'])
        self.assertEqual(len(self.local('load')['drafts']), 2)

    def test_bad_readback_does_not_replace_last_good_cache(self):
        self.sync()
        self.edit()
        before = self.cache_file.read_bytes()
        self.client.fail = 'bad_readback'
        with self.assertRaises(ValueError):
            self.sync('push', revision=self.local('status')['revision'])
        self.assertEqual(self.client.writes, ['drafts'])
        self.assertEqual(before, self.cache_file.read_bytes())
        self.client.fail = ''
        self.assertEqual(self.sync('pull')['pending'], {})

    def test_edits_after_confirmation_are_never_added_to_an_earlier_push(self):
        self.sync()
        self.edit()
        revision = self.local('status')['revision']
        original = cloud.plan
        injected = False

        def racing_plan(*args, **kwargs):
            nonlocal injected
            plan = original(*args, **kwargs)
            if not injected:
                injected = True
                store.Store(self.root).journal('体验', self.ex)
            return plan

        with patch.object(cloud, 'plan', side_effect=racing_plan):
            try:
                self.sync('push', revision=revision)
            except ValueError:
                pass  # Rejecting the stale confirmation is also safe.
        self.assertTrue(injected)
        self.assertEqual(self.client.data['experiences'], [])
        self.assertEqual(self.local('status')['pending'].get('experiences'), 1)


if __name__ == '__main__':
    unittest.main()
