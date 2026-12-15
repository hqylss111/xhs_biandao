#!/usr/bin/env python3
"""Offline workspace adapter. One JSON request and response per process."""
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import secrets
import stat
import sys
from collections import defaultdict
from contextlib import contextmanager

V2 = 'outputs/随手PO知识库V2'
V3 = '交付/蒲公英商业知识库V3'
NOTE_LINKS = '补链'
V4 = '交付/个人创作库V4'
DRAFTS = V2 + '/创作增量/drafts'
SH = dt.timezone(dt.timedelta(hours=8))
CASES = """选题 博主 产品标签 阅读分组 点赞记录 想学的写法 全片人群与困扰 观众在等什么 为什么放在这里
适用条件 首句定位 首屏与场景 第一次回应 从好奇到在意 标题透露了什么 逻辑删改试验 关键段定位 下一步追问
后文依据 收尾定位 分段全文 表达摘录 证据边界 可迁移方向 换品练习 声音回听点 试录建议 画面核对点 复核备注
资料层级 主要观看动机 次要观看动机 观众能得到什么 听完首句会问什么 开头还没说什么 和我有什么关系
为什么现在分享 换品成立条件 复用要准备什么""".split()
DECISIONS = """案例编号 选题 需求场景 想解决的问题 原有办法 旧办法的不足 购买阻碍 核心质疑 购买理由 差异化
信任依据 证明动作 决策转折 生活变化 分段解读 替代解释 下次验证 关联规律 证据边界 换品创作 不能照搬 示例开头""".split()
RULES = '规律编号 方法 适用条件 支持案例 反例与限制 验证方法 证据状态'.split()
METRICS = """博主昵称 笔记标题 发布时间 案例编号 产品标签 研究分组 阅读 点赞 收藏 是否跨域 原表外溢 旧表
外溢进店量 外溢进店人数 外溢原标签 推广标记 质量标记 采集时间 匹配方式""".split()
METRICS += [u + f for u in ('原表', '量', '人数') for f in '排名 样本数 对照数 对照中位数 相对倍数 分组'.split()]
METRICS += [f + '原文' for f in '阅读 点赞 收藏 原表外溢 外溢进店量 外溢进店人数'.split()]
DRAFT = '选题与产品 封面 笔记标题 口播草稿 怎么拍 真实体验和待核对的体验 参考案例 创作目标'.split() + ['BF 必讲内容']
LEGACY = '参考框架 品类 我的口吻 笔记配文 试录和发布复盘 进度'.split()
COUNTS = '阅读 播放 点赞 收藏 评论 分享 曝光 外溢进店量 外溢进店人数 原表外溢 成交订单数 退款订单数'.split()
VISIBLE = {
    '体验': """产品 一句话体验 本人原话 记录日期 品类 使用场景 原来困扰 刚用感受 随后感受 揭后或后续
喜欢的细节 不足 本人联想 创作提议 可拍动作 待核对 品牌必讲 下次只问""".split(),
    '复盘': """作品 产品 版本 统计时点 投流状态 归因窗口 发布时间 采集时间 选题理由 原判断 参考案例 成片要点
观众反馈 观察 替代解释 判断结果 下次验证""".split() + COUNTS,
}
NEED = {'体验': '产品 一句话体验 本人原话 记录日期 来源', '复盘': '作品 产品 版本 统计时点 投流状态 作品标识 观察 下次验证 来源'}


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def digest(parts):
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


def unique(items):
    obj = {}
    for k, v in items:
        require(k not in obj, '记录中有重复字段。')
        obj[k] = v
    return obj


# Files and directory components are opened relative to a pinned parent descriptor.
@contextmanager
def directory(root, relative, create=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    if create:
        os.makedirs(root, mode=0o700, exist_ok=True)
    fd = os.open(root, flags)
    try:
        for part in relative.split('/'):
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if create:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def read_file(fd, name):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=fd), encoding='utf-8-sig') as stream:
        meta = os.fstat(stream.fileno())
        require(stat.S_ISREG(meta.st_mode), '仅支持普通文件。')
        return stream.read(), meta.st_mtime_ns


