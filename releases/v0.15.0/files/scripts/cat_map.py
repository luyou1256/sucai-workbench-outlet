# -*- coding: utf-8 -*-
"""商品类目名称映射与简要展示：优先用叶子类目名 + 类目 ID，只有根类目时用一级类目名 + 一级 ID。"""
import os, json

_HERE = os.path.dirname(os.path.abspath(__file__))
_MAP = None
_EXTRA = {
    '201162808': '设计服务',
    '201160807': '设计素材/源文件',
}


def _load():
    global _MAP
    if _MAP is not None:
        return _MAP
    m = {}
    fp = os.path.join(_HERE, 'root_cats.json')
    try:
        d = json.load(open(fp, encoding='utf-8'))
        for r in (d.get('roots') or []):
            if r.get('id') and r.get('name'):
                m[str(r['id'])] = str(r['name'])
    except Exception:
        pass
    for k, v in _EXTRA.items():
        m.setdefault(k, v)
    _MAP = m
    return _MAP


def name_of(cat_id):
    return _load().get(str(cat_id or '').strip(), '')


def short_label(cat_id, cat_name=''):
    cid = str(cat_id or '').strip()
    cn = str(cat_name or '').strip()
    if cn:
        # 支持 "a>>b>>c" 全路径或单名；叶子名本身含 "/"（如 设计素材/源文件）原样保留
        parts = [x.strip() for x in cn.split('>>') if x.strip()]
        short = parts[-1] if parts else cn
    else:
        short = name_of(cid)
    if not cid:
        return short or '—'
    return f'{short or "类目"}（{cid}）'
