# -*- coding: utf-8 -*-
"""文字覆盖：工作台「文字编辑」保存到 products/<id>/data/texts.json，渲染时优先取覆盖值；没改的字段走模板默认。"""
import os, json, html, paths

_cache = {}


def _path(pid=None):
    return paths.get(pid, must_exist=True).data_path('texts.json')


def load(force=False, pid=None):
    key = _path(pid)
    if force or key not in _cache:
        if os.path.exists(key):
            try:
                _cache[key] = json.load(open(key, encoding='utf-8'))
            except Exception:
                _cache[key] = {}
        else:
            _cache[key] = {}
    return _cache[key]


def save(values, pid=None):
    key = _path(pid)
    vals = {str(k): v for k, v in (values or {}).items() if v is not None}
    os.makedirs(os.path.dirname(key), exist_ok=True)
    json.dump(vals, open(key, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return load(force=True, pid=pid)


def tx(key, default, pid=None):
    """取覆盖值：texts.json（人工改） > tpl.json（按商品生成） > 模板默认。"""
    v = load(pid=pid).get(key)
    if v is not None:
        return v
    import tpl
    return tpl.get(key, default, pid=pid)


# ---- 模板小工具 ----
E = html.escape


def html_lines(v, cls=None, idx=1):
    """多行文本 → HTML（<br> 分行）；第 idx 行（默认第二行）可包一层 cls 高亮。"""
    lines = str(v).split('\n')
    out = []
    for i, ln in enumerate(lines):
        e = E(ln)
        if cls and i == idx:
            e = f'<span class="{cls}">{e}</span>'
        out.append(e)
    return '<br>'.join(out)
