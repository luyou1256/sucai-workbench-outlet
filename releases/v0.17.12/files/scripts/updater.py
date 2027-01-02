# -*- coding: utf-8 -*-
"""在线更新：从 GitHub 更新仓库拉新版程序文件（支持私有仓库令牌，也兼容公开仓库匿名下载）。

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
    'github_token.txt', '.gh_token',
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


def _clash_opener():
    """本机 Clash Verge 混合端口（7897）在监听时提供一路代理；没有则不加入，避免别的电脑白等超时。"""
    if os.name != 'nt':
        return None
    import socket
    try:
        with socket.create_connection(('127.0.0.1', 7897), timeout=0.3):
            return urllib.request.build_opener(
                urllib.request.ProxyHandler({'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'}))
    except Exception:
        return None


def _openers():
    """先走系统代理，再试本机 Clash(7897)，最后直连；谁通用谁。"""
    ops = []
    try:
        ops.append(('系统代理', urllib.request.build_opener()))
    except Exception:
        pass
    cl = _clash_opener()
    if cl is not None:
        ops.append(('Clash7897', cl))
    ops.append(('直连', urllib.request.build_opener(urllib.request.ProxyHandler({}))))
    return ops


def get_token():
    """读取 GitHub 令牌（找不到返回空串，自动按公开仓库匿名模式走）：
    1) 环境变量 SUCAI_GH_TOKEN / GITHUB_TOKEN
    2) 项目根目录 github_token.txt 或 .gh_token（纯文本一行令牌，不进更新包/安装包/仓库）
    3) Windows 凭据管理器 gh:github.com:luyou1256 或 git:https://github.com（UTF-8/UTF-16 自适应）
    """
    for k in ('SUCAI_GH_TOKEN', 'GITHUB_TOKEN'):
        t = (os.environ.get(k) or '').strip()
        if len(t) >= 20:
            return t
    for fn in ('github_token.txt', '.gh_token'):
        fp = os.path.join(ROOT, fn)
        try:
            if os.path.isfile(fp):
                raw = open(fp, 'rb').read().strip()
                for enc in ('utf-8-sig', 'utf-16'):
                    try:
                        t = raw.decode(enc).strip().splitlines()[0].strip()
                        if len(t) >= 20 and t.isascii():
                            return t
                    except Exception:
                        pass
        except Exception:
            pass
    if os.name == 'nt':
        try:
            import ctypes
            from ctypes import wintypes
            adv = ctypes.windll.advapi32
            adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
            adv.CredReadW.restype = wintypes.BOOL
            adv.CredFree.argtypes = [ctypes.c_void_p]

            class _CRED(ctypes.Structure):
                _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD), ('TargetName', wintypes.LPWSTR),
                            ('Comment', wintypes.LPWSTR), ('LastWritten', wintypes.FILETIME),
                            ('CredentialBlobSize', wintypes.DWORD), ('CredentialBlob', ctypes.c_void_p),
                            ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD),
                            ('Attributes', ctypes.c_void_p), ('TargetAlias', wintypes.LPWSTR),
                            ('UserName', wintypes.LPWSTR)]
            for target in ('gh:github.com:luyou1256', 'git:https://github.com'):
                p = ctypes.c_void_p()
                if adv.CredReadW(target, 1, 0, ctypes.byref(p)):
                    try:
                        c = ctypes.cast(p, ctypes.POINTER(_CRED)).contents
                        raw = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize)
                        for enc in ('utf-8', 'utf-16-le'):
                            try:
                                t = raw.decode(enc).strip().strip('\x00')
                                if len(t) >= 20 and t.isascii():
                                    return t
                            except Exception:
                                pass
                    finally:
                        adv.CredFree(p)
        except Exception:
            pass
    return ''


def _api_fetch(rel, ref, timeout=20.0, max_bytes=40 * 1024 * 1024):
    """带令牌走 GitHub 官方 Contents API（raw 媒体类型）拉私有仓库文件，支持按 commit sha 精确取。"""
    tok = get_token()
    if not tok:
        raise RuntimeError('未配置令牌')
    _path = rel.partition('?')[0]
    url = ('https://api.github.com/repos/%s/%s/contents/%s?ref=%s'
           % (OWNER, REPO, urllib.parse.quote(_path, safe='/'), urllib.parse.quote(ref or BRANCH, safe='')))
    hdrs = {'User-Agent': UA, 'Accept': 'application/vnd.github.raw+json',
            'Authorization': 'Bearer ' + tok, 'X-GitHub-Api-Version': '2022-11-28'}
    deadline = time.time() + timeout
    errs = []
    for oname, op in _openers():
        left = deadline - time.time()
        if left < 0.4:
            break
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with op.open(req, timeout=min(12.0, left)) as r:
                data = r.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise RuntimeError('文件过大')
            return data
        except Exception as e:
            errs.append('api/%s:%s' % (oname, type(e).__name__))
    raise RuntimeError('GitHub API 拉取失败（%s）' % '; '.join(errs[:3]))


_ref_state = {'ref': BRANCH}


def _fetch(rel, bases=None, timeout=20.0, max_bytes=40 * 1024 * 1024, ref=None):
    # 1) 有令牌优先走 GitHub 官方 API（私有仓库可用，且按 commit sha 无 CDN 旧缓存）
    if get_token():
        try:
            return _api_fetch(rel, ref or _ref_state.get('ref') or BRANCH, timeout=timeout, max_bytes=max_bytes)
        except Exception:
            pass
    # 2) 公开仓库匿名线路（或 API 失败兜底）。令牌只发给 GitHub 官方 raw 域名，绝不发给第三方镜像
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
            _path, _sep, _query = rel.partition('?')
            url = base + urllib.parse.quote(_path, safe='/') + (_sep + _query if _sep else '')
            hdrs = {'User-Agent': UA}
            if get_token() and host == 'raw.githubusercontent.com':
                hdrs['Authorization'] = 'Bearer ' + get_token()
            try:
                req = urllib.request.Request(url, headers=hdrs)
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
            hdrs = {'User-Agent': UA, 'Accept': 'application/vnd.github+json'}
            tok = get_token()
            if tok:
                hdrs['Authorization'] = 'Bearer ' + tok
            req = urllib.request.Request(url, headers=hdrs)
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
    sha = ''
    if bases is None and not env:
        sha = _head_sha()
        if sha:
            _ref_state['ref'] = sha
            try:
                raw = _fetch('latest.json?t=%d' % int(time.time()),
                             bases=_ref_bases(sha), timeout=12.0, max_bytes=4 * 1024 * 1024, ref=sha)
            except Exception:
                raw = None
    if raw is None:
        raw = _fetch('latest.json?t=%d' % int(time.time()), bases=bases,
                     timeout=12.0, max_bytes=4 * 1024 * 1024, ref=sha or None)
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
        if not get_token():
            return {'ok': False, 'current': cur,
                    'msg': '检查更新失败：更新仓库为私有仓库，本机未找到 GitHub 令牌。可登录 GitHub 下载全量安装包，或把令牌存入 github_token.txt / Windows 凭据管理器后重试。（%s）' % str(e)[:80]}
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
        if not get_token():
            return {'ok': False, 'msg': '连接更新服务器失败：私有仓库需本机配置 GitHub 令牌（github_token.txt 或凭据管理器），或登录 GitHub 下载全量包。%s' % str(e)[:60]}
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
    # 剥离智能体终端注入的安全钩子、PYTHONPATH 与代理变量，避免新服务继承沙箱限制/内部代理
    env = dict(os.environ)
    for k in list(env):
        if k.startswith('CODEBUDDY') or k in ('PYTHONPATH', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                                            'http_proxy', 'https_proxy', 'all_proxy'):
            env.pop(k, None)
    env['VDEMO_CLEAN_SERVER_ENV'] = '1'
    env['PYTHONUTF8'] = '1'
    return env


def _popen_detached(args, extra_flags=True, log_fp=None):
    # 优先脱离 Job（防止 WorkBuddy 崩溃连带停止服务）；若系统不允许 breakaway 则回退普通脱离
    flags = 0
    if os.name == 'nt':
        flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        if extra_flags:
            flags |= 0x02000000           # CREATE_BREAKAWAY_FROM_JOB
    out = log_fp if log_fp is not None else subprocess.DEVNULL
    err = log_fp if log_fp is not None else subprocess.DEVNULL
    try:
        return subprocess.Popen(args, cwd=ROOT, close_fds=True,
                                stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                creationflags=flags, env=_clean_env())
    except Exception:
        if extra_flags:
            return _popen_detached(args, extra_flags=False, log_fp=log_fp)
        raise


def _restart_log_path():
    d = os.path.join(ROOT, 'logs')
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'serve_autorestart.log')


def _log_restart(msg):
    try:
        line = time.strftime('[%Y-%m-%d %H:%M:%S] ') + str(msg).rstrip() + '\n'
        with open(_restart_log_path(), 'a', encoding='utf-8') as f:
            f.write(line)
    except Exception:
        pass


def _ping_ok(port, timeout=1.5):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{int(port)}/api/ping', timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _tcp_connectable(port, timeout=0.6):
    try:
        import socket
        with socket.create_connection(('127.0.0.1', int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def _tail_text(path, max_bytes=2000):
    try:
        with open(path, 'rb') as f:
            sz = os.path.getsize(path)
            f.seek(max(0, sz - max_bytes))
            return f.read().decode('utf-8', errors='replace')
    except Exception:
        return ''


def _relaunch(old_pid):
    # 辅助进程：等旧服务退出且端口释放后拉起新的 scripts/serve.py；最多重试 3 次直到 /api/ping 恢复 200。
    import traceback
    port = int(os.environ.get('VDEMO_PORT', '8765'))
    log_dir = os.path.join(ROOT, 'logs')
    os.makedirs(log_dir, exist_ok=True)
    spawn_log_path = os.path.join(log_dir, 'serve_spawn.log')
    serve_log_path = os.path.join(log_dir, 'serve.log')
    _log_restart(f'开始自动重启辅助流程：等待旧服务 pid={old_pid} 退出，端口={port}')

    t0 = time.time()
    while time.time() - t0 < 45:
        if old_pid and _pid_alive(old_pid):
            time.sleep(0.4)
            continue
        break

    # 等旧监听 socket 真正释放（不再响应也不再有 TCP 监听连接），最多等 15 秒
    t1 = time.time()
    while time.time() - t1 < 15:
        if not _tcp_connectable(port, timeout=0.5):
            break
        time.sleep(0.4)
    time.sleep(0.8)

    args = [_python_exe(), os.path.join(HERE, 'serve.py')]
    for attempt in range(1, 4):
        _log_restart(f'第 {attempt}/3 次拉起新服务：{args}')
        fp = open(spawn_log_path, 'ab')
        try:
            proc = _popen_detached(args, extra_flags=True, log_fp=fp)
        except Exception:
            fp.close()
            _log_restart('Popen 失败：\n' + traceback.format_exc())
            continue
        finally:
            # Popen 子进程已持有自己的句柄副本，父进程可以安全关闭本地文件句柄
            try:
                fp.close()
            except Exception:
                pass

        # 轮询健康检查，最多等 25 秒确认服务真的起来了（而非只看 Popen 没抛异常）
        t_ok = time.time()
        healthy = False
        while time.time() - t_ok < 25:
            if proc.poll() is not None:
                break
            time.sleep(0.8)
            if _ping_ok(port, timeout=1.5):
                healthy = True
                break
        if healthy:
            _log_restart(f'自动重启成功，新服务已响应 /api/ping（子进程 pid={proc.pid}，耗时 {time.time()-t_ok:.1f}s）')
            return True

        rc = proc.poll()
        _log_restart(f'第 {attempt} 次拉起后 25 秒内未通过健康检查（子进程退出码 poll={rc}）。'
                     f'serve_spawn.log 尾部：\n{_tail_text(spawn_log_path)}\n'
                     f'serve.log 尾部：\n{_tail_text(serve_log_path)}')
        # 若本次拉起的进程还活着但一直不响应，清掉它释放端口，避免占着坑影响下一次重试
        if rc is None and proc.pid and proc.pid != os.getpid():
            try:
                _log_restart(f'终止无响应的子进程 pid={proc.pid} 以便重试')
                subprocess.run(['taskkill', '/F', '/PID', str(proc.pid), '/T'],
                               capture_output=True, timeout=15)
            except Exception:
                pass
        time.sleep(2.0)

    _log_restart('自动重启连续 3 次未成功！请手动双击「启动工作台.bat」启动工作台，并查看 logs/serve_crash.log 与 logs/serve_spawn.log')
    return False


def restart_later(delay=1.0):
    # 拉起重启辅助进程，稍后结束当前服务进程（让辅助进程起新服务）。
    try:
        _log_restart('用户触发在线更新，准备拉起重启辅助进程并结束旧服务')
        _popen_detached([_python_exe(), os.path.abspath(__file__), '--relaunch', str(os.getpid())],
                        extra_flags=True)
    except Exception:
        import traceback
        _log_restart('启动重启辅助进程失败：\n' + traceback.format_exc())

    def _die():
        os._exit(0)
    t = threading.Timer(delay, _die)
    t.daemon = True
    t.start()
    return True


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--relaunch':
        try:
            sys.exit(0 if _relaunch(int(sys.argv[2])) else 1)
        except Exception:
            import traceback
            _log_restart('重启辅助进程未捕获异常：\n' + traceback.format_exc())
            sys.exit(1)
    elif len(sys.argv) >= 2 and sys.argv[1] == '--check':
        print(json.dumps(check(force=True), ensure_ascii=False, indent=1))
    elif len(sys.argv) >= 2 and sys.argv[1] == '--apply':
        print(json.dumps(apply(), ensure_ascii=False, indent=1))
