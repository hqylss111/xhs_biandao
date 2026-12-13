"""Pure codecs for the four append-only tables. No CLI, credentials or workspace IO."""
import hashlib
import json
import math
import re
from urllib.parse import urlsplit

from store import COUNTS, VISIBLE, digest, note_id, require, unique, validate


METRIC_VALUES = set('原表外溢 外溢进店量 外溢进店人数 阅读 点赞 收藏 来源行'.split())
METRIC_VALUES.update(prefix + suffix for prefix in ('原表', '量', '人数')
                     for suffix in ('排名', '样本数', '对照数', '对照中位数', '相对倍数'))
NUMBERS = dict(drafts=set(), experiences=set(), reviews=set(COUNTS), metrics=METRIC_VALUES)
LINKS = dict(drafts=set(), experiences={'我的脚本'}, reviews={'我的脚本', '产品体验'}, metrics={'原案例'})
FIELDS = {
    'drafts': ['选题与产品', 'BF 必讲内容'] + '试录和发布复盘 笔记配文 品类 参考框架 怎么拍 真实体验和待核对的体验 我的口吻 口播草稿 进度'.split(),
    'experiences': VISIBLE['体验'] + ['来源', '体验编号', '我的脚本'],
    'reviews': VISIBLE['复盘'] + '作品标识 笔记ID 笔记链接 来源 复盘编号 产品体验 我的脚本'.split(),
    'metrics': """笔记标题 研究分组 案例编号 原案例 博主昵称 质量标记 发布时间 阅读 点赞 收藏 是否跨域
原表外溢 原表排名 原表样本数 原表相对倍数 原表对照数 原表对照中位数
外溢进店量 量排名 量样本数 量相对倍数 量对照数 量对照中位数 量分组
外溢进店人数 人数排名 人数样本数 人数相对倍数 人数对照数 人数对照中位数 人数分组
外溢原标签 推广标记 笔记类型 产品标签 匹配方式 笔记链接 笔记ID 博主主页 小红书ID
采集时间 快照ID 来源行 快照作品键""".split(),
}
META = '项目编号 版本 保存时间 封面 笔记标题 参考案例 创作目标'.split()
MARKER = '【编导工作台:v1】'
HOSTS = {'www.xiaohongshu.com', 'xiaohongshu.com', 'pgy.xiaohongshu.com',
         'xhslink.com', 'www.xhslink.com', 'xhslink.cn'}


def _clean(kind, record):
    require(kind in FIELDS and isinstance(record, dict), '请核对同步表和记录格式。')
    return {k: v for k, v in record.items() if v is not None and v != '' and v != []}


def _text(value, field):
    require(isinstance(value, str) and value.strip() and len(value) <= 20000
            and not re.search(r'<at\b|(?:token|xsec_token)\s*=|file://|/Users/', value, re.I),
            '请检查「' + field + '」是否有提及、私人路径、访问凭证或超长文本。')
    return value


def _rid(value):
    require(isinstance(value, str) and re.fullmatch('rec[a-zA-Z0-9]+', value), '请核对关联行 ID。')
    return value


def _link(value):
    require(isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict),
            '请核对单向关联，每条记录只能关联一个目标。')
    return _rid(value[0].get('id'))


def _url(value):
    _text(value, '链接')
    md = re.fullmatch(r'\[.*\]\((https://.+)\)', value, re.S)
    uri = md[1] if md else value
    u = urlsplit(uri)
    require(u.scheme == 'https' and u.netloc in HOSTS and not u.query and not u.fragment
            and not re.search(r'[\s\\]', uri), '请使用不含参数的小红书站内链接。')
    return uri


def _number(value, field):
    require(type(value) in (int, float) and 0 <= value <= 2**53 - 1 and math.isfinite(value),
            '请核对「' + field + '」数值。')
    if field.endswith(('中位数', '相对倍数')):
        return value
    require(int(value) == value, '请核对「' + field + '」，计数应为整数。')
    return int(value)


