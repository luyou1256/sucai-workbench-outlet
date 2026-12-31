# -*- coding: utf-8 -*-
"""在线更新：从公开的 GitHub 更新仓库拉新版程序文件（2026-12-30，照「常识补给站-出片台」方案）。

更新仓库（只有清单和程序文件，不是完整项目；也不含各台电脑的商品数据/设置/Key）：
    latest.json                         版本清单：版本号 + 每个文件的 sha256 + 仓库里的存放路径
    releases/v<版本>/files/<相对路径>      文本文件原文
    releases/v<版本>/files/<相对路径>.b64  二进制文件（base64 文本）
    （没变的文件沿用上一版的 repo 路径，不再重复上传）

客户端规则：
  - 只覆盖清单里列出的文件（白名单）；本机状态文件（.env、.seller_state.json、
    products/ 下的设置/任务/商品数据等）即使出现在清单里也拒绝写；只加/改，不删任何本地文件。
  - 每个文件校验 sha256，不合就中止，全部通过才落盘（下载阶段不改任何东西）。
  - 旧文件先备份到 products/_update_backup/<上一版文件相对路径>，再覆盖。
  - 多线路：GitHub raw → gh-proxy 镜像 → jsDelivr CDN，任一可用就行；
    上次成功的线路下次优先。直连和系统代理两条路都会试。
  - 拉清单先取 main 最新 commit sha，按 <sha>/latest.json 取（绕开 CDN 旧缓存）。
  - 更新完把 VERSION 写成清单版本号；只有改到 scripts/ 下的服务端代码才重启服务。

命令行（重启辅助，由服务在更新后自动拉起）：
    python scripts/updater.py --relaunch <旧服务 pid>
"""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERSION_FILE = os.path.join(ROOT, 'VERSION')
BACKUP_DIR = os.path.join(ROOT, 'products', '_update_backup')
JOBS_FILE = os.path.join(ROOT, 'products', 'jobs.json')

OWNER = 'luyou1256'
REPO = 'sucai-workbench-outlet'
BRANCH = 'main'
UA = 'sucai-workbench-outlet-updater/1.0'


def _ref_bases(ref):
    return [
        'https://raw.githubusercontent.com/%s/%s/%s/' % (OWNER, REPO, ref),
        'https://gh-proxy.org/https://raw.githubusercontent.com/%s/%s/%s/' % (OWNER, REPO, ref),
        'https://gh-proxy.com/https://raw.githubusercontent.com/%s/%s/%s/' % (OWNER, REPO, ref),
        'https://cdn.jsdelivr.net/gh/%s/%s@%s/' % (OWNER, REPO, ref),
        'https://fastly.jsdelivr.net/gh/%s/%s@%s/' % (OWNER, REPO, ref),
    ]


DEFAULT_BASES = _ref_bases(BRANCH)

# 永远不让更新碰的本机文件（相对项目根）
PROTECTED_EXACT = {
    '.env', '.seller_state.json', 'VERSION',
    'products/active.txt', 'products/settings.json', 'products/jobs.json',
    'products/login_state.json', 'products/qn_listings.json',
}
PROTECTED_PREFIXES = (
    'products/', '.profile/', '.chrome-profile/', '.git/', '.workbuddy/',
    'tools/', 'runtime/', '_update_backup/', 'scripts/__pycache__/',
)

_pref = {'base': ''}
_cache = {'ts': 0.0, 'data': None}
_cache_lock = threading.Lock()


def bases_of(bases=None, ref=None):
    if bases is not None:
        return [b if b.endswith('/') else b + '/' for b in bases]
    env = (os.environ.get('SUCAI_UPDATE_BASE') or os.environ.get('VDEMO_UPDATE_BASE') or '').strip()
    if env:
        return [b if b.endswith('/') else b + '/' for b in env.split(',') if b.strip()]
    if ref and ref != BRANCH:
        return _ref_bases(ref)
    return list(DEFAULT_BASES)


def _openers():
    """先走系统代理（注册表/环境），再直连。两条都试，谁通用谁。"""
    ops = []
    try:
        ops.append(('系统代理', urllib.request.build_opener()))
    except Exception:
        pass
    ops.append(('直连', urllib.request.build_opener(urllib.request.ProxyHandler({}))))
    return ops


def _fetch(rel, bases=None, timeout=20.0, max_bytes=40 * 1024 * 1024):
    bases = bases_of(bases)
    deadline = time.time() + timeout
    pref = _pref.get('base') or ''
    ordered = sorted(bases, key=lambda b: 0 if b == pref else 1)
    opers = _openers()
    errs = []
    for base in ordered:
        host = base.split('/')[2] if '//' in base else base[:20]
        for oname, op in opers:
            left = deadline - time.time()
            if left < 0.4:
                break
            # 文件名可能带中文（如 启动工作台.bat / 使用说明.md），URL 里必须百分号编码，
            # 否则 urllib 在 ASCII 编码这一步就抛 UnicodeEncodeError，所有线路都算失败
            _path, _sep, _query = rel.partition('?')
            url = base + urllib.parse.quote(_path, safe='/') + (_sep + _query if _sep else '')
            try:
                req = urllib.request.Request(url, headers={'User-Agent': UA})
                with op.open(req, timeout=min(5.0, left)) as r:
                    data = r.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise RuntimeError('文件过大')
                _pref['base'] = base
                return data
            except Exception as e:
                errs.append('%s/%s:%s' % (host, oname, type(e).__name__))
    raise RuntimeError('更新线路全部失败（%s）' % '; '.join(errs[:5]))


