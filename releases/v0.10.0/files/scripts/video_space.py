# -*- coding: utf-8 -*-
"""试看视频 → 淘宝视频空间：上传 + 审核状态轮询 + 取 mp4 链接。

数据文件：products/<pid>/data/video_links.json
  videos: { "<相对路径，如 assets/videos/detail_06_hot1.mp4>": {
      file, name, status: missing|pending|approved|rejected|timeout|error,
      video_id, link, uploaded_at, checked_at, error, long_waiting } }
  规则：上传后超过 REVIEW_TIMEOUT（2 小时）仍在审核中，按不通过（timeout）处理并停止轮询。

用法：
  python scripts/video_space.py <pid> --check      # 只看一次审核状态（不新上传）
  python scripts/video_space.py <pid> --upload     # 补齐未上传的 + 查一次状态
  python scripts/video_space.py <pid> --watch      # 上传 + 循环轮询（带退避），直到全部有结果或超 2h 按不通过
输出：过程日志 [vs] 开头；最后一行 `VS_RESULT {json}` 供 serve.py 解析。

登录态：scripts/seller_login.py 扫码后保存在项目根 .seller_state.json。
"""
import os, sys, json, time, re, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import paths  # noqa: E402

STATE_FILE = os.path.join(ROOT, '.seller_state.json')
VSPACE_URL = 'https://myseller.taobao.com/home.htm/sucai-video/home'
LINK_TPL = 'http://cloud.video.taobao.com/play/u/null/p/1/e/6/t/1/{id}.mp4'
UA_ARGS = ['--disable-blink-features=AutomationControlled']
CARD_SEL = '[class*="VideoList_videoItem"]'
MAX_SCAN_PAGES = 5          # 复用已有视频时最多翻几页
REJECT_KW = ('不通过', '未通过', '违规', '驳回', '失败', '下架')
REVIEW_TIMEOUT = 2 * 3600   # 超过 2 小时仍「审核中」按不通过处理（经验值）


def log(msg):
    print('[vs] ' + str(msg), flush=True)


def _now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _result(obj):
    print('VS_RESULT ' + json.dumps(obj, ensure_ascii=False), flush=True)
    return obj


def _fail(msg, **kw):
    o = {'ok': False, 'error': msg}
    o.update(kw)
    log('失败：' + msg)
    return _result(o)


def _store_fp(pid):
    return paths.get(pid).data_path('video_links.json')


def _load_store(pid):
    fp = _store_fp(pid)
    try:
        d = json.load(open(fp, encoding='utf-8'))
        if isinstance(d, dict) and isinstance(d.get('videos'), dict):
            return d
    except Exception:
        pass
    return {'pid': pid, 'updated_at': '', 'videos': {}}


