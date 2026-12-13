"""Exercise Base operations without an installed CLI, login or network."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Resources'))
import feishu
import sync_rows


def encode(obj):
    return json.dumps(obj).encode()


class BaseTests(unittest.TestCase):
    url = 'https://example.feishu.cn/wiki/sample'

    def setUp(self):
        self.calls = []
        self.created = []
        self.folders = []
        self.failure = ''
        self.tables = {k: 'tbl' + str(i) for i, k in enumerate(feishu.NAMES)}
        for target, attributes in [
            ('feishu.shutil.which', {'return_value': 'lark-cli'}),
            ('feishu.subprocess.run', {'side_effect': self.invoke}),
        ]:
            mock = patch(target, **attributes)
            mock.start()
            self.addCleanup(mock.stop)

    def invoke(self, args, cwd, env, **kwargs):
        path = Path(cwd)
        self.assertEqual(list(path.iterdir()) != [], '--json' in args)
        self.folders.append(path)
        self.assertEqual(args[1], 'base')
        self.assertEqual(args[3:5], ['--as', 'user'])
        self.assertIn('/opt/homebrew/bin', env['PATH'].split(':'))
        self.assertEqual(env['LARKSUITE_CLI_NO_UPDATE_NOTIFIER'], '1')
        self.assertGreater(kwargs['timeout'], 0)
        self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
        self.calls.append(args)

        def arg(flag):
            return args[args.index(flag) + 1]

        def reply(data):
            return subprocess.CompletedProcess(args, 0, encode(dict(ok=True, data=data)))

        def fail(code):
            return subprocess.CompletedProcess(args, code, b'private-output', stderr=b'private-error')

        cmd = args[2]
        if self.failure == 'timeout':
            raise subprocess.TimeoutExpired(args, 1, output=b'private-output')
        if self.failure == 'login':
            return fail(1)
        if cmd == '+url-resolve':
            return reply(dict(title='Example', base_token='example', resource_type='bitable'))
        self.assertEqual(arg('--base-token'), 'example')
        if cmd == '+table-list':
            tables = [dict(id=self.tables[k], name=n) for k, n in feishu.NAMES.items()]
            if self.failure == 'table':
                tables.pop()
            if self.failure == 'ambiguous':
                tables.append(tables[0])
            return reply(dict(tables=tables))
        kind = next(k for k, v in self.tables.items() if v == arg('--table-id'))
        if cmd == '+field-list':
            fields = []
            for name in feishu.FIELDS[kind]:
                field = dict(name=name, type='select' if name == '进度' else 'text')
                if name in sync_rows.NUMBERS.get(kind, ()):
                    field.update(type='number')
                if name in sync_rows.LINKS.get(kind, ()):
                    target = {'我的脚本': 'drafts', '产品体验': 'experiences', '原案例': 'cases'}[name]
                    field.update(type='link', bidirectional=self.failure == 'link',
                                 link_table=self.tables['rules' if self.failure == 'target' else target])
                fields.append(field)
            if self.failure == 'schema':
                fields.pop()
            fields.append(dict(name='unrelated', type='text'))
            return reply(dict(fields=fields))
        if cmd == '+record-list':
            self.assertEqual(arg('--limit'), '2000')
            self.assertEqual(arg('--format'), 'ndjson')
            fields = [args[i+1] for i, x in enumerate(args) if x == '--field-id']
            self.assertEqual(fields, feishu.FIELDS[kind])
            self.assertNotIn('unrelated', fields)
            offset = int(arg('--offset'))
            self.assertIn(offset, [0, 1])
            meta = dict(records_count=1, has_more=offset == 0, rev=1,
                        query_context=dict(record_scope='all_records'),
                        base_token=arg('--base-token'), table_id=arg('--table-id'))
            rec = {'record_id': 'rec' + str(offset), fields[0]: '示例'}
            if self.failure == 'duplicate':
                rec['record_id'] = 'rec0'
            if self.failure == 'version':
                meta['rev'] += offset
            if self.failure == 'manifest':
                meta['base_token'] = 'other'
            if self.failure == 'scope':
                meta['query_context']['record_scope'] = 'view'
            out = path / arg('--output')
            out.write_bytes(encode(rec) + b'\n')
            out.with_suffix('.manifest.json').write_bytes(encode(meta))
            return reply(dict(records_count=2 if self.failure == 'count' else 1,
                              has_more=offset == 0, next_offset=int(self.failure != 'offset')))
        self.assertEqual(cmd, '+record-batch-create')
        self.assertEqual(arg('--json'), '@batch.json')
        batch = json.loads((path / 'batch.json').read_bytes())['create_records']
        self.assertLessEqual(len(batch), 100)
        if '--dry-run' in args:
            if self.failure == 'gate' and len(batch) < 100:
                return fail(10)
            if self.failure == 'gate-reply':
                return reply({'gate': True})
            return reply({})
        ids = ['rec' + str(len(self.created) + i) for i in range(len(batch))]
        self.created.extend(batch)
        if self.failure == 'receipt':
            ids = ids[:-1]
        if self.failure == 'ignored':
            return reply(dict(record_id_list=ids, ignored_fields=['unknown']))
        return reply(dict(record_id_list=ids))

    def test_prevent_untrusted_inputs(self):
        for url in ('file:///tmp/a', 'https://feishu.cn.evil.example/wiki/x',
                    'https://a@feishu.cn/wiki/x', 'https://feishu.cn/base/../bad',
                    'https://feishu.cn/wiki/a%2Fb', 'http://larksuite.com/base/x'):
            with self.assertRaises(feishu.Error):
                feishu.Client(url)
        self.assertFalse(self.calls)

    def test_projection_pagination_and_cleanup(self):
        client = feishu.Client(self.url + '?unused=value#fragment')
        self.assertEqual(self.calls[0][-1], self.url)
        self.assertEqual(client.title, 'Example')
        self.assertEqual(client.fingerprint, hashlib.sha256(b'example').hexdigest())
        for kind in self.tables:
            self.assertEqual([r['record_id'] for r in client.rows(kind)], ['rec0', 'rec1'])
        self.assertTrue(all(not folder.exists() for folder in self.folders))
        self.assertFalse(self.created)

    def test_bad_metadata_and_redaction(self):
        for fault in ('login', 'timeout', 'table', 'ambiguous', 'schema', 'duplicate',
                      'version', 'manifest', 'scope', 'count', 'offset'):
            with self.subTest(fault=fault):
                self.failure = fault
                with self.assertRaises(feishu.Error) as err:
                    feishu.Client(self.url).rows('cases')
                self.assertNotIn('private', str(err.exception))
                self.assertNotIn(self.url, str(err.exception))

    def test_preflight_before_write(self):
        rows = [{'选题与产品': str(i)} for i in range(201)]
        client = feishu.Client('https://example.larksuite.com/base/sample')
        self.assertEqual(len(client.append('drafts', rows)), len(rows))
        self.assertEqual(self.created, rows)
        self.assertEqual(['--dry-run' in a for a in self.calls if '--json' in a],
                         [True, True, True, False, False, False])
        self.assertTrue(all(not folder.exists() for folder in self.folders))

    def test_only_allowed_fields_and_one_way_links(self):
        client = feishu.Client(self.url)
        for kind in ('cases', 'decisions', 'rules', 'drafts'):
            with self.assertRaises(feishu.Error):
                client.append(kind, [{'unrelated': 'test'}])
        for failure in ('link', 'target'):
            self.failure = failure
            with self.assertRaises(feishu.Error):
                feishu.Client(self.url).append('experiences', [{'产品': 'test'}])
        self.assertFalse(any('--json' in a for a in self.calls))

    def test_known_link_destinations(self):
        client = feishu.Client(self.url)
        for kind, fields in [('experiences', ['我的脚本']), ('reviews', ['产品体验', '我的脚本']),
                             ('metrics', ['原案例'])]:
            row = {name: [{'id': 'rec0'}] for name in fields}
            self.assertEqual(len(client.append(kind, [row])), 1)
            self.assertEqual(self.created[-1], row)

    def test_no_retry_on_gate_or_uncertain_receipt(self):
        rows = [{'选题与产品': str(i)} for i in range(101)]
        for fault, wrote in [('gate', 0), ('gate-reply', 0), ('receipt', 100), ('ignored', 100)]:
            with self.subTest(fault=fault):
                self.created = []
                self.failure = fault
                with self.assertRaises(feishu.Error):
                    feishu.Client(self.url).append('drafts', rows)
                self.assertEqual(len(self.created), wrote)


if __name__ == '__main__':
    unittest.main()
