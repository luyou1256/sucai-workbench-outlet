# -*- coding: utf-8 -*-
# 发货台账：记录已上架宝贝的「货源信息（上家链接/价格/关键词/网盘）」与「店铺宝贝信息」。
# 存储在根目录 data/ledger.json（不在 app/scripts/docs/shared 打包目录内，也不会进 products/ 被清理误删）。
# 两层结构：sources 按货源共享（同一素材铺到多个店只买一次、共用一个网盘链接）；items 每行代表某店一个宝贝。
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PATH = os.path.join(ROOT, 'data', 'ledger.json')

# 内置发货话术模板：{url} 自动替换为网盘链接，{code} 自动替换为提取码；缺占位符时自动补齐，避免漏发链接
DEFAULT_MESSAGES = [
    '您好！您购买的资料已经整理好啦～\n百度网盘链接：{url}\n提取码：{code}\n收到后请及时保存到自己网盘，下载有问题随时喊我哦。',
    '亲，感谢购买！资料下载地址在下面，请查收：\n{url}\n提取码：{code}\n小提示：建议先转存再下载，链接失效可联系我补发。',
    '您好，您的宝贝已发货～\n资料网盘：{url}（提取码：{code}）\n文件较大，推荐用电脑端下载更稳定，祝您使用顺利！',
    '亲，资料给您发过来啦：\n链接：{url}\n密码：{code}\n记得及时转存哈，如有解压或使用问题欢迎留言～',
    '您好，感谢支持！\n本次购买的素材已放在百度网盘：\n{url}\n提取码：{code}\n下载后请核对文件数量，有任何问题随时联系我处理。',
]

_LOCK = threading.RLock()

# 提取搜索关键词时去掉的形态/后缀词（保留主题词，如 天地龙鳞、中国风、婚礼、街舞等）
_STOP_WORDS = [
    '舞台大屏幕背景视频素材', 'LED大屏幕背景视频', 'LED大屏背景视频素材', 'LED大屏背景视频',
    '大屏幕背景视频素材', '大屏幕背景视频', '高清背景视频素材', '舞台背景视频素材',
    '背景视频素材', '视频素材', '背景视频', '大屏幕', 'LED大屏', 'LED屏幕', '舞台背景',
    '高清无水印', '高清素材', '配乐成品', '成品配乐', '伴奏成品', '自动发货', '网盘发货',
    '秒发', '包更新', '永久更新', '素材', '模板', '高清', '新款', '爆款', '热卖', '下载',
]


def _now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def ledger_path():
    return os.environ.get('VDEMO_LEDGER_PATH') or DEFAULT_PATH


def extract_keyword(title, maxlen=22):
    s = str(title or '').strip()
    # 去【】（）()[] 包裹的促销/规格说明
    s = re.sub(r'[【\[（(][^】\]）)]*[】\]）)]', ' ', s)
    s = re.sub(r'https?://\S+', ' ', s)
    for w in _STOP_WORDS:
        s = s.replace(w, ' ')
    # 去掉分隔符，只保留中英文数字空格
    s = re.sub(r'[^0-9A-Za-z\u4e00-\u9fff]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) > maxlen:
        s = s[:maxlen].strip()
    return s


def _norm_messages(val):
    if not isinstance(val, list):
        return list(DEFAULT_MESSAGES)
    out = []
    for m in val:
        s = str(m or '').strip()
        if s:
            out.append(s[:1000])
        if len(out) >= 50:
            break
    return out or list(DEFAULT_MESSAGES)


def _empty():
    return {'version': 1, 'shops': ['主店'], 'sources': {}, 'items': [],
            'messages': list(DEFAULT_MESSAGES), 'updated_at': ''}


def load():
    fp = ledger_path()
    with _LOCK:
        if not os.path.exists(fp):
            return _empty()
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            return _empty()
        if not isinstance(d, dict):
            return _empty()
        base = _empty()
        base.update(d)
        if not isinstance(base.get('shops'), list) or not base['shops']:
            base['shops'] = ['主店']
        if not isinstance(base.get('sources'), dict):
            base['sources'] = {}
        if not isinstance(base.get('items'), list):
            base['items'] = []
        base['messages'] = _norm_messages(base.get('messages'))
        return base


def _save(d):
    fp = ledger_path()
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    d['updated_at'] = _now()
    tmp = fp + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)


