"""Read-through Feishu Base, offline drafts, and explicit append-only publication."""
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store
import sync_rows
from feishu import Client

CACHE = '.编导工作台'
FILE = 'feishu.json'
V2, V3, V4 = store.V2, store.V3, store.V4
SOURCES = {
    'cases': (V2, '新版案例.json'),
    'decisions': (V3, '购买决策拆解.json'),
    'rules': (V3, '创作规律.json'),
    'drafts': (V2 + '/核对', '我的脚本.ndjson'),
    'metrics': (V3, '商业数据.json'),
    'experiences': (V4 + '/体验', None),
    'reviews': (V4 + '/复盘', None)
}
OUTBOX = {'drafts': store.DRAFTS, 'experiences': V4 + '/体验',
          'reviews': V4 + '/复盘', 'metrics': V3 + '/批次'}
LABELS = {'drafts': '脚本', 'experiences': '体验', 'reviews': '复盘', 'metrics': '商业记录'}


def cache(root):
    try:
        with store.directory(root, CACHE) as fd:
            data = json.loads(store.read_file(fd, FILE)[0])
            store.require(set(data['rows']) == set(SOURCES), '飞书副本不完整，请重新连接。')
            return data
    except FileNotFoundError:
        return {}


def publish(fd, data):
    name = '.pull-' + secrets.token_hex(12)
    try:
        raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf8')
        with os.fdopen(os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd), 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, FILE, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(name, dir_fd=fd)
        except FileNotFoundError:
            pass


def identity(kind, r):
    if kind == 'cases':
        return str(r.get('选题', '')).split()[0]
    if kind in ('decisions', 'rules'):
        return r['案例编号' if kind == 'decisions' else '规律编号']
    return sync_rows.key(kind, r)


def verify_links(rows):
    ids = row_ids(rows, 'cases')
    for item in rows['metrics']:
        if item.get('案例编号'):
            code = item['案例编号']
            store.require(code in ids and ids[code] == item.get('关联记录ID'),
                          '飞书的商业数据与原案例关联不一致，请先核对。')


def decode(rows):
    ids = {x['record_id']: x.get('体验编号') for x in rows['experiences']}
    for kind in OUTBOX:
        for i, row in enumerate(rows[kind]):
            if kind == 'reviews' and row.get('产品体验'):
                row['体验编号'] = ids.get(row['产品体验'][0]['id'])
            rows[kind][i] = sync_rows.decode(kind, row)
    for kind, group in rows.items():
        keys = [identity(kind, r) for r in group]
        store.require(all(keys) and len(keys) == len(set(keys)),
                      '飞书里有缺少编号或编号重复的记录，请核对表格。' + LABELS.get(kind, kind))
    verify_links(rows)
    return rows


def remote(client):
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        tables = dict(zip(SOURCES, pool.map(client.rows, SOURCES)))
    return decode(tables)


def row_ids(rows, kind):
    return {identity(kind, r): r['record_id'] for r in rows[kind] if r.get('record_id')}


def metric_candidate(row, existing, links):
    # Adding an ID changes the upload key. Check the original key first, even
    # when the local workbook already has an ID and the cloud snapshot does not.
    key = identity('metrics', row)
    if key in existing:
        return key, row
    if row.get('笔记ID') and row.get('发布时间') and row.get('笔记标题'):
        previous = identity('metrics', dict(row, 笔记ID=None, 快照作品键=None))
        if previous in existing:
            return previous, row
    if links:
        linked = store.linked_metric(row, links.get(store.metric_digest(row)))
        if linked is not row:
            return identity('metrics', linked), linked
    return key, row


def plan(root, snapshot):
    """Only app-created/append-only directories are upload candidates. Never copy the whole project."""
    source = store.Store(root)
    pending, conflicts = {}, []
    for kind, folder in OUTBOX.items():
        if kind == 'metrics':
            try:
                links = source.metric_links(strict=True)
            except store.Invalid as exc:
                conflicts.append(str(exc))
                continue
        existing = {identity(kind, r): r for r in snapshot[kind]}
        additions = {}
        for row, _, _ in source.rows(folder, strict=True):
            try:
                if kind == 'metrics':
                    k, row = metric_candidate(row, existing, links)
                else:
                    k = identity(kind, row)
                found = existing.get(k) or additions.get(k)
                if not found:
                    additions[k] = row
                elif not sync_rows.equivalent(kind, row, found):
                    conflicts.append(LABELS[kind] + '有同编号不同内容的记录，请对照飞书核对。')
            except (ValueError, KeyError, TypeError):
                conflicts.append(LABELS[kind] + '的标识或来源不完整，需人工核对。')
        if additions:
            pending[kind] = additions
    return pending, list(dict.fromkeys(conflicts))


def summary(root, data, prepared=None):
    if not data:
        return {'connected': False}
    pending, conflicts = prepared if prepared is not None else plan(root, data['rows'])
    result = {k: data[k] for k in ('title', 'updated', 'url', 'fingerprint')}
    result.update(connected=True, conflicts=conflicts,
                  counts={k: len(rows) for k, rows in data['rows'].items()},
                  pending={k: len(v) for k, v in pending.items()})
    # Bind the user's confirmation to exactly the previewed rows and destination.
    result['revision'] = hashlib.sha256(json.dumps([data['fingerprint'], pending],
                                                  sort_keys=True, allow_nan=False).encode()).hexdigest()
    return result


