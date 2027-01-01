# -*- coding: utf-8 -*-
"""下载详情页图片热点里的试看视频（jumpUrl 为 cloud.video.taobao.com/vod/*.mp4）。
输出：assets/videos/detail_XX_hotY.mp4 + data/hot_videos.json
可重跑：已存在且大小一致的跳过。"""
import os, sys, json, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

P = paths.get()
OUTDIR = P.videos
os.makedirs(OUTDIR, exist_ok=True)
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
HEADERS = {'User-Agent': UA, 'Referer': 'https://item.taobao.com/'}


def main():
    product = json.load(open(P.data_path('product.json'), encoding='utf-8'))
    out = []
    for d in product['details']:
        for hi, h in enumerate(d.get('hot_areas') or [], 1):
            url = h.get('jumpUrl') or ''
            if '.mp4' not in url:
                continue
            fname = f"detail_{d['index']:02d}_hot{hi}.mp4"
            path = os.path.join(OUTDIR, fname)
            rel = f'assets/videos/{fname}'
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=60) as r:
                total = int(r.headers.get('Content-Length') or 0)
                if os.path.exists(path) and total and os.path.getsize(path) == total:
                    print('[跳过]', fname, f'{total/1048576:.1f}MB', flush=True)
                else:
                    t = time.time()
                    got = 0
                    with open(path + '.part', 'wb') as f:
                        while True:
                            chunk = r.read(1024 * 1024)
                            if not chunk:
                                break
                            f.write(chunk)
                            got += len(chunk)
                            if got // (20 * 1048576) != (got - len(chunk)) // (20 * 1048576):
                                print(f'  {fname} {got/1048576:.0f}/{total/1048576:.0f}MB', flush=True)
                    os.replace(path + '.part', path)
                    print('[下载]', fname, f'{got/1048576:.1f}MB', f'{time.time()-t:.0f}s', flush=True)
            out.append({
                'detail_index': d['index'],
                'detail_id': d.get('id'),
                'detail_file': d.get('file'),
                'hot_index': hi,
                'position': h.get('position'),
                'url': url,
            'file': rel,
            'size': os.path.getsize(path),
        })
    # 主图视频也登记进来
    mv = product.get('main_video') or {}
    if mv.get('url'):
        mv_local = P.origin_path('main_video.mp4')
        out.insert(0, {
            'detail_index': 0, 'detail_id': 'main_video', 'detail_file': 'assets/origin/main_video.mp4',
            'hot_index': 0, 'position': None, 'url': mv['url'],
            'file': 'assets/origin/main_video.mp4',
            'size': os.path.getsize(mv_local) if os.path.exists(mv_local) else 0,
            'kind': 'main', 'duration_sec': mv.get('duration_sec'), 'cover': mv.get('cover'),
        })
    json.dump({'count': len(out), 'videos': out}, open(P.data_path('hot_videos.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('DONE', len(out), 'videos,', f"{sum(v['size'] for v in out)/1048576:.1f}MB", flush=True)


if __name__ == '__main__':
    main()