def _local_price_default():
    try:
        import config
        st = config.load_settings() or {}
        v = st.get('qn_price')
        if v is not None and str(v).strip() != '':
            return ('%.2f' % float(v)).rstrip('0').rstrip('.') if isinstance(v, float) else str(v)
    except Exception:
        pass
    return '6'


def _str(v, maxlen=None):
    s = '' if v is None else str(v).strip()
    return s[:maxlen] if maxlen else s


def _src_for(d, sid):
    src = d['sources'].get(sid)
    if not isinstance(src, dict):
        src = {'source_id': sid, 'up_title': '', 'up_url': '', 'up_price': '', 'up_shop': '',
               'kw': '', 'pan_url': '', 'pan_code': '', 'stocked': False, 'stocked_at': '',
               'alt_url': '', 'created_at': _now(), 'updated_at': _now()}
        d['sources'][sid] = src
    return src


def _merge_row(d, it):
    src = d['sources'].get(it.get('source_id')) or {}
    row = dict(it)
    row['shop'] = it.get('shop') or '主店'
    row['orders'] = int(it.get('orders') or 0)
    for k in ('up_title', 'up_url', 'up_price', 'up_shop', 'kw', 'pan_url', 'pan_code', 'alt_url'):
        row[k] = src.get(k) or ''
    row['stocked'] = bool(src.get('stocked'))
    row['stocked_at'] = src.get('stocked_at') or ''
    return row


def _public(d):
    items = []
    # 默认按最近更新时间倒序展示（新出单/刚同步的排前面？保持创建顺序或按 orders 不动，前端自排）
    for it in d['items']:
        items.append(_merge_row(d, it))
    return {'ok': True, 'shops': list(d['shops']), 'items': items,
            'messages': list(d.get('messages') or DEFAULT_MESSAGES),
            'updated_at': d.get('updated_at') or ''}


def list_public():
    with _LOCK:
        return _public(load())


def _pid_snapshot(pid):
    """只读采集/发布记录，提取上家与本地宝贝快照；清理后 product.json 不在也能用已有数据。"""
    import paths
    P = paths.get(pid)
    def _j(name):
        fp = P.data_path(name)
        if not os.path.exists(fp):
            return {}
        try:
            return json.load(open(fp, encoding='utf-8')) or {}
        except Exception:
            return {}
    prod = _j('product.json')
    pub = _j('publish.json')
    qd = _j('qn_draft.json')
    up_item_id = str(prod.get('item_id') or pid)
    up_url = prod.get('item_url') or ('https://item.taobao.com/item.htm?id=%s' % up_item_id)
    # 本地标题：推荐候选或 titles.json
    local_title = prod.get('title') or ''
    try:
        tj = _j('titles.json')
        rec = tj.get('recommended') if isinstance(tj, dict) else None
        cands = tj.get('candidates') if isinstance(tj, dict) else (tj if isinstance(tj, list) else [])
        if isinstance(cands, list) and cands:
            if isinstance(rec, int) and 0 <= rec < len(cands):
                local_title = (cands[rec].get('title') if isinstance(cands[rec], dict) else str(cands[rec])) or local_title
            else:
                local_title = (cands[0].get('title') if isinstance(cands[0], dict) else str(cands[0])) or local_title
    except Exception:
        pass
    # 复用 serve 的 _titles_for 读工作台改过的标题
    try:
        import sys
        srv = sys.modules.get('serve') or sys.modules.get('__main__')
        if srv and hasattr(srv, '_titles_for'):
            ts = srv._titles_for(pid) or []
            rec_t = next((t['title'] for t in ts if t.get('recommended')), ts[0]['title'] if ts else '')
            if rec_t:
                local_title = rec_t
    except Exception:
        pass
    local_item_id = str(pub.get('item_id') or qd.get('item_id') or '').strip()
    return {
        'pid': pid,
        'up_title': _str(prod.get('title'), 300),
        'up_url': _str(up_url, 500),
        'up_price': _str(prod.get('price'), 30),
        'up_shop': _str(prod.get('shop'), 80),
        'up_item_id': up_item_id,
        'local_title': _str(local_title, 200),
        'local_item_id': local_item_id,
        'local_price': _local_price_default(),
        'workbench_exists': bool(os.path.exists(P.workbench)),
    }


