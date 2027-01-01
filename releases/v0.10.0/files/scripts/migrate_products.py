# -*- coding: utf-8 -*-
"""一次性迁移：把单商品 demo 的根级 data/ assets/ output/ workbench.html 挪进
products/<LEGACY_ID>/，并把它设为当前商品。目录在同一磁盘上，os.replace 是瞬时的，不复制不删除。
可重复执行：已经迁移过就直接跳过。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths


def main():
    pid = paths.LEGACY_ID
    dst = os.path.join(paths.PRODUCTS, pid)
    os.makedirs(dst, exist_ok=True)
    moved = []
    for name in ('data', 'assets', 'output', 'workbench.html'):
        src = os.path.join(paths.ROOT, name)
        target = os.path.join(dst, name)
        if os.path.exists(src) and not os.path.exists(target):
            os.replace(src, target)
            moved.append(name)
        elif os.path.exists(src) and os.path.exists(target):
            print(f'[跳过] 根目录还有 {name}，但 products/{pid}/{name} 已存在（请人工确认）')
    if moved:
        paths.set_active(pid)
    print('moved:', moved or '无（已是迁移后状态）')
    print('active:', paths.active_id(), '| products:', paths.list_products())
    p = paths.get(pid)
    for k in ('data', 'origin', 'videos', 'out', 'workbench'):
        v = getattr(p, k)
        print(' ', k, '->', v, 'exists' if os.path.exists(v) else 'MISSING')


if __name__ == '__main__':
    main()
