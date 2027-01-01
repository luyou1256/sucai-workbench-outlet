# -*- coding: utf-8 -*-
"""打开淘宝登录页，等待用户扫码登录。登录态保存在项目根 .profile，所有商品共用。
用法：python scripts/login.py [商品链接或id]   （缺省用当前商品，缺省可以直接登录）
"""
import sys, time, os, json
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')

ROOT = paths.ROOT
PROFILE = os.path.join(ROOT, '.profile')


def login_url(pid=''):
    # 默认回到电脑版「我的淘宝」。不要跳 h5.m.taobao.com 商品页：H5 落地只发 wk_ 系列无线端 Cookie，
    # 身份核验后只给临时凭证，约 1 分钟就被淘宝收回，造成「窗口关了又显示未登录」。
    back = 'https://i.taobao.com/my_taobao.htm'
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
    # 注意：i.taobao.com/my_itaobao 是淘宝当前电脑版「我的淘宝」正式落地地址（左侧菜单+订单面板），不是手机版假页，不能排除
    bad = ('login', 'passport', 'havanaone', 'verify', 'sec.taobao.com', 'safecenter',
           'captcha', 'x5sec', 'identity_verify', 'verify_modes', 'continue.htm',
           'h5.m.taobao.com', 'pages-g.m.taobao.com', '//m.taobao.com')
    return not any(b in u for b in bad)


def _has_pc_session(ctx):
    """正式电脑端会话凭证：unb（用户数字 ID）+ cookie2（PC 会话 token），排除只有 wk_ 无线端 Cookie 的情况。"""
    try:
        cs = {c['name']: (c.get('value') or '') for c in ctx.cookies()}
    except Exception:
        return False
    unb = cs.get('unb') or ''
    c2 = cs.get('cookie2') or ''
    return len(unb) >= 5 and len(c2) >= 10