def append(fd, name, row):
    # Publish only complete, flushed records. A hard link cannot replace a target.
    tmp = '.' + secrets.token_hex(16) + '.tmp'
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(row, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        except FileExistsError:
            require(json.loads(read_file(fd, name)[0], object_pairs_hook=unique) == row,
                    '相同记录已有不同内容，未覆盖。请核对版本或统计时点。')
    finally:
        os.unlink(tmp, dir_fd=fd)


PRIVATE = re.compile(
    r"""(?i)(?:[a-z][a-z0-9+.-]*://|www\.|/Users/|(?:xsec_token|access_token|token)\s*=)[^\s<>"'，。；）】]+"""
    r'|(?:rec|tbl|fld|vew|bascn|wikcn|doxcn)[a-z0-9]{10,}|(?<![a-z0-9])[a-f0-9]{24,}(?![a-z0-9])')
NOTE = re.compile(r'https://(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?')


def note_id(link):
    if not isinstance(link, str):
        return None
    md = re.fullmatch(r'\[.*\]\((https://[^\s]+)\)', link, re.S)
    uri = (md[1] if md else link).split('?')[0].split('#')[0]
    match = NOTE.fullmatch(uri)
    return match[1].lower() if match else None


def metric_digest(row):
    # Bind an addition to the exact observation, independent of worksheet order.
    return digest({k: v for k, v in row.items() if k != '来源行'})


def linked_metric(row, code):
    if not code or row.get('笔记ID') or row.get('笔记链接') or row.get('匹配冲突') == '是':
        return row
    flags = re.sub(r'(^|[、；])(?:缺笔记ID|未确认笔记ID)(?=[、；]|$)', '', row.get('质量标记') or '')
    return dict(row, 笔记ID=code, 笔记链接='https://www.xiaohongshu.com/explore/' + code,
                匹配方式='笔记ID', 质量标记=flags.lstrip('、；'))


def read_links(fd):
    """Each immutable file contains only source fingerprints and public note IDs."""
    result = {}
    for name in sorted(os.listdir(fd)):
        if not name.endswith('.json'):
            continue
        patch = json.loads(read_file(fd, name)[0], object_pairs_hook=unique)
        require(isinstance(patch, dict) and name == digest(patch) + '.json', '本地补链文件异常，请核对。')
        for key, code in patch.items():
            require(re.fullmatch('[0-9a-f]{20}', key) and isinstance(code, str)
                    and re.fullmatch('[0-9a-f]{24}', code) and result.setdefault(key, code) == code,
                    '本地补链内容异常或冲突，请核对。')
    return result


def project(row, fields, with_note=False):
    result = {}
    for field in fields:
        value = row.get(field)
        if isinstance(value, list):
            value = '、'.join(str(x) for x in value if isinstance(x, (str, int, float)))
        if isinstance(value, str):
            value = PRIVATE.sub('', value).strip()
            if value:
                result[field] = value
        elif isinstance(value, (int, float)) and math.isfinite(value):
            result[field] = value
    if with_note:
        code = note_id(row.get('原帖') or row.get('笔记链接'))
        if code and str(row.get('笔记ID') or code).lower() == code and row.get('匹配冲突') != '是':
            result['原帖'] = 'https://www.xiaohongshu.com/explore/' + code
    return result


def journal_view(kind, row):
    result = project(row, VISIBLE[kind], kind == '复盘')
    for field in list(result):
        value = result[field]
        if field in COUNTS:
            if type(value) is not int or value < 0:
                del result[field]
        elif not isinstance(value, str):
            del result[field]
    field = kind + '编号'
    if re.fullmatch(('E' if kind == '体验' else 'R') + r'-[a-f0-9]{20}', str(row.get(field))):
        result[field] = row[field]
    return result


class Store:
    def __init__(self, root):
        self.root = root
        self.warnings = []

    def rows(self, folder, filename=None, strict=False):
        """Yield object, file time and filename. An unreadable file leaves other sources intact."""
        def issue():
            require(not strict, '保存目录存在异常记录，请检查文件格式、权限或符号链接。')
            msg = (filename or folder.rsplit('/', 1)[-1]) + ' 有记录无法读取，已跳过。'
            if msg not in self.warnings:
                self.warnings.append(msg)

        try:
            with directory(self.root, folder) as fd:
                names = [filename] if filename else sorted(n for n in os.listdir(fd) if n.endswith('.json'))
                for name in names:
                    try:
                        raw, stamp = read_file(fd, name)
                    except FileNotFoundError:
                        if not filename:
                            issue()
                        continue
                    except (OSError, ValueError):
                        issue()
                        continue
                    parts = raw.splitlines() if name.endswith('.ndjson') else [raw]
                    for part in parts:
                        if not part.strip() and name.endswith('.ndjson'):
                            continue
                        try:
                            data = json.loads(part, object_pairs_hook=unique)
                        except (ValueError, RecursionError):
                            issue()
                            continue
                        for row in data if isinstance(data, list) else [data]:
                            if isinstance(row, dict):
                                yield row, stamp, name
                            else:
                                issue()
        except FileNotFoundError:
            return
        except OSError:
            issue()

    def indexed(self, folder, filename, extra, fields, key):
        result = {}
        for raw, _, _ in [*self.rows(folder, filename), *self.rows(folder + '/' + extra)]:
            row = project(raw, fields, key == '编号')
            if key == '编号':
                row[key] = (str(row.get('选题', '')).split() or [''])[0]
            code = row.get(key)
            if not code or code in result:
                self.warnings.append(filename + ' 有缺少编号或编号重复的记录，已跳过。')
                continue
            result[code] = row
        return list(result.values())

    def metric_links(self, strict=False):
        try:
            with directory(self.root, V3 + '/' + NOTE_LINKS) as fd:
                return read_links(fd)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError):
            require(not strict, '本地补链文件无法核实，请检查内容和权限。')
            self.warnings.append('本地补链文件无法核实，已保留原快照。')
            return {}

    def metric_sources(self, links):
        for folder, name in ((V3, '商业数据.json'), (V3 + '/批次', None)):
            yield ((linked_metric(raw, links.get(metric_digest(raw))) if links else raw, file)
                   for raw, _, file in self.rows(folder, name))

    def metrics(self):
        rows = []
        seen = {}
        for source in self.metric_sources(self.metric_links()):
            batches = defaultdict(list)
            for raw, file in source:
                # Same order as pgy_import.identity. Older records may lack stable IDs.
                user = raw.get('博主主页') or raw.get('小红书ID') or raw.get('博主昵称')
                key = json.dumps([raw.get('快照ID') or file, user], sort_keys=True)
                batches[file, key].append(raw)
            for (_, key), sources in batches.items():
                fingerprint = sorted(metric_digest(r) for r in sources)
                if key in seen:
                    if seen[key] != fingerprint:
                        self.warnings.append('同一商业快照有不同内容，已保留先读取的一份，请核对批次。')
                    continue
                seen[key] = fingerprint
                for raw in sources:
                    row = project(raw, METRICS, with_note=True)
                    row['批'] = len(seen)
                    rows.append(row)
        return rows

    def drafts(self, strict=False):
        entries = []
        rows = [*self.rows(V2 + '/核对', '我的脚本.ndjson'), *self.rows(DRAFTS, strict=strict)]
        for index, (raw, stamp, _) in enumerate(rows):
            row = project(raw, DRAFT + LEGACY)
            if not row.get('选题与产品'):
                continue
            code = raw.get('项目编号')
            if not re.fullmatch('D-[a-f0-9]{20}', str(code)):
                code = 'D-' + digest(code or raw.get('record_id') or raw)
            version = re.fullmatch('[vV]?([0-9]{1,9})', str(raw.get('版本', 1)))
            row['版本'] = max(1, int(version[1])) if version else 1
            row['项目编号'] = code
            when = raw.get('保存时间')
            try:
                stamp = int(instant(when).timestamp() * 1e9)
                row['保存时间'] = when
            except (ValueError, TypeError, OverflowError):
                row['保存时间'] = ''
            entries.append((stamp, row['版本'], index, row))
        return [e[-1] for e in sorted(entries, reverse=True)]

    def load(self):
        experiences, reviews, products = [], [], {}
        for raw, stamp, _ in self.rows(V4 + '/体验'):
            row = journal_view('体验', raw)
            if row.get('产品'):
                experiences.append((row.get('记录日期', ''), stamp, row))
                if raw.get('体验编号'):
                    products[str(raw['体验编号'])] = row['产品']
        for raw, stamp, _ in self.rows(V4 + '/复盘'):
            row = journal_view('复盘', raw)
            row.setdefault('产品', products.get(str(raw.get('体验编号')), '未标明产品'))
            reviews.append((row.get('采集时间', row.get('发布时间', '')), stamp, row))

        def newest(items):
            return [v[-1] for v in sorted(items, key=lambda x: x[:2], reverse=True)]

        return dict(
            cases=self.indexed(V2, '新版案例.json', '创作增量/cases', CASES, '编号'),
            decisions=self.indexed(V3, '购买决策拆解.json', '增量/拆解', DECISIONS, '案例编号'),
            rules=self.indexed(V3, '创作规律.json', '增量/规律', RULES, '规律编号'),
            metrics=self.metrics(), drafts=self.drafts(),
            experiences=newest(experiences), reviews=newest(reviews), warnings=self.warnings)

    def draft(self, payload):
        row = texts(payload, DRAFT + ['项目编号'])
        require(row.get('选题与产品'), '请填写选题与产品。')
        code = row.get('项目编号') or 'D-' + secrets.token_hex(10)
        require(re.fullmatch('D-[a-f0-9]{20}', code), '项目编号无效，请重新打开草稿。')
        with directory(self.root, DRAFTS, True) as fd:
            versions = [r['版本'] for r in self.drafts(strict=True) if r['项目编号'] == code]
            version = max(versions, default=0) + 1
            row.update(项目编号=code, 版本=version, 保存时间=dt.datetime.now(SH).isoformat())
            append(fd, f'{code}-{version}.json', row)
        return row

    def journal(self, kind, payload):
        row = validate(kind, payload)
        folder = V4 + '/' + kind
        with directory(self.root, folder, True) as fd:
            if kind == '复盘':
                if row.get('体验编号'):
                    refs = [r for r, _, _ in self.rows(V4 + '/体验', strict=True)
                            if r.get('体验编号') == row['体验编号']]
                    require(len(refs) == 1 and refs[0].get('产品') == row['产品'], '请核对关联体验和产品。')
                for prev, _, _ in self.rows(folder, strict=True):
                    if prev.get('作品标识') == row['作品标识']:
                        for key in ('产品', '发布时间', '笔记ID'):
                            require(key not in prev or key not in row or prev[key] == row[key],
                                    '同一作品的' + key + '不一致。')
                    elif row.get('笔记ID') and row['笔记ID'] == prev.get('笔记ID'):
                        raise Invalid('请沿用这篇笔记已有的作品标识。')
            append(fd, row[kind + '编号'] + '.json', row)
        return journal_view(kind, row)