def _draft(row):
    require(row.get('选题与产品'), '请填写脚本选题与产品。')
    data = {k: row[k] for k in FIELDS['drafts'] + META if k in row}
    code = row.get('项目编号')
    if not re.fullmatch('D-[a-f0-9]{20}', str(code)):
        require(not code, '请核对脚本的项目编号。')
        code = 'D-' + digest(_rid(row.get('record_id')))
    version = re.fullmatch('[vV]?([0-9]{1,9})', str(row.get('版本', 1)))
    require(version and int(version[1]) > 0, '请核对脚本版本。')
    data.update(项目编号=code, 版本=int(version[1]))
    for k, v in data.items():
        if k == '进度':
            items = v if isinstance(v, list) else [v]
            require(len(items) == 1, '进度只能选择一项。')
            data[k] = [_text(items[0], k)]
        elif k != '版本':
            _text(v, k)
    require(MARKER not in data.get('参考框架', ''), '参考框架有重复的版本标记，请核对。')
    return data


def _caption(row):
    return '\n'.join(k + '｜' + row[k] for k in ('封面', '笔记标题') if row.get(k))


def _draft_cells(row):
    data = _draft(row)
    info = {k: data.pop(k) for k in META if k in data}
    caption = _caption(info)
    if caption:
        if data.get('笔记配文'):
            info['笔记配文'] = data['笔记配文']
            caption += '\n' + data['笔记配文']
        data['笔记配文'] = _text(caption, '笔记配文')
    block = MARKER + json.dumps(info, ensure_ascii=False, separators=(',', ':'))
    data['参考框架'] = _text('\n'.join(filter(None, (data.get('参考框架'), block))), '参考框架')
    return data


