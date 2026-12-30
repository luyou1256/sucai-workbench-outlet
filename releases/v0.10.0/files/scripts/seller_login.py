# -*- coding: utf-8 -*-
"""打开淘宝卖家中心登录页，等待扫码登录（登录态保存在项目根 .profile，与采集共用）。
用法：python scripts/seller_login.py [--timeout 300]
登录成功后自动关闭窗口并以退出码 0 结束；超时退出码 2。
"""
import os, sys, time, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE = os.path.join(ROOT, '.profile')
STATE = os.path.join(ROOT, '.seller_state.json')
CHECK_URL = 'https://myseller.taobao.com/home.htm'
LOGIN_HINTS = ('login.taobao.com', 'loginmyseller.taobao.com', 'havanaone', 'login')


def _is_login(url):
    u = (url or '').lower()
    return any(h in u for h in LOGIN_HINTS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--timeout', type=int, default=300)
    ap.add_argument('--headless', action='store_true')
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel='chrome', headless=a.headless,
            viewport={'width': 1360, 'height': 900},
            args=['--disable-blink-features=AutomationControlled'])
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            pg.goto(CHECK_URL, wait_until='domcontentloaded', timeout=45000)
        except Exception as e:
            print('[seller_login] open failed:', str(e)[:120], flush=True)
        t0 = time.time()
        ok = False
        hits = 0
        while time.time() - t0 < a.timeout:
            time.sleep(1.5)
            try:
                cur = pg.url or ''
                body = pg.locator('body').inner_text(timeout=1500)[:400]
            except Exception:
                cur, body = '', ''
            # 必须已离开登录域名、停在卖家中心域，且页面不再出现登录表单
            good = ('myseller.taobao.com' in cur) and not _is_login(cur) and ('扫码登录' not in body) and ('欢迎登录' not in body)
            hits = hits + 1 if good else 0
            if hits >= 2 and time.time() - t0 > 4:
                ok = True
                break
            try:
                if 'login' in cur:
                    pg.bring_to_front()
            except Exception:
                pass
        try:
            print('[seller_login] url=', pg.url, flush=True)
        except Exception:
            pass
        if ok:
            # 会话 Cookie 关窗即失效，另存一份 storage_state 供无界面自动化恢复登录
            try:
                ctx.storage_state(path=STATE)
                print('[seller_login] state saved:', STATE, flush=True)
            except Exception as e:
                print('[seller_login] save state failed:', str(e)[:120], flush=True)
        try:
            ctx.close()
        except Exception:
            pass
        if ok:
            print('[seller_login] OK 已登录卖家中心', flush=True)
            sys.exit(0)
        print('[seller_login] TIMEOUT 未检测到登录成功', flush=True)
        sys.exit(2)


if __name__ == '__main__':
    main()