def texts(payload, fields):
    require(set(payload) <= set(fields), '有未识别的保存字段。')
    result = {}
    for k, v in payload.items():
        if v is None or v == '':
            continue
        if k in COUNTS:
            if isinstance(v, str) and re.fullmatch('[0-9]{1,15}', v.strip()):
                v = int(v.strip())
            require(type(v) is int and 0 <= v < 10**15, k + ' 须为非负整数，未知请留空。')
            result[k] = v
            continue
        require(isinstance(v, str) and len(v) <= 20000, k + ' 需要 2 万字以内的文本。')
        if v.strip():
            if k not in ('笔记链接', '笔记ID', '作品标识'):
                require(not PRIVATE.search(v), '请去掉「' + k + '」中的链接、私人路径或内部标识。')
            result[k] = v.strip()
    return result


def instant(value):
    require(isinstance(value, str) and re.match(r'^\d{4}-\d\d-\d\d[T ]\d\d:\d\d', value), '时间请填到小时和分钟。')
    try:
        stamp = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise Invalid('请检查日期与时间格式。')
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=SH)).astimezone(SH)


def slot(raw, published):
    short = re.sub(r'\s+', '', raw.lower().replace('发布后', ''))
    match = re.fullmatch(r'([1-9][0-9]{0,8})(小时|天|h|d)', short)
    if match:
        hours = int(match[1]) * (24 if match[2] in ('天', 'd') else 1)
    else:
        when = instant(raw)
        if not published:
            return when.isoformat(timespec='seconds')
        elapsed = int((when - instant(published)).total_seconds())
        require(elapsed >= 0, '统计时点不能早于发布时间。')
        if not elapsed or elapsed % 3600:
            return when.isoformat(timespec='seconds')
        hours = elapsed // 3600
    return '7d' if hours == 168 else str(hours) + 'h'


