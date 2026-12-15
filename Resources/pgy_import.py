#!/usr/bin/env python3
"""Read the collector's legacy or V2 xlsx, join local notes, then preview or append a batch."""
import argparse, datetime as dt, hashlib, json, math, os, posixpath, re, statistics, sys, zipfile
import fcntl
import secrets
import stat
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from store import NOTE_LINKS, Store, digest, metric_digest

METRICS = (("原表","原表外溢"),("量","外溢进店量"),("人数","外溢进店人数"))
# Keep only the collector's source observations. Ignore extra spreadsheet columns,
# cover URLs and cached ranks, which are computed again for each snapshot.
OBSERVATIONS = set("""博主昵称 小红书ID 笔记标题 笔记ID 笔记链接 发布时间 阅读 点赞 收藏 是否跨域
外溢进店量 外溢进店人数 外溢原标签 推广标记 笔记类型 博主主页 蒲公英链接 采集时间 快照ID
普通列表完整 跨域列表完整 匹配方式 采集状态 质量标记 匹配冲突""".split())
DIR_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


@contextmanager
def directory(path, parent=None):
    """Open each fixed workspace component without following symlinks."""
    if parent is None:
        Path(path).mkdir(parents=True, exist_ok=True, mode=0o700)
    else:
        try:
            os.mkdir(path, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
    fd = os.open(path, DIR_FLAGS, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def read_at(fd, name):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=fd), encoding='utf-8-sig') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('已有快照不是普通文件，未追加')
        return json.load(stream)


def publish(fd, name, obj):
    """Flush first and publish exclusively, so an interrupted save cannot expose partial JSON."""
    tmp = '.' + secrets.token_hex(16) + '.tmp'
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(obj, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        except FileExistsError:
            if read_at(fd, name) != obj:
                raise ValueError('目标已有不同内容，未覆盖')
            return False
        return True
    finally:
        os.unlink(tmp, dir_fd=fd)


def store(path, obj):
    path = Path(path)
    with directory(path.parent) as fd:
        return publish(fd, path.name, obj)


def number(v):
    # Mirror the Swift exporter's exact-count limit. Never rank rounded Excel digits.
    s=str(v).strip().replace("，",",")
    if re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)',s):
        digits=s.replace(",","")
        if len(digits)<=15:return int(digits)
    return None
def date(v):
    try:
        if isinstance(v,(int,float)):
            return str(dt.date(1899,12,30)+dt.timedelta(days=int(v)))
        return str(dt.date.fromisoformat(str(v)[:10].replace("/","-")))
    except (ValueError,OverflowError):return None
def link(v):
    try: u=urlsplit(str(v or ''))
    except ValueError: return ''
    if u.scheme=="https" and u.hostname in ("www.xiaohongshu.com","xiaohongshu.com","pgy.xiaohongshu.com","xhslink.com","www.xhslink.com") and not u.username:
        return "https://"+u.hostname+u.path
    return ''
def note_id(v):
    if re.fullmatch("[a-fA-F0-9]{24}",str(v)):return str(v).lower()
    url=link(v)
    # A creator detail path or a display handle is never a note identifier.
    m=re.fullmatch(r'https://(?:(?:www\.)?xiaohongshu\.com/|pgy\.xiaohongshu\.com/(?:solar/pre-trade/)?)'
                   r'(?:explore|discovery/item|note(?:-detail)?)/([a-fA-F0-9]{24})/?',url)
    return m.group(1).lower() if m else None
def creator_uid(v):
    m=re.fullmatch(r'https://(?:(?:www\.)?xiaohongshu\.com/user/profile/|'
                   r'pgy\.xiaohongshu\.com/solar/pre-trade/blogger-detail/)([a-zA-Z0-9_-]+)/?',link(v))
    if not m:return ''
    uid=m.group(1)
    return uid.lower() if re.fullmatch(r'[A-Fa-f0-9]{24}',uid) else uid