def sync_pid(pid, shop='主店'):
    pid = _str(pid, 40)
    if not pid:
        return None
    shop = _str(shop, 30) or '主店'
    snap = _pid_snapshot(pid)
    with _LOCK:
        d = load()
        if shop not in d['shops']:
            d['shops'].append(shop)
        # 匹配优先级：同店同千牛宝贝 ID → 同店同来源 pid → 无则新建
        target = None
        lid = snap['local_item_id']
        if lid:
            for it in d['items']:
                if (it.get('shop') or '主店') == shop and str(it.get('local_item_id') or '') == lid:
                    target = it
                    break
        if target is None:
            for it in d['items']:
                if (it.get('shop') or '主店') == shop and str(it.get('pid') or '') == pid:
                    target = it
                    break
        is_new = target is None
        if is_new:
            sid = pid if pid.isdigit() else 'src_' + uuid.uuid4().hex[:8]
            # 若该 source_id 已被其它货源占用且不是本 pid，换随机 key
            if sid in d['sources'] and d['sources'][sid].get('up_item_id') not in ('', snap['up_item_id']):
                sid = 'src_' + uuid.uuid4().hex[:8]
            target = {
                'row_id': 'r_' + uuid.uuid4().hex[:10],
                'shop': shop, 'source_id': sid, 'pid': pid,
                'local_item_id': lid, 'local_title': snap['local_title'],
                'local_price': snap['local_price'], 'local_url': '',
                'orders': 0, 'note': '', 'created_at': _now(), 'updated_at': _now(),
            }
            d['items'].append(target)
        src = _src_for(d, target['source_id'])
        if snap['up_title']:
            src['up_title'] = snap['up_title']
        if snap['up_url']:
            src['up_url'] = snap['up_url']
        if snap['up_price'] != '':
            src['up_price'] = snap['up_price']
        if snap['up_shop']:
            src['up_shop'] = snap['up_shop']
        src['up_item_id'] = snap['up_item_id']
        if not src.get('kw'):
            src['kw'] = extract_keyword(src.get('up_title') or snap['local_title'])
        if snap['local_title']:
            target['local_title'] = snap['local_title']
        if lid:
            target['local_item_id'] = lid
        target['pid'] = pid
        target['updated_at'] = _now()
        src['updated_at'] = _now()
        _save(d)
        return {'created': is_new, 'row': _merge_row(d, target)}


def sync_published_all():
    """把当前标记为已发布或千牛有上架记录的商品全部同步进台账（幂等）。"""
    import paths
    added = updated = scanned = 0
    for pid in paths.list_products():
        P = paths.get(pid)
        pub_fp = P.data_path('publish.json')
        qd_fp = P.data_path('qn_draft.json')
        pub = {}
        qd = {}
        try:
            if os.path.exists(pub_fp):
                pub = json.load(open(pub_fp, encoding='utf-8')) or {}
        except Exception:
            pass
        try:
            if os.path.exists(qd_fp):
                qd = json.load(open(qd_fp, encoding='utf-8')) or {}
        except Exception:
            pass
        is_pub = pub.get('status') == 'published' and not pub.get('manual_unpublished')
        has_item = bool(pub.get('item_id') or qd.get('item_id')) and not pub.get('manual_unpublished')
        if not (is_pub or has_item):
            continue
        scanned += 1
        r = sync_pid(pid)
        if r:
            if r['created']:
                added += 1
            else:
                updated += 1
    return {'ok': True, 'added': added, 'updated': updated, 'scanned': scanned}


