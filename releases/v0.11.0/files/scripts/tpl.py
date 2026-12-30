# -*- coding: utf-8 -*-
"""模板固定位文案（products/<id>/data/tpl.json）与动态取值。

取值优先级：texts.json（工作台人工改） > tpl.json（按商品生成） > 模板内置默认。
换商品时跑 gen_content / gen_tpl 生成 content.json + tpl.json，模板里原来写死的文案全部跟着换；
即使没有 tpl.json，年份/版本数/视频数/时长/分辨率这些也由 dyn() 从 content.json 推出来，不会残留上一个商品。
"""
import os, json, re, time, paths

_cache = {}


def _path(pid=None):
    return paths.get(pid, must_exist=True).data_path('tpl.json')


def load(force=False, pid=None):
    key = _path(pid)
    if force or key not in _cache:
        _cache[key] = {}
        if os.path.exists(key):
            try:
                v = json.load(open(key, encoding='utf-8'))
                if isinstance(v, dict):
                    _cache[key] = v
            except Exception:
                _cache[key] = {}
    return _cache[key]


def save(values, pid=None):
    key = _path(pid)
    vals = {str(k): v for k, v in (values or {}).items() if v is not None}
    os.makedirs(os.path.dirname(key), exist_ok=True)
    json.dump(vals, open(key, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return load(force=True, pid=pid)


def get(key, default=None, pid=None):
    v = load(pid=pid).get(key)
    return default if v is None else v


def dyn(c, product=None):
    """从 content.json（+ product.json）推导年份 / 核心词 / 版本数 / 视频数 / 时长 / 分辨率。"""
    c = c or {}
    blob = json.dumps(c, ensure_ascii=False)
    ht = str(c.get('hero_title') or '')
    m = re.search(r'(20\d{2})', ht) or re.search(r'(20\d{2})', blob)
    year = m.group(1) if m else time.strftime('%Y')
    core = str(c.get('core_keyword') or '').strip()
    if not core:
        core = re.sub(r'20\d{2}', '', ht).strip() or str(c.get('subtitle') or '')
    core = re.sub(r'\s+', '', core)
    stats = c.get('stats') or []

    def st(i, k):
        try:
            return str(stats[i].get(k, '') or '')
        except Exception:
            return ''

    def add(i):
        v, u = st(i, 'value'), st(i, 'unit')
        if not v:
            return ''
        if u and not u.startswith(' '):
            u = ' ' + u
        return (v + u).strip()

    res = st(3, 'value') or '1080P'
    mm = re.search(r'(\d{3,4})\s*[×xX*]\s*(\d{3,4})', blob)
    res_full = f'{mm.group(1)}×{mm.group(2)}' if mm else '1920×1080'
    # 时长统一成 m:ss：兼容 "3:24" / "3分24秒" / value=3 unit=分24秒 / value=3 unit=分钟
    raw_d, raw_u = st(2, 'value'), st(2, 'unit')
    mm = re.search(r'(\d+)\D{0,2}分\D{0,2}(\d+)', raw_d + raw_u) or re.search(r'(\d+):(\d{2})', raw_d)
    if raw_d and ':' in raw_d:
        dur = raw_d
    elif mm:
        dur = f'{int(mm.group(1))}:{int(mm.group(2)):02d}'
    elif raw_d.isdigit() and '分' in raw_u:
        dur = f'{raw_d}:00'
    else:
        dur = raw_d
    if len(core) > 6:
        core = core[:6]
    d = {
        'year': year,
        'core': core or '商品素材',
        'sub': str(c.get('subtitle') or ''),
        'desc': str(c.get('hero_desc') or ''),
        'ver': add(0) or f"{len(c.get('versions') or [])} 套",
        'vids': add(1) or f"{len(c.get('versions') or [])} 个",
        'dur': dur,
        'res': res,
        'res_full': res_full,
    }
    d['spec'] = f"{d['res']} · {d['res_full']} · MP4" + (f" · 单首约 {d['dur']}" if d['dur'] else '')
    return d