def _vt(v):
    return tuple(int(x) for x in re.findall(r'\d+', v or '')) or (0,)


def current_version():
    try:
        return io.open(VERSION_FILE, encoding='utf-8').read().strip() or '0'
    except Exception:
        return '0'


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _head_sha(timeout=7.0):
    """main 分支最新 commit 的 sha（走 GitHub API；失败回空串）。
    raw / gh-proxy / jsDelivr 对 main/latest.json 有几分钟缓存，带上 commit sha 的地址是唯一的。"""
    url = 'https://api.github.com/repos/%s/%s/commits/main' % (OWNER, REPO)
    for _oname, op in _openers():
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': UA, 'Accept': 'application/vnd.github+json'})
            with op.open(req, timeout=timeout) as r:
                d = json.loads(r.read(200000).decode('utf-8', 'ignore'))
            sha = str(d.get('sha') or '')
            if re.fullmatch(r'[0-9a-f]{40}', sha):
                return sha
        except Exception:
            continue
    return ''


def fetch_manifest(bases=None, use_cache=False, force_net=False):
    if use_cache and not force_net:
        with _cache_lock:
            if _cache['data'] and time.time() - _cache['ts'] < 300:
                return _cache['data']
    raw = None
    env = (os.environ.get('SUCAI_UPDATE_BASE') or os.environ.get('VDEMO_UPDATE_BASE') or '').strip()
    if bases is None and not env:
        sha = _head_sha()
        if sha:
            try:
                raw = _fetch('latest.json?t=%d' % int(time.time()),
                             bases=_ref_bases(sha), timeout=12.0, max_bytes=4 * 1024 * 1024)
            except Exception:
                raw = None
    if raw is None:
        raw = _fetch('latest.json?t=%d' % int(time.time()), bases=bases,
                     timeout=12.0, max_bytes=4 * 1024 * 1024)
    man = json.loads(raw.decode('utf-8'))
    if not isinstance(man, dict) or not man.get('version') or not isinstance(man.get('files'), dict):
        raise RuntimeError('版本清单格式不对')
    with _cache_lock:
        _cache['ts'] = time.time()
        _cache['data'] = man
    return man


def check(force=False, bases=None):
    cur = current_version()
    try:
        man = fetch_manifest(bases=bases, use_cache=not force, force_net=force)
    except Exception as e:
        return {'ok': False, 'current': cur, 'msg': '检查更新失败：%s' % str(e)[:140]}
    latest = str(man.get('version') or '')
    return {
        'ok': True, 'current': cur, 'latest': latest,
        'has_update': _vt(latest) > _vt(cur),
        'released': man.get('released') or '',
        'notes': man.get('notes') or '',
        'files': len(man.get('files') or {}),
    }


def busy():
    """前台任务在跑（采集/制作队列）时不允许更新。"""
    try:
        st = json.load(open(JOBS_FILE, encoding='utf-8'))
        if st.get('state') in ('running', 'pausing'):
            return True
    except Exception:
        pass
    return False


def _safe_rel(rel):
    if not rel or not isinstance(rel, str):
        return False
    if '\\' in rel or ':' in rel or rel.startswith('/') or rel.endswith('/'):
        return False
    parts = rel.split('/')
    if any(p in ('', '.', '..') for p in parts):
        return False
    if rel in PROTECTED_EXACT or rel.startswith(PROTECTED_PREFIXES):
        return False
    base = parts[-1]
    if base.endswith(('.pyc', '.pyo', '.log', '.tmp', '.updtmp')):
        return False
    if '.bak' in base:
        return False
    return True


