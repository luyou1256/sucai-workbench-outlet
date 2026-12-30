# -*- coding: utf-8 -*-
"""打开淘宝登录页，等待用户扫码登录。登录态保存在项目根 .profile，所有商品共用。
用法：python scripts/login.py [商品链接或id]   （缺省用当前商品，缺省可以直接登录）
"""
import sys, time, os, json
from urllib.parse import quote
from playwright.sync_api import sync_playwright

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


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else ''
    pid = paths.clean_id(target) or paths.active_id()
    shot_dir = os.path.join(paths.PRODUCTS, pid, 'data') if pid else paths.PRODUCTS
    os.makedirs(shot_dir, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel='chrome', headless=False,
            viewport={'width': 1280, 'height': 860},
            locale='zh-CN',
            args=['--disable-blink-features=AutomationControlled'])
        pg = ctx.pages[0]
        pg.goto(login_url(pid), wait_until='domcontentloaded', timeout=60000)
        time.sleep(5)
        try:
            pg.screenshot(path=os.path.join(shot_dir, 'login.png'))
        except Exception:
            pass
        # 等待登录成功（离开登录页且 cookie 里出现用户标识）
        deadline = time.time() + 600
        ok = False
        while time.time() < deadline:
            time.sleep(3)
            try:
                url = pg.url
                cookies = {c['name']: c['value'] for c in ctx.cookies()}
                if 'login' not in url and ('unb' in cookies or '_nk_' in cookies or 'cookie2' in cookies):
                    ok = True
                    break
            except Exception as e:
                print('poll err', e, flush=True)
        print('LOGIN_OK' if ok else 'LOGIN_TIMEOUT', flush=True)
        try:
            pg.screenshot(path=os.path.join(shot_dir, 'after_login.png'))
        except Exception:
            pass
        time.sleep(2)
        ctx.close()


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
                args=['--disable-blink-features=AutomationControlled'])
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                pg.goto('https://i.taobao.com/my_taobao.htm', wait_until='domcontentloaded', timeout=25000)
                pg.wait_for_timeout(1500)
                url = (pg.url or '').lower()
                logged = ('login.taobao.com' not in url) and ('login' not in url) and ('passport' not in url)
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        res.update(ok=True, logged_in=bool(logged),
                   error='' if logged else '登录态已失效，请重新扫码登录')
    except Exception as e:
        res.update(ok=False, logged_in=None,
                   error='检测失败：' + str(e)[:120] + '（若登录窗口正开着，扫码完成后直接点检测）')
    return res


if __name__ == '__main__':
    if '--check' in sys.argv:
        print(json.dumps(check_login(), ensure_ascii=False))
    else:
        main()