def add_manual(payload=None):
    payload = payload or {}
    shop = _str(payload.get('shop'), 30) or '主店'
    with _LOCK:
        d = load()
        if shop not in d['shops']:
            d['shops'].append(shop)
        sid = 'custom_' + uuid.uuid4().hex[:10]
        up_url = _str(payload.get('up_url'), 500)
        local_url = _str(payload.get('local_url'), 500)
        lid = _str(payload.get('local_item_id'), 40)
        if local_url and not lid:
            m = re.search(r'[?&]id=(\d{6,})', local_url)
            if m:
                lid = m.group(1)
        kw = _str(payload.get('kw'), 60) or extract_keyword(payload.get('local_title') or '')
        src = _src_for(d, sid)
        src.update({
            'up_title': _str(payload.get('up_title'), 300),
            'up_url': up_url,
            'up_price': _str(payload.get('up_price'), 30),
            'up_shop': _str(payload.get('up_shop'), 80),
            'kw': kw, 'pan_url': _str(payload.get('pan_url'), 500),
            'pan_code': _str(payload.get('pan_code'), 30),
            'stocked': bool(payload.get('pan_url')),
            'stocked_at': _now() if payload.get('pan_url') else '',
        })
        row = {
            'row_id': 'r_' + uuid.uuid4().hex[:10], 'shop': shop, 'source_id': sid, 'pid': '',
            'local_item_id': lid, 'local_title': _str(payload.get('local_title'), 200),
            'local_price': _str(payload.get('local_price') or _local_price_default(), 30),
            'local_url': local_url, 'orders': 0, 'note': '', 'created_at': _now(), 'updated_at': _now(),
        }
        d['items'].append(row)
        _save(d)
        return {'ok': True, 'row': _merge_row(d, row)}


def save_item(payload):
    payload = payload or {}
    row_id = _str(payload.get('row_id'), 40)
    with _LOCK:
        d = load()
        row = next((x for x in d['items'] if x.get('row_id') == row_id), None)
        if not row:
            return {'ok': False, 'error': '台账行不存在（可能已被删除），请刷新页面'}
        if 'shop' in payload:
            shop = _str(payload.get('shop'), 30) or '主店'
            row['shop'] = shop
            if shop not in d['shops']:
                d['shops'].append(shop)
        for k, ml in (('local_title', 200), ('local_price', 30), ('local_item_id', 40), ('local_url', 500), ('note', 500)):
            if k in payload:
                row[k] = _str(payload.get(k), ml)
        # 从链接里自动识别宝贝 ID
        if not row.get('local_item_id') and row.get('local_url'):
            m = re.search(r'[?&]id=(\d{6,})', row['local_url'])
            if m:
                row['local_item_id'] = m.group(1)
        src = _src_for(d, row['source_id'])
        for k, ml in (('up_title', 300), ('up_url', 500), ('up_price', 30), ('up_shop', 80),
                      ('kw', 60), ('pan_url', 500), ('pan_code', 30), ('alt_url', 500)):
            if k in payload:
                src[k] = _str(payload.get(k), ml)
        if 'stocked' in payload and payload.get('stocked') is not None:
            nv = bool(payload.get('stocked'))
            if nv != bool(src.get('stocked')):
                src['stocked'] = nv
                src['stocked_at'] = _now() if nv else ''
        # 新填入网盘链接时自动标记已补货（用户显式传 stocked=False 则尊重）
        if 'pan_url' in payload and src.get('pan_url') and 'stocked' not in payload and not src.get('stocked'):
            src['stocked'] = True
            src['stocked_at'] = _now()
        if 'orders' in payload:
            try:
                row['orders'] = max(0, min(999999, int(payload.get('orders'))))
            except Exception:
                pass
        row['updated_at'] = _now()
        src['updated_at'] = _now()
        _save(d)
        return {'ok': True, 'row': _merge_row(d, row), 'items': [_merge_row(d, x) for x in d['items'] if x.get('source_id') == row['source_id']]}


def bump_order(row_id, delta=1):
    with _LOCK:
        d = load()
        row = next((x for x in d['items'] if x.get('row_id') == row_id), None)
        if not row:
            return {'ok': False, 'error': '台账行不存在'}
        try:
            delta = int(delta)
        except Exception:
            delta = 1
        row['orders'] = max(0, int(row.get('orders') or 0) + delta)
        row['updated_at'] = _now()
        _save(d)
        return {'ok': True, 'row': _merge_row(d, row)}


def delete_item(row_id):
    with _LOCK:
        d = load()
        row = next((x for x in d['items'] if x.get('row_id') == row_id), None)
        if not row:
            return {'ok': False, 'error': '台账行不存在或已删除'}
        d['items'] = [x for x in d['items'] if x.get('row_id') != row_id]
        sid = row.get('source_id')
        if sid and not any(x.get('source_id') == sid for x in d['items']):
            d['sources'].pop(sid, None)
        _save(d)
        return {'ok': True, 'deleted': row_id}


def save_messages(messages):
    with _LOCK:
        d = load()
        d['messages'] = _norm_messages(messages)
        _save(d)
        return {'ok': True, 'messages': list(d['messages'])}


