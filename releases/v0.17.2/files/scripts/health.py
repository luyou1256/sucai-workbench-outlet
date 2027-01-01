# -*- coding: utf-8 -*-
"""部署环境自检：不联网、不启动浏览器，只读检查运行工作台/采集/制作/出图所需的本地条件。

用法：python scripts/health.py   → 打印 JSON
"""
import os, sys, json, time, shutil, importlib.util, importlib.metadata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

ROOT = paths.ROOT
MIN_DISK = 2 * 1024 ** 3          # 建议至少保留 2 GB


def _ver(pkg):
    try:
        return importlib.metadata.version(pkg)
    except Exception:
        return ''


def _read_env():
    d = {}
    try:
        for line in open(os.path.join(ROOT, '.env'), encoding='utf-8'):
            s = line.strip()
            if not s or s.startswith('#') or '=' not in s:
                continue
            k, v = s.split('=', 1)
            d[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return d


def _chrome_path():
    for base in (os.environ.get('PROGRAMFILES', r'C:\Program Files'),
                 os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)'),
                 os.environ.get('LOCALAPPDATA', '')):
        if not base:
            continue
        p = os.path.join(base, 'Google', 'Chrome', 'Application', 'chrome.exe')
        if os.path.isfile(p):
            return p
    return shutil.which('chrome') or shutil.which('chrome.exe') or ''


def _item(iid, name, detail='', hint='', level='ok'):
    return {'id': iid, 'name': name, 'ok': level == 'ok', 'level': level,
            'detail': detail, 'hint': hint if level != 'ok' else ''}


def check():
    items = []

    # 1) Python 版本
    pv = sys.version_info
    items.append(_item('python', 'Python 运行环境', f'Python {sys.version.split()[0]}',
                       '需要 Python 3.9 或更高版本', 'ok' if pv >= (3, 9) else 'bad'))

    # 2) 第三方依赖库
    miss, vers = [], []
    for mod, pkg, label in (('PIL', 'pillow', 'Pillow'), ('playwright', 'playwright', 'Playwright')):
        if importlib.util.find_spec(mod):
            v = _ver(pkg)
            vers.append(f'{label} {v}' if v else label)
        else:
            miss.append(label)
    if miss:
        items.append(_item('libs', 'Python 依赖库', '缺少：' + '、'.join(miss),
                           '在项目目录执行：pip install pillow playwright', 'bad'))
    else:
        items.append(_item('libs', 'Python 依赖库', ' · '.join(vers)))

    # 3) Chrome（采集与出图都用 channel=chrome 启动）
    chrome = _chrome_path()
    items.append(_item('chrome', 'Chrome 浏览器（采集 + 出图）', chrome or '未找到 chrome.exe',
                       '安装 Google Chrome（脚本以 channel=chrome 启动浏览器）',
                       'ok' if chrome else 'bad'))

    # 4) AI 接口密钥（.env）
    env = _read_env()
    need = (('DEEPSEEK_API_KEY', 'DeepSeek Key'), ('DEEPSEEK_BASE', 'DeepSeek 地址'),
            ('QWEN_API_KEY', '千问 VL Key'), ('QWEN_BASE', '千问 VL 地址'))
    lack = [label for k, label in need if not env.get(k)]
    if lack:
        items.append(_item('ai_keys', 'AI 接口密钥（DeepSeek + 千问 VL）', '缺少：' + '、'.join(lack),
                           '检查项目根目录 .env（DEEPSEEK_API_KEY / QWEN_API_KEY 等）', 'bad'))
    else:
        detail = (f"DeepSeek {env.get('DEEPSEEK_MODEL', 'deepseek-flash')} · "
                  f"千问 {env.get('QWEN_VL_MODEL', 'qwen3-vl-plus')} 已配置")
        items.append(_item('ai_keys', 'AI 接口密钥（DeepSeek + 千问 VL）', detail))

    # 5) 淘宝登录态（与顶栏共用 login.taobao_login_status，同一口径）
    try:
        import login as _login_mod
        st = _login_mod.taobao_login_status()
    except Exception as e:
        st = None
    if st is not None:
        lvl = 'ok' if st.get('logged_in') is True else ('bad' if st.get('state') == 'no_profile' else 'warn')
        at = (st.get('checked_at') or '')
        if st.get('state') == 'ok':
            detail = '已登录' + (f'（上次检测 {at[:16]}）' if at else '')
            hint = ''
        elif st.get('state') == 'no_profile':
            detail = '未登录（本机无 .profile 登录数据）'
            hint = '点「设置」→ 扫码登录（或登录千牛，共用登录目录）'
        else:
            detail = st.get('text') or '未登录'
            if at:
                detail += f'（检测于 {at[:16]}）'
            hint = st.get('error') or '点「设置」→ 扫码登录'
        items.append(_item('taobao', '淘宝登录态（与顶栏同步）', detail, hint, lvl))
    else:
        items.append(_item('taobao', '淘宝登录态', '读取失败', '点「设置」→ 检测登录态', 'warn'))

    # 5b) 千牛登录态（与顶栏共用 seller_login.seller_login_status，同一口径）
    try:
        import seller_login as _seller_mod
        qs = _seller_mod.seller_login_status()
        qlevel = 'ok' if qs['valid'] else ('bad' if qs['state'] == 'missing' else 'warn')
        qdetail = qs['text']
        if qs.get('updated_text'):
            qdetail += f"（更新于 {qs['updated_text']}）" if qs['valid'] else f"（文件更新于 {qs['updated_text']}）"
        qhint = '' if qs['valid'] else '点「发布」→「登录千牛」扫码登录'
        items.append(_item('qn_login', '千牛登录态（与顶栏同步）', qdetail, qhint, qlevel))
    except Exception as e:
        items.append(_item('qn_login', '千牛登录态', f'读取失败：{str(e)[:60]}', '点「发布」→「登录千牛」扫码', 'warn'))

    # 6) 磁盘可用空间
    try:
        du = shutil.disk_usage(ROOT)
        gb = du.free / 1024 ** 3
        lvl = 'ok' if du.free >= MIN_DISK else ('warn' if du.free >= 1024 ** 3 else 'bad')
        items.append(_item('disk', '磁盘可用空间', f'{gb:.1f} GB 可用（共 {du.total / 1024 ** 3:.0f} GB）',
                           '建议保留至少 2 GB（每个商品出图约 50–80 MB）', lvl))
    except Exception as e:
        items.append(_item('disk', '磁盘可用空间', f'读取失败：{e}', '', 'bad'))

    # 7) 项目目录读写
    ok_w = os.path.isdir(ROOT) and os.access(ROOT, os.W_OK)
    try:
        if ok_w:
            os.makedirs(paths.PRODUCTS, exist_ok=True)
            ok_w = os.access(paths.PRODUCTS, os.W_OK)
    except Exception:
        ok_w = False
    items.append(_item('dir', '项目目录读写权限', '可写' if ok_w else '不可写',
                       '检查目录权限，或把项目移到可写磁盘', 'ok' if ok_w else 'bad'))

    passed = sum(1 for x in items if x['level'] == 'ok')
    warned = sum(1 for x in items if x['level'] == 'warn')
    failed = sum(1 for x in items if x['level'] == 'bad')
    return {'ok': failed == 0, 'total': len(items), 'passed': passed, 'warned': warned, 'failed': failed,
            'items': items, 'checked_at': time.strftime('%Y-%m-%d %H:%M:%S')}


if __name__ == '__main__':
    print(json.dumps(check(), ensure_ascii=False, indent=2))
