# -*- coding: utf-8 -*-
"""打开淘宝登录页，等待用户扫码登录。登录态保存在项目根 .profile，所有商品共用。
用法：python scripts/login.py [商品链接或id]   （缺省用当前商品，缺省可以直接登录）
"""
import sys, time, os, json
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

ROOT = paths.ROOT
PROFILE = os.path.join(ROOT, '.profile')


def login_url(pid=''):
    if pid:
        back = f'https://h5.m.taobao.com/awp/core/detail.htm?id={pid}'
    else:
        back = 'https://www.taobao.com/'
    return 'https://login.taobao.com/member/login.jhtml?redirectURL=' + quote(back, safe='')


CMD_FILE = os.path.join(paths.PRODUCTS, '.tb_login_cmd.json')


def _read_cmd(last_ts):
    try:
        with open(CMD_FILE, encoding='utf-8') as f:
            d = json.load(f)
        ts = float(d.get('ts') or 0)
        if ts > last_ts:
            return ts, str(d.get('cmd') or '')
    except Exception:
        pass
    return last_ts, ''


def _bring_login_front(ctx):
    """把登录浏览器窗口从最小化/后台恢复并切到前台（Windows）。"""
    pages = [pg for pg in ctx.pages]
    if not pages:
        return
    # 优先挑非空白页（密码/验证码页若在第二个标签也能选中）
    target = pages[-1]
    for pg in pages:
        try:
            if pg.url and not pg.url.startswith('about:blank'):
                target = pg
        except Exception:
            pass
    hwnd = 0
    try:
        sess = ctx.new_cdp_session(target)
        info = sess.send('Browser.getWindowForTarget')
        hwnd = int(info.get('windowId') or 0)
        try:
            sess.detach()
        except Exception:
            pass
    except Exception:
        hwnd = 0
    try:
        target.bring_to_front()
    except Exception:
        pass
    if hwnd and os.name == 'nt':
        import ctypes
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        u32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
        fg = u32.GetForegroundWindow()
        cur_tid = k32.GetCurrentThreadId()
        fg_tid = u32.GetWindowThreadProcessId(ctypes.c_void_p(fg), None) if fg else 0
        target_tid = u32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), None)
        attached = False
        try:
            if fg_tid and fg_tid != cur_tid:
                u32.AttachThreadInput(ctypes.c_ulong(cur_tid), ctypes.c_ulong(fg_tid), True)
                attached = True
            if target_tid and target_tid != cur_tid and target_tid != fg_tid:
                u32.AttachThreadInput(ctypes.c_ulong(cur_tid), ctypes.c_ulong(target_tid), True)
            u32.BringWindowToTop(ctypes.c_void_p(hwnd))
            u32.SetForegroundWindow(ctypes.c_void_p(hwnd))
            u32.SetActiveWindow(ctypes.c_void_p(hwnd))
        except Exception:
            pass
        finally:
            if attached:
                u32.AttachThreadInput(ctypes.c_ulong(cur_tid), ctypes.c_ulong(fg_tid), False)


def _page_url_ok_for_login(url):
    """登录真正完成的落地页：taobao/tmall 普通页面，排除登录、SSO、passport、验证中间页。"""
    u = (url or '').lower().strip()
    if not u.startswith('http'):
        return False
    bad = ('login', 'passport', 'havanaone', 'verify', 'sec.taobao.com', 'safecenter', 'captcha', 'x5sec')
    return not any(b in u for b in bad)


