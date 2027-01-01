# -*- coding: utf-8 -*-
"""采集淘宝商品：给一个商品链接或 id，用已登录的 .profile 打开商品页抓 mtop 响应，
存 products/<id>/data/cap_*.json，然后解析成 product.json 并下载原图/主图视频/详情试看视频。

用法：
  python scripts/collect.py https://item.taobao.com/item.htm?id=1234567890
  python scripts/collect.py 1234567890
  python scripts/collect.py --caps-only [id]   # 不打开浏览器：用已有 cap_*.json 重新解析+下载（调试/回归）

登录态失效时先跑： python scripts/login.py <商品链接>
环境变量 VDEMO_HEADLESS=0 可改为有界面浏览器（默认无界面）。
"""
import os, sys, re, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

# 需要的 mtop 接口（缺一不可的只有前两个；video 接口缺了时长记为 0）
CAP_APIS = {
    'mtop.taobao.pcdetail.data.adjust': '主商品数据（标题/价格/主图/店铺）',
    'mtop.taobao.detail.getdesc': '详情图 + 图片热点（试看视频）',
    'mtop.taobao.cloudvideo.video.query': '主图视频信息（时长/大小，可选）',
}
REQUIRED = ('mtop.taobao.pcdetail.data.adjust', 'mtop.taobao.detail.getdesc')