def resolve_links(item, fields, links, row):
    # Excel may show a title or an ordinary URL over a different hyperlink target.
    # Check all evidence before normalizing to the public permalink.
    targets={n:links.get(k+str(row),'') for k,n in fields.items() if n}
    refs=[item.get('笔记链接'),targets.get('笔记链接'),targets.get('笔记标题')]
    ids={nid for v in refs if (nid:=note_id(v))}
    if len(ids)>1:item['匹配冲突']='是'
    for name in ('博主主页','蒲公英链接'):
        shown,target=item.get(name),targets.get(name)
        if creator_uid(shown) and creator_uid(target) and creator_uid(shown)!=creator_uid(target):
            item['匹配冲突']='是'
        if not link(shown) and target:item[name]=target
    if not note_id(item.get('笔记链接')):
        for url in refs[1:]:
            if note_id(url):
                item['笔记链接']=url
                break
def parse_xlsx(path):
    """Read typed values, real cell references and external hyperlinks. Never evaluate formulas."""
    with zipfile.ZipFile(path) as z:
        if sum(a.file_size for a in z.infolist())>160*1024**2:raise ValueError("请按批次拆分大表")
        def xml(p):return ET.fromstring(z.read(p))
        def rels(p):
            return {e.get('Id'):e.get('Target','') for e in xml(p)} if p in z.namelist() else {}
        ss=[''.join(t.text or '' for t in item.findall('.//{*}t')) for item in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        book=xml("xl/workbook.xml")
        if any(e.get("date1904") in ("1","true") for e in book.findall(".//{*}workbookPr")):raise ValueError('不支持 1904 日期系统')
        targets=rels("xl/_rels/workbook.xml.rels")
        def rid(e):return next(x for k,x in e.attrib.items() if k.endswith("}id"))
        tabs={e.get('name'):posixpath.normpath(posixpath.join("xl",targets[rid(e)])).lstrip("/") for e in book.findall(".//{*}sheet")}
        v2="全部笔记明细" in tabs
        name=tabs.get("全部笔记明细",next(iter(tabs.values())))
        sh=xml(name)
        rr=rels(posixpath.join(posixpath.dirname(name),"_rels",posixpath.basename(name)+".rels"))
        links={e.get("ref"):link(rr.get(rid(e))) for e in sh.findall(".//{*}hyperlink") if any(k.endswith("}id") for k in e.attrib)}
        def cell(c):
            if c.find("{*}f") is not None:return None
            t=c.get("t","n")
            x=c.findtext("{*}v")
            if t=="inlineStr":return ''.join(a.text or "" for a in c.findall(".//{*}t")).strip()
            if x is None or t=="e":return None
            if t=="s":return ss[int(x)].strip()
            if t=="n":
                n=float(x)
                if not math.isfinite(n):return None
                return int(n) if n.is_integer() else n
            return x.strip()
        fields=None; prev={}; creator={}; active=False; batch=None; count=0
        for row in sh.findall(".//{*}row"):
            i=int(row.get("r")); raw={re.sub(r'[0-9]','',c.get('r')):cell(c) for c in row.findall("{*}c")}
            if not any(v is not None and v!='' for v in raw.values()):continue
            if v2:
                if fields is None:
                    if '笔记标题' not in raw.values():continue
                    fields={k:n for k,n in raw.items() if n in OBSERVATIONS}
                    if len(fields) != len(set(fields.values())):raise ValueError("明细存在同名列，请先核对")
                    if not {'快照ID','阅读','是否跨域','外溢进店量','外溢进店人数','博主昵称'}.issubset(raw.values()):raise ValueError("明细缺字段")
                    continue
                item={n:raw.get(k) for k,n in fields.items() if n}
                resolve_links(item,fields,links,i)
                if not item.get('快照ID') or not item.get('博主昵称'):raise ValueError(f'第{i}行缺少快照或博主')
            else:
                b=raw.get('B')
                if b=='小红书 ID':
                    creator={"博主昵称":prev.get('B'),"小红书ID":str(raw.get('C') or '')}
                    active=False
                elif b=="小红书主页链接":creator['博主主页']=links.get('C'+str(i),'')
                elif b=="蒲公英链接":creator['蒲公英链接']=links.get('C'+str(i),'')
                elif b=="笔记标题" and raw.get('C')=='发布时间':
                    active=True
                    if raw.get('H')!='外溢进店量':raise ValueError("原表格式不匹配")
                elif active and raw.get('G') in ('是','否','待核实'):
                    if not creator.get('博主昵称'):raise ValueError("未识别博主")
                    item=dict(creator,笔记标题=b,发布时间=raw.get('C'),阅读=raw.get('D'),点赞=raw.get('E'),收藏=raw.get('F'),
                              是否跨域=raw.get("G"),原表外溢=raw.get("H"),笔记链接=links.get("B"+str(i),""),
                              外溢原标签="旧表未区分",推广标记="未知",笔记类型="未知",采集时间=None,快照ID="")
                else:
                    if b and not raw.get("C"):active=False
                    prev=raw;continue
                prev=raw
                if not (active and raw.get('G') in ('是','否','待核实')):continue
            item['来源行']=i;item['发布时间']=date(item.get('发布时间'));item['旧表']=not v2
            for k in ['博主主页','笔记链接','蒲公英链接']:item[k]=link(item.get(k))
            item['采集匹配']=item.pop('匹配方式','')
            count+=1
            yield item
        if not count:raise ValueError("未读到规范的蒲公英笔记明细")
def sha(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24]


def cached_cases(root):
    """Read an existing local cache only. Preview never creates folders or contacts Feishu."""
    try:
        fd = os.open(root / '.编导工作台', DIR_FLAGS)
        try:
            cache = read_at(fd, 'feishu.json')
        finally:
            os.close(fd)
    except FileNotFoundError:
        return []
    rows = cache.get('rows') if isinstance(cache, dict) else None
    cases = rows.get('cases', []) if isinstance(rows, dict) else None
    if not isinstance(cases, list) or not all(isinstance(x, dict) for x in cases):
        raise ValueError('飞书案例缓存格式异常，请刷新后再试')
    return cases


def local_index(root):
    base=root/"outputs/随手PO知识库V2"
    cases=read(base/"新版案例.json") if (base/"新版案例.json").exists() else []
    for file in (base/"创作增量/cases").glob('*.json'):
        row=read(file);cases.extend(row if isinstance(row,list) else [row])
    def by_note(records):
        groups = defaultdict(list)
        for item in records:
            code = note_id(item.get('笔记ID'))
            if code:
                groups[code].append(item)
        return groups

    byid = by_note(cases)
    rec={}
    p=base/"核对/开头升级全列验收.ndjson"
    if p.exists():
        for line in p.read_text().splitlines():
            if not line.strip():
                continue
            x = json.loads(line)
            code = note_id(x.get('笔记ID'))
            if code:
                rec[code] = x['record_id']
    # A case in both stores is one reference. Duplicates within either source
    # remain ambiguous, so bind() will mark a conflict and withhold the link.
    for code, group in by_note(cached_cases(root)).items():
        rec.pop(code, None)
        if len(byid.get(code, [])) > 1:
            continue
        byid[code] = group
        if len(group) == 1:
            if not str(group[0].get('选题') or '').strip():
                raise ValueError('飞书案例缺少选题，请核对后刷新')
            if group[0].get('record_id'):
                rec[code] = group[0]['record_id']
    lookup=defaultdict(set);author={}
    for file in (root/"博主分析").glob('*/笔记目录.json'):
        for obj in read(file):
            if not isinstance(obj,dict):continue
            c=obj.get("noteCard",{});uid=(c.get("user") or {}).get("userId") or file.parent.name
            nid=note_id(obj.get('id') or c.get('noteId'));time=c.get("time")
            if not nid or not isinstance(time,(float,int)) or not uid:continue
            day=str(dt.datetime.fromtimestamp(time/1000,dt.timezone(dt.timedelta(hours=8))).date())
            author[nid]=uid
            title=(c.get("displayTitle") or "").strip()
            if title:lookup[(uid,day,title)].add(nid)
    return lookup,byid,rec,author
def bind(r,index):
    lookup,byid,rec,author=index
    flags=[]
    uid=creator_uid(r['博主主页'])
    pgy_uid=creator_uid(r['蒲公英链接'])
    # Compare canonical profile IDs only. 小红书ID is a user-facing handle.
    if not re.fullmatch(r'[a-f0-9]{24}',pgy_uid):pgy_uid=''
    profile_conflict=bool(uid and pgy_uid and uid!=pgy_uid)
    uid=uid or pgy_uid
    candidates=lookup.get((uid,r['发布时间'],r['笔记标题']),set())
    direct=note_id(r.get('笔记ID')); via=note_id(r['笔记链接'])
    ids={v for v in [direct,via] if v}
    nid=direct or via
    mode="笔记ID" if direct else "原帖链接"
    if r.get('笔记ID') and not direct:flags.append('笔记ID格式待核')
    if not nid and len(candidates)==1 and not flags:
        nid=next(iter(candidates));mode="作者主页＋日期＋完整标题"
    conflict=(profile_conflict or len(ids)>1 or r.get('匹配冲突')=='是' or (nid and uid and author.get(nid,uid)!=uid)
              or (nid and candidates and nid not in candidates) or (nid and len(byid.get(nid,[]))>1))
    if conflict:
        flags.append("身份冲突");nid=None;r['匹配冲突']='是'
    if not nid:
        mode="待核对";flags.append("目录重名" if len(candidates)>1 else "未确认笔记ID")
    r['笔记ID']=nid;r['匹配方式']=mode
    if nid:r['笔记链接']='https://www.xiaohongshu.com/explore/'+nid
    x=byid[nid][0] if nid and byid.get(nid) else {}
    r["案例编号"]=x["选题"].split()[0] if x else None
    r["产品标签"]=x.get("产品标签",[])
    r['关联记录ID']=rec.get(nid) if x else None
    if not x:flags.append("待补案例")
    if not r.get('发布时间'):flags.append("缺日期")
    if r.get('旧表'):flags.append("旧表未区分口径")
    if r.get('推广标记') in ('未知',None,''):flags.append("推广未知")
    if r.get('是否跨域')=='待核实':flags.append("跨域待核实")
    if not r['旧表'] and (r.get('普通列表完整')!='是' or r.get('跨域列表完整')!='是'):flags.append('列表不完整')
    for k in ['阅读','点赞','收藏']+[s for _,s in METRICS]:
        v=r.get(k);r[k]=number(v)
        if r[k] is None and v not in (None,'','-','—'):flags.append(k+"非精确值");r[k+'原文']=str(v)
    if r.get('是否跨域')=='是' and all(r[k] is None for _,k in METRICS):flags.append('未读到进店')
    if r.get('质量标记'):flags.insert(0,r['质量标记'])
    r['_flags']=flags
def rank(rows):
    def eligible(r):
        return r["是否跨域"]=='是' and r.get("匹配冲突")!='是' and (r['旧表'] or
                (r.get('普通列表完整')=='是' and r.get("跨域列表完整")=='是' and r.get('采集匹配')!='仅跨域列表'))
    for r in rows:r['研究分组']='非跨域' if r['是否跨域']=='否' else '待核对'
    for prefix,col in METRICS:
        for r in rows:
            for field in ('排名','对照数','对照中位数','相对倍数'):r[prefix+field]=None
        subset=[r for r in rows if eligible(r) and r[col] is not None and ((prefix=='原表')==r['旧表'])]
        positions={v:i+1 for i,v in reversed(list(enumerate(sorted([r[col] for r in subset],reverse=True))))}
        pool=[r for r in subset if r['阅读'] and r['阅读']>=r[col]]
        for r in subset:
            val=r[col]; r[prefix+'排名']=positions[val]; r[prefix+'样本数']=len(subset)
            if r['阅读'] is not None and val>r['阅读']:
                r['_flags'].append(col+"高于阅读");continue
            if not r['阅读']:r['_flags'].append('阅读缺失或零');continue
            peers=[x[col] for x in pool if x is not r and 4*r['阅读']<=x['阅读']*5<=6*r['阅读']]
            r[prefix+'对照数']=len(peers)
            if len(peers)<5:
                group='对照不足'
            else:
                mid=statistics.median(peers);r[prefix+'对照中位数']=mid
                if mid==0:group='中位数为零'
                else:
                    ratio=val/mid; r[prefix+'相对倍数']=round(ratio,4)
                    if ratio>=2 and positions[val]<=math.ceil(len(subset)/4):group='优先复看'
                    elif ratio>=2:group='同档突出'
                    elif ratio<.5:group='观察反例'
                    else:group='常规对照'
            r[prefix+'分组']=group
            if r['研究分组']=='待核对' or group=='优先复看':r['研究分组']=group
    for r in rows:r['质量标记']='、'.join(dict.fromkeys(r.pop('_flags')))
def analyze(path,root,creator=None):
    idx=local_index(root)
    batches=defaultdict(list)
    for r in parse_xlsx(path):
        if creator and r['博主昵称']!=creator:continue
        k=(identity(r),r['快照ID'])
        if not k[0]:raise ValueError('缺少稳定的博主标识')
        bind(r,idx)
        batches[k].append(r)
    out=[]
    if not batches:raise ValueError("找不到指定博主")
    for (uid,snap),rows in batches.items():
        batch=snap or 'legacy-'+sha([uid,sorted((sha([r.get(k) for k in ('笔记标题','发布时间','阅读','点赞','收藏','是否跨域','原表外溢')]) for r in rows))])
        seen=defaultdict(list)
        for r in rows:
            r['快照ID']=batch
            key=r['笔记ID'] or sha([r.get('笔记标题'),r.get('发布时间')])
            seen[key].append(r)
        for items in seen.values():
            if len(items)>1:
                for r in items:r['匹配冲突']='是';r['_flags'].append('同批重复');r['关联记录ID']=None;r['案例编号']=None
        rank(rows)
        out.extend(rows)
    return out
def identity(r):
    return r.get('博主主页') or r.get('小红书ID')
def report(rows):
    return {'笔记记录':len(rows),'快照数':len(set((r['快照ID'],identity(r)) for r in rows)),
       '已配案例':sum(bool(r['案例编号']) for r in rows),
       '已配外溢':sum(bool(r['案例编号']) and r['是否跨域']=='是' and any(r[k] is not None for _,k in METRICS) for r in rows),
       '待确认标题':[r['笔记标题'] for r in rows if not r['案例编号']],
       '研究分组':dict(Counter(r['研究分组'] for r in rows)),
       '优先复看':[r['案例编号'] or r['笔记标题'] for r in rows if r['研究分组']=='优先复看']}
def preview(rows):
    output=report(rows)
    groups=defaultdict(list)
    for r in rows:groups[identity(r)].append(r)
    output['按博主']=[]
    for group in groups.values():
        summary=report(group)
        summary.pop("待确认标题")
        summary.pop("研究分组")
        summary.update(博主=group[0]['博主昵称'],
                       缺笔记ID=sum(not r.get('笔记ID') for r in group),
                       冲突行=sum(r.get('匹配冲突')=='是' for r in group),
                       有数值的行数={col:sum(r.get(col) is not None for r in group) for _,col in METRICS},
                       推广未知=sum(r.get('推广标记') in (None,'','未知') for r in group))
        summary['待核对明细']=[{k:r.get(k) for k in ('来源行','案例编号','笔记标题','质量标记')}
                          for r in group if r.get('匹配冲突')=='是' or r['研究分组']=='待核对'
                          or re.search('非精确值|高于阅读|列表不完整|未读到进店', r['质量标记'])]
        output['按博主'].append(summary)
    if any(r['旧表'] for r in rows):
        output['旧表说明']='原表外溢未区分量与人数，只在原批次内比较。进店不能证明成交。'
    return output


def canonical(group):
    return sorted(json.dumps({k:v for k,v in r.items() if k!="来源行"},
                             ensure_ascii=False,sort_keys=True,allow_nan=False) for r in group)


def check_links(original, incoming, saved, additions):
    """Validate the entire snapshot before staging links for uniquely identified rows."""
    def by_title(group):
        items = defaultdict(list)
        for row in group:
            items[row['快照ID'], identity(row), row.get('发布时间'), row.get('笔记标题')].append(row)
        return items

    def check(condition):
        if not condition:
            raise ValueError('同一快照已有不同内容或笔记身份不明确，未覆盖原批次，请核对')

    before, after = by_title(original), by_title(incoming)
    check(before.keys() == after.keys())
    for ref, old in before.items():
        new = after[ref]
        if canonical(old) == canonical(new):
            continue
        _, _, day, title = ref
        check(len(old) == len(new) == 1 and day and date(day) == day and
              isinstance(title, str) and title.strip() not in ('', '-', '--', '—', '（未读到标题）', '暂无数据') and
              not title.rstrip().endswith(('…', '...')))
        source, target = old[0], new[0]
        for row in (source, target):
            check(row.get('匹配冲突') in (None, '', '否') and
                  not re.search('冲突|同批重复|目录重名|笔记ID格式待核', row.get('质量标记') or ''))
        code = target.get('笔记ID')
        check(code and code == note_id(code) and target.get('笔记链接') == 'https://www.xiaohongshu.com/explore/' + code
              and target.get('匹配方式') in ('笔记ID', '原帖链接'))
        missing = not any(source.get(k) for k in ('笔记ID', '笔记链接', '原帖'))
        check(missing or (source.get('笔记ID') == code and source.get('笔记链接') == target['笔记链接']))

        # A new ID can resolve a local case in bind(). Never replace the archived
        # association, the source flags unrelated to identity, or any metrics.
        skip = {'笔记ID', '笔记链接', '匹配方式'}
        flags = {'缺笔记ID', '未确认笔记ID'}
        if missing and not any(source.get(k) for k in ('案例编号', '关联记录ID', '产品标签')):
            skip.update(('案例编号', '关联记录ID', '产品标签'))
            flags.add('待补案例')

        def observation(row):
            content = {k: v for k, v in row.items() if k not in skip}
            content['质量标记'] = [s for s in re.split('[；、]', row.get('质量标记') or '') if s and s not in flags]
            return content
        check(canonical([observation(source)]) == canonical([observation(target)]))
        if missing:
            key = metric_digest(source)
            check(saved.get(key, code) == code and additions.setdefault(key, code) == code)

    # Include earlier partial repairs when checking for a duplicate ID in this snapshot.
    ids = []
    for row in original:
        key = metric_digest(row)
        code = row.get('笔记ID') or saved.get(key) or additions.get(key)
        if code:
            ids.append(code)
    check(len(ids) == len(set(ids)))


def append_result(root, rows):
    """Return the counts of new snapshots and newly linked local observations."""

    def grouped(records):
        groups = defaultdict(list)
        if not isinstance(records, list):
            raise ValueError('已有快照结构异常，已停止追加')
        for record in records:
            if not isinstance(record, dict) or not record.get('快照ID') or not identity(record):
                raise ValueError('快照缺少编号或博主标识，已停止追加')
            groups[sha([record['快照ID'], identity(record)])].append(record)
        return groups

    batches = grouped(rows)
    known = set()
    additions = {}

    def check(existing):
        for key, group in existing.items():
            if key in batches:
                if canonical(group) != canonical(batches[key]):
                    check_links(group, batches[key], saved, additions)
                known.add(key)

    with directory(root) as workspace, directory('交付', workspace) as delivery, \
            directory('蒲公英商业知识库V3', delivery) as base:
        fcntl.flock(base, fcntl.LOCK_EX)
        saved = Store(root).metric_links(strict=True)
        try:
            initial = read_at(base, '商业数据.json')
        except FileNotFoundError:
            initial = []
        check(grouped(initial))
        created = 0
        if known != batches.keys() or additions:
            with directory('批次', base) as fd:
                # A legacy file may be renamed. Match its contents, not just the filename.
                for name in os.listdir(fd):
                    if not name.endswith('.json'):
                        continue
                    groups = grouped(read_at(fd, name))
                    if name[:-5] in batches and name[:-5] not in groups:
                        raise ValueError('快照文件名与内容不符，未追加')
                    check(groups)
                created = sum(publish(fd, key + '.json', group)
                              for key, group in batches.items() if key not in known)
        patch = {key: code for key, code in additions.items() if key not in saved}
        if patch:
            with directory(NOTE_LINKS, base) as fd:
                publish(fd, digest(patch) + '.json', patch)
        return created, len(patch)


def append_batches(root, rows):
    return append_result(root, rows)[0]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('xlsx',type=Path);p.add_argument('--root',type=Path,required=True);p.add_argument('--creator')
    p.add_argument('--out',type=Path,help='本地独立输出目录。省略只预览')
    p.add_argument('--append',action='store_true',help='追加快照或单独补齐缺失的原帖链接，重跑相同内容跳过')
    a=p.parse_args()
    rows=analyze(a.xlsx,a.root,a.creator)
    if a.out:
        store(a.out/'商业数据.json',rows);store(a.out/'质量核验.json',report(rows))
    output=preview(rows)
    if a.append:
        output['本地新增快照'], output['本地补链条数'] = append_result(a.root, rows)
    print(json.dumps(output,ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:main()
    except (OSError,KeyError,ValueError,zipfile.BadZipFile,ET.ParseError) as e:sys.exit('导入中止：'+str(e))