def _read_draft(row):
    cells = {k: row[k] for k in FIELDS['drafts'] + ['record_id'] if k in row}
    frame = _text(cells.get('参考框架', '-'), '参考框架')
    if MARKER in frame:
        prefix, _, raw = frame.partition(MARKER)
        try:
            info = json.loads(raw, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise ValueError('草稿版本标记有误，请核对参考框架。') from None
        require(isinstance(info, dict) and {'项目编号', '版本'} <= info.keys()
                and info.keys() <= set(META + ['笔记配文']), '草稿版本标记缺失或字段异常。')
        cells.pop('参考框架')
        if prefix:
            require(prefix.endswith('\n'), '请核对参考框架的版本标记。')
            cells['参考框架'] = prefix[:-1]
        if '封面' in info or '笔记标题' in info:
            cells.pop('笔记配文', None)
        cells.update(info)
        result = _draft(cells)
        require(_draft_cells(result).get('笔记配文') == row.get('笔记配文'), '飞书配文与脚本版本标记不符，请核对。')
        return result
    return _draft(cells)


def _journal(kind, row):
    title = '体验' if kind == 'experiences' else '复盘'
    allowed = set(FIELDS[kind]) - LINKS[kind]
    if kind == 'reviews':
        allowed.add('体验编号')
    data = {k: row[k] for k in allowed if k in row}
    require(data.get('记录日期' if title == '体验' else '作品标识'), '请核对记录日期或作品标识。')
    for k, v in data.items():
        data[k] = _number(v, k) if k in NUMBERS[kind] else _text(v, k)
    if '笔记链接' in data:
        data['笔记链接'] = _url(data['笔记链接'])
    result = validate(title, data)
    if '脚本记录ID' in row:
        result['脚本记录ID'] = _rid(row['脚本记录ID'])
    return result


def _snapshot(row):
    author = _url(row['博主主页']) if row.get('博主主页') else row.get('小红书ID')
    require(author and row.get('快照ID'), '商业数据需要稳定的博主标识和快照 ID。')
    note = row.get('笔记ID')
    if not note:
        require(row.get('发布时间') and row.get('笔记标题'), '无笔记 ID 时请补齐发布时间和完整标题。')
        note = [row['发布时间'], row['笔记标题']]
    data = json.dumps([row['快照ID'], author, note], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(data.encode()).hexdigest()


def _metric(row):
    require(row.get('匹配冲突') != '是', '商业快照存在身份冲突，请先核对作者与作品。')
    data = {}
    for k in FIELDS['metrics']:
        if k not in row or k == '原案例':
            continue
        v = row[k]
        if k == '产品标签' and isinstance(v, list):
            v = '、'.join(_text(tag, k) for tag in v)
        if k in {'笔记链接', '博主主页'}:
            v = _url(v)
        data[k] = _number(v, k) if k in METRIC_VALUES else _text(v, k)
    require(data.get('笔记标题'), '请补齐商业快照中的笔记标题。')
    if '笔记ID' in data:
        require(re.fullmatch('[a-fA-F0-9]{24}', data['笔记ID']), '请核对笔记 ID。')
        linked = note_id(data.get('笔记链接'))
        require(not linked or linked == data['笔记ID'].lower(), '笔记链接与编号不符。')
    old = row.get('旧表') is True or data.get('外溢原标签') == '旧表未区分' or '原表外溢' in data
    require(not (old and ('外溢进店量' in data or '外溢进店人数' in data)), '旧表外溢不能混填进店量或人数。')
    if old:
        data['旧表'] = True
    snap = _snapshot(data)
    require(data.setdefault('快照作品键', snap) == snap, '快照作品键与作者、作品或批次不符。')
    if row.get('关联记录ID'):
        require(data.get('案例编号'), '原案例关联缺少案例编号。')
        data['关联记录ID'] = _rid(row['关联记录ID'])
    return data


def check_fallbacks(rows):
    """Run across both sides after merging exact snapshot keys."""
    seen = {}
    for row in rows:
        if not row.get('发布时间') or not row.get('笔记标题'):
            continue
        author = _url(row['博主主页']) if row.get('博主主页') else row.get('小红书ID')
        ref = (row.get('快照ID'), author, row['发布时间'], row['笔记标题'])
        nid = row.get('笔记ID')
        require(ref not in seen or (nid and seen[ref]), '同批无编号作品与其他记录重合，请先核对。')
        seen[ref] = nid


def encode(kind, record, case_ids, experience_ids):
    row = _clean(kind, record)
    if kind == 'drafts':
        return _draft_cells(row)
    if kind == 'metrics':
        data = _metric(row)
        data.pop('旧表', None)
        if data.get('案例编号'):
            rid = case_ids.get(data['案例编号'])
            require(rid and data.pop('关联记录ID', rid) == rid, '案例编号与飞书原案例不符，请核对。')
            data['原案例'] = [{'id': _rid(rid)}]
        return data
    data = _journal(kind, row)
    if '脚本记录ID' in data:
        data['我的脚本'] = [{'id': data.pop('脚本记录ID')}]
    if kind == 'reviews' and '体验编号' in data:
        rid = experience_ids.get(data.pop('体验编号'))
        require(rid, '请先同步关联体验，再同步复盘。')
        data['产品体验'] = [{'id': _rid(rid)}]
    return data


def _read_cells(kind, record):
    """Resolve a review's 产品体验 ID to 体验编号 in the caller's experience index first."""
    row = _clean(kind, record)
    if kind == 'drafts':
        return _read_draft(row)
    if kind == 'metrics':
        require(row.get('快照作品键'), '云端商业快照缺少快照作品键。')
        if '原案例' in row:
            row['关联记录ID'] = _link(row['原案例'])
        require(bool(row.get('关联记录ID')) == bool(row.get('案例编号')), '请核对云端原案例关联。')
        return _metric(row)
    if '我的脚本' in row:
        row['脚本记录ID'] = _link(row['我的脚本'])
    if kind == 'reviews' and '产品体验' in row:
        _link(row['产品体验'])
        require(row.get('体验编号'), '请先通过体验表核对产品体验关联。')
    require(row.get('体验编号' if kind == 'experiences' else '复盘编号'), '飞书记录缺少日记编号。')
    return _journal(kind, row)


def decode(kind, record):
    """Keep the cloud record ID only in the caller's private link index."""
    result = _read_cells(kind, record)
    if record.get('record_id'):
        result['record_id'] = _rid(record['record_id'])
    return result


def _canonical(kind, record):
    row = _clean(kind, record)
    if kind == 'drafts':
        return _draft(row)
    if kind == 'metrics':
        data = _metric(row)
        data.pop('来源行', None)
        data.pop('旧表', None)
        return data
    return _journal(kind, row)


def key(kind, record):
    data = _canonical(kind, record)
    if kind == 'drafts':
        return data['项目编号'] + '-' + str(data['版本'])
    return data[{'experiences': '体验编号', 'reviews': '复盘编号', 'metrics': '快照作品键'}[kind]]


def equivalent(kind, local, remote):
    lhs, rhs = _canonical(kind, local), _canonical(kind, remote)
    if kind == 'metrics' and lhs.get('案例编号') and '关联记录ID' not in lhs:
        # The caller checks this derived link against the current case index.
        rhs.pop('关联记录ID', None)
    return lhs == rhs
