# -*- coding: utf-8 -*-
"""从采集到的 mtop 响应（data/cap_*.json）提取商品数据，并下载原图/主图视频到本地。
按 api 名查找响应，不依赖文件序号；商品 id 取当前商品（products/<id>/），旧版写死的店铺/卖家改为从响应里读。"""
import json, re, os, sys, glob, urllib.request, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

P = paths.get()
DATA = P.data
ORIG = P.origin
os.makedirs(ORIG, exist_ok=True)

API_MAIN = 'mtop.taobao.pcdetail.data.adjust'      # 主图/标题/价格/店铺
API_DESC = 'mtop.taobao.detail.getdesc'            # 详情图 + 图片热点
API_VIDEO = 'mtop.taobao.cloudvideo.video.query'   # 主图视频信息


def load_jsonp(path):
    s = open(path, encoding='utf-8').read().strip()
    m = re.match(r'^[^(]*\((.*)\)\s*;?\s*$', s, re.S)
    return json.loads(m.group(1) if m else s)


def load_caps():
    """data/cap_*.json → {api: 解析后的响应}（同名 api 取内容最大的那份）。"""
    caps = {}
    for fp in glob.glob(os.path.join(DATA, 'cap_*.json')):
        try:
            d = load_jsonp(fp)
        except Exception:
            continue
        api = d.get('api') if isinstance(d, dict) else None
        if not api:
            continue
        if api not in caps or len(json.dumps(d)) > len(json.dumps(caps[api])):
            caps[api] = d
    return caps


def fetch(url, out, referer='https://item.taobao.com/'):
    if os.path.exists(out) and os.path.getsize(out) > 1024:
        return out
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Referer': referer})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    with open(out, 'wb') as f:
        f.write(data)
    return out


def parse_product(caps, item_id):
    """caps → product 字典（不发网络请求，便于单独测试）。"""
    if API_MAIN not in caps:
        raise RuntimeError(f'缺少主商品数据响应 {API_MAIN}：先跑 collect.py 抓取')
    if API_DESC not in caps:
        raise RuntimeError(f'缺少详情数据响应 {API_DESC}：先跑 collect.py 抓取')
    comp = caps[API_MAIN]['data']['componentsVO']
    desc = caps[API_DESC]['data']['components']

    title = comp['titleVO']['title']['title']
    price = comp['priceVO']['price']['priceText']
    sales = comp['titleVO'].get('salesDesc', '')
    head = comp['headImageVO']
    main_images = list(head.get('images', []))
    mv = (head.get('videos') or [{}])[0]
    store = comp.get('storeCardVO') or {}

    # 卖家 id：详情响应里带 sellerId（有就取，没有留空）
    seller_id = ''
    m = re.search(r'"sellerId"\s*:\s*"(\d+)"', json.dumps(caps[API_DESC], ensure_ascii=False))
    if m:
        seller_id = m.group(1)

    # 详情图顺序 + 热点（跳转视频/商品）
    cd = desc['componentData']
    details = []
    idx = 0
    for it in desc['layout']:
        node = cd.get(it['ID'])
        if not node:
            continue
        model = node.get('model', {})
        pic = model.get('picUrl')
        if not pic:
            continue
        if pic.startswith('//'):
            pic = 'https:' + pic
        if 'tmallPriceDesc' in it['ID']:
            continue  # 平台价格说明图，跳过
        idx += 1
        hot = []
        for ch in node.get('children', []):
            cn = cd.get(ch['ID'])
            if not cn:
                continue
            ju = cn.get('model', {}).get('jumpUrl', '')
            if not ju:
                continue
            pos = (cn.get('styles', {}) or {}).get('position', {})
            kind = 'video' if ('cloud.video' in ju or '.mp4' in ju) else 'link'
            hot.append({'type': kind, 'jumpUrl': ju, 'position': pos})
        details.append({'index': idx, 'id': it['ID'], 'picUrl': pic, 'hot_areas': hot})

    cv = (caps.get(API_VIDEO) or {}).get('data') or {}
    # 主图视频信息有两种响应结构：老版 head.videos + cv.videos；新版 cv 直接给 id/coverUrl/resources[].video_url
    mv_url = str(mv.get('url') or '').replace('http://', 'https://')
    mv_vid = str(mv.get('videoId') or cv.get('realVideoId') or cv.get('id') or '')
    mv_cover = mv.get('videoThumbnailURL') or cv.get('coverUrl') or ''
    mv_dur = int(mv.get('duration') or cv.get('duration') or 0)
    if not mv_url:
        _res = (cv.get('resources') or [{}])[0] or {}
        mv_url = str(_res.get('video_url') or '').replace('http://', 'https://')
        if not mv_url and mv_vid and seller_id:
            mv_url = f'https://cloud.video.taobao.com/play/u/{seller_id}/p/2/e/6/t/1/{mv_vid}.mp4?appKey=38829'
    _cache = (cv.get('caches') or [{}])[0] or {}
    product = {
        'item_id': str(item_id),
        'item_url': f'https://item.taobao.com/item.htm?id={item_id}',
        'title': title,
        'price': price,
        'sales': sales,
        'shop': store.get('shopName', ''),
        'seller_id': seller_id,
        'main_images': main_images,
        'main_video': {
            'url': mv_url,
            'video_id': mv_vid,
            'cover': mv_cover,
            'dimension': mv.get('spatialVideoDimension') or cv.get('dimension') or '',
            'duration_sec': mv_dur,
            'size_bytes': int(_cache.get('length') or cv.get('size') or 0),
        },
        'details': details,
        'collected_at': time.strftime('%Y-%m-%d %H:%M:%S'),
    }
    return product


def main():
    caps = load_caps()
    product = parse_product(caps, P.pid)
    details = product['details']

    # 下载主图
    for i, u in enumerate(list(product['main_images']), 1):
        if isinstance(u, dict):
            continue
        ext = '.png' if '.png' in u else '.jpg'
        out = os.path.join(ORIG, f'main_{i}{ext}')
        try:
            fetch(u, out)
            product['main_images'][i - 1] = {'url': u, 'file': os.path.relpath(out, P.root).replace('\\', '/')}
        except Exception as e:
            print('main img fail', i, e)

    # 下载详情图
    for d in details:
        out = os.path.join(ORIG, f'detail_{d["index"]:02d}.jpg')
        try:
            fetch(d['picUrl'], out)
            d['file'] = os.path.relpath(out, P.root).replace('\\', '/')
        except Exception as e:
            print('detail img fail', d['index'], e)

    _pe = os.path.join(DATA, 'page_extra.json')
    if os.path.exists(_pe):
        try:
            _ex = json.load(open(_pe, encoding='utf-8')) or {}
            for _k in ('cat_id', 'cat_root_id', 'cat_name'):
                if _ex.get(_k):
                    product[_k] = _ex[_k]
        except Exception:
            pass
    json.dump(product, open(os.path.join(DATA, 'product.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    # 下载主图视频
    mv = product['main_video']
    if mv.get('url'):
        out = os.path.join(ORIG, 'main_video.mp4')
        try:
            fetch(mv['url'], out)
        except Exception as e:
            print('video fail', e)

    print('item:', P.pid, '| shop:', product['shop'] or '-', '| title:', product['title'])
    print('main images:', len(product['main_images']), 'details:', len(details),
          'hot videos:', sum(1 for d in details for h in d['hot_areas'] if h['type'] == 'video'))
    print('main video:', mv['duration_sec'], 's')
    return product


if __name__ == '__main__':
    main()