def _save_store(pid, store):
    store['pid'] = pid
    store['updated_at'] = _now()
    fp = _store_fp(pid)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + '.tmp'
    json.dump(store, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def needed_videos(pid):
    """试看配置里用到的视频：[(相对路径, 绝对路径, 文件名)]，按预览分组顺序去重。"""
    P = paths.get(pid)
    fp = P.data_path('preview.json')
    try:
        cfg = json.load(open(fp, encoding='utf-8'))
    except Exception:
        return []
    out, seen = [], set()
    for g in (cfg.get('groups') or []):
        for it in (g.get('items') or []):
            rel = str(it.get('video') or '').strip().replace('\\', '/')
            if not rel or rel in seen:
                continue
            seen.add(rel)
            out.append((rel, os.path.join(P.root, rel), os.path.basename(rel)))
    return out


def _classify(mask_text):
    """视频空间卡片遮罩文案 → pending / approved / rejected。"""
    t = (mask_text or '').strip()
    if not t:
        return 'approved'
    if any(k in t for k in REJECT_KW):
        return 'rejected'
    if '通过' in t and '未' not in t and '不' not in t:
        return 'approved'
    return 'pending'


def _open_page(p, headless=True):
    b = p.chromium.launch(channel='chrome', headless=headless, args=UA_ARGS)
    ctx = b.new_context(storage_state=STATE_FILE, viewport={'width': 1600, 'height': 1000},
                        permissions=['clipboard-read', 'clipboard-write'])
    pg = ctx.new_page()
    pg.goto(VSPACE_URL, wait_until='domcontentloaded', timeout=60000)
    _wait_list(pg)
    return b, pg


def _logged_in(pg):
    return 'login' not in (pg.url or '').lower() and 'sucai-video' in (pg.url or '')


def _wait_list(pg, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            n = pg.locator(CARD_SEL).count()
            if n:
                return n
            body = pg.evaluate("() => (document.body.innerText || '').slice(0, 6000)")
            if '暂时没有视频' in body:
                time.sleep(1.5)
                if pg.locator(CARD_SEL).count() == 0:
                    return 0
        except Exception:
            pass
        time.sleep(1)
    return pg.locator(CARD_SEL).count()


def _scan_page(pg):
    """读当前页卡片：[{id, name, mask, state}]"""
    try:
        return pg.evaluate("""() => [...document.querySelectorAll('[class*="VideoList_videoItem"]')].map(c => {
            const q = s => c.querySelector(s);
            const name = ((q('[class*="itemTitleContent"]') || {}).innerText || '').trim();
            const maskEl = q('[class*="invalidMask"]');
            const mask = maskEl ? ((q('[class*="invalidTitle"]') || maskEl).innerText || '').trim() : '';
            return {id: (c.id || '').trim(), name, mask};
        }).filter(x => x.name)""")
    except Exception:
        return []


def scan_all(pg, max_pages=MAX_SCAN_PAGES):
    """翻最多 max_pages 页，汇总所有卡片（同名多条都保留）。"""
    cards = []
    for i in range(max_pages):
        _wait_list(pg)
        cards += _scan_page(pg)
        nxt = pg.locator('button', has_text='下一页').first
        try:
            if not nxt.count() or nxt.is_disabled():
                break
            nxt.click()
            time.sleep(2.2)
        except Exception:
            break
    # 回到第一页
    try:
        prev = pg.locator('button', has_text='上一页').first
        for _ in range(max_pages):
            if not prev.count() or prev.is_disabled():
                break
            prev.click()
            time.sleep(1.5)
    except Exception:
        pass
    return cards


def _pick_card(name, cards):
    """同名卡片里优先：已通过（有 id 且无遮罩）> 审核中 > 被拒。"""
    cand = [c for c in cards if c.get('name') == name]
    if not cand:
        return None
    for c in cand:
        if _classify(c.get('mask')) == 'approved' and c.get('id'):
            return c
    for c in cand:
        if _classify(c.get('mask')) == 'pending':
            return c
    return cand[0]


def upload_files(pg, abs_files, timeout=1200):
    """在视频空间点「上传文件」批量上传；等弹窗里全部「发布成功」/自动关闭。"""
    if not abs_files:
        return True, ''
    pg.locator('button', has_text='上传文件').first.click()
    time.sleep(3)
    fi = pg.locator('input[type=file]').first
    if not fi.count():
        return False, '没找到上传文件输入框（视频空间页面可能改版）'
    fi.set_input_files(abs_files)
    t0 = time.time()
    names = [os.path.basename(f) for f in abs_files]
    last = ''
    while time.time() - t0 < timeout:
        time.sleep(3)
        try:
            txt = pg.evaluate("""() => { const d = document.querySelector('.next-dialog'); return d ? (d.innerText || '').replace(/\\s+/g, ' ') : ''; }""")
        except Exception:
            txt = ''
        if txt != last:
            last = txt
            log('上传中：' + txt[:160])
        if not txt:
            break  # 弹窗已自动关闭
        if '发布成功' in txt and ('已上传 %d / %d' % (len(names), len(names))) in txt:
            time.sleep(3)
            break
        if '失败' in txt or '错误' in txt:
            return False, '上传失败：' + txt[:160]
    else:
        return False, f'上传超时（{timeout}s）：{last[:120]}'
    time.sleep(2)
    # 关掉可能还开着的上传弹窗
    try:
        if pg.locator('.next-dialog').count():
            pg.keyboard.press('Escape')
            time.sleep(1)
    except Exception:
        pass
    return True, ''


def _status_pass(pid, store, pg):
    """扫一次视频空间，更新 store 里每个视频的审核状态。返回本次快照。"""
    cards = scan_all(pg)
    log(f'视频空间第 1 次扫描：当前页共 {len(cards)} 条')
    now = _now()
    for rel, absp, name in needed_videos(pid):
        cur = store['videos'].setdefault(rel, {'file': rel, 'name': name, 'status': 'missing',
                                               'video_id': '', 'link': '', 'uploaded_at': '',
                                               'checked_at': '', 'error': '', 'long_waiting': False})
        cur['file'], cur['name'] = rel, name
        local_ok = os.path.exists(absp)
        c = _pick_card(name, cards)
        cur['checked_at'] = now
        if not c:
            if cur.get('status') == 'approved' and cur.get('link'):
                continue  # 之前拿到的通过结果不因翻页没扫到而丢
            cur['status'] = 'missing'
            cur['error'] = '' if local_ok else '本地视频文件不存在：' + rel
            continue
        state = _classify(c.get('mask'))
        if state == 'approved' and c.get('id'):
            cur['status'] = 'approved'
            cur['video_id'] = c['id']
            cur['link'] = LINK_TPL.format(id=c['id'])
            cur['error'] = ''
            cur['long_waiting'] = False
            if not cur.get('uploaded_at'):
                cur['uploaded_at'] = now
        elif state == 'rejected':
            cur['status'] = 'rejected'
            cur['video_id'] = c.get('id') or cur.get('video_id') or ''
            cur['error'] = c.get('mask') or '审核不通过'
            cur['long_waiting'] = False
        else:
            cur['status'] = 'pending'
            cur['error'] = c.get('mask') or '审核中'
            if not cur.get('uploaded_at'):
                cur['uploaded_at'] = now
            # 超 2 小时仍在审核中 → 按不通过处理，停止自动轮询
            try:
                ut = time.mktime(time.strptime(cur['uploaded_at'], '%Y-%m-%d %H:%M:%S'))
                aged = (time.time() - ut) >= REVIEW_TIMEOUT
            except Exception:
                aged = False
            if aged:
                cur['status'] = 'timeout'
                cur['error'] = '审核超过 2 小时仍未通过（按不通过处理，请更换视频后重新上传）'
                cur['long_waiting'] = False
            else:
                cur['long_waiting'] = False
    _save_store(pid, store)
    return store['videos']


def _summary(videos):
    s = {'total': len(videos), 'approved': 0, 'pending': 0, 'rejected': 0, 'timeout': 0, 'missing': 0}
    for v in videos.values():
        k = v.get('status') or 'missing'
        if k == 'error':
            k = 'missing'
        s[k] = s.get(k, 0) + 1
    return s


def _backoff(elapsed):
    """按等待时长给轮询间隔：10 分钟内 30s；满 2 小时后由 REVIEW_TIMEOUT 判超时。"""
    if elapsed < 600:
        return 30
    return 120


def _pending_elapsed(videos):
    """距离最早一条待审核视频上传（或开始轮询）已过多少秒。"""
    now = time.time()
    out = []
    for v in videos.values():
        if v.get('status') == 'pending' and v.get('uploaded_at'):
            try:
                out.append(now - time.mktime(time.strptime(v['uploaded_at'], '%Y-%m-%d %H:%M:%S')))
            except Exception:
                pass
    return max(out) if out else 0


def run(pid, mode='check', headless=True):
    if not os.path.exists(STATE_FILE):
        return _fail('千牛未登录：请先在发布页点「登录千牛」扫码')
    need = needed_videos(pid)
    if not need:
        _save_store(pid, {'pid': pid, 'updated_at': _now(), 'videos': {}})
        return _result({'ok': True, 'skipped': True, 'summary': _summary({}), 'videos': {},
                        'message': '该商品没有试看视频（试看配置为空）'})
    store = _load_store(pid)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = None
        try:
            b, pg = _open_page(p, headless=headless)
            if not _logged_in(pg):
                return _fail('千牛登录态已失效：请到发布页点「登录千牛」重新扫码')
            # 1) 上传：需要上传的 = 既没有通过、也没有审核中卡片的
            if mode in ('upload', 'watch'):
                cards = scan_all(pg)
                to_up = []
                for rel, absp, name in need:
                    c = _pick_card(name, cards)
                    st = _classify(c.get('mask')) if c else ''
                    if c and (st == 'approved' and c.get('id')):
                        cur = store['videos'].setdefault(rel, {})
                        cur['status'] = 'approved'
                        cur['video_id'] = c['id']
                        cur['link'] = LINK_TPL.format(id=c['id'])
                        log(f'视频空间已有通过的同名视频，直接复用：{name} → {cur["link"]}')
                        continue
                    if c and st == 'pending':
                        # 同名待审卡片：本地记录的这次上传已超 2 小时 → 视为不通过，允许重传当前本地文件
                        old_at = (store['videos'].get(rel) or {}).get('uploaded_at') or ''
                        try:
                            old_age = time.time() - time.mktime(time.strptime(old_at, '%Y-%m-%d %H:%M:%S')) if old_at else 0
                        except Exception:
                            old_age = 0
                        if old_age >= REVIEW_TIMEOUT and os.path.exists(absp):
                            log(f'同名视频审核已超 2 小时，按不通过处理，重新上传：{name}')
                        else:
                            log(f'视频空间已有同名视频在审核中，不重复上传：{name}')
                            continue
                    if not os.path.exists(absp):
                        log(f'本地文件不存在，跳过：{rel}')
                        continue
                    to_up.append((rel, absp, name))
                if to_up:
                    log('待上传：' + ', '.join(n for _, _, n in to_up))
                    ok, err = upload_files(pg, [x[1] for x in to_up])
                    if not ok:
                        return _fail(err)
                    # 记录上传时间
                    for rel, absp, name in to_up:
                        cur = store['videos'].setdefault(rel, {'file': rel, 'name': name})
                        cur.update({'status': 'pending', 'uploaded_at': _now(), 'checked_at': _now(),
                                    'error': '审核中', 'video_id': '', 'link': '', 'long_waiting': False})
                    _save_store(pid, store)
                    log('上传完成，等待状态刷新…')
                    time.sleep(3)
                    pg.reload(wait_until='domcontentloaded', timeout=60000)
                    _wait_list(pg)
                else:
                    log('没有需要新上传的视频')
            # 2) 状态检查（watch 模式下循环）
            first_check_at = time.time()
            if mode != 'watch':
                videos = _status_pass(pid, store, pg)
            else:
                while True:
                    videos = _status_pass(pid, store, pg)
                    s = _summary(videos)
                    log(f'审核状态：通过 {s["approved"]}/{s["total"]} · 审核中 {s["pending"]} · 不通过 {s["rejected"]} · 超时未过 {s["timeout"]} · 未上传 {s["missing"]}')
                    pending = [v for v in videos.values() if v.get('status') == 'pending' and not v.get('long_waiting')]
                    if not pending:
                        if s['timeout']:
                            log(f'有 {s["timeout"]} 个视频审核超过 2 小时仍未通过，已按不通过处理并停止轮询')
                        break
                    elapsed = max(_pending_elapsed(videos), time.time() - first_check_at)
                    if elapsed >= REVIEW_TIMEOUT:
                        log('有视频审核超过 2 小时仍未出结果：按不通过处理，停止自动轮询')
                        break
                    wait = _backoff(elapsed)
                    log(f'{wait}s 后再查（已等待约 {int(elapsed // 60)} 分钟）')
                    time.sleep(wait)
                    try:
                        pg.reload(wait_until='domcontentloaded', timeout=60000)
                        _wait_list(pg)
                    except Exception as e:
                        log('刷新视频空间失败：' + str(e)[:80])
                        time.sleep(10)
            return _result({'ok': True, 'summary': _summary(videos), 'videos': videos})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return _fail(f'{type(e).__name__}: {e}')
        finally:
            try:
                if b:
                    b.close()
            except Exception:
                pass


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('pid')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--upload', action='store_true')
    ap.add_argument('--watch', action='store_true')
    ap.add_argument('--headed', action='store_true')
    a = ap.parse_args()
    mode = 'watch' if a.watch else ('upload' if a.upload else 'check')
    r = run(a.pid, mode=mode, headless=not a.headed)
    sys.exit(0 if r.get('ok') else 1)
