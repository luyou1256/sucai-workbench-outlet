# -*- coding: utf-8 -*-
"""采集页「待采集宝贝」列表持久化（products/pending_collect.json）。

只存已导入但还没采集完成的商品链接：
  - 导入 CSV/TXT 或粘贴链接时合并进来（按商品 ID 去重）；
  - 本机已经有完整采集资料（product.json）的自动移出；
  - 采集成功立即移出（由 jobs.py 回调 mark_success，list_items 也会兜底自动剔除）；
  - 采集失败留在列表里并记下失败原因，方便之后勾选重试；
  - 手动停止/暂停剩余的仍然保留为待采集状态，不丢。
"""
import os, re, json, time, threading
import paths

STORE_PATH = os.path.join(paths.PRODUCTS, 'pending_collect.json')
_lock = threading.RLock()


def _is_collected(pid):
    try:
        return os.path.exists(paths.get(pid).data_path('product.json'))
    except Exception:
        return False


def _load_raw():
    try:
        st = json.load(open(STORE_PATH, encoding='utf-8'))
        if isinstance(st, dict) and isinstance(st.get('items'), list):
            return st['items']
    except Exception:
        pass
    return []


def _save_raw(items):
    os.makedirs(os.path.dirname(STORE_PATH), exist_ok=True)
    tmp = STORE_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'updated_at': time.time(), 'items': items}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STORE_PATH)


def _running_pids():
    try:
        import jobs
        cur = jobs.snapshot()
        if cur.get('busy') and cur.get('type') == 'collect':
            return {str(it.get('pid')) for it in (cur.get('items') or []) if it.get('state') == 'running'}
    except Exception:
        pass
    return set()


def list_items():
    """返回带状态与原因的待采集列表；顺手清掉本机已采集成功的条目并落盘。"""
    with _lock:
        raw = _load_raw()
        clean, changed = [], False
        seen = set()
        for it in raw:
            pid = str((it or {}).get('pid') or '').strip()
            if not re.fullmatch(r'\d{6,}', pid) or pid in seen:
                changed = True
                continue
            seen.add(pid)
            if _is_collected(pid):
                changed = True
                continue
            row = dict(it)
            row['pid'] = pid
            clean.append(row)
        run_pids = _running_pids()
        for row in clean:
            pid = row['pid']
            if pid in run_pids:
                row['status'] = 'running'
                row['reason'] = ''
            elif row.get('fail_reason'):
                row['status'] = 'failed'
                row['reason'] = row.get('fail_reason') or '采集失败'
            else:
                row['status'] = 'pending'
                row['reason'] = ''
        if changed:
            slim = [{k: r[k] for k in ('pid', 'link', 'added_at', 'fail_reason') if k in r} for r in clean]
            _save_raw(slim)
        return clean


def add_items(pairs):
    """pairs: [(pid, link)]。返回 {added, existing, dup, total}。"""
    with _lock:
        raw = _load_raw()
        keep, seen = [], set()
        for it in raw:
            pid = str((it or {}).get('pid') or '').strip()
            if not re.fullmatch(r'\d{6,}', pid) or pid in seen or _is_collected(pid):
                continue
            seen.add(pid)
            keep.append(it)
        added, dup, existing = 0, 0, 0
        for pid, link in (pairs or []):
            pid = str(pid or '').strip()
            if not re.fullmatch(r'\d{6,}', pid):
                continue
            if _is_collected(pid):
                existing += 1
                continue
            if pid in seen:
                dup += 1
                continue
            seen.add(pid)
            keep.append({'pid': pid, 'link': link or f'https://item.taobao.com/item.htm?id={pid}',
                         'added_at': time.time(), 'fail_reason': ''})
            added += 1
        _save_raw(keep)
        return {'added': added, 'existing': existing, 'dup': dup, 'total': len(keep)}


def remove_items(pids):
    want = {str(x or '').strip() for x in (pids or []) if str(x or '').strip()}
    if not want:
        return 0
    run_pids = _running_pids()
    with _lock:
        raw = _load_raw()
        new_list = [it for it in raw if str(it.get('pid')) not in want or str(it.get('pid')) in run_pids]
        removed = len(raw) - len(new_list)
        if removed:
            _save_raw(new_list)
        return removed


def clear_items():
    with _lock:
        run_pids = _running_pids()
        raw = _load_raw()
        new_list = [it for it in raw if str(it.get('pid')) in run_pids]
        removed = len(raw) - len(new_list)
        _save_raw(new_list)
        return removed


def mark_success(pid):
    try:
        remove_items([pid])
    except Exception:
        pass


def mark_failed(pid, reason):
    pid = str(pid or '').strip()
    if not pid:
        return
    with _lock:
        try:
            raw = _load_raw()
            changed = False
            for it in raw:
                if str(it.get('pid')) == pid:
                    it['fail_reason'] = str(reason or '采集失败')[:120]
                    changed = True
                    break
            if changed:
                _save_raw(raw)
        except Exception:
            pass
