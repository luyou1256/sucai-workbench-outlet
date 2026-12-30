# -*- coding: utf-8 -*-
"""按商品隔离的目录解析。

每个商品一套目录，互不覆盖：
  products/<item_id>/
    data/       product.json content.json tpl.json texts.json titles.json
                preview.json common.json hot_videos.json vl.json cap_*.json ...
    assets/     origin/（采集原图 + 主图视频）  videos/（详情试看视频）
    output/     <风格>/  common/  zips/  manifest.json
    workbench.html
项目根共享：scripts/ .env .profile products/active.txt
"""
import os, re

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS)                       # 项目根 taobao-vdemo/
PRODUCTS = os.path.join(ROOT, 'products')
ACTIVE_FILE = os.path.join(PRODUCTS, 'active.txt')
LEGACY_ID = '1006547506202'                          # 从单商品 demo 迁过来的样例商品


def clean_id(s):
    """商品链接或 id → 数字商品 id；解析不出返回 ''。"""
    s = str(s or '').strip()
    if not s:
        return ''
    m = re.search(r'[?&](?:id|itemId|item_id|item_id_str)=(\d+)', s)
    if m:
        return m.group(1)
    if re.fullmatch(r'\d{6,}', s):
        return s
    m = re.search(r'item/(\d{6,})', s)
    return m.group(1) if m else ''


def list_products():
    """已建目录的商品 id（按目录名排序）。"""
    if not os.path.isdir(PRODUCTS):
        return []
    out = []
    for d in sorted(os.listdir(PRODUCTS)):
        full = os.path.join(PRODUCTS, d)
        if re.fullmatch(r'\d{6,}', d) and os.path.isdir(os.path.join(full, 'data')):
            out.append(d)
    return out


def active_id():
    """当前商品：环境变量 VDEMO_PRODUCT > products/active.txt > 唯一商品。"""
    env = os.environ.get('VDEMO_PRODUCT', '').strip()
    if env:
        return clean_id(env) or env
    if os.path.exists(ACTIVE_FILE):
        v = clean_id(open(ACTIVE_FILE, encoding='utf-8').read())
        if v:
            return v
    ps = list_products()
    return ps[0] if ps else ''


def set_active(pid):
    pid = clean_id(pid) or str(pid).strip()
    os.makedirs(PRODUCTS, exist_ok=True)
    with open(ACTIVE_FILE, 'w', encoding='utf-8') as f:
        f.write(pid)
    return pid


class Paths:
    def __init__(self, pid):
        self.pid = pid
        self.root = os.path.join(PRODUCTS, pid)
        self.data = os.path.join(self.root, 'data')
        self.assets = os.path.join(self.root, 'assets')
        self.origin = os.path.join(self.assets, 'origin')
        self.videos = os.path.join(self.assets, 'videos')
        self.out = os.path.join(self.root, 'output')
        self.workbench = os.path.join(self.root, 'workbench.html')

    def data_path(self, *parts):
        return os.path.join(self.data, *parts)

    def out_path(self, *parts):
        return os.path.join(self.out, *parts)

    def asset_path(self, *parts):
        return os.path.join(self.assets, *parts)

    def origin_path(self, *parts):
        return os.path.join(self.origin, *parts)

    def video_path(self, *parts):
        return os.path.join(self.videos, *parts)

    def ensure(self):
        for d in (self.data, self.origin, self.videos, self.out):
            os.makedirs(d, exist_ok=True)
        return self


def get(pid=None, must_exist=False):
    """取某商品的路径集合；pid 缺省用当前商品。"""
    pid = clean_id(pid) or str(pid or '').strip() or active_id()
    if not pid:
        raise RuntimeError('没有当前商品：先跑 scripts/build.py <链接> 或 scripts/collect.py <链接> 建一个商品目录')
    p = Paths(pid)
    if must_exist and not os.path.isdir(p.data):
        raise RuntimeError(f'商品 {pid} 尚未采集（{p.data} 不存在）')
    return p


def ensure_product(pid, title='', url=''):
    """新建商品目录骨架，写一份最小的 product.json；已存在则不动。
    新商品会自动拷一份通用库 shared/common.json（发货与售后/购买须知/页脚，所有商品共用）。"""
    pid = clean_id(pid) or str(pid).strip()
    if not re.fullmatch(r'\d{6,}', pid):
        raise ValueError(f'商品 id 不合法：{pid!r}')
    p = get(pid).ensure()
    meta = os.path.join(p.root, 'meta.json')
    if not os.path.exists(meta):
        import json, time
        json.dump({'item_id': pid, 'item_url': url or f'https://item.taobao.com/item.htm?id={pid}',
                   'title': title, 'created_at': time.strftime('%Y-%m-%d %H:%M:%S')},
                  open(meta, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    common_dst = p.data_path('common.json')
    common_src = os.path.join(ROOT, 'shared', 'common.json')
    if not os.path.exists(common_dst) and os.path.exists(common_src):
        import shutil
        shutil.copyfile(common_src, common_dst)
    return p


if __name__ == '__main__':
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == 'use':
        print('active ->', set_active(sys.argv[2]))
    else:
        print('active:', active_id(), '| products:', list_products())