def sync(root, action, payload, factory=Client):
    with store.directory(root, CACHE, True) as fd:
        before = cache(root)
        if action == 'connect':
            address = urlsplit(payload['url'].strip())
            store.require(address.scheme == 'https' and not address.username and not address.password,
                          '请粘贴飞书多维表格或知识库的 HTTPS 链接。')
            url = address._replace(query='', fragment='').geturl()
        else:
            store.require(before, '请先连接飞书。')
            url = before['url']
        client = factory(url)
        if before:
            store.require(before['fingerprint'] == client.fingerprint,
                          '当前目录已绑定另一份飞书库。请切换到独立的本机目录后连接。')
        rows = remote(client)
        result = dict(title=client.title, url=url, fingerprint=client.fingerprint, rows=rows)
        if action == 'push':
            result['updated'] = before['updated']
            prepared = plan(root, rows)
            preview = summary(root, result, prepared)
            store.require(not preview['conflicts'], '有同编号内容冲突，已停止追加。请先与飞书内容核对。')
            store.require(payload.get('revision') == preview['revision'], '待同步内容已变化，请刷新后重新预览。')
            pending, _ = prepared
            if 'metrics' in pending:
                sync_rows.check_fallbacks(rows['metrics'] + list(pending['metrics'].values()))
            cases = row_ids(rows, 'cases')
            for kind, additions in pending.items():
                experiences = row_ids(rows, 'experiences')
                body = [sync_rows.encode(kind, row, cases, experiences) for row in additions.values()]
                created = client.append(kind, body)
                # Verify by stable keys, never blindly retry uncertain POSTs.
                fresh = client.rows(kind)
                decoded = []
                for record in fresh:
                    if kind == 'reviews' and record.get('产品体验'):
                        reverse = {v:k for k,v in experiences.items()}
                        record['体验编号'] = reverse.get(record['产品体验'][0]['id'])
                    decoded.append(sync_rows.decode(kind, record))
                found = {identity(kind, row): row for row in decoded}
                store.require(len(found) == len(decoded) and all(
                    k in found and sync_rows.equivalent(kind, v, found[k]) for k, v in additions.items()),
                    '追加后的内容尚未核实。请先从飞书刷新，避免重复上传。')
                store.require(set(created) == {found[k].get('record_id') for k in additions},
                              '追加回执与读回记录不符。请先从飞书刷新，避免重复上传。')
                rows[kind] = decoded
                verify_links(rows)
        result['updated'] = dt.datetime.now(store.SH).isoformat(timespec='seconds')
        status = summary(root, result)
        publish(fd, result)
        return status


class CloudStore(store.Store):
    """Prefer a complete cloud snapshot, plus unsynced creations on this computer."""
    def __init__(self, root, data):
        super().__init__(root)
        self.cloud = data.get('rows') or {}
        self.primary = {v:k for k,v in SOURCES.items()}
        self.others = {v:k for k,v in OUTBOX.items()}
        self.others.update({V2+'/创作增量/cases':'cases', V3+'/增量/拆解':'decisions', V3+'/增量/规律':'rules'})

    def metric_sources(self, links):
        if not self.cloud or not links:
            yield from super().metric_sources(links)
            return
        existing = {identity('metrics', row): row for row in self.cloud['metrics']}
        view = existing.copy()
        for index, (raw, _, _) in enumerate(super().rows(OUTBOX['metrics'])):
            try:
                key, row = metric_candidate(raw, existing, links)
                if key not in existing:
                    view.setdefault(key, row)
                elif not existing[key].get('笔记ID'):
                    # Display a local link on a verified copy only. Keep the
                    # remote row, cached snapshot and upload plan unchanged.
                    code = links.get(store.metric_digest(raw))
                    if code and sync_rows.equivalent('metrics', raw, existing[key]):
                        view[key] = store.linked_metric(existing[key], code)
            except (ValueError, TypeError, KeyError):
                self.warnings.append('有本地商业记录无法核对，请检查来源。')
                view[index] = raw  # Keep a flagged row visible, outside the string-keyed sync index.
        yield ((row, 'feishu') for row in view.values())

    def rows(self, folder, filename=None, strict=False):
        main = self.primary.get((folder, filename))
        kind = main or self.others.get(folder)
        if not self.cloud or not kind:
            yield from super().rows(folder, filename, strict)
            return
        cloud = self.cloud[kind]
        if main:
            for r in cloud:
                yield r, 0, 'feishu'
            if kind not in ('reviews','experiences'):
                return
        seen = {identity(kind, r) for r in cloud}
        for row, stamp, file in super().rows(folder, filename, strict):
            try:
                if identity(kind, row) in seen:
                    continue
            except (ValueError, IndexError, TypeError, KeyError):
                self.warnings.append('有本地记录缺少可核对的标识，请检查来源。')
            yield row, stamp, file


def dispatch(root, req):
    action = req['action']
    payload = req.get('payload', {})
    if action in ('connect','pull','push'):
        return sync(root, action, payload)
    current = cache(root)
    source = CloudStore(root, current)
    if action == 'load':
        result = source.load()
        result['cloud'] = summary(root, current)
        return result
    if action == 'status':
        return summary(root, current)
    if action == 'draft':
        return source.draft(payload)
    if action in ('experience','review'):
        return source.journal('体验' if action == 'experience' else '复盘', payload)
    raise ValueError('无效的工作台请求。')


if __name__ == '__main__':
    try:
        os.umask(0o077)
        result = dispatch(sys.argv[1], json.load(sys.stdin))
        print(json.dumps({'result': result}, ensure_ascii=False, allow_nan=False))
    except (OSError, KeyError, IndexError, TypeError, json.JSONDecodeError):
        print(json.dumps({'error': '资料读取失败，请核对文件权限、飞书连接和字段。'}, ensure_ascii=False))
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False))
