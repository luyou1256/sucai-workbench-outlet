# -*- coding: utf-8 -*-
"""用千问 VL 逐张识别原图（主图 + 详情图）：提取图上文字、规格信息、水印/店名风险、图片角色。
输出 products/<id>/data/vl.json（gen_content.py 的文案事实、工作台原图审核/水印提示都读它）。

用法： python scripts/analyze.py [商品id]
环境变量 VDEMO_VL_WORKERS 控制并发（默认 4，太大容易被限流）。
"""
import os, sys, re, json, time
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
from ai import vl_json

PROMPT = """你是淘宝虚拟商品素材分析助手。请仔细看这张图（可能是商品主图或详情页图片），只输出一个 JSON 对象，不要 Markdown、不要解释：
{
 "all_text": ["图上能看清的主要文字，按阅读顺序，最多 18 条；包含标题、卖点、版本/规格、价格、按钮/提示词等，去重、去掉明显乱码"],
 "watermark": {"has": false, "text": "", "position": ""},
 "layout": "一句话描述版式（30字内）",
 "main_color": "#RRGGBB",
 "accent_colors": ["#RRGGBB"],
 "role": "这张图在商品里的作用（从这些里选最贴切的：封面 / 卖点图 / 规格说明 / 版本清单 / 试看截图 / 发货说明 / 售后说明 / 注意事项 / 分区标题 / 适用场景 / 常见问题 / 其他）",
 "info": {"files": ["出现的文件名或网盘文件列表"], "resolution": "如 1920×1080", "duration": "如 3分24秒", "formats": "如 MP4", "count": "如 9套/18个", "scenarios": ["适用场景/人群"], "other": "其他关键信息（产品内容、卖点、使用方式等，60字内）"}
}
判断 watermark：图中是否有店铺名、店标、微信号/QQ/手机号、网址、“XX素材网/XX工作室”等来源标记或防盗水印（商品本身的主题文字、歌曲名、年份不算水印）。没有就 "has": false, "text": "", "position": ""。
看不清或没有的信息用空字符串/空数组，不要编造。"""

KEEP_KEYS = ('all_text', 'watermark', 'layout', 'main_color', 'accent_colors', 'role', 'info')


def _list_images(P):
    files = os.listdir(P.origin)
    mains = [f for f in files if re.match(r'^main_\d+\.(jpg|jpeg|png|webp)$', f, re.I)]
    dets = [f for f in files if re.match(r'^detail_\d+\.(jpg|jpeg|png|webp)$', f, re.I)]
    num = lambda s: int(re.findall(r'\d+', s)[0])
    return sorted(mains, key=num) + sorted(dets, key=num)


def _clean(v, fallback=None):
    """把 VL 输出规整成固定结构，字段类型不对就丢。"""
    if not isinstance(v, dict):
        return fallback
    out = {}
    at = v.get('all_text')
    out['all_text'] = [str(x).strip() for x in at if str(x).strip()][:20] if isinstance(at, list) else []
    wm = v.get('watermark') if isinstance(v.get('watermark'), dict) else {}
    out['watermark'] = {'has': bool(wm.get('has')), 'text': str(wm.get('text') or '')[:120],
                        'position': str(wm.get('position') or '')[:60]}
    out['layout'] = str(v.get('layout') or '')[:120]
    out['main_color'] = str(v.get('main_color') or '')[:16]
    ac = v.get('accent_colors')
    out['accent_colors'] = [str(x)[:16] for x in ac][:6] if isinstance(ac, list) else []
    out['role'] = str(v.get('role') or '')[:20]
    inf = v.get('info') if isinstance(v.get('info'), dict) else {}
    info = {}
    for k in ('files', 'scenarios'):
        x = inf.get(k)
        info[k] = [str(i).strip()[:60] for i in x if str(i).strip()][:12] if isinstance(x, list) else []
    for k in ('resolution', 'duration', 'formats', 'count', 'other'):
        info[k] = str(inf.get(k) or '')[:120]
    out['info'] = info
    return out


def _one(P, name, tries=2):
    fp = P.origin_path(name)
    last = None
    for i in range(tries):
        try:
            return _clean(vl_json(fp, PROMPT))
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


def main(pid=None, limit=0, force=False):
    """逐图 VL 识别；vl.json 里已有的图默认跳过（省调用费），--force 重做；limit>0 只跑前 N 张（调试）。"""
    P = paths.get(pid, must_exist=True)
    files = _list_images(P)
    if not files:
        print(f'[{P.pid}] 没有原图可识别（assets/origin 为空）：跳过 analyze')
        return {}
    vp = P.data_path('vl.json')
    old = {}
    if os.path.exists(vp):
        try:
            old = json.load(open(vp, encoding='utf-8'))
        except Exception:
            old = {}
    todo = [f for f in files if force or f not in old or not old.get(f)]
    if limit and limit > 0:
        todo = todo[:limit]
    if not todo:
        print(f'[{P.pid}] vl.json 已包含全部 {len(files)} 张图，跳过 VL 识别（要重做加 --force）')
        return old
    workers = int(os.environ.get('VDEMO_VL_WORKERS', '4'))
    out, fails = dict(old), []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(_one, P, f): f for f in todo}
        for i, fu in enumerate(as_completed(futs), 1):
            f = futs[fu]
            try:
                r = fu.result()
                if r:
                    out[f] = r
                    wm = ' [水印?]' if (r.get('watermark') or {}).get('has') else ''
                    print(f'  [{i}/{len(todo)}] {f} ✓ {r.get("role", "")}{wm}', flush=True)
            except Exception as e:
                fails.append(f)
                print(f'  [{i}/{len(todo)}] {f} ✗ {e}', flush=True)
    # 保持主图在前、详情按序号排
    order = {f: i for i, f in enumerate(files)}
    out = dict(sorted(out.items(), key=lambda kv: order.get(kv[0], 999)))
    json.dump(out, open(vp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    wm_n = sum(1 for v in out.values() if (v.get('watermark') or {}).get('has'))
    print(f'[{P.pid}] vl.json <- {len(out)} 张图（本次识别 {len(todo)}，失败 {len(fails)}），疑似水印 {wm_n} 张，{time.time()-t0:.0f}s')
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    force = '--force' in a
    limit = 0
    if '--limit' in a:
        limit = int(a[a.index('--limit') + 1])
    rest = [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] != '--limit')]
    main(rest[0] if rest else None, limit=limit, force=force)