def validate(kind, payload):
    fields = VISIBLE[kind] + ['来源', '体验编号']
    if kind == '复盘':
        fields += ['作品标识', '笔记链接', '笔记ID', '复盘编号']
    row = texts(payload, fields)
    row.setdefault('来源', '编导工作台')
    if kind == '体验':
        row.setdefault('记录日期', dt.datetime.now(SH).date().isoformat())
    missing = [k for k in NEED[kind].split() if not row.get(k)]
    require(not missing, '请填写' + '、'.join(missing) + '。')
    if kind == '体验':
        try:
            date = dt.date.fromisoformat(row['记录日期'])
            require(date.isoformat() == row['记录日期'], '')
        except ValueError:
            raise Invalid('记录日期请写成 YYYY-MM-DD。')
        parts = [row['产品'], row['记录日期'], row['本人原话']]
    else:
        require(row['投流状态'] in ('已投流', '未投流', '未知'), '请核对投流状态。')
        require(any(k in row for k in COUNTS) or row.get('观众反馈') or row.get('成片要点'),
                '请至少填写一项真实数据、观众反馈或成片要点。')
        require('原表外溢' not in row or not {'外溢进店量', '外溢进店人数'} & row.keys(),
                '旧表外溢与已区分单位的外溢数据不能混写。')
        require(row.get('判断结果', '未能判断') in ('支持', '相反', '未能判断'), '请核对判断结果。')
        identifier = row['作品标识']
        require(identifier not in '未知 待定 待发布 待试录 未发布 待核对 无'.split(), '请填写已发布作品的唯一标识。')
        if '笔记链接' in row:
            code = note_id(row['笔记链接'])
            require(code and row.setdefault('笔记ID', code).lower() == code, '请核对小红书原帖链接与笔记编号。')
        if '笔记ID' in row:
            code = row['笔记ID'].lower()
            require(re.fullmatch('[a-f0-9]{24}', code), '请核对笔记编号。')
            require(not re.fullmatch('[a-fA-F0-9]{24}', identifier) or identifier.lower() == code,
                    '作品标识与笔记编号冲突。')
            row['笔记ID'] = code
            row['笔记链接'] = 'https://www.xiaohongshu.com/explore/' + code
        require(re.fullmatch('[a-fA-F0-9]{24}', identifier) or not PRIVATE.search(identifier),
                '请用稳定的作品标识，去掉链接与私密参数。')
        if '体验编号' in row:
            require(re.fullmatch('E-[0-9a-f]{20}', row['体验编号']), '请核对体验编号。')
        for k in ('发布时间', '采集时间'):
            if k in row:
                row[k] = instant(row[k]).isoformat(timespec='seconds')
        if '发布时间' in row and '采集时间' in row:
            require(row['发布时间'] <= row['采集时间'], '采集时间早于发布时间。')
        row['统计时点'] = slot(row['统计时点'], row.get('发布时间'))
        parts = [identifier, row['版本'], row['统计时点']]
    key = ('E-' if kind == '体验' else 'R-') + digest(parts)
    require(row.setdefault(kind + '编号', key) == key, '编号与内容冲突。')
    return row