def main():
    from playwright.sync_api import sync_playwright
    target = sys.argv[1] if len(sys.argv) > 1 else ''
    pid = paths.clean_id(target) or paths.active_id()
    shot_dir = os.path.join(paths.PRODUCTS, pid, 'data') if pid else paths.PRODUCTS
    os.makedirs(shot_dir, exist_ok=True)
    # 清掉上一次留下的窗口命令，防止刚开的新窗口立刻收到旧的 close/front
    try:
        os.remove(CMD_FILE)
    except Exception:
        pass
    cmd_ts = time.time()
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel='chrome', headless=False,
            viewport={'width': 1280, 'height': 860},
            locale='zh-CN',
            args=['--disable-blink-features=AutomationControlled'])
        pg = ctx.pages[0]
        pg.goto(login_url(pid), wait_until='domcontentloaded', timeout=60000)
        time.sleep(2)
        try:
            pg.bring_to_front()
        except Exception:
            pass
        try:
            pg.screenshot(path=os.path.join(shot_dir, 'login.png'))
        except Exception:
            pass
        # 等待登录成功：支持用户在任意标签页操作（扫码或账号密码+验证码）。
        # 只有拿到完整登录标识 unb、且至少一个打开的标签页已离开登录/passport/验证页时才判成功；
        # 绝不因为单个旧标签被关而关掉整个浏览器（只有所有标签都被关才算用户主动关窗）。
        deadline = time.time() + 900
        ok = False
        closed_early = False
        hits = 0
        while time.time() < deadline:
            time.sleep(1.5)
            cmd_ts, cmd = _read_cmd(cmd_ts)
            try:
                open_pages = list(ctx.pages)
                if cmd == 'front':
                    try:
                        _bring_login_front(ctx)
                    except Exception:
                        pass
                elif cmd == 'close':
                    closed_early = True
                    break
                if not open_pages:
                    closed_early = True
                    break
                cookies = {c['name']: c['value'] for c in ctx.cookies()}
                landed = False
                for page in open_pages:
                    try:
                        u = page.url
                    except Exception:
                        continue
                    if _page_url_ok_for_login(u):
                        landed = True
                        break
                if landed and 'unb' in cookies:
                    hits += 1
                    if hits >= 2:
                        ok = True
                        break
                else:
                    hits = 0
            except Exception as e:
                msg = str(e)
                print('poll err', msg[:120], flush=True)
                try:
                    rem = list(ctx.pages)
                except Exception:
                    rem = []
                if 'closed' in msg.lower() and not rem:
                    closed_early = True
                    break
        print('LOGIN_OK' if ok else ('LOGIN_CLOSED' if closed_early else 'LOGIN_TIMEOUT'), flush=True)
        try:
            # 关闭前尽量截最后一张活动标签页
            open_pages = [x for x in ctx.pages]
            if open_pages:
                open_pages[-1].screenshot(path=os.path.join(shot_dir, 'after_login.png'))
        except Exception:
            pass
        try:
            ctx.close()
        except Exception:
            pass
        time.sleep(1.5)
        for attempt in range(3):
            try:
                res = check_login()
            except Exception as e:
                res = {'ok': False, 'logged_in': None, 'error': '自动检测异常：' + str(e)[:100]}
            save_login_result(res)
            print('AUTO_CHECK ' + json.dumps({'ok': res.get('ok'), 'logged_in': res.get('logged_in')}, ensure_ascii=False), flush=True)
            if res.get('ok') or not ok:
                break
            time.sleep(3)
        try:
            os.remove(CMD_FILE)
        except Exception:
            pass
        sys.exit(0 if ok else 2)


def _is_login_url(u):
    u = (u or '').lower()
    return ('login' in u) or ('passport' in u) or ('havanaone' in u) or (u.startswith('about:')) or ('chrome-error' in u)


def check_login():
    """无界面打开 .profile 看一眼登录态（被登录窗口占用时会报错）。返回 {ok, logged_in, error, checked_at}。"""
    from playwright.sync_api import sync_playwright
    res = {'ok': None, 'logged_in': None, 'error': '', 'checked_at': ''}
    if not os.path.isdir(PROFILE):
        res.update(ok=True, logged_in=False, error='尚未登录（无 .profile），请先扫码登录')
        return res
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                PROFILE, channel='chrome', headless=True,
                viewport={'width': 1280, 'height': 800}, locale='zh-CN',
                args=['--disable-blink-features=AutomationControlled'])
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                logged = False
                for attempt in range(3):
                    if attempt:
                        time.sleep(2.5)
                    try:
                        pg.goto('https://i.taobao.com/my_taobao.htm', wait_until='domcontentloaded', timeout=25000)
                    except Exception:
                        pass
                    # 淘宝 SSO 跳转可能耗时数秒，最多等 8 秒看它自动跳回业务页
                    for _ in range(8):
                        pg.wait_for_timeout(1000)
                        u = (pg.url or '').lower()
                        if u and not _is_login_url(u):
                            break
                    u = (pg.url or '').lower()
                    if _is_login_url(u):
                        # 若停在「确认登录 / 快速进入」页（cookie2 有效但会话 Cookie 未续上），
                        # 点击「快速进入」用现有会话免密恢复，无需用户重新扫码
                        try:
                            body = pg.locator('body').inner_text(timeout=2000)[:600]
                            if '快速进入' in body:
                                loc = pg.get_by_text('快速进入', exact=False).first
                                if loc.count():
                                    loc.click(timeout=3000)
                                    pg.wait_for_timeout(4000)
                        except Exception:
                            pass
                        u = (pg.url or '').lower()
                    # 严格判定：回到 taobao.com 非登录页，且具备登录用户标识 Cookie（unb 或 _nk_）
                    try:
                        names = {c['name'] for c in ctx.cookies() if c.get('value')}
                    except Exception:
                        names = set()
                    has_id = bool(names & {'unb', '_nk_'})
                    if (not _is_login_url(u)) and ('taobao.com' in u) and has_id:
                        logged = True
                        break
                res.update(ok=True, logged_in=bool(logged),
                           error='' if logged else '登录态已失效，请重新扫码登录')
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        res.update(ok=True, logged_in=bool(logged),
                   error='' if logged else '登录态已失效，请重新扫码登录')
    except Exception as e:
        res.update(ok=False, logged_in=None,
                   error='检测暂时未完成：' + str(e)[:120] + '（登录窗口、采集或千牛登录占用浏览器时会暂时检测不了，稍后会自动复查）')
    return res


