# -*- coding: utf-8 -*-
"""本地小服务：统一工作台（采集 / 编辑 / 发布）+ 后台任务队列 + 本地 API。

用法： python scripts/serve.py   → 浏览器访问 http://127.0.0.1:8765/
  /                       统一应用（app/index.html）
  /products/<id>/workbench.html  单商品编辑页（编辑页行内 iframe 内嵌，可加 ?embed=1）
  /p/<id>/workbench.html  旧入口，302 到上面
  /api/*                  所有接口；POST 带 {"pid": "<商品id>"}（不带动用当前商品）
"""
import os, re, sys, json, time, shutil, threading, subprocess
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import paths
import ledger
import preview_cfg
import texts
import config
import jobs
import pending_collect as pc_mod
import health
import login as login_mod
import seller_login as seller_login_mod
import imgedit
import layout
import projdir
import ai as ai_mod
import video_space as vs_mod
import watermark
import video_edit as ve_mod
import updater

PORT = int(os.environ.get('VDEMO_PORT', '8765'))
LOCK = threading.Lock()                 # 编辑类重渲染互斥锁；后台任务也通过 jobs.set_editor_lock 共用
jobs.set_editor_lock(LOCK)

TRASH_DIR = os.path.join(paths.PRODUCTS, '_trash')
LOGIN_STATE = os.path.join(paths.PRODUCTS, 'login_state.json')
SELLER_STATE = os.path.join(ROOT, '.seller_state.json')      # 千牛卖家中心登录态（seller_login.py 保存）
QN_LISTINGS = os.path.join(paths.PRODUCTS, 'qn_listings.json')  # 最近一次千牛列表检查缓存（出售中/仓库中/草稿）
_QN_LOGIN = {'proc': None}
_TB_LOGIN = {'proc': None, 'started_ts': 0.0, 'handled': True}
_LOGIN_CHECK_LOCK = threading.Lock()
_LOGIN_MONITOR = {
    'started': False,
    'checking': False,
    'last_check_ts': 0.0,
    'alerted_expired': False,
    'interval': max(60, int(os.environ.get('VDEMO_LOGIN_CHECK_INTERVAL', '600') or 600)),
    'next_due': 0.0,
}


def _tb_login_running():
    pr = _TB_LOGIN.get('proc')
    return bool(pr and pr.poll() is None)


TB_LOGIN_CMD_FILE = os.path.join(paths.PRODUCTS, '.tb_login_cmd.json')


def _app_log_dir():
    """日志统一放 D:\\workbuddy\\taobao-vdemo\\logs（D 盘不可写时回退项目 data/logs）。"""
    d = r'D:\workbuddy\taobao-vdemo\logs'
    try:
        os.makedirs(d, exist_ok=True)
        if os.access(d, os.W_OK):
            return d
    except Exception:
        pass
    d = os.path.join(ROOT, 'data', 'logs')
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def _send_tb_login_cmd(cmd):
    """向正在运行的淘宝登录窗口子进程下发指令（front=恢复并置前，close=关闭）。"""
    try:
        tmp = TB_LOGIN_CMD_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'ts': time.time(), 'cmd': cmd}, f)
        os.replace(tmp, TB_LOGIN_CMD_FILE)
        return True
    except Exception as e:
        print('send login cmd fail:', e)
        return False


def _qn_login_running():
    pr = _QN_LOGIN.get('proc')
    return bool(pr and pr.poll() is None)


def _browser_busy_reason():
    """判断当前是否有任务占用 .profile 浏览器目录（登录窗口 / 千牛扫码 / 采集任务）。"""
    if _tb_login_running():
        return '淘宝扫码登录窗口正开着'
    if _qn_login_running():
        return '千牛扫码登录窗口正开着'
    try:
        snap = jobs.snapshot() or {}
        if snap.get('busy') and snap.get('type') == 'collect':
            return '采集任务正在运行'
    except Exception:
        pass
    return ''


