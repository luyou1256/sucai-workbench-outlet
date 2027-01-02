# -*- coding: utf-8 -*-
"""后台任务队列：采集 / 制作 / 换风格重新出图。单线程串行，状态持久化到 products/jobs.json。

任务类型：
  collect  逐条跑 scripts/collect.py <链接>（抓包 + 解析 + 下载原图/视频）
  produce  逐条跑 scripts/build.py <pid> --from analyze（VL 识别 + 文案 + 模板 + 试看 + 出图 + 打包 + 工作台 + 报告）
  restyle  单个商品换风格：build.py <pid> --only render,workbench,report
"""
import os, re, sys, json, time, random, threading, subprocess
import paths
import config
import projdir

JOBS_PATH = os.path.join(paths.PRODUCTS, 'jobs.json')
_PY = sys.executable
_SCRIPTS = os.path.dirname(os.path.abspath(__file__))

_mu = threading.RLock()          # 内部状态锁（读写 jobs.json）
_editor_lock = None              # 由 serve.py 注入：编辑类重渲染用的全局锁，避免和后台任务同时跑
_stop = False
_pause = False
_proc = None
_worker = None
_wait_info = None            # 采集间隔倒计时信息：{'kind','left','total','label'}

_ACTIVE_STATES = ('running', 'pausing')          # 后台线程还在跑
_BUSY_STATES = ('running', 'pausing', 'paused')  # 有未结束的任务（暂停中也算占用，不允许新任务）

STAGE_NAMES = {
    'collect': '抓取商品页', 'extract': '解析下载', 'analyze': '识别图片文字', 'content': '生成文案',
    'tpl': '生成模板文案', 'preview': '配置试看', 'render': '出图打包', 'workbench': '生成工作台', 'report': '归档报告',
}


def set_editor_lock(lock):
    global _editor_lock
    _editor_lock = lock


def _now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _busy_msg():
    return '当前任务已暂停，请先点「继续」或「停止」' if snapshot().get('paused') else '已有任务正在运行'


def _load():
    try:
        st = json.load(open(JOBS_PATH, encoding='utf-8'))
        if not isinstance(st, dict):
            st = {}
    except Exception:
        st = {}
    st.setdefault('seq', 0)
    st.setdefault('job', None)
    return st


def _save(st):
    os.makedirs(paths.PRODUCTS, exist_ok=True)
    tmp = JOBS_PATH + '.tmp'
    json.dump(st, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, JOBS_PATH)


def _update(fn):
    with _mu:
        st = _load()
        job = st.get('job')
        if job:
            fn(job)
            _save(st)
        return job


def snapshot():
    with _mu:
        st = _load()
        job = st.get('job')
        if not job:
            return {'state': 'idle', 'types': [], 'running': False, 'paused': False, 'busy': False}
        job['running'] = job.get('state') in _ACTIVE_STATES
        job['paused'] = job.get('state') == 'paused'
        job['busy'] = job.get('state') in _BUSY_STATES
        job['wait_info'] = dict(_wait_info) if (_wait_info and job.get('state') in _ACTIVE_STATES) else None
        return job


def recover():
    """服务启动时调用：上次未跑完的任务标为中断。"""
    def fix(job):
        if job.get('state') in _ACTIVE_STATES:
            for it in job.get('items', []):
                if it.get('state') == 'running':
                    it['state'] = 'failed'
                    it['reason'] = '服务重启中断，可点重试'
                    it['finished_at'] = _now()
                elif it.get('state') == 'queued':
                    it['state'] = 'failed'
                    it['reason'] = '服务重启中断，可点重试'
            job['state'] = 'stopped'
            job['current'] = None
            job.setdefault('log', []).append(f'[{_now()}] 服务重启，未完成的任务已中断')
    _update(fix)


def _log(job, text):
    job.setdefault('log', []).append(text if text.startswith('[') else f'[{time.strftime("%H:%M:%S")}] {text}')
    if len(job['log']) > 80:
        job['log'] = job['log'][-80:]