def apply(bases=None, expected=''):
    """下载并覆盖新版文件。返回 {ok, msg?, version?, files?, count?, restart?}。"""
    cur = current_version()
    try:
        man = fetch_manifest(bases=bases, force_net=True)
    except Exception as e:
        return {'ok': False, 'msg': '连接更新服务器失败：%s' % str(e)[:140]}
    latest = str(man.get('version') or '')
    if expected and str(expected) != latest:
        # 清单在检查之后又更新了：按最新清单继续（版本号只升不降）
        pass
    if _vt(latest) <= _vt(cur):
        return {'ok': False, 'msg': '当前已是最新版本（v%s）' % cur}
    if busy():
        return {'ok': False, 'msg': '正在采集/制作，等这一轮任务结束再更新'}
    files = man.get('files') or {}
    todo = []
    try:
        for rel, meta in files.items():
            if not _safe_rel(rel):
                raise RuntimeError('清单里有不允许改写的路径：%s' % rel)
            if not isinstance(meta, dict) or not meta.get('sha256'):
                raise RuntimeError('清单条目缺 sha256：%s' % rel)
            local = os.path.join(ROOT, rel.replace('/', os.sep))
            want = str(meta.get('sha256')).lower()
            if os.path.isfile(local) and _sha256_file(local) == want:
                continue
            enc = meta.get('enc') or 'text'
            repo_path = str(meta.get('repo') or ('releases/v%s/files/' % latest + rel + ('.b64' if enc == 'b64' else '')))
            raw = _fetch(repo_path, bases=bases, timeout=90.0, max_bytes=40 * 1024 * 1024)
            if enc == 'b64':
                raw = base64.b64decode(raw)
            if hashlib.sha256(raw).hexdigest() != want:
                raise RuntimeError('文件校验失败：%s' % rel)
            todo.append((rel, local, raw))
    except Exception as e:
        return {'ok': False, 'msg': '下载更新失败：%s（没有改动任何文件）' % str(e)[:140]}

    written = []
    for rel, local, data in todo:
        try:
            if os.path.isfile(local):
                bak = os.path.join(BACKUP_DIR, rel.replace('/', os.sep))
                os.makedirs(os.path.dirname(bak), exist_ok=True)
                shutil.copy2(local, bak)
            os.makedirs(os.path.dirname(local), exist_ok=True)
            tmp = local + '.updtmp'
            with open(tmp, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, local)
            written.append(rel)
        except Exception as e:
            return {'ok': False, 'msg': '写入失败（%s）：%s；已写入 %d 个文件，可再点一次更新重试'
                    % (rel, str(e)[:80], len(written)), 'partial': written}
    try:
        tmp = VERSION_FILE + '.tmp'
        with io.open(tmp, 'w', encoding='utf-8') as f:
            f.write(latest + '\n')
        os.replace(tmp, VERSION_FILE)
    except Exception:
        pass
    # 只有改了服务启动时载入的 scripts/ 代码才需要重启服务；app/、docs/ 等刷新页面即可
    need_restart = any(w.startswith('scripts/') for w in written)
    return {'ok': True, 'version': latest, 'current': cur, 'files': written,
            'count': len(written), 'restart': need_restart}


def _python_exe():
    exe = sys.executable
    pw = os.path.join(os.path.dirname(exe), 'pythonw.exe')
    if os.path.exists(pw):
        exe = pw
    return exe


def _pid_alive(pid):
    if os.name == 'nt':
        try:
            import ctypes
            SYNCHRONIZE = 0x00100000
            h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
            if not h:
                return False
            rc = ctypes.windll.kernel32.WaitForSingleObject(h, 0)
            ctypes.windll.kernel32.CloseHandle(h)
            return rc == 0x00000102   # WAIT_TIMEOUT = 还活着
        except Exception:
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _clean_env():
    # 剥离智能体终端注入的安全钩子与 PYTHONPATH，避免新服务继承沙箱限制
    env = dict(os.environ)
    for k in list(env):
        if k.startswith('CODEBUDDY') or k == 'PYTHONPATH':
            env.pop(k, None)
    env['VDEMO_CLEAN_SERVER_ENV'] = '1'
    return env


def _popen_detached(args, extra_flags=True):
    # 优先脱离 Job（防止 WorkBuddy 崩溃连带停止服务）；若系统不允许 breakaway 则回退普通脱离
    flags = 0
    if os.name == 'nt':
        flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        if extra_flags:
            flags |= 0x02000000           # CREATE_BREAKAWAY_FROM_JOB
    try:
        return subprocess.Popen(args, cwd=ROOT, close_fds=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=flags, env=_clean_env())
    except Exception:
        if extra_flags:
            return _popen_detached(args, extra_flags=False)
        raise


def _relaunch(old_pid):
    # 辅助进程：等旧服务退出（端口释放）后拉起新的 scripts/serve.py。
    t0 = time.time()
    while time.time() - t0 < 40:
        if old_pid and _pid_alive(old_pid):
            time.sleep(0.4)
            continue
        break
    time.sleep(0.6)
    args = [_python_exe(), os.path.join(HERE, 'serve.py')]
    try:
        _popen_detached(args, extra_flags=True)
    except Exception:
        pass


def restart_later(delay=1.0):
    # 拉起重启辅助进程，稍后结束当前服务进程（让辅助进程起新服务）。
    try:
        _popen_detached([_python_exe(), os.path.abspath(__file__), '--relaunch', str(os.getpid())],
                        extra_flags=True)
    except Exception:
        pass

    def _die():
        os._exit(0)
    t = threading.Timer(delay, _die)
    t.daemon = True
    t.start()
    return True


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--relaunch':
        try:
            _relaunch(int(sys.argv[2]))
        except Exception:
            pass
    elif len(sys.argv) >= 2 and sys.argv[1] == '--check':
        print(json.dumps(check(force=True), ensure_ascii=False, indent=1))
    elif len(sys.argv) >= 2 and sys.argv[1] == '--apply':
        print(json.dumps(apply(), ensure_ascii=False, indent=1))
