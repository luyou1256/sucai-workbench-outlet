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
import os, json, paths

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
    """取前 n 个 hot1（每个视频单独成一张试看图：1 张图 = 1 个画面 = 1 个热点）。
    不做品类假设：组名用「试看 01…」、画面名「在线试听」，可在工作台改成商品里的真实版本名。"""
    vids = originals(pid)
    out = []
    for i in range(min(n, MAX_TRYVIEW, len(vids))):
        out.append({'name': f'试看 {i+1:02d}', 'spec': _dur(vids[i]),
                    'items': [{'label': '在线试听', 'video': vids[i]['file']}]})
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
            items.append({'label': str(it.get('label') or '在线试听')[:16], 'video': f})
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
    """读取 preview.json；文件不存在时退回默认（最多 4 个 hot1，没有试看视频则空）。"""
    cp = _cfg_path(pid)
    if not os.path.exists(cp):
        return default_groups(MAX_TRYVIEW, pid)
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