def add_shop(name):
    name = _str(name, 30)
    if not name:
        return {'ok': False, 'error': '店铺名不能为空'}
    with _LOCK:
        d = load()
        if name not in d['shops']:
            d['shops'].append(name)
            _save(d)
        return {'ok': True, 'shops': d['shops']}


def import_data(obj):
    if not isinstance(obj, dict) or not isinstance(obj.get('items'), list):
        return {'ok': False, 'error': '备份文件格式不正确（缺少 items 列表）'}
    with _LOCK:
        d = load()
        added_rows = updated_rows = 0
        # 合并货源：手动行每次导入生成新 key 防串数据，普通 pid 按 key 合并
        src_map = {}
        for osid, osrc in (obj.get('sources') or {}).items():
            if not isinstance(osrc, dict):
                continue
            if str(osid).startswith('custom_'):
                nsid = 'custom_' + uuid.uuid4().hex[:10]
            else:
                nsid = str(osid)
            src_map[str(osid)] = nsid
            ns = _src_for(d, nsid)
            for k in ('up_title', 'up_url', 'up_price', 'up_shop', 'up_item_id', 'kw', 'pan_url', 'pan_code',
                      'alt_url', 'stocked', 'stocked_at'):
                if osrc.get(k) not in (None, ''):
                    ns[k] = osrc.get(k)
        for s in obj.get('shops') or []:
            s = _str(s, 30)
            if s and s not in d['shops']:
                d['shops'].append(s)
        if isinstance(obj.get('messages'), list) and any(str(x or '').strip() for x in obj['messages']):
            d['messages'] = _norm_messages(obj['messages'])
        for oit in obj['items']:
            if not isinstance(oit, dict):
                continue
            shop = _str(oit.get('shop'), 30) or '主店'
            lid = _str(oit.get('local_item_id'), 40)
            sid_old = _str(oit.get('source_id'), 60)
            sid = src_map.get(sid_old, sid_old if not sid_old.startswith('custom_') else 'custom_' + uuid.uuid4().hex[:10])
            if not sid:
                sid = 'custom_' + uuid.uuid4().hex[:10]
                src_map[sid_old] = sid
                # 部分备份可能只导 items 不带 sources，兼容内联货源字段
                ns = _src_for(d, sid)
                for k in ('up_title', 'up_url', 'up_price', 'up_shop', 'kw', 'pan_url', 'pan_code', 'alt_url'):
                    if oit.get(k) not in (None, ''):
                        ns[k] = oit.get(k)
            # 目标库货源存在时确保创建
            src = _src_for(d, sid)
            exist = None
            if lid:
                exist = next((x for x in d['items'] if (x.get('shop') or '主店') == shop and str(x.get('local_item_id') or '') == lid), None)
            if exist:
                exist['source_id'] = sid
                for k in ('local_title', 'local_price', 'local_url', 'note'):
                    if oit.get(k) is not None:
                        exist[k] = oit.get(k)
                exist['orders'] = max(int(exist.get('orders') or 0), int(oit.get('orders') or 0))
                exist['updated_at'] = _now()
                updated_rows += 1
            else:
                row = {
                    'row_id': 'r_' + uuid.uuid4().hex[:10], 'shop': shop, 'source_id': sid,
                    'pid': _str(oit.get('pid'), 40), 'local_item_id': lid,
                    'local_title': _str(oit.get('local_title'), 200),
                    'local_price': _str(oit.get('local_price'), 30),
                    'local_url': _str(oit.get('local_url'), 500),
                    'orders': max(0, int(oit.get('orders') or 0)), 'note': _str(oit.get('note'), 500),
                    'created_at': _now(), 'updated_at': _now(),
                }
                d['items'].append(row)
                added_rows += 1
        _save(d)
        res = list_public()
        res.update({'added': added_rows, 'updated': updated_rows})
        return res


def local_status_map(pids):
    """返回 {pid: {'workbench_exists': bool}}，只查本机文件是否存在，不读淘宝。"""
    import paths
    out = {}
    for pid in pids:
        if pid and str(pid).isdigit():
            try:
                out[str(pid)] = {'workbench_exists': os.path.exists(paths.get(str(pid)).workbench)}
            except Exception:
                out[str(pid)] = {'workbench_exists': False}
    return out