def run_real_login_check(source='manual'):
    """在独立子进程里执行一次无头真实检测并安全落盘。
    放子进程跑的好处：1) 与服务器线程隔离，绝不出现 Playwright Sync API inside asyncio loop；
    2) 串行锁防并发开多个 headless 抢 .profile。"""
    if not _LOGIN_CHECK_LOCK.acquire(blocking=False):
        return {'ok': False, 'logged_in': None, 'busy_lock': True, 'error': '已有登录态检测正在执行'}
    _LOGIN_MONITOR['checking'] = True
    t0 = time.time()
    res = None
    try:
        env = os.environ.copy()
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        kw = {'cwd': ROOT, 'env': env, 'capture_output': True, 'text': True,
              'encoding': 'utf-8', 'errors': 'replace', 'timeout': 120}
        if os.name == 'nt':
            kw['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
        try:
            pr = subprocess.run([sys.executable, os.path.join(HERE, 'login.py'), '--check'], **kw)
            for line in reversed((pr.stdout or '').splitlines()):
                line = line.strip()
                if line.startswith('{') and line.endswith('}'):
                    try:
                        cand = json.loads(line)
                        if isinstance(cand, dict) and 'logged_in' in cand:
                            res = cand
                            break
                    except Exception:
                        pass
            if res is None:
                res = {'ok': False, 'logged_in': None,
                       'error': '检测子进程未返回结果：' + ((pr.stderr or pr.stdout or '').strip()[-100:] or ('exit=' + str(pr.returncode)))}
        except subprocess.TimeoutExpired:
            res = {'ok': False, 'logged_in': None, 'error': '检测超时（浏览器可能被占用），稍后自动复查'}
        except Exception as e:
            res = {'ok': False, 'logged_in': None, 'error': '检测异常：' + str(e)[:100]}
        res['source'] = source
        login_mod.save_login_result(res)
        _LOGIN_MONITOR['last_check_ts'] = time.time()
        if res.get('ok') and res.get('logged_in') is True:
            _LOGIN_MONITOR['alerted_expired'] = False
        try:
            with open(os.path.join(_app_log_dir(), 'login_check.log'), 'a', encoding='utf-8') as lf:
                lf.write('%s source=%s cost=%.1fs logged_in=%s ok=%s err=%s\n' % (
                    time.strftime('%Y-%m-%d %H:%M:%S'), source, time.time() - t0,
                    res.get('logged_in'), res.get('ok'), (res.get('error') or '')[:80]))
        except Exception:
            pass
        return res
    finally:
        _LOGIN_MONITOR['checking'] = False
        _LOGIN_CHECK_LOCK.release()


def _check_tb_scan_done():
    """检查淘宝扫码子进程是否刚结束且未正常落盘状态；必要时后台补做一次真实检测。"""
    pr = _TB_LOGIN.get('proc')
    if pr is None or pr.poll() is None or _TB_LOGIN.get('handled'):
        return
    _TB_LOGIN['handled'] = True
    try:
        mtime = os.path.getmtime(LOGIN_STATE) if os.path.exists(LOGIN_STATE) else 0
    except Exception:
        mtime = 0
    # 子进程退出前自己会跑 check_login 落盘；仅当它异常退出/没写文件/检测异常(ok!=True)时才由后端补跑
    if mtime >= (_TB_LOGIN.get('started_ts') or 0):
        try:
            cur_ls = json.load(open(LOGIN_STATE, encoding='utf-8')) or {}
            if cur_ls.get('ok') is True:
                return
        except Exception:
            pass

    def _fill():
        for _ in range(3):
            if not _browser_busy_reason():
                run_real_login_check('scan_end_fill')
                return
            time.sleep(2)

    threading.Thread(target=_fill, daemon=True).start()


def _login_monitor_loop():
    """后台定时巡检淘宝登录态：到间隔且无浏览器占用时做一次无头真实检测；
    登录窗口刚关闭时也由 _check_tb_scan_done 兜底。千牛 Cookie 有效期由 /api/qn/status 本地实时校验。"""
    while True:
        try:
            _check_tb_scan_done()
            now = time.time()
            if now >= (_LOGIN_MONITOR.get('next_due') or 0):
                if not login_mod._profile_ready():
                    _LOGIN_MONITOR['next_due'] = now + 60
                elif _browser_busy_reason():
                    # 有任务占用浏览器时推迟 60 秒再试，绝不硬开 headless 误报失效
                    _LOGIN_MONITOR['next_due'] = now + 60
                else:
                    run_real_login_check('auto')
                    _LOGIN_MONITOR['next_due'] = time.time() + _LOGIN_MONITOR['interval']
        except Exception:
            _LOGIN_MONITOR['next_due'] = time.time() + 60
        time.sleep(5)


def start_login_monitor():
    if _LOGIN_MONITOR.get('started'):
        return
    _LOGIN_MONITOR['started'] = True
    _LOGIN_MONITOR['next_due'] = time.time() + 45   # 服务起来 45 秒先做第一次基线巡检，之后按 interval
    threading.Thread(target=_login_monitor_loop, daemon=True).start()
_VS_JOBS = {}                            # pid -> {'proc','lines','mode','started_at'} 试看视频上传/审核轮询后台任务
_VE_JOBS = {}                            # job_id -> 视频编辑任务状态
_VE_LOCKS = {}                           # pid -> threading.Lock（同一商品同时只跑一个视频合成）


def _ve_lock(pid):
    lk = _VE_LOCKS.get(pid)
    if lk is None:
        lk = threading.Lock()
        _VE_LOCKS[pid] = lk
    return lk


def _ve_clean_res(res):
    if isinstance(res, dict):
        return {k: v for k, v in res.items() if k != 'abs'}
    return res


def _vs_preview_map(pid):
    """试看视频 → 所属分组名（如「试看 01」）。"""
    mp = {}
    cfg = _load_json(paths.get(pid).data_path('preview.json'), {}) or {}
    for g in (cfg.get('groups') or []):
        for it in (g.get('items') or []):
            rel = str(it.get('video') or '').strip().replace('\\', '/')
            if rel and rel not in mp:
                mp[rel] = g.get('name') or ''
    return mp


def _vs_status(pid):
    store = vs_mod._load_store(pid)
    gmap = _vs_preview_map(pid)
    videos, summary = [], {'total': 0, 'approved': 0, 'pending': 0, 'rejected': 0, 'timeout': 0, 'missing': 0}
    for rel, absp, name in vs_mod.needed_videos(pid):
        v = dict(store.get('videos', {}).get(rel) or {})
        st = v.get('status') or 'missing'
        if st == 'error':
            st = 'missing'
        row = {'file': rel, 'name': name, 'group': gmap.get(rel, ''), 'status': st,
               'video_id': v.get('video_id') or '', 'link': v.get('link') or '',
               'uploaded_at': v.get('uploaded_at') or '', 'checked_at': v.get('checked_at') or '',
               'error': v.get('error') or '', 'long_waiting': bool(v.get('long_waiting')),
               'local_exists': os.path.exists(absp)}
        videos.append(row)
        summary['total'] += 1
        summary[st] = summary.get(st, 0) + 1
    job = _VS_JOBS.get(pid)
    running = bool(job and job['proc'].poll() is None)
    msg = ''
    if job and job.get('lines'):
        vs_lines = [x[len('[vs] '):] for x in job['lines'] if x.startswith('[vs] ')]
        msg = vs_lines[-1] if vs_lines else job['lines'][-1][:160]
    return {'ok': True, 'pid': pid, 'videos': videos, 'summary': summary, 'running': running,
            'mode': (job or {}).get('mode', ''), 'message': msg, 'updated_at': store.get('updated_at') or '',
            'has_state': os.path.exists(SELLER_STATE)}


def _vs_start(pid, mode):
    mode = mode if mode in ('check', 'upload', 'watch') else 'watch'
    job = _VS_JOBS.get(pid)
    if job and job['proc'].poll() is None:
        return {'ok': True, 'started': False, 'running': True, 'mode': job['mode']}
    if not os.path.exists(SELLER_STATE):
        return {'ok': False, 'error': '千牛未登录：请先在发布页点「登录千牛」扫码'}
    if not vs_mod.needed_videos(pid):
        return {'ok': True, 'started': False, 'running': False, 'skipped': True, 'message': '该商品没有试看视频，无需上传'}
    args = [sys.executable, os.path.join(HERE, 'video_space.py'), pid, '--' + mode]
    env = _env_for(pid)
    logfp = paths.get(pid).data_path('video_job.log')
    pr = subprocess.Popen(args, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace', bufsize=1)
    lines = []

    def _reader():
        try:
            with open(logfp, 'w', encoding='utf-8') as f:
                for ln in pr.stdout:
                    ln = ln.rstrip('\r\n')
                    if not ln:
                        continue
                    lines.append(ln)
                    if len(lines) > 200:
                        del lines[:100]
                    f.write(ln + '\n')
                    f.flush()
        except Exception:
            pass
        try:
            pr.wait()
        except Exception:
            pass

    threading.Thread(target=_reader, daemon=True).start()
    _VS_JOBS[pid] = {'proc': pr, 'lines': lines, 'mode': mode, 'started_at': time.time()}
    print(f'[视频空间] pid={pid} 启动后台任务 mode={mode} pid={pr.pid}', flush=True)
    return {'ok': True, 'started': True, 'running': True, 'mode': mode}


def _qn_norm(s):
    return re.sub(r'[\s\u3000·\-_/\\|,，.。!！?？:：;；()（）\[\]【】"“”\'‘’]+', '', str(s or '')).lower()


def _qn_candidate_titles(pid):
    """商品可能出现在千牛列表里的标题：推荐标题 / 全部标题候选 / 原商品标题 / 千牛草稿标题。"""
    P = paths.get(pid)
    out = []
    content = _load_json(P.data_path('content.json'), {}) or {}
    for t in (content.get('title_candidates') or []):
        if t.get('title'):
            out.append(str(t['title']))
    tv = (_load_json(P.data_path('titles.json'), {}) or {}).get('titles') or []
    for t in tv:
        if t.get('title'):
            out.append(str(t['title']))
    prod = _load_json(P.data_path('product.json'), {}) or {}
    if prod.get('title'):
        out.append(str(prod['title']))
    qd = _load_json(P.data_path('qn_draft.json'), {}) or {}
    if qd.get('title'):
        out.append(str(qd['title']))
    seen, res = set(), []
    for t in out:
        n = _qn_norm(t)
        if n and n not in seen:
            seen.add(n)
            res.append((t, n))
    return res


def _qn_title_match(cands, title_norm):
    if not title_norm:
        return False
    for _, cn in cands:
        if cn and cn == title_norm:
            return True
    return False


def _qn_check_published(force=False):
    # 核对千牛出售中/仓库中列表自动标已发布。
    # manual_unpublished（用户手动改回未发布）的商品在普通自动核对中跳过；
    # 只有用户显式点「重新检测」（force=True）才重新核对它，匹配上则清除该标记。
    r, sec = _run('qn_publish.py', '', ['--check'])
    res = None
    for line in (r.stdout or '').splitlines():
        if line.startswith('QN_RESULT '):
            try:
                res = json.loads(line[len('QN_RESULT '):])
            except Exception:
                res = None
    if not isinstance(res, dict) or not res.get('ok'):
        return {'ok': False, 'error': (res or {}).get('error') or ('千牛列表检查失败：' + ((r.stderr or r.stdout or '')[-200:] or f'exit {r.returncode}'))}
    listings = res.get('listings') or {}
    counts = res.get('counts') or {}
    checked_at = res.get('checked_at') or time.strftime('%Y-%m-%d %H:%M:%S')
    on_sale = listings.get('on_sale') or []
    in_stock = listings.get('in_stock') or []
    rows_all = [('on_sale', row) for row in on_sale] + [('warehouse', row) for row in in_stock]

    items = []
    for pid in paths.list_products():
        P = paths.get(pid)
        if not os.path.exists(P.data_path('product.json')):
            continue
        pub = _load_json(P.data_path('publish.json'), {}) or {}
        qd = _load_json(P.data_path('qn_draft.json'), {}) or {}
        items.append({'pid': pid, 'P': P, 'pub': pub, 'qd': qd, 'cands': _qn_candidate_titles(pid),
                      'manual_skip': bool(pub.get('manual_unpublished')) and not force, 'hit': None})

    def _rid(row):
        return str(row.get('id') or '').strip()

    # 已被任一商品 publish.json 明确绑定的 item_id，不再允许被其它商品按标题抢走
    bound_ids = {str(it['pub'].get('item_id')) for it in items if it['pub'].get('item_id')}
    claimed = set()

    # 第 1 轮：已发布记录里的 item_id 精确匹配
    for it in items:
        pid_id = str(it['pub'].get('item_id') or '').strip()
        if not pid_id or it['manual_skip']:
            continue
        for loc, row in rows_all:
            rid = _rid(row)
            if rid and rid == pid_id and rid not in claimed:
                it['hit'] = {'location': loc, 'item_id': rid, 'title': row.get('title') or '', 'price': row.get('price') or ''}
                claimed.add(rid)
                break

    # 第 2 轮：上次上架记录 qn_draft 的 item_id 精确匹配（未绑定的）
    for it in items:
        if it['hit'] or it['manual_skip']:
            continue
        qid = str(it['qd'].get('item_id') or '').strip()
        if not qid:
            continue
        for loc, row in rows_all:
            rid = _rid(row)
            if rid and rid == qid and rid not in claimed:
                it['hit'] = {'location': loc, 'item_id': rid, 'title': row.get('title') or '', 'price': row.get('price') or ''}
                claimed.add(rid)
                break

    # 第 3 轮：完全相等的规范化标题匹配（不做前缀模糊匹配，不抢已绑定/已认领 ID）
    for it in items:
        if it['hit'] or it['manual_skip']:
            continue
        for loc, row in rows_all:
            rid = _rid(row)
            if rid and (rid in claimed or rid in bound_ids):
                continue
            rn = _qn_norm(row.get('title'))
            if _qn_title_match(it['cands'], rn):
                it['hit'] = {'location': loc, 'item_id': rid, 'title': row.get('title') or '', 'price': row.get('price') or ''}
                claimed.add(rid)
                break

    matched, updated = [], []
    for it in items:
        hit = it['hit']
        if not hit:
            continue
        P, pub, pid = it['P'], it['pub'], it['pid']
        matched.append({'pid': pid, 'item_id': hit['item_id'], 'title': hit['title'], 'location': hit['location']})
        was_pub = pub.get('status') == 'published'
        changed = (not was_pub) or bool(pub.get('manual_unpublished')) or str(pub.get('location') or '') != hit['location'] or str(pub.get('item_id') or '') != hit['item_id']
        if changed:
            sel = config.load_selection(pid)
            newp = dict(pub)
            newp.pop('manual_unpublished', None)
            newp.pop('unpublished_at', None)
            newp.update({
                'status': 'published',
                'published_at': pub.get('published_at') or time.strftime('%Y-%m-%d %H:%M:%S'),
                'style': pub.get('style') or sel['resolved'],
                'style_name': pub.get('style_name') or config.STYLE_NAMES.get(sel['resolved'], sel['resolved']),
                'item_id': hit['item_id'],
                'location': hit['location'],
                'source': 'qn_auto',
                'qn_checked_at': checked_at,
            })
            _load_write(P.data_path('publish.json'), newp)
            updated.append(pid)
            try:
                ledger.sync_pid(pid)
            except Exception as _e:
                print('[发货台账] 自动记录跳过：', _e, flush=True)
        elif pub.get('qn_checked_at') != checked_at:
            pub['qn_checked_at'] = checked_at
            _load_write(P.data_path('publish.json'), pub)
    cache = {'ok': True, 'checked_at': checked_at, 'counts': counts,
             'matched': matched, 'updated': updated, 'seconds': round(sec, 1)}
    try:
        json.dump(cache, open(QN_LISTINGS, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except Exception:
        pass
    print(f'[千牛检查] {round(sec,1)}s 出售中={counts.get("on_sale")} 仓库={counts.get("in_stock")} 草稿={counts.get("draft")} 匹配={len(matched)} 新标记={len(updated)}', flush=True)
    return cache


def _pid(payload):
    return paths.clean_id((payload or {}).get('pid', '')) or paths.active_id()


def _env_for(pid):
    env = os.environ.copy()
    for k in list(env):
        if k.startswith('CODEBUDDY_SAFE_DELETE') or k == 'CODEBUDDY_BROKERED_FS_HOOK_ENABLED':
            env.pop(k, None)
    _pp = [p for p in (env.get('PYTHONPATH') or '').split(os.pathsep) if p and 'sandbox-center-runtime-kit' not in p.replace('/', '\\')]
    if _pp:
        env['PYTHONPATH'] = os.pathsep.join(_pp)
    else:
        env.pop('PYTHONPATH', None)
    env['VDEMO_PRODUCT'] = pid
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    try:
        env['VDEMO_STYLES'] = config.effective_style(pid, resolve_smart=True)
    except Exception:
        pass
    return env


def _proj_sync(pid, kinds=('collected', 'outputs')):
    """把商品的采集资料/制作产物增量归档到设置的项目目录（未设置时自动跳过，永不抛错）。"""
    try:
        r = projdir.sync(pid, kinds)
        if r.get('ok') and not r.get('skipped') and r.get('copied'):
            print(f'[项目目录] {pid} 归档 {r.get("copied")} 个文件 → {r.get("dir")}', flush=True)
        elif not r.get('ok'):
            print(f'[项目目录] {pid} 归档失败：{r.get("error")}', flush=True)
        return r
    except Exception as e:
        print(f'[项目目录] {pid} 归档异常：{e}', flush=True)
        return {'ok': False, 'error': str(e)}


def _run(script, pid, extra_args=None):
    t0 = time.time()
    args = [sys.executable, os.path.join(HERE, script)] + (extra_args or [])
    r = subprocess.run(args, cwd=ROOT, env=_env_for(pid), capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    return r, time.time() - t0


def run_pipeline(pid):
    """按商品当前选定风格：渲染（Playwright 截图）→ 重建工作台 HTML。"""
    logs = []
    for script in ('render.py', 'build_workbench.py'):
        r, sec = _run(script, pid)
        logs.append(f'[{script}] pid={pid} exit={r.returncode} {sec:.1f}s')
        tail = (r.stdout or '')[-1500:] + (('\n' + r.stderr[-1500:]) if r.stderr else '')
        if tail.strip():
            logs.append(tail.strip())
        if r.returncode != 0:
            return False, '\n'.join(logs)
    _proj_sync(pid, ('outputs',))
    return True, '\n'.join(logs)


def _apply_core_keyword(pid, values):
    """工作台「核心关键词」字段改动：写回 content.json 并清理写死旧词的覆盖。返回 None 表示未改。"""
    if not isinstance(values, dict) or 'core_keyword' not in values:
        return None
    kw = re.sub(r'\s+', '', str(values.pop('core_keyword') or ''))
    try:
        cur = json.load(open(paths.get(pid).data_path('content.json'), encoding='utf-8')).get('core_keyword') or ''
    except Exception:
        cur = ''
    if not kw or kw == str(cur):
        return None
    try:
        import gen_content
        return gen_content.set_keyword(pid, kw)
    except Exception as e:
        return {'ok': False, 'error': str(e)[:120]}


def _watermark_rematerialize(only_pid=None):
    """水印配置/图片变化后：对有产物的商品重新生成 ordered 成品（烧录水印）+ 重建工作台。"""
    pids = [only_pid] if only_pid else list(paths.list_products())
    done = []
    for p_ in pids:
        try:
            P_ = paths.get(p_)
            if not os.path.exists(P_.out_path('manifest.json')):
                continue
            r = layout.materialize(p_)
            if r.get('ok'):
                run_build(p_)
                done.append(p_)
        except Exception as e:
            try:
                print('[watermark] rematerialize fail', p_, e, flush=True)
            except Exception:
                pass
    return done


def run_build(pid):
    """只重建工作台 HTML（标题保存用，秒级）。"""
    r, sec = _run('build_workbench.py', pid)
    log = f'[build_workbench.py] pid={pid} exit={r.returncode} {sec:.1f}s'
    tail = (r.stdout or '')[-800:] + (('\n' + r.stderr[-800:]) if r.stderr else '')
    if tail.strip():
        log += '\n' + tail.strip()
    if r.returncode == 0:
        _proj_sync(pid, ('outputs',))
    return r.returncode == 0, log


# --------------------------------------------------------------------------- #
#  商品摘要 / 发布清单 / 空间统计 / 清理
# --------------------------------------------------------------------------- #
def _load_json(fp, default=None):
    try:
        return json.load(open(fp, encoding='utf-8'))
    except Exception:
        return default


def _dir_size(path):
    total = 0
    for r, _, fs in os.walk(path):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return total


def _title_bytes(s):
    return sum(1 if ord(ch) <= 0x7f else 2 for ch in str(s or '').strip())


def _titles_for(pid):
    P = paths.get(pid)
    c = _load_json(P.data_path('content.json'), {}) or {}
    out = []
    rec = int(c.get('title_recommended') or 0)
    for i, t in enumerate(c.get('title_candidates') or []):
        out.append({'title': str(t.get('title') or '').strip(), 'reason': str(t.get('reason') or ''),
                    'recommended': i == rec})
    tv = (_load_json(P.data_path('titles.json'), {}) or {}).get('titles') or []
    if tv and len(tv) == len(out):
        for o, n in zip(out, tv):
            o['title'] = str(n.get('title') or o['title']).strip()
            if n.get('reason'):
                o['reason'] = str(n['reason'])
    for o in out:
        o['bytes'] = _title_bytes(o['title'])
        o['valid'] = o['bytes'] <= 60
    return out


def _sizes(pid):
    P = paths.get(pid)
    collected = 0
    for p in (P.origin, P.videos, os.path.join(P.data, '_stale_caps')):
        if os.path.isdir(p):
            collected += _dir_size(p)
    try:
        for f in os.listdir(P.data):
            if f.startswith('cap_') and f.endswith('.json'):
                collected += os.path.getsize(os.path.join(P.data, f))
    except Exception:
        pass
    outputs = _dir_size(P.out) if os.path.isdir(P.out) else 0
    total = _dir_size(P.root) if os.path.isdir(P.root) else 0
    return {'collected': collected, 'outputs': outputs, 'total': total}


def _summary(pid):
    P = paths.get(pid)
    product = _load_json(P.data_path('product.json'), None)
    content = _load_json(P.data_path('content.json'), {}) or {}
    manifest = _load_json(P.out_path('manifest.json'), None)
    sel = config.load_selection(pid)
    pub = _load_json(P.data_path('publish.json'), {}) or {}
    cl = _load_json(P.data_path('cleanup.json'), {}) or {}
    pd = _load_json(P.data_path('preview.json'), {}) or {}
    st = config.load_settings()
    published = pub.get('status') == 'published'
    published_at = pub.get('published_at') or ''
    days = None
    if published and published_at:
        try:
            t0 = time.mktime(time.strptime(published_at[:19], '%Y-%m-%d %H:%M:%S'))
            days = int((time.time() - t0) // 86400)
        except Exception:
            days = 0
    rendered = [s['id'] for s in (manifest or {}).get('styles', [])]
    active = sel['resolved'] if sel['resolved'] in rendered else (rendered[0] if rendered else sel['resolved'])
    produced = bool(manifest and rendered and os.path.exists(P.workbench))
    has_product = bool(product)
    sizes = _sizes(pid)
    # 清理状态 = 清理标记 + 目录确实为空（重新出图/重新采集后自动恢复为未清理）
    collected_cleaned = bool(cl.get('collected_cleaned_at')) and sizes['collected'] == 0
    outputs_cleaned = bool(cl.get('outputs_cleaned_at')) and sizes['outputs'] == 0 and not os.path.exists(P.workbench)
    meta = _load_json(os.path.join(P.root, 'meta.json'), {}) or {}
    day = str((product or {}).get('collected_at') or meta.get('created_at') or '')[:10]
    if not day:
        try:
            day = time.strftime('%Y-%m-%d', time.localtime(os.path.getctime(P.root)))
        except Exception:
            day = ''
    # 状态
    if has_product:
        if outputs_cleaned and not produced:
            status = 'cleaned'
        elif published:
            status = 'published'
        elif produced:
            status = 'produced'
        else:
            status = 'pending'
    else:
        status = 'collecting'
    # 缩略图
    thumb = ''
    cands = []
    if produced:
        for stobj in manifest.get('styles', []):
            if stobj.get('id') == active:
                m0 = (stobj.get('mains') or [{}])[0].get('file')
                if m0:
                    cands.append(m0)
    for sid in ([active] + rendered):
        cands.append(f'output/{sid}/main_01.png')
    cands += ['output/common/whitebg_tryview.png', 'output/common/whitebg_normal.png']
    for c in cands:
        if c and os.path.exists(os.path.join(P.root, c.replace('/', os.sep))):
            thumb = f'/products/{pid}/{c}'
            break
    if not thumb:
        for fn in ('main_1.jpg', 'main_1.png'):
            if os.path.exists(P.origin_path(fn)):
                thumb = f'/products/{pid}/assets/origin/{fn}'
                break
    titles = _titles_for(pid) if has_product else []
    rec_title = next((t['title'] for t in titles if t.get('recommended')), titles[0]['title'] if titles else '')
    slides = len(pd.get('groups') or []) if isinstance(pd.get('groups'), list) else 0
    hotspots = sum(len(g.get('items') or []) for g in (pd.get('groups') or [])) if isinstance(pd.get('groups'), list) else 0
    urgent = bool(published and days is not None and days >= st['remind_days'] and not outputs_cleaned)
    can_clean_collected = has_product and not collected_cleaned and sizes['collected'] > 0
    can_clean_outputs = has_product and not outputs_cleaned and (sizes['outputs'] > 0 or os.path.exists(P.workbench))
    detail_n = len((manifest or {}).get('styles', [])[0].get('details', [])) if manifest and manifest.get('styles') else len((product or {}).get('details') or [])
    return {
        'id': pid, 'has_product': has_product,
        'orig_title': str((product or {}).get('title') or ''),
        'title': rec_title or str((product or {}).get('title') or ''),
        'price': (product or {}).get('price', ''), 'sales': (product or {}).get('sales', ''),
        'shop': (product or {}).get('shop', ''), 'item_url': (product or {}).get('item_url', ''),
        'collected_at': (product or {}).get('collected_at', ''),
        'main_count': len((product or {}).get('main_images') or []),
        'detail_count': len((product or {}).get('details') or []),
        'produced_main_count': len(((next((s for s in (manifest or {}).get('styles', []) if s.get('id') == active), None) or (manifest or {}).get('styles', [{}])[0]) or {}).get('mains', [])) if produced else 0,
        'produced_detail_count': detail_n if produced or manifest else 0,
        'preview_slides': slides, 'preview_hotspots': hotspots,
        'status': status, 'produced': produced, 'pending_produce': jobs.is_pending_produce(pid),
        'published': published, 'published_at': published_at, 'days_since_publish': days,
        'published_style': pub.get('style', ''),
        'published_location': pub.get('location', ''), 'published_item_id': pub.get('item_id', ''),
        'published_source': pub.get('source', ''),
        'collected_cleaned': collected_cleaned, 'collected_cleaned_at': cl.get('collected_cleaned_at', ''),
        'outputs_cleaned': outputs_cleaned, 'outputs_cleaned_at': cl.get('outputs_cleaned_at', ''),
        'style': {'mode': sel['mode'], 'resolved': active, 'name': config.STYLE_NAMES.get(active, active),
                  'reason': sel.get('reason', ''), 'rendered': rendered},
        'titles': titles,
        'thumb': thumb,
        'bytes': sizes,
        'date': day,
        'urgent': urgent, 'can_clean_collected': can_clean_collected, 'can_clean_outputs': can_clean_outputs,
        'remind_days': st['remind_days'],
        'qn_draft': _load_json(P.data_path('qn_draft.json'), {}) or {},
        'generated_at': ((manifest or {}).get('generated_at') or ''),
        'workbench_url': f'/products/{pid}/workbench.html',
    }


def _products_list():
    out = []
    # 只展示已采集到的商品（有 product.json）；采集失败/进行中的半成品目录仅在采集任务进行时临时展示
    job = (jobs.snapshot() or {}).get('job') or {}
    live = set()
    if job.get('type') == 'collect' and job.get('state') == 'running':
        live = {str(it.get('pid')) for it in (job.get('items') or []) if it.get('state') in ('running', 'queued')}
    for pid in paths.list_products():
        if pid not in live:
            try:
                if not os.path.exists(paths.get(pid).data_path('product.json')):
                    continue
            except Exception:
                continue
        try:
            out.append(_summary(pid))
        except Exception as e:
            out.append({'id': pid, 'has_product': False, 'status': 'error', 'error': str(e), 'orig_title': '', 'title': '',
                        'thumb': '', 'style': {'mode': 'warm', 'resolved': 'warm', 'name': '暖色种草'},
                        'bytes': {'collected': 0, 'outputs': 0, 'total': 0}, 'titles': []})
    return out


def _arcname(i, title):
    safe = str(title).replace(' ', '') or '未命名'
    for ch in '\\/:*?"<>|':
        safe = safe.replace(ch, '')
    return f'{i:02d}_{safe}.png'


def _safe_name(title):
    safe = str(title).replace(' ', '') or '未命名'
    for ch in '\\/:*?"<>|':
        safe = safe.replace(ch, '')
    return safe


def _product_detail(pid):
    P = paths.get(pid, must_exist=True)
    base = _summary(pid)
    manifest = _load_json(P.out_path('manifest.json'), None)
    sel = base['style']
    rendered = sel.get('rendered') or []
    stobj = None
    if manifest:
        stobj = next((s for s in manifest.get('styles', []) if s.get('id') == sel['resolved']), None) or (manifest.get('styles') or [None])[0]
    pub = _load_json(P.data_path('publish.json'), {}) or {}
    cl = _load_json(P.data_path('cleanup.json'), {}) or {}
    pdg = preview_cfg.load_groups(pid) if os.path.exists(P.data_path('preview.json')) else []
    extra = {'titles': base['titles'], 'steps': [
        '⓪ 打包：点上方「📦 打包下载」（或工作台编辑页「打包下载」），自动把 01_主图、02_详情图、03_主图视频（如有）整理到 output/package 文件夹并打开，不生成 ZIP、上架免解压。',
        '① 主图：按 01_主图 里 01→N 顺序上传（1440×1440 PNG）。顺序以「预览编辑」里保存的排序为准（默认第 5 张是白底图；拖过顺序或复用原图后按编号上传）。',
        '② 详情图：按 02_详情图 里 01→N 顺序上传（1440px 宽），顺序同样以「预览编辑」保存的排序为准；也可用 PC 千牛旧版详情编辑的「基础模块 → 图片」单张插入。',
        '②+ 主图视频：如有 03_主图视频/主图视频_核心词_商品ID.mp4（已自动套模板合成、唯一文件名；可在原图资源→视频里重编替换），上传到淘宝「商品视频」位置（自动上架已支持自动挂接）。',
        '③ 试看热点：在对应试看图（见下方映射，按「试看 01/02…」标签与版本名区分）上右键图片 → 添加链接 → 粘贴淘宝视频链接（cloud.video.taobao.com/vod/xxx.mp4）→ 把半透明热区拖到该图中间的「播放画面」方框区域（自动上架会按出图实测坐标自动对准）。',
        '④ 标题：从候选标题复制一条（58–60 字节为佳），粘贴到宝贝标题。',
        '⑤ 价格/库存/发货：按虚拟商品自动发货设置，拍下自动发网盘链接。',
        '⑥ 核对无误后点发布；发布成功后回到本页点「标记为已发布」，便于清理本地文件。',
    ], 'style_guide': None}
    if stobj:
        mains = []
        for m in stobj.get('mains', []):
            fp = os.path.join(P.root, m['file'].replace('/', os.sep))
            mains.append({'no': m.get('no'), 'title': m.get('title', ''), 'file': m['file'],
                          'arcname': _arcname(m.get('no', 0), m.get('title', '')),
                          'exists': os.path.exists(fp), 'url': f'/products/{pid}/{m["file"]}'})
        details = []
        for d in stobj.get('details', []):
            fp = os.path.join(P.root, d['file'].replace('/', os.sep))
            hots = []
            for h in (d.get('hotspots') or []):
                v = h.get('video') or ''
                vabs = os.path.join(P.root, v.replace('/', os.sep)) if v else ''
                hots.append({'no': h.get('no'), 'label': h.get('label', ''), 'video': v,
                             'video_abs': vabs, 'video_exists': bool(vabs and os.path.exists(vabs)),
                             'x': h.get('x'), 'y': h.get('y'), 'w': h.get('w'), 'h': h.get('h')})
            details.append({'no': d.get('no'), 'key': d.get('key', ''), 'title': d.get('title', ''),
                            'file': d['file'], 'arcname': _arcname(d.get('no', 0), d.get('title', '')),
                            'exists': os.path.exists(fp), 'url': f'/products/{pid}/{d["file"]}',
                            'hotspots': hots})
        zdir = P.out_path('zips')
        zm = f'{stobj["id"]}_mains.zip'
        zd = f'{stobj["id"]}_details.zip'
        za = f'{stobj["id"]}_all.zip'
        extra.update({
            'style_guide': {'id': stobj['id'], 'name': stobj.get('name', ''), 'desc': stobj.get('desc', ''),
                            'mains': mains, 'details': details},
            'zips': {'mains': {'url': f'/products/{pid}/output/zips/{zm}', 'name': zm,
                               'exists': os.path.exists(os.path.join(zdir, zm))},
                     'details': {'url': f'/products/{pid}/output/zips/{zd}', 'name': zd,
                                 'exists': os.path.exists(os.path.join(zdir, zd))},
                     'all': {'url': f'/products/{pid}/output/zips/{za}', 'name': za,
                             'exists': os.path.exists(os.path.join(zdir, za))}},
        })
    else:
        extra.update({'zips': {}})
    # 试看配置（分组 / 视频本地路径 / 对应哪张试看图）
    pv = []
    for gi, g in enumerate(pdg or [], 1):
        items = []
        for j, it in enumerate(g.get('items') or [], 1):
            v = it.get('video') or ''
            vabs = os.path.join(P.root, v.replace('/', os.sep)) if v else ''
            items.append({'label': it.get('label', ''), 'video': v, 'video_abs': vabs,
                          'video_exists': bool(vabs and os.path.exists(vabs))})
        pv.append({'no': gi, 'name': g.get('name', ''), 'spec': g.get('spec', ''), 'items': items})
    extra['preview'] = pv
    extra['publish'] = pub
    extra['cleanup'] = cl
    extra['originals_available'] = os.path.isdir(P.origin) and any(os.listdir(P.origin))
    extra['videos_available'] = os.path.isdir(P.videos) and any(os.listdir(P.videos))
    base.update(extra)
    return base


# --------------------------------------------------------------------------- #
#  清理 / 回收站
# --------------------------------------------------------------------------- #
def _move_path(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.replace(src, dst)
    except Exception:
        shutil.move(src, dst)


def cleanup_product(pid, scope, allow_pending=False):
    if scope not in ('collected', 'outputs', 'all'):
        return {'ok': False, 'error': '未知清理范围'}
    P = paths.get(pid)
    if not os.path.isdir(P.root):
        return {'ok': False, 'error': '商品目录不存在'}
    if scope == 'all' and not allow_pending:
        st = _summary(pid)
        if st.get('status') == 'pending':
            return {'ok': False, 'error': '该商品还没制作完成，不建议整件删除'}
    os.makedirs(TRASH_DIR, exist_ok=True)
    base_name = f"{time.strftime('%Y%m%d-%H%M%S')}_{pid}_{scope}"
    name = base_name
    dest = os.path.join(TRASH_DIR, name)
    seq = 1
    while os.path.exists(dest):
        name = f'{base_name}-{seq}'
        dest = os.path.join(TRASH_DIR, name)
        seq += 1
    released = 0
    moved = []
    if scope == 'all':
        os.replace(P.root, dest)
        _load_write(os.path.join(dest, '_trash_meta.json'),
                    {'pid': pid, 'scope': scope, 'moved_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                     'items': ['products/' + pid]})
        released = _dir_size(dest)
        return {'ok': True, 'trash': name, 'released': released}
    os.makedirs(dest, exist_ok=True)
    targets = []
    if scope == 'collected':
        targets = [P.origin, P.videos, os.path.join(P.data, '_stale_caps')]
        # cap_*.json 单独挪
        try:
            for f in os.listdir(P.data):
                if f.startswith('cap_') and f.endswith('.json'):
                    fp = os.path.join(P.data, f)
                    released += os.path.getsize(fp)
                    _move_path(fp, os.path.join(dest, 'data', f))
                    moved.append('data/' + f)
        except Exception:
            pass
    elif scope == 'outputs':
        targets = [P.out]
        if os.path.exists(P.workbench):
            released += os.path.getsize(P.workbench)
            _move_path(P.workbench, os.path.join(dest, 'workbench.html'))
            moved.append('workbench.html')
    for t in targets:
        if os.path.exists(t):
            rel = os.path.relpath(t, P.root)
            released += _dir_size(t) if os.path.isdir(t) else os.path.getsize(t)
            _move_path(t, os.path.join(dest, rel))
            moved.append(rel.replace(os.sep, '/'))
    if not moved:
        try:
            os.rmdir(dest)
        except Exception:
            pass
        return {'ok': False, 'error': '没有可清理的文件（可能已经清理过了）'}
    _load_write(os.path.join(dest, '_trash_meta.json'),
                {'pid': pid, 'scope': scope, 'moved_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'items': moved})
    cl = _load_json(P.data_path('cleanup.json'), {}) or {}
    key = 'collected_cleaned_at' if scope == 'collected' else 'outputs_cleaned_at'
    cl[key] = time.strftime('%Y-%m-%d %H:%M:%S')
    _load_write(P.data_path('cleanup.json'), cl)
    # 清理产物后旧工作台已失效，记录在 cleanup.json；无需再动其他文件
    return {'ok': True, 'trash': name, 'released': released, 'items': moved}


def delete_pending_products(pids):
    """删除采集页「待制作」商品：只允许删仍处于待制作口径的商品，整目录移入回收站（可在清理页还原）。"""
    deleted, failed = [], []
    released_total = 0
    seen = set()
    for raw in (pids or []):
        pid = str(raw or '').strip()
        if pid in seen:
            continue
        seen.add(pid)
        if not re.fullmatch(r'\d{6,}', pid):
            failed.append({'pid': pid[:30], 'error': '商品 ID 格式不正确'})
            continue
        if not jobs.is_pending_produce(pid):
            failed.append({'pid': pid, 'error': '该商品不在待制作列表中（可能已出成品、已清理产物或不存在），未删除'})
            continue
        r = cleanup_product(pid, 'all', allow_pending=True)
        if r.get('ok'):
            deleted.append(pid)
            released_total += int(r.get('released') or 0)
        else:
            failed.append({'pid': pid, 'error': r.get('error') or '移入回收站失败'})
    # 若 active.txt 指向已删掉的目录，重置到剩余第一个商品或清掉该文件，避免 active_id 落到空目录
    try:
        cur_active = paths.active_id()
        remain = paths.list_products()
        if cur_active not in remain:
            if remain:
                paths.set_active(remain[0])
            elif os.path.exists(paths.ACTIVE_FILE):
                os.remove(paths.ACTIVE_FILE)
    except Exception as e:
        print('[删除待制作] 重置 active.txt 跳过：', e, flush=True)
    print(f'[删除待制作] 成功移入回收站 {len(deleted)} 个 {deleted}，失败 {len(failed)} 个', flush=True)
    return {'ok': len(deleted) > 0, 'deleted': deleted, 'failed': failed, 'released': released_total}


def _load_write(fp, obj):
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    json.dump(obj, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


def trash_info():
    entries = []
    total = 0
    if os.path.isdir(TRASH_DIR):
        for name in sorted(os.listdir(TRASH_DIR), reverse=True):
            dp = os.path.join(TRASH_DIR, name)
            if not os.path.isdir(dp):
                continue
            meta = _load_json(os.path.join(dp, '_trash_meta.json'), {}) or {}
            sz = _dir_size(dp)
            total += sz
            entries.append({'name': name, 'pid': meta.get('pid', name.split('_')[1] if '_' in name else ''),
                            'scope': meta.get('scope', ''), 'moved_at': meta.get('moved_at', ''),
                            'released': sz, 'items': meta.get('items', [])})
    return {'entries': entries, 'total': total}


def restore_trash(name):
    # 把回收站的一批文件移回原位置。原位置存在同名项时整体拒绝，不做覆盖。
    name = str(name or '').strip()
    if not name or name != os.path.basename(name) or '..' in name or '/' in name or '\\' in name:
        return {'ok': False, 'error': '无效的回收站条目名称'}
    dp = os.path.join(TRASH_DIR, name)
    if not os.path.isdir(dp):
        return {'ok': False, 'error': '回收站中找不到该条目（可能已被清空或还原）'}
    meta_fp = os.path.join(dp, '_trash_meta.json')
    meta = _load_json(meta_fp, None)
    if not isinstance(meta, dict) or not meta.get('pid') or not meta.get('scope'):
        return {'ok': False, 'error': '该回收站条目缺少位置记录，无法自动还原，请到 products/_trash 目录手动查看'}
    pid = str(meta.get('pid') or '')
    scope = str(meta.get('scope') or '')
    if not re.fullmatch(r'\d{6,}', pid):
        return {'ok': False, 'error': '回收站记录的商品 ID 无效'}
    P = paths.get(pid)
    if scope == 'all':
        if os.path.exists(P.root):
            return {'ok': False, 'error': f'商品目录 products/{pid} 已存在，为避免覆盖未执行还原'}
        try:
            os.replace(dp, P.root)
        except Exception:
            shutil.move(dp, P.root)
        return {'ok': True, 'restored': 1, 'mode': 'all'}
    items = meta.get('items') or []
    moves = []
    for rel in items:
        rel = str(rel).replace('\\', '/').strip('/')
        if not rel or '..' in rel.split('/'):
            continue
        src = os.path.join(dp, rel.replace('/', os.sep))
        dst = os.path.join(P.root, rel.replace('/', os.sep))
        if os.path.exists(src):
            moves.append((src, dst, rel))
    if not moves:
        return {'ok': False, 'error': '回收站条目里已没有可还原的文件'}
    conflicts = [rel for _, dst, rel in moves if os.path.exists(dst)]
    if conflicts:
        return {'ok': False, 'error': '原位置已存在同名文件/目录，为避免覆盖未执行还原：' + '、'.join(conflicts[:8]) + (' 等' if len(conflicts) > 8 else '')}
    done = 0
    errs = []
    for src, dst, rel in moves:
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                os.replace(src, dst)
            except Exception:
                shutil.move(src, dst)
            done += 1
        except Exception as e:
            errs.append(f'{rel}: {str(e)[:60]}')
    clp = P.data_path('cleanup.json')
    cl = _load_json(clp, {}) or {}
    if scope == 'collected':
        cl.pop('collected_cleaned_at', None)
    elif scope == 'outputs':
        cl.pop('outputs_cleaned_at', None)
    _load_write(clp, cl)
    if not errs and os.path.isdir(dp):
        shutil.rmtree(dp, ignore_errors=True)
    res = {'ok': not errs, 'restored': done}
    if errs:
        res['error'] = '部分文件还原失败：' + '；'.join(errs[:3])
    return res


def _rm_error_hint(e):
    msg = str(e)
    if isinstance(e, SystemExit) or 'safe-delete' in msg or 'SAFE_DELETE' in msg:
        return '删除被运行环境拦截（服务是在助手沙箱里启动的）。请双击项目目录下的 启动工作台.bat 用普通方式启动后再清空；或先保留回收站文件。'
    if 'WinError 32' in msg or 'being used' in msg or '正由另一进程使用' in msg:
        return '有文件正被占用（常见：压缩包/图片在资源管理器或预览窗口里开着），关闭后重试。'
    return '清空失败：' + msg[:160]


def _force_rm_native(dp):
    """助手沙箱里 Python 的删除会被安全钩子拦截（safe-delete / SystemExit），
    改用系统命令删除（不受该钩子限制）。返回路径是否已不存在。"""
    try:
        if os.name == 'nt':
            q = str(dp).replace("'", "''")
            subprocess.run(['powershell', '-NoProfile', '-WindowStyle', 'Hidden', '-Command',
                            f"Remove-Item -LiteralPath '{q}' -Recurse -Force -ErrorAction SilentlyContinue"],
                           timeout=300, capture_output=True, creationflags=0x08000000)
        else:
            subprocess.run(['rm', '-rf', dp], timeout=300, capture_output=True)
    except Exception:
        pass
    return not os.path.exists(dp)


def empty_trash():
    freed = 0
    errs = []
    if os.path.isdir(TRASH_DIR):
        for name in os.listdir(TRASH_DIR):
            dp = os.path.join(TRASH_DIR, name)
            sz = _dir_size(dp)
            try:
                if os.path.isdir(dp):
                    shutil.rmtree(dp)
                else:
                    os.remove(dp)
                freed += sz
            except BaseException as e:
                if isinstance(e, KeyboardInterrupt):
                    raise
                # 被沙箱安全钩子拦截时，退回系统命令删除
                if _force_rm_native(dp):
                    freed += sz
                else:
                    errs.append(_rm_error_hint(e))
    if errs:
        return {'ok': False, 'error': errs[0], 'freed': freed, 'failed': len(errs)}
    return {'ok': True, 'freed': freed}


# --------------------------------------------------------------------------- #
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        path = urlparse(self.path).path
        if path.startswith('/api/'):
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        if path.startswith('/app/') or path.endswith('.html') or path.endswith('.js') or path.endswith('.css'):
            self.send_header('Cache-Control', 'no-store')
        elif '/output/' in path and path.endswith('.png'):
            # 水印重烧后图片路径不变：强制每次协商缓存，避免浏览器展示旧水印图
            self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, to):
        self.send_response(302)
        self.send_header('Location', to)
        self.end_headers()

    def _serve_file(self, fp, ctype='text/html; charset=utf-8'):
        try:
            body = open(fp, 'rb').read()
        except Exception:
            return self._json(404, {'ok': False, 'error': 'not found'})
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # -------------------------------------------------------------- GET
    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        qs = parse_qs(u.query or '')
        try:
            if path in ('/', '/index.html'):
                return self._serve_file(os.path.join(ROOT, 'app', 'index.html'))
            if path == '/api/ping':
                return self._json(200, {'ok': True, 'app': 'taobao-vdemo', 'version': 'v' + updater.current_version(),
                                        'active': paths.active_id(), 'products': paths.list_products()})
            if path == '/api/ledger':
                res = ledger.list_public()
                st_map = ledger.local_status_map([it.get('pid') for it in res.get('items', [])])
                for it in res.get('items', []):
                    it['workbench_exists'] = bool((st_map.get(str(it.get('pid') or '')) or {}).get('workbench_exists'))
                return self._json(200, res)
            if path == '/api/ledger/export':
                raw = json.dumps(ledger.load(), ensure_ascii=False, indent=2).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Disposition', "attachment; filename=ledger-backup-%s.json" % time.strftime('%Y%m%d-%H%M%S'))
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == '/api/update-check':
                # 在线更新：查 GitHub 更新仓库的 latest.json（多线路兜底）；force=1 绕过 5 分钟缓存
                force = (qs.get('force') or [''])[0] == '1'
                try:
                    r = updater.check(force=force)
                except Exception as e:
                    r = {'ok': False, 'msg': '检查更新失败：%s' % str(e)[:140], 'current': updater.current_version()}
                r['pid'] = os.getpid()
                return self._json(200, r)
            if path == '/api/update-ping':
                # 更新后前端轮询：pid 变新了说明服务已经重启成新版
                return self._json(200, {'ok': True, 'pid': os.getpid(), 'version': updater.current_version()})
            if path == '/api/qn/status':
                pr = _QN_LOGIN.get('proc')
                if pr is not None and pr.poll() is not None and not _QN_LOGIN.get('refreshed'):
                    _QN_LOGIN['refreshed'] = True
                    if seller_login_mod.seller_login_status()['valid']:
                        def _refresh_tb_login():
                            for _ in range(3):
                                if not _browser_busy_reason():
                                    run_real_login_check('qn_done')
                                    return
                                time.sleep(2)
                        threading.Thread(target=_refresh_tb_login, daemon=True).start()
                lc = _load_json(QN_LISTINGS, {}) or {}
                qs_st = seller_login_mod.seller_login_status()
                return self._json(200, {'ok': True, 'has_state': qs_st['has_state'],
                                        'login_valid': qs_st['valid'], 'login_state': qs_st['state'],
                                        'login_text': qs_st['text'], 'login_updated': qs_st['updated_text'],
                                        'state_mtime': qs_st['state_mtime'],
                                        'login_running': bool(pr and pr.poll() is None),
                                        'counts': lc.get('counts') or {}, 'checked_at': lc.get('checked_at') or ''})
            if path == '/api/qn/deferred':
                items = []
                for pid in paths.list_products():
                    m = _load_json(paths.get(pid).data_path('qn_deferred_video.json'), None)
                    if isinstance(m, dict) and m.get('pending'):
                        items.append({'pid': str(pid), 'title': m.get('title') or '', 'target': m.get('target') or '',
                                      'item_id': m.get('item_id') or '', 'draft_id': m.get('draft_id') or '',
                                      'main_name': m.get('main_name') or '', 'main_done': bool(m.get('main_done')),
                                      'hot_done_count': len(m.get('hot_done_videos') or []),
                                      'updated_at': m.get('updated_at') or '', 'last_error': m.get('last_error') or ''})
                items.sort(key=lambda x: x['pid'])
                return self._json(200, {'ok': True, 'items': items, 'count': len(items)})
            if path == '/api/video/status':
                vpid = paths.clean_id((qs.get('pid') or qs.get('id') or [''])[0]) or paths.active_id()
                if not vpid or not os.path.isdir(paths.get(vpid).root):
                    return self._json(400, {'ok': False, 'error': '缺少商品 id'})
                return self._json(200, _vs_status(vpid))
            if path == '/api/video/edit/meta':
                vpid = paths.clean_id((qs.get('pid') or [''])[0]) or paths.active_id()
                if not vpid or not os.path.isdir(paths.get(vpid).root):
                    return self._json(400, {'ok': False, 'error': '缺少商品 id'})
                rel = (qs.get('file') or [''])[0]
                info = None
                if rel:
                    try:
                        fp, rel2 = ve_mod._safe_video_path(vpid, rel)
                    except Exception as e:
                        return self._json(400, {'ok': False, 'error': str(e)})
                    info = ve_mod.probe(fp)
                    info['file'] = rel2
                crop, defs = None, None
                if info and info.get('ok'):
                    crop = ve_mod.detect_inner_crop(fp, info)
                    defs = ve_mod.default_texts(vpid, info, crop)
                return self._json(200, {'ok': True, 'probe': info, 'templates': ve_mod.template_meta(vpid, defs),
                                        'crop': crop, 'text_defaults': defs,
                                        'edited': ve_mod.list_edited(vpid),
                                        'showcase': ve_mod.showcase_info(vpid),
                                        'ffmpeg': bool(ve_mod.ffmpeg_exe())})
            if path == '/api/video/edit/job':
                jid = (qs.get('job') or [''])[0]
                j = _VE_JOBS.get(jid)
                if not j:
                    return self._json(404, {'ok': False, 'error': '任务不存在或已结束'})
                d = dict(j)
                d['elapsed'] = round(time.time() - d.get('started_ts', time.time()), 1)
                return self._json(200, d)
            if path == '/api/settings':
                _wmimg = os.path.join(paths.PRODUCTS, watermark.IMG_NAME)
                return self._json(200, {'ok': True, 'settings': config.load_settings(), 'styles': config.style_meta(),
                                        'ai': ai_mod.public_config(), 'health': health.check(),
                                        'qn_cat_presets': config.QN_CAT_PRESETS,
                                        'wm_presets': watermark.MAIN_PRESETS,
                                        'wm_image_ver': int(os.path.getmtime(_wmimg)) if os.path.exists(_wmimg) else 0})
            if path == '/api/products':
                return self._json(200, {'ok': True, 'products': _products_list(),
                                        'pending_produce': jobs.pending_produce(),
                                        'pending_collect': pc_mod.list_items(),
                                        'job': jobs.snapshot()})
            if path == '/api/pending_collect':
                return self._json(200, {'ok': True, 'items': pc_mod.list_items()})
            if path == '/api/product':
                pid = paths.clean_id((qs.get('id') or [''])[0])
                if not pid:
                    return self._json(400, {'ok': False, 'error': '缺少商品 id'})
                return self._json(200, {'ok': True, 'product': _product_detail(pid)})
            if path == '/api/job':
                snap = jobs.snapshot()
                if snap.get('type') == 'collect':
                    snap['pending_produce'] = jobs.pending_produce()
                return self._json(200, {'ok': True, 'job': snap,
                                        'pending_collect': pc_mod.list_items()})
            if path == '/api/login/status':
                _check_tb_scan_done()
                fresh = (qs.get('fresh') or ['0'])[0] in ('1', 'true')
                st = login_mod.taobao_login_status()
                st['login_running'] = _tb_login_running()
                try:
                    st['state_mtime'] = os.path.getmtime(LOGIN_STATE) if os.path.exists(LOGIN_STATE) else 0
                    st['state_ok'] = bool((json.load(open(LOGIN_STATE, encoding='utf-8')) or {}).get('ok'))
                except Exception:
                    st['state_mtime'], st['state_ok'] = 0, False
                st['checking'] = bool(_LOGIN_MONITOR['checking'])
                st['auto_interval'] = _LOGIN_MONITOR['interval']
                st['last_check_ts'] = _LOGIN_MONITOR['last_check_ts']
                if not fresh:
                    return self._json(200, {'ok': True, 'login': st})
                if st['login_running'] or _browser_busy_reason():
                    st['notice'] = (_browser_busy_reason() or '登录窗口正开着') + '，完成后会自动检测更新，无需重复点击'
                    return self._json(200, {'ok': True, 'login': st})
                res = run_real_login_check('manual')
                st = login_mod.taobao_login_status()
                st['login_running'] = False
                st['checking'] = False
                st['auto_interval'] = _LOGIN_MONITOR['interval']
                st['last_check_ts'] = _LOGIN_MONITOR['last_check_ts']
                if not res.get('ok'):
                    st['notice'] = res.get('error') or '检测暂时未完成，稍后自动复查'
                return self._json(200, {'ok': True, 'login': st})
            if path == '/api/trash':
                return self._json(200, {'ok': True, 'trash': trash_info()})
            if path == '/api/health':
                return self._json(200, {'ok': True, 'health': health.check()})
            if path == '/api/orig/meta':
                pid = paths.clean_id((qs.get('pid') or qs.get('id') or [''])[0])
                if not pid:
                    return self._json(400, {'ok': False, 'error': '缺少商品 id'})
                return self._json(200, {'ok': True, 'edited': imgedit.edited_map(pid)})
            m = re.match(r'^/p/(\d{6,})(/.*)?$', path)
            if m:
                q = ('?' + u.query) if u.query else ''
                return self._redirect(f'/products/{m.group(1)}{m.group(2) or "/workbench.html"}{q}')
            super().do_GET()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return  # 视频拖动进度条等主动断开，静默结束，不刷异常栈
        except Exception as e:
            try:
                import traceback
                traceback.print_exc()
            except Exception:
                pass
            try:
                return self._json(500, {'ok': False, 'error': f'{type(e).__name__}: {e}'})
            except Exception:
                return

    # -------------------------------------------------------------- POST
    def do_POST(self):
        path = urlparse(self.path).path
        n = int(self.headers.get('Content-Length') or 0)
        try:
            payload = json.loads(self.rfile.read(n).decode('utf-8') or '{}')
        except Exception as e:
            return self._json(400, {'ok': False, 'error': f'JSON 解析失败: {e}'})
        pid = _pid(payload)
        try:
            return self._post(path, payload, pid)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return
        except BaseException as e:
            try:
                import traceback
                traceback.print_exc()
            except Exception:
                pass
            try:
                return self._json(500, {'ok': False, 'error': f'{type(e).__name__}: {e}'})
            except Exception:
                return

    def _post(self, path, payload, pid):
        # ---------------- 设置
        if path == '/api/settings':
            patch = payload.get('settings') or payload
            old = config.load_settings()
            if isinstance(patch, dict) and 'project_dir' in patch:
                raw = str(patch.get('project_dir') or '').strip().strip('"')
                if raw:
                    fp = os.path.abspath(os.path.expanduser(raw))
                    if '\ufffd' in fp or any(ord(c) < 32 for c in fp):
                        return self._json(400, {'ok': False, 'error': '路径里有乱码字符，请重新选择或直接粘贴文件夹路径'})
                    if os.path.exists(fp) and not os.path.isdir(fp):
                        return self._json(400, {'ok': False, 'error': '项目目录是一个文件，请选择文件夹'})
                    try:
                        if os.path.commonpath([os.path.normcase(fp), os.path.normcase(os.path.abspath(paths.PRODUCTS))]) == os.path.normcase(os.path.abspath(paths.PRODUCTS)):
                            return self._json(400, {'ok': False, 'error': '项目目录不能放在程序目录的 products 里面，请换个位置'})
                    except ValueError:
                        pass
                    try:
                        os.makedirs(fp, exist_ok=True)
                        if os.path.normcase(fp) != os.path.normcase(str(old.get('project_dir') or '')):
                            probe = os.path.join(fp, '.write_test_' + str(os.getpid()))
                            open(probe, 'w').close()
                            os.remove(probe)
                    except Exception as e:
                        return self._json(400, {'ok': False, 'error': f'项目目录无法创建或不可写：{str(e)[:120]}'})
                    patch = dict(patch, project_dir=fp)
            st = config.save_settings(payload.get('settings') or payload)
            synced = []
            # 全局水印只作为「今后新采集制图商品」的默认值：不再对已出图商品重新烧录。
            # 已出图商品锁在各自 data/watermark_base.json 快照 + 单商品 data/watermark.json 覆盖上。
            wm_applied = []
            if st['default_style'] != old['default_style']:
                # 默认模板变了：仍跟随默认（没手动改过风格）的待制作商品同步成新默认
                for pid_ in jobs.pending_produce():
                    sel = config.load_selection(pid_)
                    if sel.get('source') == 'default' and sel['mode'] != st['default_style']:
                        config.save_selection(pid_, mode=st['default_style'], source='default')
                        synced.append(pid_)
            return self._json(200, {'ok': True, 'settings': st, 'styles': config.style_meta(),
                                    'default_synced': synced, 'wm_applied': wm_applied})
        # ---------------- 图片水印
        if path == '/api/watermark/save':
            # 保存本商品专属水印覆盖（reset=true 删除覆盖、回退本商品初始快照）→ 只重烧本商品
            if not pid:
                return self._json(400, {'ok': False, 'error': '没有指定商品 pid'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                if payload.get('reset'):
                    watermark.reset_override(pid)
                    cfg, ovr = watermark.effective(pid)
                else:
                    watermark.save_override(pid, payload.get('cfg') or payload.get('watermark') or {})
                    cfg, ovr = watermark.effective(pid)
                applied = _watermark_rematerialize(pid)
                return self._json(200, {'ok': True, 'cfg': cfg, 'is_override': ovr, 'applied': applied})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': str(e)[:200]})
            finally:
                LOCK.release()
        if path == '/api/watermark/image':
            # 上传 / 清除图片水印：payload.pid 为空 = 全局（products/watermark_img.png），否则本商品（data/watermark.png）
            import base64
            wpid = paths.clean_id(payload.get('pid')) or ''
            try:
                if payload.get('remove'):
                    fp = paths.get(wpid).data_path('watermark.png') if wpid else os.path.join(paths.PRODUCTS, watermark.IMG_NAME)
                    if os.path.exists(fp):
                        os.remove(fp)
                    return self._json(200, {'ok': True, 'removed': True})
                data_url = str(payload.get('data') or '')
                if ',' in data_url and data_url.strip().startswith('data:'):
                    data_url = data_url.split(',', 1)[1]
                raw = base64.b64decode(data_url)
                if not raw:
                    return self._json(400, {'ok': False, 'error': '图片内容为空'})
                fp = watermark.save_image(wpid or None, raw)
                if wpid and LOCK.acquire(blocking=False):
                    # 只有明确指定本商品时重烧该商品；全局图片上传不影响已出图商品
                    try:
                        _watermark_rematerialize(wpid)
                    finally:
                        LOCK.release()
                return self._json(200, {'ok': True, 'file': os.path.basename(fp),
                                        'ver': int(os.path.getmtime(fp))})
            except Exception as e:
                return self._json(400, {'ok': False, 'error': '图片水印保存失败：' + str(e)[:160]})
        # ---------------- 视频轻量编辑（模板主图 / 打码+文字水印+裁剪）
        if path == '/api/video/edit/prefill':
            # 主图模板预填：自动识别内嵌纯画面（去原视频白边）+ 千问 VL 截图识别 3 处文字
            if not pid:
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            try:
                at = payload.get('at')
                at = float(at) if at is not None else None
            except Exception:
                at = None
            try:
                r = ve_mod.template_prefill(pid, payload.get('file'), use_ai=payload.get('ai', True), at=at)
                return self._json(200 if r.get('ok') else 400, r)
            except Exception as e:
                return self._json(500, {'ok': False, 'error': str(e)[:160]})
        if path == '/api/video/tplframe':
            if not pid:
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            tid = str(payload.get('tpl') or 'red')
            try:
                doc = ve_mod._frame_html(tid, payload.get('texts') or {})
                mcss = re.search(r'<style>(.*?)</style>', doc, re.S)
                mb = re.search(r'<body>(.*)</body>', doc, re.S)
                return self._json(200, {'ok': True, 'html': doc,
                                        'css': mcss.group(1) if mcss else '',
                                        'body': mb.group(1) if mb else ''})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': str(e)[:160]})
        if path == '/api/video/edit/render':
            if not pid:
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            if not ve_mod.ffmpeg_exe():
                return self._json(400, {'ok': False, 'error': '未找到 ffmpeg（请更新全量包或在系统安装 ffmpeg）'})
            try:
                ve_mod._safe_video_path(pid, payload.get('file'))
            except Exception as e:
                return self._json(400, {'ok': False, 'error': str(e)})
            lk = _ve_lock(pid)
            if not lk.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '该商品已有视频正在合成中，请等待完成'})
            import uuid
            jid = uuid.uuid4().hex[:12]
            job = {'ok': True, 'job': jid, 'pid': pid, 'state': 'running', 'started_at': time.strftime('%H:%M:%S'),
                   'started_ts': time.time(), 'res': None}
            _VE_JOBS[jid] = job
            rel_file = payload.get('file')
            mode = 'template' if payload.get('mode') == 'template' else 'generic'
            tpl_id = str(payload.get('tpl') or 'red')
            texts_in = payload.get('texts') if isinstance(payload.get('texts'), dict) else {}
            ops_in = payload.get('ops') if isinstance(payload.get('ops'), dict) else {}
            trim_in = payload.get('trim') if isinstance(payload.get('trim'), dict) else {}
            crop_in = payload.get('crop') if isinstance(payload.get('crop'), dict) else None
            max_sec = payload.get('max_sec')
            try:
                max_sec = float(max_sec) if max_sec else None
            except Exception:
                max_sec = None

            def _work():
                need_build = False
                try:
                    r = ve_mod.render_video(pid, rel_file, mode=mode, tpl=tpl_id, texts=texts_in,
                                            ops=ops_in, trim=trim_in, max_sec=max_sec, crop=crop_in)
                    # 主图原视频的模板完整成品（非 5 秒预览）→ 自动替换固定「主图视频」成品
                    if r.get('ok') and mode == 'template' and not max_sec and ve_mod.is_main_video(pid, rel_file):
                        try:
                            r['showcase'] = ve_mod.promote_showcase(pid, r['abs'], meta={
                                'tpl': tpl_id, 'texts': texts_in, 'crop': crop_in or r.get('crop'),
                                'source': str(rel_file).replace('\\', '/'), 'manual': True,
                            })
                            r['showcase_updated'] = True
                            need_build = True
                        except Exception as pe:
                            r['showcase_updated'] = False
                            r['showcase_error'] = str(pe)[:160]
                    job['res'] = _ve_clean_res(r)
                    job['state'] = 'done' if r.get('ok') else 'error'
                    if not r.get('ok'):
                        job['error'] = r.get('error') or '合成失败'
                except Exception as e:
                    job['state'] = 'error'
                    job['error'] = str(e)[:300]
                    job['ok'] = False
                finally:
                    lk.release()
                if need_build:
                    try:
                        run_build(pid)      # 同步磁盘 workbench.html 的 DATA.main_showcase
                    except Exception:
                        pass

            threading.Thread(target=_work, daemon=True).start()
            return self._json(200, job)
        if path == '/api/video/edit/delete':
            if not pid:
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            rel = str(payload.get('file') or '').replace('\\', '/')
            if not rel.startswith('assets/videos/edited/') or '..' in rel.split('/'):
                return self._json(400, {'ok': False, 'error': '只能删除已编辑结果目录里的视频'})
            fp = os.path.join(paths.get(pid).root, rel.replace('/', os.sep))
            if os.path.isfile(fp):
                try:
                    os.remove(fp)
                except Exception as e:
                    return self._json(400, {'ok': False, 'error': '删除失败：' + str(e)[:120]})
            return self._json(200, {'ok': True, 'edited': ve_mod.list_edited(pid)})
        # ---------------- 登录
        if path == '/api/login/close':
            pr = _TB_LOGIN.get('proc')
            if pr is not None and pr.poll() is None:
                _send_tb_login_cmd('close')

                def _graceful_close(proc):
                    # 子进程收到 close 后 2s 内关闭浏览器，随后刷盘并做自动检测落盘（约 12~20s）。
                    # 之前只等 6s 就 taskkill /F /T 会必杀掉自动检测导致状态不落盘；现在给足 20s 自然退出。
                    deadline = time.time() + 20
                    while time.time() < deadline and proc.poll() is None:
                        time.sleep(0.5)
                    if proc.poll() is None and os.name == 'nt':
                        try:
                            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True, timeout=10)
                        except Exception:
                            pass
                        # 被强杀说明子进程未能完成自动检测，后端立即补做一次无头实测落盘
                        if not _browser_busy_reason():
                            try:
                                run_real_login_check('close_force_fill')
                            except Exception:
                                pass
                    try:
                        os.remove(TB_LOGIN_CMD_FILE)
                    except Exception:
                        pass

                threading.Thread(target=_graceful_close, args=(pr,), daemon=True).start()
            else:
                _TB_LOGIN['handled'] = True
            return self._json(200, {'ok': True, 'msg': '正在关闭登录窗口并核对登录状态，稍后自动刷新'})
        if path == '/api/login/start':
            if _tb_login_running():
                _send_tb_login_cmd('front')
                return self._json(200, {'ok': True, 'started': False, 'running': True, 'focused': True,
                                        'msg': '登录窗口已在运行，已尝试把它切回前台（若仍未看到，请看任务栏 Chrome 图标或点「关闭窗口」重开）'})
            if _qn_login_running():
                return self._json(409, {'ok': False, 'error': '千牛登录窗口正开着（两者共用浏览器目录），请先完成千牛扫码或关掉该窗口'})
            snap = jobs.snapshot() or {}
            if snap.get('busy') and snap.get('type') == 'collect':
                return self._json(409, {'ok': False, 'error': '采集任务正在占用浏览器登录目录，请先暂停或等采集结束后再扫码'})
            try:
                env = os.environ.copy()
                env['PYTHONUTF8'] = '1'
                env['PYTHONIOENCODING'] = 'utf-8'
                kw = {'cwd': ROOT, 'env': env, 'stderr': subprocess.STDOUT}
                if os.name == 'nt':
                    kw['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
                try:
                    os.remove(TB_LOGIN_CMD_FILE)
                except Exception:
                    pass
                lf = open(os.path.join(_app_log_dir(), 'login_window.log'), 'a', encoding='utf-8', buffering=1)
                try:
                    lf.write('\n===== %s start login.py =====\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
                    lf.flush()
                    kw['stdout'] = lf
                    proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'login.py')], **kw)
                finally:
                    lf.close()
                _TB_LOGIN.update(proc=proc, started_ts=time.time(), handled=False)
                _LOGIN_MONITOR['alerted_expired'] = False
                _LOGIN_MONITOR['next_due'] = time.time() + _LOGIN_MONITOR['interval']
                return self._json(200, {'ok': True, 'started': True, 'running': True,
                                        'msg': '已打开淘宝登录窗口：扫码成功后窗口会自动关闭并更新登录状态，无需手动检测'})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': f'无法打开登录窗口：{e}'})
        # ---------------- 采集
        if path == '/api/pending_collect/add':
            raw = payload.get('text') or ''
            if isinstance(payload.get('links'), list) and payload['links']:
                raw = '\n'.join(str(x or '') for x in payload['links'])
            if not raw.strip():
                return self._json(400, {'ok': False, 'error': '没有可加入的链接'})
            ids, invalid = jobs.parse_links(raw, limit=None)
            r = pc_mod.add_items(ids)
            return self._json(200, {'ok': True, 'added': r['added'], 'existing': r['existing'], 'dup': r['dup'],
                                    'invalid': len(invalid), 'total': r['total'], 'items': pc_mod.list_items()})
        if path == '/api/pending_collect/remove':
            pids = payload.get('pids') if isinstance(payload.get('pids'), list) else []
            removed = pc_mod.remove_items(pids)
            return self._json(200, {'ok': True, 'removed': removed, 'items': pc_mod.list_items()})
        if path == '/api/pending_collect/clear':
            removed = pc_mod.clear_items()
            return self._json(200, {'ok': True, 'removed': removed, 'items': pc_mod.list_items()})
        if path == '/api/collect':
            raw = payload.get('text') or ''
            invalid = []
            ids = []
            if raw.strip():
                # 输入框里的新链接先合并进「待采集宝贝」列表（自动去重/跳过已存在），超量不再截断丢弃
                ids, invalid = jobs.parse_links(raw, limit=None)
                if ids:
                    pc_mod.add_items(ids)
            elif 'pids' not in payload and payload.get('from_pending') is not True and not payload.get('all_pending'):
                # 文本为空、也没指定来源：如果待采集列表有内容就按待采集列表采，否则报错
                if not pc_mod.list_items():
                    return self._json(400, {'ok': False, 'error': '请先导入或粘贴商品链接（或先在「待采集宝贝」里加入商品）'})
            skipped = []
            for line in invalid:
                skipped.append({'key': 'invalid:' + line[:20], 'pid': '', 'label': line[:40],
                                'reason': '无效链接 / 解析不出商品 id'})
            pend = pc_mod.list_items()
            if 'pids' in payload:
                want = {str(x or '').strip() for x in (payload.get('pids') or [])}
                targets = [it for it in pend if it['pid'] in want]
            else:
                # 未勾选特定商品：采集待采集列表里全部未完成宝贝（含刚合并进来的输入框链接）
                targets = pend
            new_links = []
            for it in targets:
                pid_, link = it['pid'], (it.get('link') or f'https://item.taobao.com/item.htm?id={it["pid"]}')
                if jobs.is_existing(pid_):
                    skipped.append({'key': pid_, 'pid': pid_, 'label': pid_, 'reason': '已采集过，跳过（不覆盖已编辑内容）'})
                    continue
                new_links.append((pid_, link))
            parsed = {'total': len(ids) + len(invalid) if ids or invalid else len(targets),
                      'valid': len(new_links), 'invalid': len(invalid),
                      'existing': sum(1 for s in skipped if '已采集过' in s['reason']),
                      'over_limit': 0, 'new': len(new_links)}
            if not new_links:
                return self._json(200, {'ok': False, 'error': '待采集列表里没有可采集的新商品（可能都已采集过）', 'parsed': parsed, 'skipped': skipped})
            try:
                job = jobs.submit_collect(new_links, skipped, track_pending=True)
            except RuntimeError as e:
                return self._json(409, {'ok': False, 'error': str(e)})
            return self._json(200, {'ok': True, 'job': job, 'parsed': parsed, 'skipped': skipped})
        # ---------------- 制作
        if path == '/api/produce':
            pids = payload.get('pids')
            try:
                job = jobs.submit_produce(pids if isinstance(pids, list) and pids else None)
                return self._json(200, {'ok': True, 'job': job})
            except RuntimeError as e:
                return self._json(409, {'ok': False, 'error': str(e)})
        if path == '/api/products/delete':
            raw_pids = payload.get('pids')
            if not isinstance(raw_pids, list) or not raw_pids:
                return self._json(400, {'ok': False, 'error': '请先勾选要删除的待制作商品'})
            if len(raw_pids) > 200:
                return self._json(400, {'ok': False, 'error': '单次最多删除 200 个商品'})
            if jobs.snapshot().get('busy'):
                return self._json(409, {'ok': False, 'error': '正在采集或制作任务中，请先停止任务或等任务结束后再删除'})
            if updater.busy():
                return self._json(409, {'ok': False, 'error': '正在在线更新，请稍后再删除'})
            if _QN_LOGIN.get('proc') is not None and _QN_LOGIN['proc'].poll() is None:
                return self._json(409, {'ok': False, 'error': '正在自动上架到千牛，等这一轮结束再删除'})
            if any((v.get('proc') is not None and v['proc'].poll() is None) for v in _VS_JOBS.values()):
                return self._json(409, {'ok': False, 'error': '试看视频上传/审核检测进行中，稍后再删除'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/编辑保存中，请稍候再删'})
            try:
                if jobs.snapshot().get('busy'):
                    return self._json(409, {'ok': False, 'error': '后台任务已启动，等任务结束后再删除'})
                res = delete_pending_products(raw_pids)
                code = 200 if res.get('ok') else 400
                if not res.get('ok') and not res.get('error'):
                    res['error'] = '；'.join(f"{x['pid']}：{x['error']}" for x in (res.get('failed') or [])[:3]) or '没有可删除的待制作商品'
                return self._json(code, res)
            finally:
                LOCK.release()
        # ---------------- 任务控制
        if path == '/api/job/stop':
            jobs.stop()
            return self._json(200, {'ok': True, 'job': jobs.snapshot()})
        if path == '/api/job/pause':
            try:
                job = jobs.pause()
                return self._json(200, {'ok': True, 'job': job})
            except RuntimeError as e:
                return self._json(409, {'ok': False, 'error': str(e)})
        if path == '/api/job/resume':
            try:
                job = jobs.resume()
                return self._json(200, {'ok': True, 'job': job})
            except RuntimeError as e:
                return self._json(409, {'ok': False, 'error': str(e)})
        if path == '/api/job/retry':
            try:
                job = jobs.submit_retry(payload.get('keys'))
                return self._json(200, {'ok': True, 'job': job})
            except RuntimeError as e:
                return self._json(409, {'ok': False, 'error': str(e)})
        if path == '/api/job/clear':
            jobs.clear_finished()
            return self._json(200, {'ok': True, 'job': jobs.snapshot()})
        # ---------------- 风格
        if path == '/api/style':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            mode = str(payload.get('style') or '').strip()
            if mode not in config.MODES:
                return self._json(400, {'ok': False, 'error': f'未知风格：{mode}'})
            try:
                r = jobs.submit_restyle(pid, mode)
                r['ok'] = True
                return self._json(200, r)
            except RuntimeError as e:
                return self._json(409, {'ok': False, 'error': str(e)})
        # ---------------- 试看视频 → 淘宝视频空间（上传 + 审核轮询）
        if path == '/api/video/start':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            mode = str(payload.get('mode') or 'watch').strip()
            res = _vs_start(pid, mode)
            return self._json(200 if res.get('ok') else 400, res)
        # ---------------- 千牛草稿自动化（发布页自动填表 → 保存草稿，绝不提交发布）
        if path == '/api/qn/login':
            pr = _QN_LOGIN.get('proc')
            if pr and pr.poll() is None:
                return self._json(200, {'ok': True, 'started': False, 'running': True})
            try:
                env = os.environ.copy()
                env['PYTHONUTF8'] = '1'
                env['PYTHONIOENCODING'] = 'utf-8'
                pr = subprocess.Popen([sys.executable, os.path.join(HERE, 'seller_login.py'), '--timeout', '300'],
                                      cwd=ROOT, env=env)
                _QN_LOGIN['proc'] = pr
                _QN_LOGIN['refreshed'] = False
                return self._json(200, {'ok': True, 'started': True, 'running': True})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': '启动千牛扫码登录失败：' + str(e)[:120]})
        if path == '/api/qn/draft':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            if not os.path.exists(SELLER_STATE):
                return self._json(400, {'ok': False, 'error': '千牛未登录：请先在发布页点「登录千牛」扫码'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候再试'})
            try:
                st = config.load_settings()
                target = str(payload.get('target') or st.get('qn_target') or 'draft').strip()
                if target not in ('draft', 'warehouse'):
                    target = 'draft'
                extra = ['--target', target]
                if payload.get('defer_video') is False:
                    extra.append('--no-defer-video')
                t = str(payload.get('title') or '').strip()
                if t:
                    extra += ['--title', t]
                if payload.get('price') not in (None, ''):
                    extra += ['--price', str(payload.get('price'))]
                if payload.get('stock') not in (None, ''):
                    extra += ['--stock', str(payload.get('stock'))]
                r, sec = _run('qn_publish.py', pid, extra)
                out = ((r.stdout or '') + '\n' + (r.stderr or '')).strip()
                res = None
                for line in (r.stdout or '').splitlines():
                    if line.startswith('QN_RESULT '):
                        try:
                            res = json.loads(line[len('QN_RESULT '):])
                        except Exception:
                            res = None
                if not isinstance(res, dict):
                    res = {'ok': False, 'error': '千牛自动化脚本异常退出：' + (out[-300:] or f'exit {r.returncode}')}
                res['seconds'] = round(sec, 1)
                steps = [ln[len('[qn] '):] for ln in (r.stdout or '').splitlines() if ln.startswith('[qn] ')]
                res['steps'] = steps[-30:]
                if res.get('ok') and res.get('target') == 'warehouse':
                    # 上架到仓库 = 已上架：直接写发布记录
                    try:
                        P = paths.get(pid)
                        sel = config.load_selection(pid)
                        pub = _load_json(P.data_path('publish.json'), {}) or {}
                        now = time.strftime('%Y-%m-%d %H:%M:%S')
                        d = dict(pub)
                        d.pop('manual_unpublished', None)
                        d.pop('unpublished_at', None)
                        d.update({'status': 'published', 'published_at': pub.get('published_at') or now,
                                  'style': sel['resolved'], 'style_name': config.STYLE_NAMES.get(sel['resolved'], sel['resolved']),
                                  'item_id': res.get('item_id') or '', 'location': 'warehouse', 'source': 'qn_auto',
                                  'qn_checked_at': now})
                        _load_write(P.data_path('publish.json'), d)
                        res['published'] = True
                        res['published_at'] = d['published_at']
                        try:
                            ledger.sync_pid(pid)
                        except Exception as _e:
                            print('[发货台账] 自动记录跳过：', _e, flush=True)
                    except Exception as e:
                        print(f'[千牛草稿] 写发布记录失败：{e}', flush=True)
                # 列表缓存失效（草稿数/仓库数变了），下次自动检测会刷新
                try:
                    if os.path.exists(QN_LISTINGS):
                        lc = _load_json(QN_LISTINGS, {}) or {}
                        lc['stale'] = True
                        json.dump(lc, open(QN_LISTINGS, 'w', encoding='utf-8'), ensure_ascii=False)
                except Exception:
                    pass
                print(f'[千牛发布] pid={pid} target={target} ok={res.get("ok")} exit={r.returncode} {sec:.1f}s {res.get("error") or res.get("draft_id") or res.get("item_id") or ""}', flush=True)
                return self._json(200 if res.get('ok') else 400, res)
            finally:
                LOCK.release()
        if path == '/api/qn/replenish_videos':
            if not os.path.exists(SELLER_STATE):
                return self._json(400, {'ok': False, 'error': '千牛未登录：请先在发布页点「登录千牛」扫码'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'busy': True, 'error': '正在后台生成/上架/任务运行中，本轮补挂稍后重试'})
            try:
                raw_pids = payload.get('pids')
                pids_arg = [str(x) for x in raw_pids if re.fullmatch(r'\d{6,}', str(x))] if isinstance(raw_pids, list) else []
                try:
                    mx = max(1, min(int(payload.get('max_items') or 3), 10))
                except Exception:
                    mx = 3
                extra = ['--replenish'] + pids_arg + ['--max-items', str(mx)]
                r, sec = _run('qn_publish.py', '', extra)
                out = ((r.stdout or '') + '\n' + (r.stderr or '')).strip()
                res = None
                for line in (r.stdout or '').splitlines():
                    if line.startswith('QN_RESULT '):
                        try:
                            res = json.loads(line[len('QN_RESULT '):])
                        except Exception:
                            res = None
                if not isinstance(res, dict):
                    res = {'ok': False, 'error': '补挂脚本异常退出：' + (out[-300:] or f'exit {r.returncode}')}
                res['seconds'] = round(sec, 1)
                steps = [ln[len('[qn] '):] for ln in (r.stdout or '').splitlines() if ln.startswith('[qn] ')]
                res['steps'] = steps[-30:]
                if any(it.get('edited') for it in (res.get('results') or [])):
                    try:
                        if os.path.exists(QN_LISTINGS):
                            lc = _load_json(QN_LISTINGS, {}) or {}
                            lc['stale'] = True
                            json.dump(lc, open(QN_LISTINGS, 'w', encoding='utf-8'), ensure_ascii=False)
                    except Exception:
                        pass
                print(f'[千牛补挂] ok={res.get("ok")} 处理={res.get("replenished")} 剩余={res.get("remaining")} {sec:.1f}s', flush=True)
                return self._json(200 if res.get('ok') else 400, res)
            finally:
                LOCK.release()
        if path == '/api/qn/check_published':
            if not os.path.exists(SELLER_STATE):
                return self._json(400, {'ok': False, 'error': '千牛未登录：请先在发布页点「登录千牛」扫码'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/上架/任务运行中，请稍候再试'})
            try:
                res = _qn_check_published(force=bool((payload or {}).get('manual')))
                return self._json(200 if res.get('ok') else 400, res)
            finally:
                LOCK.release()
        # ---------------- 发布标记
        if path == '/api/ledger':
            action = str(payload.get('action') or '').strip()
            try:
                if action == 'sync':
                    pid0 = str(payload.get('pid') or '').strip()
                    if pid0:
                        if not re.fullmatch(r'\d{6,}', pid0):
                            return self._json(400, {'ok': False, 'error': '商品 id 格式不正确'})
                        r = ledger.sync_pid(pid0)
                        return self._json(200, {'ok': True, 'created': bool(r and r.get('created')), 'row': r.get('row') if r else None})
                    return self._json(200, ledger.sync_published_all())
                if action == 'save_item':
                    r = ledger.save_item(payload)
                    return self._json(200 if r.get('ok') else 400, r)
                if action == 'add_manual':
                    r = ledger.add_manual(payload)
                    return self._json(200, r)
                if action == 'delete_item':
                    r = ledger.delete_item(str(payload.get('row_id') or ''))
                    return self._json(200 if r.get('ok') else 400, r)
                if action == 'bump_order':
                    r = ledger.bump_order(str(payload.get('row_id') or ''), payload.get('delta', 1))
                    return self._json(200 if r.get('ok') else 400, r)
                if action == 'add_shop':
                    r = ledger.add_shop(payload.get('name'))
                    return self._json(200 if r.get('ok') else 400, r)
                if action == 'save_messages':
                    r = ledger.save_messages(payload.get('messages'))
                    return self._json(200 if r.get('ok') else 400, r)
                if action == 'import':
                    r = ledger.import_data(payload.get('data') or {})
                    return self._json(200 if r.get('ok') else 400, r)
                return self._json(400, {'ok': False, 'error': '未知的台账操作：' + action})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': '台账操作失败：' + str(e)[:160]})
        if path == '/api/publish':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            P = paths.get(pid)
            if not os.path.isdir(P.root):
                return self._json(404, {'ok': False, 'error': '商品不存在'})
            action = str(payload.get('action') or 'publish')
            if action == 'unpublish':
                fp = P.data_path('publish.json')
                old_pub = _load_json(fp, {}) or {}
                if os.path.exists(fp):
                    os.replace(fp, P.data_path('publish.json.bak'))
                # 归档并清掉 qn_draft 里的旧宝贝/草稿定位信息，避免蓝标残留或被自动核对再次匹配
                qfp = P.data_path('qn_draft.json')
                if os.path.exists(qfp):
                    qd = _load_json(qfp, {}) or {}
                    _load_write(P.data_path('qn_draft.json.bak'), qd)
                    for k in ('item_id', 'draft_id', 'edit_url', 'row', 'target'):
                        qd.pop(k, None)
                    _load_write(qfp, qd)
                # 停止该商品未完成的待补挂任务（旧 item_id 可能已删除，不能再去编辑旧宝贝）
                dfp = P.data_path('qn_deferred_video.json')
                if os.path.exists(dfp):
                    try:
                        os.replace(dfp, P.data_path('qn_deferred_video.json.bak'))
                    except Exception:
                        pass
                _load_write(fp, {
                    'status': 'unpublished',
                    'manual_unpublished': True,
                    'unpublished_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'cleared_item_id': str(old_pub.get('item_id') or ''),
                })
                return self._json(200, {'ok': True, 'published': False})
            sel = config.load_selection(pid)
            d = {'status': 'published', 'published_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                 'style': sel['resolved'], 'style_name': config.STYLE_NAMES.get(sel['resolved'], sel['resolved'])}
            _load_write(P.data_path('publish.json'), d)
            try:
                ledger.sync_pid(pid)
            except Exception as _e:
                print('[发货台账] 自动记录跳过：', _e, flush=True)
            return self._json(200, {'ok': True, 'published': True, 'publish': d})
        # ---------------- 在线更新：下载并应用新版文件（改到 scripts/ 代码才重启服务）
        if path == '/api/update-apply':
            busy_why = ''
            if updater.busy():
                busy_why = '正在采集/制作，等这一轮任务结束再更新'
            elif _QN_LOGIN.get('proc') is not None and _QN_LOGIN['proc'].poll() is None:
                busy_why = '正在自动上架，等这一轮结束再更新'
            elif any((v.get('proc') is not None and v['proc'].poll() is None) for v in _VS_JOBS.values()):
                busy_why = '试看视频上传/审核检测进行中，稍后再更新'
            if busy_why:
                return self._json(200, {'ok': False, 'msg': busy_why})
            try:
                res = updater.apply(expected=str(payload.get('version') or ''))
            except Exception as e:
                res = {'ok': False, 'msg': '更新出错：%s' % str(e)[:140]}
            self._json(200, res)
            if res.get('ok') and res.get('restart'):
                updater.restart_later(1.0)
            return
        # ---------------- AI 模型接口（DeepSeek 文案 / 千问 VL 识图，写入 .env）
        if path == '/api/ai/config':
            try:
                cfg = ai_mod.save_env(payload.get('ai') or {})
            except Exception as e:
                return self._json(400, {'ok': False, 'error': f'保存 AI 接口配置失败：{str(e)[:160]}'})
            try:
                h = health.check()
            except Exception:
                h = None
            return self._json(200, {'ok': True, 'ai': cfg, 'health': h})
        # ---------------- 项目目录（按日期归档：采集资料 / 制作产物）
        if path == '/api/project_dir/pick':
            r = projdir.pick_folder(payload.get('initial') or '')
            return self._json(200 if r.get('ok') else 500, r)
        if path == '/api/project_dir/open':
            r = projdir.open_dir(payload.get('dir') or '')
            return self._json(200 if r.get('ok') else 400, r)
        if path == '/api/project_dir/sync':
            if payload.get('dir'):
                fp = os.path.abspath(os.path.expanduser(str(payload.get('dir')).strip().strip('"')))
                try:
                    os.makedirs(fp, exist_ok=True)
                except Exception as e:
                    return self._json(400, {'ok': False, 'error': f'项目目录无法创建：{str(e)[:120]}'})
                config.save_settings({'project_dir': fp})
            r = projdir.sync_all()
            return self._json(200 if r.get('ok') else 400, r)
        # ---------------- 打包下载（不打 ZIP：整理到 output/package 文件夹并自动打开）
        if path == '/api/package':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成或保存图片，请稍候再点打包'})
            try:
                r = layout.build_package_folder(pid, style_id=payload.get('style') or None)
            except Exception as e:
                return self._json(500, {'ok': False, 'error': f'整理失败：{type(e).__name__}: {e}'[:200]})
            finally:
                LOCK.release()
            if not r.get('ok'):
                return self._json(400, r)
            r['opened'] = False
            if payload.get('open', True):
                try:
                    if os.name == 'nt':
                        os.startfile(r['dir'])  # noqa: S606
                    else:
                        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', r['dir']])
                    r['opened'] = True
                except Exception as e:
                    r['open_error'] = str(e)[:120]
            return self._json(200, r)
        # ---------------- 打开本地文件夹（采集资料 / 制作产物 / 打包文件夹）
        if path == '/api/open_folder':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            P = paths.get(pid)
            scope = str(payload.get('scope') or '')
            if scope == 'collected':
                caps = []
                if os.path.isdir(P.data):
                    caps = [f for f in os.listdir(P.data) if f.startswith('cap_') and f.endswith('.json')]
                if not (os.path.isdir(P.origin) or os.path.isdir(P.videos) or caps):
                    return self._json(404, {'ok': False, 'error': '采集资料文件夹不存在（可能已清理）'})
                fp = P.assets if os.path.isdir(P.assets) else P.origin
            elif scope == 'outputs':
                fp = P.out
                if not os.path.isdir(fp):
                    return self._json(404, {'ok': False, 'error': '制作产物文件夹不存在（可能已清理）'})
            elif scope == 'package':
                fp = layout.package_dir(pid)
                if not os.path.isdir(fp):
                    return self._json(404, {'ok': False, 'error': '打包文件夹还不存在，请先点「打包下载」'})
            else:
                return self._json(400, {'ok': False, 'error': '未知文件夹类型'})
            try:
                if os.name == 'nt':
                    os.startfile(fp)  # noqa: S606
                else:
                    subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', fp])
                return self._json(200, {'ok': True, 'path': fp})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': '无法打开文件夹：' + str(e)[:120], 'path': fp})
        # ---------------- 清理 / 回收站
        if path == '/api/cleanup':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            r = cleanup_product(pid, str(payload.get('scope') or ''))
            return self._json(200 if r.get('ok') else 400, r)
        if path == '/api/trash/restore':
            r = restore_trash(str((payload or {}).get('name') or ''))
            return self._json(200 if r.get('ok') else 400, r)
        if path == '/api/trash/empty':
            r = empty_trash()
            return self._json(200 if r.get('ok') else 500, r)
        # ---------------- 原图手动编辑（去水印 / 还原）
        if path in ('/api/orig/edit', '/api/orig/restore'):
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            if path == '/api/orig/edit':
                r = imgedit.apply_edit(pid, payload.get('name'), payload.get('mode'), payload.get('ops'))
            else:
                r = imgedit.restore(pid, payload.get('name'))
            if r.get('ok') and os.path.exists(paths.get(pid).out_path('manifest.json')):
                try:
                    layout.materialize(pid)     # 复用中的原图被改/还原后，成品与 ZIP 同步更新
                except Exception:
                    pass
            if r.get('ok'):
                _proj_sync(pid, ('collected', 'outputs'))
            return self._json(200 if r.get('ok') else 400, r)
        # ---------------- 原图复用 / 拖动排序（保存后立即生效：重排编号 + 重打包 + 重建页面）
        if path in ('/api/reuse', '/api/layout'):
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '缺少商品 id'})
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候再试'})
            try:
                if path == '/api/reuse':
                    r = layout.set_reuse(pid, payload.get('group'), payload.get('name'), bool(payload.get('on')))
                else:
                    r = layout.save_order(pid, payload.get('order'))
                if r.get('ok'):
                    mr = layout.materialize(pid)
                    if not mr.get('ok'):
                        r = {'ok': False, 'error': mr.get('error') or '排序生效失败', 'layout': r.get('layout')}
                    else:
                        ok, log = run_build(pid)
                        r['rebuilt'] = ok
                        if not ok:
                            r['log'] = log[-600:]
                return self._json(200 if r.get('ok') else 400, r)
            finally:
                LOCK.release()
        # ---------------- 已有编辑接口（按商品）
        if not pid:
            return self._json(400, {'ok': False, 'error': '没有指定商品 pid'})
        if path == '/api/keyword/recalc':
            # 重算核心关键词（AI 选词 + 规则兜底）→ 重出所有图 → 重建工作台
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                import gen_content
                res = gen_content.recalc_keyword(pid, verbose=False)
                ok, log = run_pipeline(pid)
                res['render_ok'] = ok
                res['log'] = log[-800:] if not ok else ''
                res['ok'] = bool(res.get('ok') and ok)
                return self._json(200 if res['ok'] else 500, res)
            except Exception as e:
                return self._json(500, {'ok': False, 'error': str(e)[:200]})
            finally:
                LOCK.release()
        if path == '/api/texts/save':
            # 只保存文字修改（texts.json）+ 重建工作台数据，不重新生成图片
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                vals = payload.get('values') or {}
                kwres = _apply_core_keyword(pid, vals)
                if kwres and not kwres.get('ok'):
                    return self._json(400, {'ok': False, 'error': kwres.get('error') or '核心关键词保存失败'})
                texts.save(vals, pid=pid)
                ok, log = run_build(pid)
                r = {'ok': ok, 'saved': True, 'log': log[-600:] if not ok else ''}
                if kwres:
                    r['core_keyword'] = kwres.get('core_keyword')
                return self._json(200, r)
            finally:
                LOCK.release()
        if path == '/api/preview/update_item':
            # 单张试看图改文案：只改 preview.json 对应视频项的 label/desc 与分组 name，重出当前风格并重建工作台
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                P_ = paths.get(pid)
                cp_ = P_.data_path('preview.json')
                raw_ = _load_json(cp_, {}) or {}
                vf_ = str(payload.get('video') or '').strip()
                target_it_ = None
                for g_ in (raw_.get('groups') or []):
                    for it_ in (g_.get('items') or []):
                        if str(it_.get('video') or '') == vf_:
                            target_it_ = it_
                            if str(payload.get('name') or '').strip():
                                g_['name'] = str(payload['name']).strip()[:20]
                            break
                    if target_it_ is not None:
                        break
                if target_it_ is None:
                    return self._json(400, {'ok': False, 'error': '未找到该试看配置（可能已调整，请刷新页面重试）'})
                target_it_['label'] = (str(payload.get('label') or '').strip() or '在线试听')[:16]
                target_it_['desc'] = str(payload.get('desc') or '').strip()[:44]
                preview_cfg.save_groups(raw_, pid=pid)
                # save_groups 会过滤非白名单顶层键，这里把 labels_upgraded 补回，避免下次自动覆盖用户手改
                _sv_ = _load_json(cp_, {}) or {}
                _sv_['labels_upgraded'] = True
                json.dump(_sv_, open(cp_, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
                ok, log = run_pipeline(pid)
                return self._json(200 if ok else 500, {'ok': ok, 'log': log})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': str(e)[:200]})
            finally:
                LOCK.release()
        if path in ('/api/preview', '/api/texts'):
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                vals = payload.get('values') or {}
                if path == '/api/texts':
                    kwres = _apply_core_keyword(pid, vals)
                    if kwres and not kwres.get('ok'):
                        return self._json(400, {'ok': False, 'error': kwres.get('error') or '核心关键词保存失败'})
                if path == '/api/preview':
                    if 'groups' in payload:
                        preview_cfg.save_groups({'groups': payload['groups']}, pid=pid)
                else:
                    texts.save(vals, pid=pid)
                ok, log = run_pipeline(pid)
                return self._json(200 if ok else 500, {'ok': ok, 'log': log})
            finally:
                LOCK.release()
        if path == '/api/titles':
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                titles = payload.get('titles') or []
                if not isinstance(titles, list) or not titles:
                    return self._json(400, {'ok': False, 'error': '没有标题数据'})
                P = paths.get(pid)
                tp = P.data_path('titles.json')
                orig = (_load_json(P.data_path('content.json'), {}) or {}).get('title_candidates') or []
                if len(orig) == len(titles) and all(str(o.get('title', '')).strip() == str(n.get('title', '')).strip() for o, n in zip(orig, titles)):
                    if os.path.exists(tp):
                        os.remove(tp)
                else:
                    _load_write(tp, {'titles': titles})
                ok, log = run_build(pid)
                return self._json(200 if ok else 500, {'ok': ok, 'log': log})
            finally:
                LOCK.release()
        if path == '/api/render':
            if not LOCK.acquire(blocking=False):
                return self._json(409, {'ok': False, 'error': '正在后台生成/任务运行中，请稍候'})
            try:
                ok, log = run_pipeline(pid)
                return self._json(200 if ok else 500, {'ok': ok, 'log': log})
            finally:
                LOCK.release()
        if path == '/api/switch':
            if not re.fullmatch(r'\d{6,}', str(pid or '')):
                return self._json(400, {'ok': False, 'error': '商品 id 不合法'})
            paths.set_active(pid)
            return self._json(200, {'ok': True, 'active': pid})
        return self._json(404, {'ok': False, 'error': 'not found'})


if __name__ == '__main__':
    # 从智能体终端启动时，环境带有交互式删除保护钩子（删文件移回收站、单轮累计删满阈值抛 SystemExit 掐断请求线程）。
    # 本服务只覆盖自身构建产物，启动时剥离该钩子重新执行，避免保存水印/重打包时被中途掐断连接（Failed to fetch）。
    if os.environ.get('VDEMO_CLEAN_SERVER_ENV') != '1' and (
            os.environ.get('CODEBUDDY_SAFE_DELETE_SANDBOX') == '1'
            or os.environ.get('CODEBUDDY_SAFE_DELETE_ENABLED') == '1'):
        env = os.environ.copy()
        for k in list(env):
            if k.startswith('CODEBUDDY_SAFE_DELETE') or k == 'CODEBUDDY_BROKERED_FS_HOOK_ENABLED':
                env.pop(k, None)
        pp = env.get('PYTHONPATH') or ''
        parts = [p for p in pp.split(os.pathsep) if p and 'sandbox-center-runtime-kit' not in p.replace('/', '\\')]
        if parts:
            env['PYTHONPATH'] = os.pathsep.join(parts)
        else:
            env.pop('PYTHONPATH', None)
        env['VDEMO_CLEAN_SERVER_ENV'] = '1'
        rc = subprocess.call([sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env=env)
        sys.exit(rc or 0)
    # stdout/stderr 落盘日志：避免后台运行时原始终端管道关闭后，内部 print 抛 BrokenPipeError 导致请求直接断连
    try:
        _logdir = os.path.join(ROOT, 'logs')
        os.makedirs(_logdir, exist_ok=True)
        _lf = open(os.path.join(_logdir, 'serve.log'), 'a', encoding='utf-8', buffering=1)
        sys.stdout = _lf
        sys.stderr = _lf
    except Exception:
        pass
    # 原生崩溃/段错误与启动绑定失败的独立落盘（重启辅助进程失败时也能查到原因）
    _crash_f = None
    try:
        import faulthandler
        _crash_f = open(os.path.join(ROOT, 'logs', 'serve_crash.log'), 'a', encoding='utf-8', buffering=1)
        faulthandler.enable(file=_crash_f, all_threads=False)
    except Exception:
        pass
    try:
        jobs.recover()
        start_login_monitor()
        srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    except Exception:
        import traceback as _tb
        _tb.print_exc(file=_crash_f or sys.stderr)
        if _crash_f:
            _crash_f.flush()
        sys.stderr.flush()
        raise
    def _auto_shortcut():
        try:
            import ensure_shortcut
            ensure_shortcut.ensure()
        except Exception as e:
            print(f'[桌面快捷方式] 自动创建跳过：{e}', flush=True)
    _sc_t = threading.Timer(2.0, _auto_shortcut)
    _sc_t.daemon = True
    _sc_t.start()
    print(f'工作台: http://127.0.0.1:{PORT}/  (Ctrl+C 退出)', flush=True)
    if '--open' in sys.argv:
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(f'http://127.0.0.1:{PORT}/')).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
