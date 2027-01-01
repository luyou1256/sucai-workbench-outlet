# -*- coding: utf-8 -*-
"""试看配置：detail 试看图分组（每组 1 张详情图，含 1~2 个画面/热点）。

products/<id>/data/preview.json 结构：
{
  "groups": [
    {"name": "试看 01", "spec": "3:24",
     "items": [{"label": "试看", "video": "assets/videos/detail_07_hot1.mp4"}]}
  ]
}
groups 为空数组 = 不做试看图（白底图提示自动切回「更多介绍请看详情页」）。
所有函数可传 pid（缺省=当前商品），本机服务多商品切换时用得到。
"""
import os, re, json, paths


def _rj(fp, default=None):
    try:
        return json.load(open(fp, encoding='utf-8')) if os.path.exists(fp) else default
    except Exception:
        return default


def _dur_str(sec):
    try:
        s = int(round(float(sec or 0)))
    except Exception:
        s = 0
    return f'{s // 60}:{s % 60:02d}' if s > 0 else ''


def _probe_meta(vrec, pid):
    """视频时长与清晰度（ffmpeg probe 一次后写回 hot_videos.json 缓存）。"""
    dur = vrec.get('duration_sec')
    res_label = str(vrec.get('res_label') or '')
    fp = _hot_path(pid)
    if dur and res_label:
        return int(round(float(dur))), res_label
    absp = os.path.join(paths.get(pid).root, str(vrec.get('file') or '').replace('/', os.sep))
    try:
        import video_edit
        r = video_edit.probe(absp)
    except Exception:
        r = {}
    sec = int(round(float(r.get('duration') or 0))) if r.get('ok') else int(dur or 0)
    w, h = r.get('width') or 0, r.get('height') or 0
    short = min(w, h)
    if short >= 2000:
        res_label = '4K'
    elif short >= 1000:
        res_label = '1080P'
    elif short >= 700:
        res_label = '720P'
    if not res_label and w and h:
        res_label = f'{w}×{h}'
    # 写回 hot_videos.json 缓存（保留原列表其它字段）
    try:
        hv = _rj(fp, {}) or {}
        changed = False
        for v in hv.get('videos') or []:
            if v.get('file') == vrec.get('file'):
                if sec and not v.get('duration_sec'):
                    v['duration_sec'] = sec
                    changed = True
                if res_label and v.get('res_label') != res_label:
                    v['res_label'] = res_label
                    changed = True
        if changed:
            json.dump(hv, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except Exception:
        pass
    return sec, res_label


_BAD_WORDS = ('多版本', '各版本', '所有版本', '其它版本', '其他版本', '不同版本', '哪个版', '什么版', '版本清单', '网盘')
_VER_HINTS = [('原唱', '原唱'), ('伴奏', '伴奏'), ('字幕', '字幕'), ('无声', '无声'), ('纯享', '纯享'), ('纯净', '纯净'), ('完整', '完整')]


def _extract_ver_word(texts):
    """从 OCR 文本里提取「原唱版」「伴奏版」这类版本词（避开“多版本”等词）。"""
    for t in texts:
        s = str(t or '').strip()
        if not s or len(s) > 28:
            continue
        for w in ('点击下方播放', '下方点击播放', '点击播放', '点击下方', '向下播放', '往下播放', '点我播放', '点击试听', '下方播放'):
            s = s.replace(w, ' ')
        for tok in re.split(r'[\s，。、/·：:！!【】\[\]\(\)（）]+', s):
            if len(tok) < 2 or len(tok) > 8:
                continue
            if any(b in tok for b in _BAD_WORDS):
                continue
            m = re.fullmatch(r'([\u4e00-\u9fa5]{1,4}(?:版|音质|画质))', tok)
            if m and not tok.startswith(('点', '播', '下')):
                return m.group(1)
            if re.fullmatch(r'[\u4e00-\u9fa5]{2,4}版', tok) is None and tok in ('原唱', '伴奏', '字幕', '无声', '纯享', '纯净', '完整版'):
                return tok if tok.endswith('版') else tok + '版'
        # 整句兜底：句首紧跟版本词（如「原唱版点击下方播放」替换后首尾截断的情况）
        m2 = re.search(r'([\u4e00-\u9fa5]{1,4}版)', s)
        if m2 and not any(b in m2.group(1) for b in _BAD_WORDS):
            return m2.group(1)
    return ''


def infer_item_meta(video_rel, vpos, pid=None, exclude_labels=None):
    """根据源商品相邻引导图 OCR、content.versions 和视频真实参数，推断试看卡的标题/说明/时长。
    exclude_labels：同一批试看里已占用的版本名，避免把上一条视频的引导词重复套到这一条。"""
    P = paths.get(pid)
    vl = _rj(P.data_path('vl.json'), {}) or {}
    content = _rj(P.data_path('content.json'), {}) or {}
    versions = [v for v in (content.get('versions') or []) if isinstance(v, dict) and v.get('name')]
    hv_list = hot_videos(pid)
    vid_di_set = {int(v.get('detail_index') or 0) for v in hv_list}
    vrec = next((v for v in hv_list if v.get('file') == video_rel), {}) or {}
    di = int(vrec.get('detail_index') or 0)
    excl = set(exclude_labels or ())

    # 当前海报图自身的文字最可信；前一张「纯引导图」（本身不带视频）次之；带视频的上一条海报不取其标题。
    cand_texts = []
    seq = []
    if di in vid_di_set:
        seq = [('self', di), ('pre_pure', di - 1), ('next', di + 1), ('pre2_pure', di - 2)]
    else:
        seq = [('self', di), ('next', di + 1)]
    for kind, idx in seq:
        if idx <= 0:
            continue
        if kind != 'self' and idx in vid_di_set and kind != 'next':
            continue  # 别的视频海报图不当本视频引导语
        for ext in ('.jpg', '.png', '.jpeg'):
            e = vl.get(f'detail_{idx:02d}{ext}')
            if not e:
                continue
            txt = list(e.get('all_text') or [])
            cand_texts.extend((kind, t) for t in txt)

    label = ''
    # 先只在「本图 + 纯引导图」里找，避免次近邻的弱相关词误导
    primary = [t for k, t in cand_texts if k in ('self', 'pre_pure')]
    secondary = [t for k, t in cand_texts]
    for pool in (primary, secondary):
        got = _extract_ver_word(pool)
        if got and got not in excl:
            label = got
            break
        if got and not label:
            label = got  # 先记着，后面若 versions 有更合适未占用项再换

    ver_obj = None
    for v in versions:
        vn = str(v['name'])
        key2 = re.sub(r'[版\s]', '', vn)[:2]
        if vn in excl:
            continue
        if label and (label in vn or vn in label or (key2 and key2 in label)):
            label = vn
            ver_obj = v
            break
        if not label and key2 and any(key2 in str(t) for t in primary):
            label = vn
            ver_obj = v
            break
    # 与已占用 label 冲突（例如同一 OCR 词推断了两遍）→ 找第一个没被占用的 versions 版本名
    if not label or label in excl:
        spare = next((v for v in versions if str(v['name']) not in excl and str(v['name']) != label), None)
        if spare:
            label = str(spare['name'])
            ver_obj = spare
    if ver_obj is None:
        ver_obj = next((v for v in versions if str(v['name']) == label), None)
    if not label or label in excl:
        core = str(content.get('core_keyword') or '').strip()
        label = f'{core}片段{vpos + 1:02d}' if (core and len(core) <= 5) else f'试听片段 {vpos + 1:02d}'

    sec, res_label = _probe_meta(vrec, pid)
    dspec = _dur_str(sec)
    if ver_obj and ver_obj.get('desc'):
        desc = str(ver_obj['desc']).strip(' 。；;')
    elif '原唱' in label:
        desc = '含人声原唱与完整画面效果'
    elif '伴奏' in label:
        desc = '纯伴奏音轨无人声 · 试听配乐节奏'
    elif '字幕' in label:
        desc = '带歌词字幕画面 · 预览同步效果'
    elif '无声' in label:
        desc = '纯画面无音轨 · 预览背景视觉素材'
    else:
        core = str(content.get('core_keyword') or '').strip()
        desc = (f'{core}素材 · ' if core else '') + '高清完整内容实际效果预览'
    return {'label': str(label)[:16], 'desc': str(desc)[:44],
            'spec': dspec, 'res': res_label}


def upgrade_defaults(pid=None):
    """一次性把旧默认「在线试听」的试看项升级为推断出的真实版本名/说明；之后用户手改不再动。"""
    P = paths.get(pid)
    cp = _cfg_path(pid)
    if not os.path.exists(cp):
        return False
    raw = _rj(cp, None)
    if not isinstance(raw, dict) or raw.get('labels_upgraded'):
        return False
    changed = False
    pos = 0
    used = set()
    for g in (raw.get('groups') or []):
        for it in (g.get('items') or []):
            vf = str(it.get('video') or '')
            meta = infer_item_meta(vf, pos, pid, exclude_labels=used) if vf else {}
            pos += 1
            if str(it.get('label') or '').strip() in ('', '在线试听') and meta.get('label'):
                it['label'] = meta['label']
                changed = True
            used.add(str(it.get('label') or meta.get('label') or ''))
            if not str(it.get('desc') or '').strip() and meta.get('desc'):
                it['desc'] = meta['desc']
                changed = True
            if not str(g.get('spec') or '').strip() and meta.get('spec'):
                g['spec'] = meta['spec']
                changed = True
    raw['labels_upgraded'] = True
    if changed or True:
        cfg = save_groups(raw, pid=pid)
        # save_groups 会过滤未知顶层键，这里把标记补回，避免下次再覆盖用户改回「在线试听」的操作
        raw_out = dict(cfg)
        raw_out['labels_upgraded'] = True
        json.dump(raw_out, open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return changed

MAX_TRYVIEW = 4   # 试看最多 4 个（一个画面 = 一张试看图 = 一个热点）


def _cfg_path(pid=None):
    return paths.get(pid, must_exist=True).data_path('preview.json')


def _hot_path(pid=None):
    return paths.get(pid, must_exist=True).data_path('hot_videos.json')


def _dur(vid):
    """视频时长 → mm:ss（hot_videos.json 里有 duration_sec 才显示，没有就留空）。"""
    try:
        s = int(vid.get('duration_sec') or 0)
    except Exception:
        s = 0
    return f'{s // 60}:{s % 60:02d}' if s > 0 else ''


def hot_videos(pid=None):
    """已下载的详情试看视频（不含主图视频）。"""
    hp = _hot_path(pid)
    if not os.path.exists(hp):
        return []
    vs = json.load(open(hp, encoding='utf-8')).get('videos', [])
    return [v for v in vs if v.get('detail_index', 0) > 0]


def originals(pid=None):
    """只取原唱视频（hot1，跳过伴奏 hot2）。"""
    return [v for v in hot_videos(pid) if v.get('hot_index') == 1]


def default_groups(n, pid=None):
    """取前 n 个 hot1（1 张试看图 = 1 个视频 = 1 个热点）。自动推断版本名/说明/时长，可在工作台逐张改。"""
    vids = originals(pid)
    out, used = [], set()
    for i in range(min(n, MAX_TRYVIEW, len(vids))):
        meta = infer_item_meta(vids[i]['file'], i, pid, exclude_labels=used)
        used.add(meta['label'])
        out.append({'name': f'试看 {i+1:02d}', 'spec': meta.get('spec') or _dur(vids[i]),
                    'items': [{'label': meta['label'], 'desc': meta.get('desc', ''), 'video': vids[i]['file']}]})
    return out


def normalize(cfg, pid=None):
    """清洗外部传入/落盘的配置，只保留合法字段，非法视频文件丢弃。"""
    valid = {v['file']: v for v in hot_videos(pid)}
    groups = []
    for g in (cfg or {}).get('groups', []) or []:
        items = []
        for it in (g.get('items') or [])[:2]:
            f = it.get('video', '')
            if f not in valid:
                continue
            items.append({'label': str(it.get('label') or '在线试听')[:16],
                          'desc': str(it.get('desc') or '')[:44], 'video': f})
        if not items:
            continue
        groups.append({'name': str(g.get('name') or f'试看 {len(groups)+1:02d}')[:20],
                       'spec': str(g.get('spec') or '')[:12], 'items': items})
    # 上限：整页试看热点最多 MAX_TRYVIEW 个，多出的截掉
    trimmed, total = [], 0
    for g in groups:
        keep = []
        for it in g['items']:
            if total >= MAX_TRYVIEW:
                break
            keep.append(it)
            total += 1
        if keep:
            trimmed.append({**g, 'items': keep})
    return {'groups': trimmed}


def load_groups(pid=None):
    """读取 preview.json（顺带把旧的默认「在线试听」一次性升级为推断文案）；不存在时退回默认。"""
    cp = _cfg_path(pid)
    if not os.path.exists(cp):
        return default_groups(MAX_TRYVIEW, pid)
    upgrade_defaults(pid)
    cfg = json.load(open(cp, encoding='utf-8'))
    return normalize(cfg, pid)['groups']


def save_groups(cfg, pid=None):
    cp = _cfg_path(pid)
    cfg = normalize(cfg, pid)
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    json.dump(cfg, open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return cfg


def auto_setup(pid=None, n=MAX_TRYVIEW):
    """新商品自动配置：有试看视频就取前 n 个 hot1，没有就写空 groups（白底图自动切 normal）。"""
    groups = default_groups(n, pid)
    return save_groups({'groups': groups}, pid)


if __name__ == '__main__':
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == 'set':
        n = min(int(sys.argv[2]), MAX_TRYVIEW)
        save_groups({'groups': default_groups(n)})
        print('preview.json ->', n, '个试看画面')
    elif sys.argv[1:] == ['dump']:
        print(json.dumps(load_groups(), ensure_ascii=False, indent=2))