def dispatch(root, request):
    require(isinstance(request, dict), '需要一条 JSON 请求。')
    require(root and not os.path.islink(root) and (not os.path.exists(root) or os.path.isdir(root)),
            '请重新选择本地工作目录。')
    store = Store(root)
    action, payload = request.get('action'), request.get('payload', {})
    require(isinstance(payload, dict), '请检查提交内容。')
    if action == 'load':
        return store.load()
    if action == 'draft':
        return store.draft(payload)
    if action in ('experience', 'review'):
        return store.journal('体验' if action == 'experience' else '复盘', payload)
    raise Invalid('不支持该操作。')


def main():
    try:
        require(len(sys.argv) == 2, '请指定一个工作目录。')
        result = dispatch(sys.argv[1], json.loads(sys.stdin.buffer.read(), object_pairs_hook=unique))
        response = json.dumps({'result': result}, ensure_ascii=False, allow_nan=False).encode()
    except Invalid as exc:
        response = json.dumps({'error': str(exc)}, ensure_ascii=False).encode()
    except OSError:
        response = '{"error":"无法访问本地文件，请检查目录权限、磁盘空间和符号链接。"}'.encode()
    except (ValueError, TypeError, OverflowError, RecursionError):
        response = '{"error":"请检查提交的内容及数据文件格式。"}'.encode()
    sys.stdout.buffer.write(response + b'\n')


if __name__ == '__main__':
    main()