# --------------------------------------------------------------------------- #
#  提交任务
# --------------------------------------------------------------------------- #
def parse_links(text, existing=None, limit=None):
    """从多行文本 / 分享文案中解析商品 id。返回 (有效列表[(id, 原链接)], 无效行列表)。"""
    existing = existing or set()
    ids, invalid, seen = [], [], set()
    for raw in str(text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        pid = paths.clean_id(line)
        if not pid:
            m = re.search(r'(?:item\.taobao\.com|item\.tmall\.com|h5\.m\.taobao\.com)[^\s]*?(?:[?&]id=|/item/)(\d{6,})', line)
            if not m:
                m = re.search(r'(?<!\d)(\d{9,14})(?!\d)', line)
            pid = m.group(1) if m else ''
        if not pid or not re.fullmatch(r'\d{6,}', pid):
            invalid.append(line[:80])
            continue
        if pid in seen:
            continue
        seen.add(pid)
        ids.append((pid, 'https://item.taobao.com/item.htm?id=' + pid))
    if limit and limit > 0 and len(ids) > limit:
        ids = ids[:limit]
    return ids, invalid


def is_existing(pid):
    return os.path.exists(paths.get(pid).data_path('product.json'))


def submit_collect(links, skipped=None, track_pending=True):
    """links: [(pid, link)]；skipped: [{'key','reason'}] 直接带进任务记录（已存在/无效等）。
    超过「每批采集数量」（batch_limit）不再丢弃，按批次自动接着采，批间走随机休息间隔。"""
    if snapshot().get('busy'):
        raise RuntimeError(_busy_msg())
    global _stop
    _stop = False
    with _mu:
        st = _load()
        st['seq'] = int(st.get('seq') or 0) + 1
        now = time.time()
        items = []
        for it in (skipped or []):
            items.append({'key': it['key'], 'pid': it.get('pid', ''), 'label': it.get('label', it['key']),
                          'state': 'skipped', 'reason': it.get('reason', ''), 'stage': '', 'sec': 0})
        for pid, link in links:
            items.append({'key': pid, 'pid': pid, 'link': link, 'label': pid, 'state': 'queued',
                          'stage': '排队中', 'reason': '', 'sec': 0})
        job = {'id': f"collect-{st['seq']}-{int(now)}", 'type': 'collect', 'created_at': _now(),
               'state': 'running', 'total': len(links), 'current': None,
               'track_pending': bool(track_pending), 'col_batch_done': 0,
               'items': items, 'log': []}
        _log(job, f'采集任务开始：{len(links)} 个新链接' + (f'，跳过 {len(skipped or [])} 条' if skipped else ''))
        st['job'] = job
        _save(st)
    _start_worker()
    return snapshot()


def is_pending_produce(pid):
    """单个商品是否属于「已采集但还没出过成品、且未清理过产物」（前端与后端统一口径）。"""
    P = paths.get(pid)
    if not os.path.exists(P.data_path('product.json')):
        return False
    if os.path.exists(P.out_path('manifest.json')) and os.path.exists(P.workbench):
        return False
    try:
        cl = json.load(open(P.data_path('cleanup.json'), encoding='utf-8'))
        if cl.get('outputs_cleaned_at'):
            return False
    except Exception:
        pass
    return True


def pending_produce():
    """已采集但还没出过成品的商品 id 列表。"""
    return [pid for pid in paths.list_products() if is_pending_produce(pid)]


def submit_produce(pids=None):
    if snapshot().get('busy'):
        raise RuntimeError(_busy_msg())
    todo = pending_produce()
    if pids:
        want = set(pids)
        todo = [p for p in todo if p in want]
    if not todo:
        raise RuntimeError('没有待制作的商品')
    global _stop
    _stop = False
    with _mu:
        st = _load()
        st['seq'] = int(st.get('seq') or 0) + 1
        items = [{'key': pid, 'pid': pid, 'label': pid, 'state': 'queued', 'stage': '排队中', 'reason': '', 'sec': 0}
                 for pid in todo]
        job = {'id': f"produce-{st['seq']}-{int(time.time())}", 'type': 'produce', 'created_at': _now(),
               'state': 'running', 'total': len(items), 'current': None, 'items': items, 'log': []}
        _log(job, f'制作任务开始：{len(items)} 个商品（识别→文案→模板→试看→出图→打包）')
        st['job'] = job
        _save(st)
    _start_worker()
    return snapshot()


def submit_restyle(pid, mode):
    """切换某商品风格：保存模式；若目标风格已渲染过则只需重建工作台（sync 完成，不排队）。"""
    if snapshot().get('busy'):
        raise RuntimeError(_busy_msg())
    sel = config.save_selection(pid, mode=mode, source='user')
    sel = config.resolve_style(pid)           # smart → 具体风格并落盘
    resolved = sel['resolved']
    P = paths.get(pid)
    rendered = []
    manifest = None
    try:
        manifest = json.load(open(P.out_path('manifest.json'), encoding='utf-8'))
        rendered = [s['id'] for s in manifest.get('styles', [])]
    except Exception:
        pass
    try:
        _cl = json.load(open(P.data_path('cleanup.json'), encoding='utf-8')) or {}
    except Exception:
        _cl = {}
    outputs_cleaned = bool(_cl.get('outputs_cleaned_at'))
    if (not manifest or not os.path.exists(P.workbench)) and not outputs_cleaned:
        # 还没制作：只记下选择，制作时按它出图
        return {'queued': False, 'mode': sel['mode'], 'resolved': resolved, 'reason': '已保存风格，制作时按该风格出图'}
    if not outputs_cleaned and resolved in rendered:
        ok, log = rebuild_workbench(pid)
        return {'queued': False, 'mode': sel['mode'], 'resolved': resolved, 'ok': ok, 'log': log,
                'reason': f'已切换到 {config.STYLE_NAMES.get(resolved, resolved)}（无需重新出图）'}
    global _stop
    _stop = False
    with _mu:
        st = _load()
        st['seq'] = int(st.get('seq') or 0) + 1
        job = {'id': f"restyle-{st['seq']}-{int(time.time())}", 'type': 'restyle', 'created_at': _now(),
               'state': 'running', 'total': 1, 'current': None,
               'items': [{'key': f'{pid}:{resolved}', 'pid': pid, 'label': pid, 'style': resolved,
                          'state': 'queued', 'stage': '排队中', 'reason': '', 'sec': 0}], 'log': []}
        _log(job, f'换风格：{pid} → {config.STYLE_NAMES.get(resolved, resolved)}，只重出这一套')
        st['job'] = job
        _save(st)
    _start_worker()
    return {'queued': True, 'resolved': resolved, 'mode': sel['mode']}


def submit_retry(keys=None):
    """重试当前任务里失败的项（keys 为空=全部失败项）。"""
    cur = snapshot()
    if cur.get('state') in _ACTIVE_STATES:
        raise RuntimeError('当前任务还在运行')
    items = [it for it in (cur.get('items') or []) if it.get('state') == 'failed']
    if keys:
        want = set(keys)
        items = [it for it in items if it.get('key') in want]
    if not items:
        raise RuntimeError('没有可重试的失败项')
    typ = cur.get('type')
    if typ == 'collect':
        links = [(it['pid'], it.get('link') or ('https://item.taobao.com/item.htm?id=' + it['pid'])) for it in items]
        return submit_collect(links)
    if typ == 'produce':
        return submit_produce([it['pid'] for it in items])
    if typ == 'restyle':
        it = items[0]
        return submit_restyle(it['pid'], config.load_selection(it['pid'])['mode'])
    raise RuntimeError('无法重试该任务类型')


def pause():
    """暂停：不中断当前子进程，等当前这条做完后停下，剩余项保持排队。"""
    global _pause
    cur = snapshot()
    if cur.get('state') not in _ACTIVE_STATES:
        raise RuntimeError('当前没有运行中的任务')
    _pause = True

    def fn(job):
        if job.get('state') in _ACTIVE_STATES:
            job['state'] = 'pausing'
            _log(job, '收到暂停指令：当前商品完成后暂停')
    _update(fn)
    return snapshot()


def resume():
    """继续：清除暂停标记并重新拉起 worker，从 queued 的下一项接着跑。"""
    global _pause, _stop
    cur = snapshot()
    if cur.get('state') != 'paused':
        raise RuntimeError('当前任务不在暂停状态')
    _pause = False
    _stop = False

    def fn(job):
        if job.get('state') == 'paused':
            job['state'] = 'running'
            _log(job, '继续执行')
    _update(fn)
    _start_worker()
    return snapshot()


def stop():
    """停止：杀掉当前子进程，剩余项标为已停止；暂停中的任务直接停止。"""
    global _stop, _proc, _pause
    _stop = True
    _pause = False
    p = _proc
    if p is not None and p.poll() is None:
        try:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(p.pid)], capture_output=True)
            else:
                p.terminate()
        except Exception:
            pass
    cur = snapshot()
    if cur.get('state') == 'paused':
        def fn(job):
            if job.get('state') != 'paused':
                return
            for it in job['items']:
                if it.get('state') == 'queued':
                    it['state'] = 'skipped'
                    it['reason'] = '已手动停止'
                    it['finished_at'] = _now()
            job['state'] = 'stopped'
            job['current'] = None
            _log(job, '任务已停止')
        _update(fn)
    else:
        _update(lambda job: _log(job, '收到停止指令'))
    return {'ok': True}