def _chrome_ua_for_headless():
    """生成与真实安装版本一致的桌面 Chrome UA（去掉 HeadlessChrome 标识，降低无头检测触发风控概率）。"""
    import winreg
    ver = ''
    for hive, path in ((winreg.HKEY_CURRENT_USER, r'Software\Google\Chrome\BLBeacon'),
                       (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Google\Chrome\BLBeacon'),
                       (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Google\Update\Clients\{8A69D345-D564-463c-AFF1-A69D9E530F96}')):
        try:
            with winreg.OpenKey(hive, path) as k:
                name = 'pv' if 'Clients' in path else 'version'
                v = str(winreg.QueryValueEx(k, name)[0] or '')
                if v and v[0].isdigit():
                    ver = v
                    break
        except Exception:
            pass
    if not ver:
        ver = '131.0.0.0'
    return ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/%s Safari/537.36' % ver)


_CAPTCHA_JS = r"""() => {
  const isVis = (el) => {
    try {
      const r = el.getBoundingClientRect();
      const st = window.getComputedStyle(el);
      return r.width > 40 && r.height > 30 && st.display !== 'none' && st.visibility !== 'hidden';
    } catch (e) { return false; }
  };
  const sels = ['#baxia-dialog', '.baxia-dialog', '[id*="baxia-dialog"]', '.baxia-container',
                '#nc_1_wrapper', '[id^="nc_"][id*="wrapper"]', '[id*="J-Captcha"]'];
  for (const s of sels) {
    for (const el of document.querySelectorAll(s)) {
      if (isVis(el)) return 'selector:' + s;
    }
  }
  for (const f of document.querySelectorAll('iframe')) {
    const src = (f.src || '').toLowerCase();
    if (/captcha|sec[.]taobao|punish|baxia/.test(src) && isVis(f)) return 'iframe:' + src.slice(0, 60);
  }
  return '';
}"""


def _has_captcha_visible(page):
    """页面上是否有可见的图片验证码/滑块/霸下安全验证弹窗。异常时不武断判定有，由 URL 规则兜底。"""
    try:
        r = page.evaluate(_CAPTCHA_JS)
        return r or ''
    except Exception:
        return ''


def _upgrade_pc_session(ctx):
    """临时身份核验会话（只有 wk_/cookie2、缺正式 unb）自动走一次免密「快速进入/确认登录」换正式 PC unb。
    成功拿到 unb 返回 True；仍停留在登录页或需要重新输密码/扫码则返回 False，绝不强行判成功。"""
    up = None
    try:
        up = ctx.new_page()
        target = quote('https://i.taobao.com/my_taobao.htm', safe='')
        up.goto('https://login.taobao.com/member/login.jhtml?redirectURL=' + target,
                wait_until='domcontentloaded', timeout=25000)
        clicked = False
        for _ in range(24):  # 最多约 12 秒
            up.wait_for_timeout(500)
            u = (up.url or '').lower()
            if _has_pc_session(ctx) and _page_url_ok_for_login(u):
                up.wait_for_timeout(1200)
                if _has_pc_session(ctx):
                    print('upgrade_pc_session: got unb via SSO ->', u[:90], flush=True)
                    return True
            if not clicked:
                for kw in ('快速进入', '确认登录'):
                    done = False
                    try:
                        exact_loc = up.get_by_text(kw, exact=True).first
                        if exact_loc.count() and exact_loc.is_visible():
                            exact_loc.click(timeout=2500)
                            done = True
                    except Exception:
                        pass
                    if not done:
                        try:
                            loc = up.locator('a, button').filter(has_text=kw).first
                            if loc.count() and loc.is_visible() and len((loc.inner_text(timeout=1000) or '')) <= 12:
                                loc.click(timeout=2500)
                                done = True
                        except Exception:
                            pass
                    if done:
                        clicked = True
                        print('upgrade_pc_session: clicked', kw, flush=True)
                        break
        ok = _has_pc_session(ctx)
        print('upgrade_pc_session: unb=%s final=%s' % (ok, (up.url or '')[:90]), flush=True)
        return ok
    except Exception as e:
        print('upgrade_pc_session err:', str(e)[:120], flush=True)
        return False
    finally:
        if up is not None:
            try:
                up.close()
            except Exception:
                pass


def _verify_session_in_context(ctx):
    """关主窗口前先用当前会话开临时标签实测「我的淘宝」：
    不跳登录页、不弹身份验证/验证码、且 unb 仍在，才认为登录真正完成。"""
    tmp = None
    try:
        tmp = ctx.new_page()
        try:
            tmp.goto('https://i.taobao.com/my_taobao.htm', wait_until='domcontentloaded', timeout=25000)
        except Exception:
            pass
        for _ in range(20):
            tmp.wait_for_timeout(500)
            u = (tmp.url or '').lower()
            if u and 'login' not in u and 'passport' not in u and _page_url_ok_for_login(u):
                # 再多等 1.5 秒，看会不会又跳出二次验证/验证码弹窗
                tmp.wait_for_timeout(1500)
                break
        u = (tmp.url or '').lower()
        if not _page_url_ok_for_login(u) or ('taobao.com' not in u and 'tmall.com' not in u):
            print('pre-close verify: not on pc taobao page ->', u[:100], flush=True)
            return False
        if not _has_pc_session(ctx):
            print('pre-close verify: missing pc unb/cookie2 cookies', flush=True)
            return False
        cap = _has_captcha_visible(tmp)
        if cap:
            print('pre-close verify: captcha visible ->', cap, flush=True)
            return False
        try:
            title = tmp.title() or ''
            body = tmp.locator('body').inner_text(timeout=2000)[:400]
            if '身份验证' in title or '安全验证' in title or title.strip() == '登录' or '滑块' in body[:80]:
                print('pre-close verify: still verify/login page ->', title, flush=True)
                return False
        except Exception:
            pass
        print('pre-close verify OK:', u[:100], flush=True)
        return True
    except Exception as e:
        print('pre-close verify err:', str(e)[:120], flush=True)
        return False
    finally:
        if tmp is not None:
            try:
                tmp.close()
            except Exception:
                pass


def main():
    from playwright.sync_api import sync_playwright
    target = sys.argv[1] if len(sys.argv) > 1 else ''
    pid = paths.clean_id(target) or paths.active_id()
    shot_dir = os.path.join(paths.PRODUCTS, pid, 'data') if pid else paths.PRODUCTS
    os.makedirs(shot_dir, exist_ok=True)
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
        # 登录成功判定（严格防误关，尤其防「验证码/图片点选还没点完就被关窗」）：
        # 1) 所有仍开着的 http 标签都不能停在 login/passport/verify/continue 等中间页（不再只看其中一个标签跳走）；
        # 2) 至少一个标签落在 taobao.com/tmall.com 非登录业务页，且 Cookie 有 unb；
        # 3) 所有页面上都不能有可见的图片验证码/滑块/霸下验证弹窗；
        # 4) 连续 4 轮（约 6 秒）稳定满足，再通过临时标签实测「我的淘宝」一次才关窗；实测不过则保留窗口继续等。
        deadline = time.time() + 900
        ok = False
        closed_early = False
        hits = 0
        next_verify_ts = 0.0
        next_upgrade_ts = 0.0
        last_beat = 0.0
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
                http_pages = []
                bad_open = False
                landed_page = False
                captcha_on = ''
                for page in open_pages:
                    try:
                        u = (page.url or '').lower()
                    except Exception:
                        continue
                    if not u.startswith('http'):
                        continue
                    http_pages.append(page)
                    if not _page_url_ok_for_login(u):
                        bad_open = True
                    elif 'taobao.com' in u or 'tmall.com' in u:
                        landed_page = True
                    cap = _has_captcha_visible(page)
                    if cap and not captcha_on:
                        captcha_on = cap
                landed_clean = bool(landed_page and not bad_open and not captcha_on and http_pages)
                if landed_clean and _has_pc_session(ctx):
                    hits += 1
                    if hits >= 4 and time.time() >= next_verify_ts:
                        if _verify_session_in_context(ctx):
                            ok = True
                            break
                        else:
                            print('window kept open: session verification not passed yet', flush=True)
                            hits = 0
                            next_verify_ts = time.time() + 15
                elif landed_clean and ('cookie2' in cookies or 'wk_cookie2' in cookies):
                    # 已过图片验证落在业务页（如 my_itaobao），但只有临时/无线凭证缺 unb：自动走免密升级换正式 unb
                    hits = 0
                    if time.time() >= next_upgrade_ts:
                        next_upgrade_ts = time.time() + 30
                        print('landed without formal unb, trying quick-enter SSO upgrade...', flush=True)
                        if _upgrade_pc_session(ctx):
                            hits = 3  # 下轮起累计 4 次并做关窗前实测
                else:
                    if hits and (bad_open or captcha_on):
                        print('progressing/still verifying (keep window open): bad_open=%s captcha=%s' % (bad_open, captcha_on), flush=True)
                    hits = 0
                if time.time() - last_beat >= 15:
                    last_beat = time.time()
                    ulist = [(p.url or '')[:80] for p in http_pages][:4]
                    print('tick urls=%s pc_ck=%s bad=%s cap=%s hits=%s' % (
                        ulist, _has_pc_session(ctx), bad_open, captcha_on, hits), flush=True)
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
            open_pages = [x for x in ctx.pages]
            if open_pages:
                open_pages[-1].screenshot(path=os.path.join(shot_dir, 'after_login.png'))
        except Exception:
            pass
        try:
            ctx.close()
        except Exception:
            pass
    # 关键：必须等外层 with sync_playwright() 完全退出（本线程事件循环关闭）后再跑无头 check_login()，
    # 否则在同一未关闭的 asyncio loop 里再次进入 sync_playwright() 必报
    # "Sync API inside the asyncio loop"，导致关窗后自动检测永远失败、前台只能靠手动点检测！
    time.sleep(3.0)  # 给 Chrome 足够时间把会话 Cookie 刷到 .profile 磁盘再跑无头实测
    final_logged = False
    for attempt in range(3):
        try:
            res = check_login()
        except Exception as e:
            res = {'ok': False, 'logged_in': None, 'error': '自动检测异常：' + str(e)[:100]}
        save_login_result(res)
        print('AUTO_CHECK ' + json.dumps({'ok': res.get('ok'), 'logged_in': res.get('logged_in')}, ensure_ascii=False), flush=True)
        if res.get('ok'):
            final_logged = bool(res.get('logged_in'))
            break
        time.sleep(3)
    try:
        os.remove(CMD_FILE)
    except Exception:
        pass
    sys.exit(0 if (ok and final_logged) else 2)


def _is_login_url(u):
    u = (u or '').lower()
    return ('login' in u) or ('passport' in u) or ('havanaone' in u) or (u.startswith('about:')) or ('chrome-error' in u) \
        or ('h5.m.taobao.com' in u) or ('pages-g.m.taobao.com' in u)


def check_login():
    """无界面打开 .profile 看一眼登录态（被登录窗口占用时会报错）。返回 {ok, logged_in, error, checked_at}。"""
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
                user_agent=_chrome_ua_for_headless(),
                args=['--disable-blink-features=AutomationControlled'])
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                logged = False
                for attempt in range(3):
                    if attempt:
                        time.sleep(2.0)
                    try:
                        pg.goto('https://i.taobao.com/my_taobao.htm', wait_until='domcontentloaded', timeout=25000)
                    except Exception:
                        pass
                    # 淘宝 SSO 跳转可能耗时数秒，最多等 8 秒看它自动跳回业务页；明确停在登录页则不空等
                    for _ in range(8):
                        pg.wait_for_timeout(1000)
                        u = (pg.url or '').lower()
                        if u and not _is_login_url(u):
                            break
                        if 'login.taobao.com/havanaone/login' in u:
                            break
                    u = (pg.url or '').lower()
                    if ('login' in u or 'passport' in u or 'havanaone' in u) and ('taobao' in u):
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
                    # 严格判定：回到电脑版淘宝非登录页（排除 H5 手机页与登录/验证页），且具备正式 PC 会话凭证 unb + cookie2
                    if (not _is_login_url(u)) and ('taobao.com' in u) and _has_pc_session(ctx):
                        try:
                            t = (pg.title() or '').strip()
                            if t != '登录':
                                logged = True
                        except Exception:
                            logged = True
                        break
                    if attempt >= 1 and ('login.taobao.com' in u):
                        break
                res.update(ok=True, logged_in=bool(logged),
                           error='' if logged else '登录态已失效，请重新扫码登录',
                           checked_at=time.strftime('%Y-%m-%d %H:%M:%S'))
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        res.update(ok=True, logged_in=bool(logged),
                   error='' if logged else '登录态已失效，请重新扫码登录',
                   checked_at=time.strftime('%Y-%m-%d %H:%M:%S'))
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