def _parse_body(txt):
    """mtop 响应可能是 JSONP（mtopjsonp1({...})），统一转成 dict。"""
    s = (txt or '').strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        pass
    m = re.match(r'^[^(]*\((.*)\)\s*;?\s*$', s, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            return None
    return None


def _move_old_caps(P):
    """上一次采集的 cap_*.json 挪到 data/_stale_caps/，避免新旧响应混在一起。"""
    d = P.data
    old = [f for f in os.listdir(d) if re.match(r'^cap_.*\.json$', f)]
    if not old:
        return
    st = os.path.join(d, '_stale_caps')
    os.makedirs(st, exist_ok=True)
    stamp = time.strftime('%H%M%S')
    for f in old:
        os.replace(os.path.join(d, f), os.path.join(st, f'{stamp}_{f}'))


def save_caps(P, caps):
    _move_old_caps(P)
    for api, d in caps.items():
        name = re.sub(r'[^A-Za-z0-9_.-]', '_', api)
        json.dump(d, open(P.data_path(f'cap_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    return list(caps)


def capture(pid, timeout=40):
    """打开商品页抓 mtop 响应。返回 {api: 响应dict}。"""
    from playwright.sync_api import sync_playwright
    headless = os.environ.get('VDEMO_HEADLESS', '1') not in ('0', 'false', 'False')
    profile = os.path.join(paths.ROOT, '.profile')
    urls, resp_list = [], []
    got = {}

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile, channel='chrome', headless=headless,
            viewport={'width': 1366, 'height': 900}, locale='zh-CN',
            args=['--disable-blink-features=AutomationControlled'])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        def on_resp(r):
            u = r.url or ''
            if 'mtop' in u or 'h5api' in u:
                resp_list.append(r)
                urls.append(u[:160])

        page.on('response', on_resp)
        try:
            page.goto(f'https://item.taobao.com/item.htm?id={pid}', wait_until='domcontentloaded',
                      timeout=timeout * 1000)
        except Exception as e:
            print('打开商品页超时/失败：', e)
        # 等主数据接口
        t0 = time.time()
        while time.time() - t0 < 20:
            page.wait_for_timeout(1000)
            if any('pcdetail.data.adjust' in u for u in urls):
                break
        # 往下滚，触发详情接口（详情图/热点在页面下半部分才加载）
        for _ in range(5):
            try:
                page.mouse.wheel(0, 2600)
            except Exception:
                pass
            page.wait_for_timeout(1100)
            if any('detail.getdesc' in u for u in urls):
                page.wait_for_timeout(900)
                break
        page.wait_for_timeout(1200)
        cur_url, page_title = page.url, ''
        try:
            page_title = page.title()
        except Exception:
            pass
        try:
            cat_info = page.evaluate("""()=>{
              const t=[...document.scripts].map(s=>s.textContent||'').join(' ');
              const grab=(re)=>{const m=t.match(re);return m?m[1]:'';};
              const rootCatId=grab(/"rootCatId"\\s*:\\s*"?(\\d{5,12})"?/);
              const leafCatId=grab(/"(?:leafCatId|catId|categoryId)"\\s*:\\s*"?(\\d{5,12})"?/);
              return {rootCatId, leafCatId};
            }""")
        except Exception:
            cat_info = {}
        # 解析已抓到的响应体
        for r in resp_list:
            try:
                txt = r.text()
            except Exception:
                continue
            d = _parse_body(txt)
            if not isinstance(d, dict):
                continue
            api = d.get('api') or ''
            if api in CAP_APIS:
                if api not in got or len(txt) > got[api][1]:
                    got[api] = (d, len(txt))
        ctx.close()

    meta = {'final_url': cur_url, 'page_title': page_title, 'mtop_urls': len(urls),
            'got': {k: bool(v) for k, v in got.items()}, 'cat': cat_info}
    if cur_url and 'login.taobao.com' in cur_url:
        meta['error'] = 'login'
    elif not any(k in got for k in REQUIRED):
        meta['error'] = 'blocked' if ('验证' in page_title or 'punish' in cur_url) else 'no_data'
    return {k: v[0] for k, v in got.items()}, meta


def run(link_or_id, skip_capture=False):
    """采集入口：建目录 → （抓包）→ 解析下载 → 试看视频。返回 product。"""
    pid = paths.clean_id(link_or_id)
    if not pid:
        raise SystemExit(f'解析不出商品 id：{link_or_id!r}（支持 item.htm?id=xxx 的完整链接或数字 id）')
    P = paths.ensure_product(pid, url=link_or_id if str(link_or_id).startswith('http') else '')
    print(f'[collect] 商品 {pid} -> {P.root}')
    if not skip_capture:
        print('[collect] 打开商品页抓包（无界面；VDEMO_HEADLESS=0 可看浏览器）…')
        caps, meta = capture(pid)
        missing = [a for a in REQUIRED if a not in caps]
        if missing:
            hint = {'login': '登录态失效：先跑 python scripts/login.py ' + pid + ' 扫码，再重跑 collect',
                    'blocked': '被淘宝风控/验证页拦了：用 VDEMO_HEADLESS=0 python scripts/collect.py ' + pid + ' 手动过验证后再试',
                    'no_data': '页面没返回需要的接口：可能商品下架或页面改版，可先用 VDEMO_HEADLESS=0 看页面情况'}.get(
                        meta.get('error'), '缺少接口：' + ', '.join(missing))
            print('[collect] 抓取失败：' + hint)
            print('[collect] meta:', json.dumps(meta, ensure_ascii=False)[:400])
            return None
        names = save_caps(P, caps)
        print('[collect] 已存 cap:', names)
        try:
            import cat_map
            cinfo = meta.get('cat') or {}
            root_id = str(cinfo.get('rootCatId') or '')
            leaf_id = str(cinfo.get('leafCatId') or '') or root_id
            extra = {'cat_id': leaf_id, 'cat_root_id': root_id,
                     'cat_name': cat_map.name_of(leaf_id) if leaf_id == root_id else cat_map.name_of(leaf_id)}
            json.dump(extra, open(P.data_path('page_extra.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        except Exception as e:
            print('[collect] 类目信息提取跳过：', e)
    import extract, extract_videos
    product = extract.main()
    try:
        extract_videos.main()
    except Exception as e:
        print('[collect] 试看视频下载失败（可重跑 scripts/extract_videos.py）：', e)
    return product


if __name__ == '__main__':
    a = [x for x in sys.argv[1:]]
    skip = '--caps-only' in a
    a = [x for x in a if not x.startswith('--')]
    target = a[0] if a else paths.active_id()
    r = run(target, skip_capture=skip)
    if r is None:
        sys.exit(1)