def clear_finished():
    def fn(job):
        pass
    with _mu:
        st = _load()
        if st.get('job') and st['job'].get('state') not in _BUSY_STATES:
            st['job'] = None
            _save(st)
            return True
    return False


def rebuild_workbench(pid):
    """只重建工作台 + 报告（秒级）。"""
    env = os.environ.copy()
    env['VDEMO_PRODUCT'] = pid
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    logs = []
    ok = True
    for script in ('build_workbench.py',):
        r = subprocess.run([_PY, os.path.join(_SCRIPTS, script)], cwd=paths.ROOT, env=env,
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        logs.append(f'[{script}] exit={r.returncode}')
        if r.returncode != 0:
            ok = False
            logs.append(((r.stdout or '') + '\n' + (r.stderr or ''))[-600:])
    return ok, '\n'.join(logs)


# --------------------------------------------------------------------------- #
#  Worker
# --------------------------------------------------------------------------- #
def _start_worker():
    global _worker
    t = threading.Thread(target=_worker_loop, name='vjob', daemon=True)
    _worker = t
    t.start()


def _set_item(job_id, key, **kw):
    def fn(job):
        if job.get('id') != job_id:
            return
        for it in job['items']:
            if it.get('key') == key:
                it.update(kw)
                break
    _update(fn)


def _set_job(job_id, **kw):
    def fn(job):
        if job.get('id') == job_id:
            job.update(kw)
    _update(fn)


def _append_log(job_id, text):
    def fn(job):
        if job.get('id') == job_id:
            _log(job, text)
    _update(fn)


def _sleep_with_countdown(seconds, kind):
    """采集间隔/批次休息倒计时：0.5s 粒度检查停止与暂停，同步 wait_info 给前端显示剩余时间。"""
    global _wait_info
    seconds = max(0.0, float(seconds or 0))
    if seconds <= 0:
        return
    end_ts = time.time() + seconds
    try:
        while True:
            if _stop or _pause:
                break
            left = end_ts - time.time()
            if left <= 0.05:
                break
            _wait_info = {'kind': kind, 'left': max(0, int(round(left))), 'left_exact': round(left, 1),
                          'total': round(seconds, 1),
                          'label': '批次休息中' if kind == 'batch' else '商品间隔等待中'}
            time.sleep(min(0.5, max(0.05, left)))
    finally:
        _wait_info = None


def _worker_loop():
    global _proc
    snap = snapshot()
    if snap.get('state') not in _ACTIVE_STATES:
        return
    job_id, typ = snap['id'], snap['type']
    while True:
        with _mu:
            cur = snapshot()
            if cur.get('id') != job_id:
                return
            nxt = next((it for it in cur['items'] if it.get('state') == 'queued'), None)
        if _stop:
            def stop_fn(job):
                for it in job['items']:
                    if it.get('state') == 'queued':
                        it['state'] = 'skipped'
                        it['reason'] = '已手动停止'
                        it['finished_at'] = _now()
                job['state'] = 'stopped'
                job['current'] = None
                _log(job, '任务已停止')
            _update(stop_fn)
            return
        if nxt is None:
            def done_fn(job):
                job['state'] = 'done'
                job['current'] = None
                failed = sum(1 for it in job['items'] if it.get('state') == 'failed')
                done = sum(1 for it in job['items'] if it.get('state') == 'done')
                _log(job, f'任务结束：完成 {done} / 失败 {failed}')
            _update(done_fn)
            return
        if _pause:
            def pause_fn(job):
                if job.get('state') in _ACTIVE_STATES:
                    job['state'] = 'paused'
                    job['current'] = None
                    left = sum(1 for it in job['items'] if it.get('state') == 'queued')
                    _log(job, f'已暂停：剩余 {left} 条排队中，点「继续」接着执行')
            _update(pause_fn)
            return
        key = nxt['key']
        t0 = time.time()
        _set_item(job_id, key, state='running', stage='准备中', started_at=_now())
        _set_job(job_id, current={'key': key, 'pid': nxt.get('pid', ''), 'label': nxt.get('label', key), 'stage': '准备中'})
        # 等编辑类请求让出锁
        got = False
        if _editor_lock is None:
            got = True
        else:
            while not _stop and not _pause:
                if _editor_lock.acquire(blocking=False):
                    got = True
                    break
                time.sleep(0.8)
        if not got:
            if _pause and not _stop:
                # 暂停：这一条还没开始，退回排队，等继续后重新跑
                _set_item(job_id, key, state='queued', stage='排队中')
                continue
            _set_item(job_id, key, state='skipped', reason='已手动停止', finished_at=_now())
            continue
        ok, reason = False, ''
        try:
            if typ == 'collect':
                ok, reason = _run_collect(job_id, nxt)
            elif typ == 'produce':
                ok, reason = _run_produce(job_id, nxt)
            elif typ == 'restyle':
                ok, reason = _run_restyle(job_id, nxt)
        except Exception as e:
            ok, reason = False, f'{type(e).__name__}: {e}'
        finally:
            if _editor_lock is not None:
                _editor_lock.release()
        # 项目目录归档（已设置 project_dir 才生效；失败不影响任务结果）
        if ok and not _stop:
            try:
                _jpid = nxt.get('pid') or ''
                if typ == 'collect':
                    projdir.sync(_jpid, ('collected',))
                elif typ in ('produce', 'restyle'):
                    projdir.sync(_jpid, ('outputs',))
            except Exception:
                pass
        sec = round(time.time() - t0, 1)
        if _stop and not ok:
            _set_item(job_id, key, state='failed', reason='已手动停止', finished_at=_now(), sec=sec)
        else:
            _set_item(job_id, key, state='done' if ok else 'failed',
                      stage='完成' if ok else '失败', reason=reason, finished_at=_now(), sec=sec)
            _append_log(job_id, f"{nxt.get('label', key)} {'完成' if ok else '失败'} {sec}s  {reason}"[:300])
        # 同步「待采集宝贝」列表：成功移出（进待制作），真实失败记原因留在列表；手动停止的不记失败
        if typ == 'collect':
            try:
                import pending_collect as pc
                if ok:
                    pc.mark_success(nxt.get('pid'))
                elif not _stop:
                    pc.mark_failed(nxt.get('pid'), reason)
            except Exception:
                pass

        if typ == 'collect' and not _stop:
            cur_c = snapshot()
            queued_left = any(it.get('state') == 'queued' for it in (cur_c.get('items') or []))
            # 手动停止时已无 queued（全被标 skipped），此分支只在还有排队项时执行
            if queued_left and not _pause:
                st_cfg = config.load_settings()
                batch_n = int(st_cfg.get('batch_limit') or 20)
                b_done = int(cur_c.get('col_batch_done') or 0) + 1
                if batch_n > 0 and b_done >= batch_n:
                    # 满一批，进入批次间随机休息（不再叠加普通商品间隔），并将计数清零供下一批
                    lo = float(st_cfg.get('col_rest_min', 1) if st_cfg.get('col_rest_min') is not None else 1) * 60.0
                    hi = float(st_cfg.get('col_rest_max', 3) if st_cfg.get('col_rest_max') is not None else 3) * 60.0
                    lo, hi = max(0.0, min(lo, hi)), max(lo, hi)
                    sec = random.uniform(lo, hi) if hi > 0 else 0.0
                    _set_job(job_id, col_batch_done=0)
                    _append_log(job_id, f'本批已完成 {b_done} 个，批次休息 {sec / 60:.2f} 分钟后自动开始下一批')
                    _sleep_with_countdown(sec, 'batch')
                else:
                    _set_job(job_id, col_batch_done=b_done)
                    glo = st_cfg.get('col_gap_min', 5)
                    ghi = st_cfg.get('col_gap_max', 12)
                    glo = float(5 if glo is None else glo)
                    ghi = float(glo if ghi is None else ghi)
                    glo, ghi = max(0.0, min(glo, ghi)), max(glo, ghi)
                    sec = random.uniform(glo, ghi) if ghi > 0 else 0.0
                    _sleep_with_countdown(sec, 'gap')


def _exec(job_id, key, pid, args, stage_fn=None):
    """跑一个子进程并把输出逐行回调。返回 (returncode, 全部输出文本)。"""
    global _proc
    env = os.environ.copy()
    env['VDEMO_PRODUCT'] = pid
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    p = subprocess.Popen([_PY] + args, cwd=paths.ROOT, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', bufsize=1)
    _proc = p
    lines = []
    try:
        for line in p.stdout:
            line = line.rstrip('\r\n')
            lines.append(line)
            if stage_fn:
                stage = stage_fn(line)
                if stage:
                    _set_item(job_id, key, stage=stage)
                    _set_job(job_id, current={'key': key, 'pid': pid, 'label': pid, 'stage': stage})
        rc = p.wait()
    finally:
        _proc = None
    return rc, '\n'.join(lines[-60:])


def _stage_from_line(line):
    """build.py 输出里解析当前阶段。"""
    m = re.match(r'^\[(\w+)\]\s+(开始|✓|✗)', line.strip())
    if m and m.group(1) in STAGE_NAMES:
        name = STAGE_NAMES[m.group(1)]
        return name
    if '智能选择' in line or '风格：' in line:
        return '出图打包'
    return ''


def _short_reason(text, default='执行失败'):
    txt = (text or '').strip()
    low = txt.lower()
    if '登录态失效' in txt or "'login'" in low or 'login.taobao.com' in low or 'login_timeout' in low:
        return '登录态失效，需要重新扫码登录'
    if '验证页' in txt or 'punish' in low or '被淘宝风控' in txt or "'blocked'" in low or '滑块' in txt:
        return '被淘宝风控/验证页拦截（可稍后重试，或用有界面模式过验证）'
    if '下架' in txt or 'no_data' in low or '页面没返回需要的接口' in txt or '页面改版' in txt:
        return '商品下架或页面取不到数据'
    tail = [l.strip() for l in txt.splitlines() if l.strip()]
    for l in reversed(tail):
        if l.startswith('Traceback') or l.startswith('File "'):
            continue
        if 'Error' in l or '错误' in l or '失败' in l or 'Exception' in l or l.startswith('['):
            return l[:180]
    return (tail[-1][:180] if tail else default)


def _run_collect(job_id, item):
    pid = item.get('pid') or ''
    link = item.get('link') or pid
    stage = {'v': '抓取商品页'}

    def st(line):
        if '打开商品页' in line or '抓包' in line:
            stage['v'] = '抓取商品页'
        elif '已存 cap' in line or '解析' in line:
            stage['v'] = '解析商品数据'
        elif '下载' in line or '视频' in line:
            stage['v'] = '下载素材'
        return stage['v']

    def stage_fn(line):
        s = st(line)
        _set_item(job_id, item['key'], stage=s)
        return ''   # stage 已直接写入
    # 需要先知道 pid：从输出里解析也可，这里直接用 item.pid
    rc, out = _exec(job_id, item['key'], pid, [os.path.join(_SCRIPTS, 'collect.py'), link], stage_fn)
    if rc != 0:
        return False, _short_reason(out, '采集失败')
    P = paths.get(pid)
    try:
        pr = json.load(open(P.data_path('product.json'), encoding='utf-8'))
        config.init_selection(pid)
        n_hot = sum(1 for d in pr.get('details') or [] for h in (d.get('hot_areas') or []) if h.get('type') == 'video')
        return True, f"{len(pr.get('main_images') or [])} 主图 / {len(pr.get('details') or [])} 详情图 / {n_hot} 试看视频"
    except Exception as e:
        return False, f'解析产物失败：{e}'


def _run_produce(job_id, item):
    pid = item['pid']

    def stage_fn(line):
        return _stage_from_line(line)

    rc, out = _exec(job_id, item['key'], pid, [os.path.join(_SCRIPTS, 'build.py'), pid, '--from', 'analyze'], stage_fn)
    if rc != 0:
        return False, _short_reason(out, '制作失败')
    P = paths.get(pid)
    try:
        sel = config.load_selection(pid)
        man = json.load(open(P.out_path('manifest.json'), encoding='utf-8'))
        st = man['styles'][0]
        return True, f"{config.STYLE_NAMES.get(sel['resolved'], sel['resolved'])}：主图 {len(st['mains'])} 张 / 详情 {len(st['details'])} 张"
    except Exception:
        return True, '制作完成'


def _run_restyle(job_id, item):
    pid = item['pid']

    def stage_fn(line):
        if '[render]' in line:
            return '出图打包'
        if '[workbench]' in line or 'written' in line and 'workbench' in line:
            return '更新工作台'
        if '[report]' in line:
            return '归档报告'
        return ''

    rc, out = _exec(job_id, item['key'], pid,
                    [os.path.join(_SCRIPTS, 'build.py'), pid, '--only', 'render,workbench,report'], stage_fn)
    if rc != 0:
        return False, _short_reason(out, '换风格失败')
    # 出图成功后清掉「制作产物已清理」标记（重新出图恢复了产物）
    P = paths.get(pid)
    try:
        clp = P.data_path('cleanup.json')
        if os.path.exists(clp):
            cl = json.load(open(clp, encoding='utf-8')) or {}
            if cl.pop('outputs_cleaned_at', None):
                json.dump(cl, open(clp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except Exception:
        pass
    sel = config.load_selection(pid)
    return True, f"已按 {config.STYLE_NAMES.get(sel['resolved'], sel['resolved'])} 重新出图"