def save_login_result(res, state_path=None):
    """把一次真实检测结果写入 login_state.json。
    关键保护：检测异常（ok=False，多为浏览器被占用或网络超时）时绝不清空已有的「已登录/未登录」结论，
    只记录 last_error 与 last_attempt_at，避免误判把已登录冲成待检测。"""
    fp = state_path or os.path.join(paths.PRODUCTS, 'login_state.json')
    now_str = time.strftime('%Y-%m-%d %H:%M:%S')
    old = {}
    try:
        if os.path.exists(fp):
            old = json.load(open(fp, encoding='utf-8')) or {}
    except Exception:
        old = {}
    if res.get('ok'):
        out = {
            'ok': True,
            'logged_in': bool(res.get('logged_in')),
            'error': ('' if res.get('logged_in') else (res.get('error') or '')),
            'checked_at': res.get('checked_at') or now_str,
        }
    else:
        if old.get('logged_in') in (True, False):
            out = dict(old)
            out['last_error'] = res.get('error') or '检测暂时未完成'
            out['last_attempt_at'] = now_str
        else:
            out = {
                'ok': False,
                'logged_in': None,
                'error': res.get('error') or '检测暂时未完成',
                'checked_at': res.get('checked_at') or now_str,
            }
    try:
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        tmp = fp + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        os.replace(tmp, fp)
    except Exception as e:
        print('save_login_result failed:', str(e)[:100], flush=True)
    return out


def _profile_ready():
    """本机 .profile 是否真实存在且有浏览器用户数据（排除空目录或仅有锁文件的目录）。"""
    if not os.path.isdir(PROFILE):
        return False
    try:
        entries = [n for n in os.listdir(PROFILE) if n not in ('SingletonLock', 'SingletonSocket', 'SingletonCookie', '.lock')]
        if not entries:
            return False
        return (os.path.isdir(os.path.join(PROFILE, 'Default'))
                or os.path.exists(os.path.join(PROFILE, 'Local State'))
                or os.path.exists(os.path.join(PROFILE, 'Cookies'))
                or bool(entries))
    except Exception:
        return False


def taobao_login_status():
    """统一的「淘宝登录态」本地状态（顶栏 /api/login/status?fresh=0 与自检 health.check 共用同一函数）。
    不联网、不启动浏览器；只认本机真实存在的 .profile 目录，避免把别的电脑同步来的 login_state.json 误当已登录。
    返回 {ok, logged_in, state, text, error, checked_at, cached}。"""
    ls_path = os.path.join(paths.PRODUCTS, 'login_state.json')
    ls = {}
    try:
        if os.path.exists(ls_path):
            ls = json.load(open(ls_path, encoding='utf-8')) or {}
    except Exception:
        ls = {}
    at = ls.get('checked_at') or ''
    if not _profile_ready():
        return {'ok': True, 'logged_in': False, 'state': 'no_profile', 'text': '未登录',
                'error': '尚未登录（本机无 .profile 登录数据），请先扫码登录',
                'checked_at': '', 'cached': True}
    # .profile 最近有重新写入 cookie（如刚扫码登录过）而晚于上次检测时间时，提示待检测而不是沿用旧失效结论
    try:
        mtime = os.path.getmtime(PROFILE)
        for sub in ('Default/Network/Cookies', 'Default/Cookies'):
            sp = os.path.join(PROFILE, sub)
            if os.path.exists(sp):
                mtime = max(mtime, os.path.getmtime(sp))
        prof_ts = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mtime))
    except Exception:
        prof_ts = ''
    if ls.get('logged_in') is True:
        return {'ok': True, 'logged_in': True, 'state': 'ok', 'text': '已登录',
                'error': '', 'checked_at': at, 'cached': True}
    if ls.get('logged_in') is False and at and prof_ts and prof_ts <= at:
        return {'ok': True, 'logged_in': False, 'state': 'expired', 'text': '登录已失效',
                'error': ls.get('error') or '登录态已失效，请重新扫码登录', 'checked_at': at, 'cached': True}
    return {'ok': True, 'logged_in': None, 'state': 'unknown', 'text': '待检测',
            'error': '本机已有登录目录，点「检测登录态」确认是否有效', 'checked_at': at, 'cached': True}


if __name__ == '__main__':
    if '--check' in sys.argv:
        r = check_login()
        save_login_result(r)
        print(json.dumps(r, ensure_ascii=False))
    else:
        main()
