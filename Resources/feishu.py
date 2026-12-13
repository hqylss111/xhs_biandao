"""Read the configured Base via lark-cli. Only append() issues a write."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

import store
import sync_rows

NAMES = {
    'cases': '随手PO｜三位博主逐条拆解 V2',
    'decisions': '购买决策拆解',
    'rules': '创作规律',
    'metrics': '蒲公英商业数据',
    'drafts': '我的脚本',
    'experiences': '个人产品体验库',
    'reviews': '个人商业复盘库',
}
WRITABLE = frozenset(('drafts', 'metrics', 'experiences', 'reviews'))
LINK_TARGET = {'原案例': 'cases', '我的脚本': 'drafts', '产品体验': 'experiences'}
FIELDS = dict(sync_rows.FIELDS, cases=store.CASES + ['原帖', '笔记ID'],
              decisions=store.DECISIONS, rules=store.RULES)
LIMIT = 2000
RETRY = '飞书未能完整确认本次操作。请核对登录和访问权限，重新预览后再决定是否追加。'
GATE = '飞书需要额外授权或确认，已停止操作。请在飞书客户端处理后重新预览。'


class Error(ValueError):
    """Safe to present to the user. CLI output may contain private data."""


def require(ok, message=RETRY):
    if not ok:
        raise Error(message)


def canonical(url):
    message = '请填写飞书或 Lark 的 HTTPS 知识库或多维表格链接。'
    require(isinstance(url, str) and not re.search(r'[\s\\\x00-\x1f\x7f]', url), message)
    try:
        parts = urlsplit(url)
    except ValueError:
        raise Error(message) from None
    require(parts.scheme == 'https' and re.fullmatch(
        r'(?:[a-z0-9][a-z0-9-]*\.)*(?:feishu\.cn|larksuite\.com|larkoffice\.com)',
        parts.netloc.lower(), flags=re.ASCII) and
        re.fullmatch(r'/(?:wiki|base)/[A-Za-z0-9]+/?', parts.path), message)
    # Table/view and sharing parameters do not determine the target Base.
    return 'https://' + parts.netloc.lower() + parts.path.rstrip('/')


def parse(raw):
    try:
        return json.loads(raw, object_pairs_hook=store.unique)
    except (ValueError, RecursionError):
        raise Error(RETRY) from None


def indexed(data, key):
    result = {}
    require(isinstance(data.get(key), list) and not data.get('has_more'))
    for item in data[key]:
        require(isinstance(item, dict) and isinstance(item.get('name'), str) and item['name'])
        require(item['name'] not in result, '飞书中存在同名表格或字段，请核对后重试。')
        result[item['name']] = item
    return result


def record_id(value):
    return isinstance(value, str) and re.fullmatch(r'rec[A-Za-z0-9]+', value)


class Client:
    def __init__(self, url):
        url = canonical(url)
        # Finder launches have a short PATH. Never resolve the executable under cwd.
        directories = ['/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin']
        directories.extend(p for p in os.get_exec_path() if os.path.isabs(p))
        path = os.pathsep.join(dict.fromkeys(directories))
        self._cli = shutil.which('lark-cli', path=path)
        require(self._cli, '没有找到 lark-cli，请先安装并完成用户登录。')
        self._env = dict(os.environ, PATH=path, LARKSUITE_CLI_NO_UPDATE_NOTIFIER='1',
                         LARKSUITE_CLI_NO_SKILLS_NOTIFIER='1')
        info = self._run('url-resolve', '--url', url)
        token = info.get('base_token')
        require(isinstance(token, str) and re.fullmatch('[A-Za-z0-9]+', token) and
                info.get('resource_type', 'bitable') in ('bitable', 'base'),
                '链接没有指向可访问的多维表格。')
        self._token = token
        self.fingerprint = hashlib.sha256(token.encode()).hexdigest()
        self.title = info.get('title') or '飞书多维表格'
        require(isinstance(self.title, str))
        tables = indexed(self._run('table-list'), 'tables')
        self._tables = {}
        for kind, name in NAMES.items():
            table_id = tables.get(name, {}).get('id')
            require(isinstance(table_id, str) and re.fullmatch('tbl[A-Za-z0-9]+', table_id),
                    '未找到对应的飞书表格「' + name + '」，请核对知识库链接。')
            require(table_id not in self._tables.values(), '飞书表格标识重复，已停止匹配。')
            self._tables[kind] = table_id
        self._schema = {}

    def _run(self, command, *args, kind=None, payload=None, dry=False):
        write = command == 'record-batch-create'
        read = command in ('url-resolve', 'table-list', 'field-list', 'record-list')
        require(read or (write and kind in WRITABLE and payload))
        argv = [self._cli, 'base', '+' + command, '--as', 'user']
        if command != 'url-resolve':
            argv.extend(['--base-token', self._token])
        if kind is not None:
            require(kind in self._tables)
            argv.extend(['--table-id', self._tables[kind]])
        argv.extend(args)
        if write:
            argv.extend(['--json', '@batch.json'])
            if dry:
                argv.append('--dry-run')
        try:
            with tempfile.TemporaryDirectory(prefix='base-') as folder:
                path = Path(folder)
                if write:
                    (path / 'batch.json').write_bytes(payload)
                # Never pass through raw output, the URL, or exception text.
                reply = subprocess.run(argv, cwd=folder, env=self._env, timeout=125,
                                       stdin=subprocess.DEVNULL, capture_output=True)
                if reply.returncode == 10:
                    raise Error(GATE)
                require(reply.returncode == 0)
                raw = reply.stdout.strip()
                if dry and raw and not raw.startswith(b'{'):
                    # Some CLI releases print the dry-run plan as plain text.
                    return
                obj = parse(raw)
                require(isinstance(obj, dict) and obj.get('ok', True) is True and
                        obj.get('identity', 'user') == 'user' and not obj.get('error'))
                data = obj.get('data', obj)
                require(isinstance(data, dict) and not data.get('error') and
                        data.get('ok', True) is True)
                require(not any(value.get('gate') or value.get('requires_confirmation')
                                for value in (obj, data)), GATE)
                require(not data.get('ignored_fields'))
                if command == 'record-list':
                    meta = parse((path / 'page.manifest.json').read_bytes())
                    with (path / 'page.ndjson').open('rb') as stream:
                        block = [parse(line) for line in stream if line.strip()]
                    return data, meta, block
                return data
        except (OSError, subprocess.SubprocessError):
            raise Error(RETRY) from None

    def fields(self, kind):
        require(kind in NAMES, '不支持此表格。')
        if kind not in self._schema:
            available = indexed(self._run('field-list', kind=kind), 'fields')
            require(set(FIELDS[kind]) <= available.keys(),
                    '「' + NAMES[kind] + '」字段不完整，请核对表结构。')
            self._schema[kind] = {key: available[key] for key in FIELDS[kind]}
        return self._schema[kind].copy()

    def rows(self, kind):
        names = self.fields(kind)
        fields = [item for key in names for item in ('--field-id', key)]
        rows, seen, rev = [], set(), None
        while True:
            data, meta, block = self._run(
                'record-list', *fields, '--limit', str(LIMIT), '--offset', str(len(rows)),
                '--format', 'ndjson', '--output', './page.ndjson', kind=kind)
            require(isinstance(meta, dict) and meta.get('base_token') == self._token and
                    meta.get('table_id') == self._tables[kind] and
                    isinstance(meta.get('query_context'), dict) and
                    meta['query_context'].get('record_scope') == 'all_records')
            require(meta.get('rev') is not None and (rev is None or rev == meta['rev']),
                    '飞书表格在分页读取时发生变化，请重新预览。')
            rev = meta['rev']
            more = data.get('has_more')
            require(type(more) is bool and more is meta.get('has_more') and
                    type(data.get('records_count')) is int and
                    type(meta.get('records_count')) is int and
                    meta['records_count'] == data['records_count'] == len(block) <= LIMIT)
            for row in block:
                require(isinstance(row, dict) and record_id(row.get('record_id')) and
                        row['record_id'] not in seen and row.keys() <= names.keys() | {'record_id'})
                seen.add(row['record_id'])
                rows.append(row)
            if not more:
                return rows
            require(block and type(data.get('next_offset')) is int and data['next_offset'] == len(rows))

    def append(self, kind, rows):
        require(kind in WRITABLE and isinstance(rows, list), '此表不允许追加。')
        if not rows:
            return []
        schema = self.fields(kind)
        require(all(isinstance(row, dict) and row and row.keys() <= schema.keys() for row in rows),
                '追加内容有未知字段或空记录，请核对表结构。')
        for name, field in schema.items():
            expected = ('link' if name in sync_rows.LINKS[kind] else
                        'number' if name in sync_rows.NUMBERS[kind] else
                        'select' if name == '进度' else 'text')
            require(field.get('type') == expected, '飞书字段类型有变化，已停止追加。')
            if expected == 'link':
                require(field.get('link_table') == self._tables[LINK_TARGET[name]] and
                        field.get('bidirectional') is False, '飞书关联方向或目标有变化，已停止追加。')
        batches = []
        for start in range(0, len(rows), 100):
            batch = rows[start:start + 100]
            try:
                payload = json.dumps({'create_records': batch}, ensure_ascii=False,
                                     allow_nan=False).encode()
            except (ValueError, TypeError, RecursionError):
                raise Error('追加数据格式有误。') from None
            batches.append((len(batch), payload))
        # Preflight every batch before the first write. A failed write is never retried.
        for _, payload in batches:
            self._run('record-batch-create', kind=kind, payload=payload, dry=True)
        created = []
        for count, payload in batches:
            result = self._run('record-batch-create', kind=kind, payload=payload)
            ids = result.get('record_id_list')
            require(isinstance(ids, list) and len(ids) == count and all(map(record_id, ids)) and
                    len(set(ids)) == count and set(ids).isdisjoint(created),
                    '飞书新增回执异常，请重新预览确认已写入的记录，避免重复追加。')
            created.extend(ids)
        return created
