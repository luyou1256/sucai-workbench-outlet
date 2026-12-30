# -*- coding: utf-8 -*-
"""千牛发布自动化：
  - 默认：打开淘宝发布页，自动填标题 / 品牌 / 类目属性 / 一口价 / 总库存 / 1:1 主图 / 详情图 /
          店铺分类（按月自动新增）/ 上架位置，最后「保存草稿」或「提交宝贝信息（放入仓库/立刻上架）」。
  - --check：读取 出售中 / 仓库中 / 草稿 列表，供 serve.py 自动核对上架状态。
登录态：scripts/seller_login.py 扫码后保存在项目根 .seller_state.json。

用法：
  python scripts/qn_publish.py <pid> [--title ..] [--price 6.00] [--stock 10000] [--target draft|warehouse]
  python scripts/qn_publish.py --check
输出：过程日志以 [qn] 开头；最后一行 `QN_RESULT {json}` 供 serve.py 解析。
"""
import os, sys, time, glob, json, re, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import config, paths  # noqa: E402
import video_space as vs_mod  # noqa: E402

DEFER_META = 'qn_deferred_video.json'

STATE_FILE = os.path.join(ROOT, '.seller_state.json')
CAT_ID = '201160807'
CAT_NAME = '商务/设计服务>>设计服务>>设计素材/源文件'
DRAFT_LIST_URL = 'https://myseller.taobao.com/home.htm/SellManage/draft?current=1&pageSize=100'
ON_SALE_URL = 'https://myseller.taobao.com/home.htm/SellManage/on_sale?current=1&pageSize=100'
IN_STOCK_URL = 'https://myseller.taobao.com/home.htm/SellManage/in_stock?current=1&pageSize=100'
SHOPCAT_URL = 'https://siteadmin.taobao.com/category/index.htm'
UA_ARGS = ['--disable-blink-features=AutomationControlled']


def log(msg):
    print('[qn] ' + str(msg), flush=True)


def _done(obj):
    print('QN_RESULT ' + json.dumps(obj, ensure_ascii=False), flush=True)
    return obj


def _fail(msg, **kw):
    o = {'ok': False, 'error': msg}
    o.update(kw)
    log('失败：' + msg)
    return _done(o)


def _norm(s):
    return re.sub(r'[\s\u3000·\-_/\\|,，.。!！?？:：;；()（）\[\]【】"“”\'‘’]+', '', str(s or '')).lower()


def _title_for(pid, override):
    t = (override or '').strip()
    if t:
        return t[:60]
    try:
        c = json.load(open(paths.get(pid).data_path('content.json'), encoding='utf-8'))
        cands = c.get('title_candidates') or []
        rec = int(c.get('title_recommended') or 0)
        if cands and 0 <= rec < len(cands) and cands[rec].get('title'):
            return str(cands[rec]['title']).strip()[:60]
        for x in cands:
            if x.get('valid') and x.get('title'):
                return str(x['title']).strip()[:60]
    except Exception:
        pass
    try:
        p = json.load(open(paths.get(pid).data_path('product.json'), encoding='utf-8'))
        return str(p.get('title') or '').strip()[:60]
    except Exception:
        return ''


def _images(pid):
    style = config.effective_style(pid, resolve_smart=True)
    P = paths.get(pid)
    odir = P.out_path(style, 'ordered')
    mains = sorted(glob.glob(os.path.join(odir, 'main_*.png')))[:5]
    details = sorted(glob.glob(os.path.join(odir, 'detail_*.png')))[:20]
    return style, mains, details


def _wait_uploaded(fl, n, timeout=120):
    """等上传结果里出现「N 个文件上传成功」（避免在还没传完时就点完成）。"""
    t0 = time.time()
    last = ''
    while time.time() - t0 < timeout:
        try:
            t = fl.locator('body').inner_text()
            m = re.search(r'(\d+)\s*个文件上传成功', t)
            if m and int(m.group(1)) >= n:
                time.sleep(1.5)
                return True
            last = t[-160:].replace('\n', ' ')
        except Exception:
            pass
        time.sleep(1)
    log('上传等待超时，最后界面：' + last)
    return False


def _pick_topmost(fl, name):
    """同名图片在图片空间有多份：取最靠上（最新上传）那张。"""
    els = fl.get_by_text(name)
    best = None
    for j in range(els.count()):
        bb = els.nth(j).bounding_box()
        if not bb:
            continue
        key = (round(bb['y'] / 8), bb['x'])
        if best is None or key < best[0]:
            best = (key, bb)
    return best[1] if best else None


def _upload_mains(pg, fl, files):
    with pg.expect_file_chooser(timeout=8000) as fci:
        fl.get_by_text('本地上传').first.click()
    fc = fci.value
    fc.set_files(files if fc.is_multiple() else files)
    if not _wait_uploaded(fl, len(files), 120):
        return '主图上传超时（未全部上传成功）'
    fl.get_by_text('完成').first.click()
    time.sleep(4)
    for f in files:
        nm = os.path.basename(f)
        bb = _pick_topmost(fl, nm)
        if not bb:
            return f'主图列表里找不到刚上传的 {nm}'
        pg.mouse.click(bb['x'] + bb['width'] / 2, bb['y'] - 30)
        time.sleep(2.2)
    time.sleep(1.5)
    pg.keyboard.press('Escape')
    time.sleep(1.8)
    if pg.locator('iframe[src*="crs-qn"]').count():
        return '主图弹窗没有关闭'
    return None


def _upload_details(pg, fl, files):
    with pg.expect_file_chooser(timeout=8000) as fci:
        fl.get_by_text('本地上传').first.click()
    fc = fci.value
    fc.set_files(files if fc.is_multiple() else files)
    if not _wait_uploaded(fl, len(files), 150):
        return '详情图上传超时（未全部上传成功）'
    fl.get_by_text('完成').first.click()
    time.sleep(4)
    btn = fl.locator('button', has_text='确定').first
    t0 = time.time()
    while time.time() - t0 < 30:
        try:
            if btn.count() and '确定（' in (btn.inner_text() or ''):
                break
        except Exception:
            pass
        time.sleep(1)
    if not btn.count():
        return '详情图弹窗没有「确定」按钮'
    txt = btn.inner_text() or ''
    log('详情图待插入：' + txt)
    btn.click()
    time.sleep(6)
    return None


# --------------------------------------------------------------------------- #
#  试看热点（阶段 B）：在试看详情图上自动「添加链接 → 填 mp4 → 热区调到图片正中」
# --------------------------------------------------------------------------- #
HOT_RECT = {'x': 0.22, 'y': 0.22, 'w': 0.56, 'h': 0.56}   # 兜底热区（无 manifest 实测坐标时才用）
BOX_SEL = '.create-component-editor-container-hyperlink'


def _norm_hot_rect(h):
    try:
        x, y, w, hh = (float(h.get(k)) for k in ('x', 'y', 'w', 'h'))
    except Exception:
        return None
    if w <= 0.02 or hh <= 0.02:
        return None
    x = max(0.0, min(0.9, x)); y = max(0.0, min(0.9, y))
    w = min(0.98 - x, w); hh = min(0.98 - y, hh)
    return {'x': round(x, 4), 'y': round(y, 4), 'w': round(w, 4), 'h': round(hh, 4)}


def _hotspot_plan(pid, details):
    '''按当前风格 manifest 实测 hotspots 定位 ordered 详情图与热区（不用源 detail_index 拼文件名）。
    items: 审核已通过、可写入的；skipped: 未通过 / 找不到对应详情图的（照常上架不带热点）；
    all: 全部记录（附 stt 视频审核状态、attachable 是否有对应详情图），供交错补挂判断。'''
    P = paths.get(pid)

    def rj(name):
        try:
            return json.load(open(P.data_path(name), encoding='utf-8')) or {}
        except Exception:
            return {}

    pv, vl = rj('preview.json'), rj('video_links.json')
    videos = vl.get('videos') or {}
    style = config.effective_style(pid, resolve_smart=True)
    mp_hot, ordered_previews = {}, []
    try:
        m = json.load(open(P.out_path('manifest.json'), encoding='utf-8')) or {}
        sts = m.get('styles') or []
        st_obj = next((x for x in sts if x.get('id') == style), (sts[0] if sts else {}))
        for d in (st_obj.get('details') or []):
            dfile = os.path.basename(str(d.get('file') or ''))
            if not dfile:
                continue
            hs = d.get('hotspots') or []
            for h in hs:
                vrel = str(h.get('video') or '').strip().replace('\\', '/')
                if not vrel:
                    continue
                info_ = (dfile, _norm_hot_rect(h), int(d.get('no') or 0))
                mp_hot[vrel] = info_
                mp_hot[os.path.basename(vrel)] = info_
            if str(d.get('key') or '').startswith('preview_'):
                r0 = _norm_hot_rect(hs[0]) if hs else None
                ordered_previews.append((dfile, r0, int(d.get('no') or 0)))
    except Exception:
        pass

    dnames = [os.path.basename(f) for f in details]
    items, skipped, all_recs, seen = [], [], [], set()
    pv_idx = 0
    for g in (pv.get('groups') or []):
        for it in (g.get('items') or []):
            vf = str(it.get('video') or '').strip()
            cur_pv_idx = pv_idx
            pv_idx += 1
            if not vf:
                continue
            bn = os.path.basename(vf)
            if bn in seen:
                continue
            seen.add(bn)
            hit = mp_hot.get(vf.replace('\\', '/')) or mp_hot.get(bn)
            if not hit and cur_pv_idx < len(ordered_previews):
                hit = ordered_previews[cur_pv_idx]
            dfile = hit[0] if hit else ''
            dno = hit[2] if hit else 0
            hrect = hit[1] if hit else None
            info = videos.get(vf) or videos.get('assets/videos/' + bn) or {}
            stt = str(info.get('status') or '')
            rec = {'group': g.get('name') or '', 'video': vf, 'video_name': bn,
                   'detail_no': dno, 'detail_file': dfile, 'rect': hrect,
                   'link': '', 'status': '', 'reason': '', 'stt': stt or 'missing',
                   'attachable': bool(dfile and dfile in dnames)}
            if not rec['attachable']:
                rec['status'] = 'skipped'
                rec['reason'] = ('试看详情图 %s 不在当前详情列表中（请核对排序后重新出图）' % dfile) if dfile else '未找到对应试看详情图（请重新出图后再上架）'
                skipped.append(rec)
            else:
                link = str(info.get('link') or '').strip()
                if stt == 'approved' and link:
                    if link.startswith('http://'):
                        link = 'https://' + link[7:]
                    elif link.startswith('//'):
                        link = 'https:' + link
                    rec['link'] = link
                    rec['status'] = 'ready'
                    items.append(rec)
                else:
                    rec['status'] = 'skipped'
                    rec['reason'] = '视频未审核通过（%s）' % (stt or '未上传')
                    skipped.append(rec)
            all_recs.append(rec)
    return {'items': items, 'skipped': skipped, 'all': all_recs}

def _nup_frame(pg):
    for f in pg.frames:
        if 'new_user_panel' in (f.url or ''):
            return f
    return None


def _nup_offset(pg):
    try:
        return pg.frames[0].evaluate("""()=>{const i=document.querySelector('iframe[src*="new_user_panel"]'); if(!i) return [0,0]; const r=i.getBoundingClientRect(); return [r.x, r.y];}""")
    except Exception:
        return [0, 0]


def _thumb_center(pg, idx, scroll=False):
    """发布页图文模块里第 idx 张（0 基）详情图缩略图条目的中心点（页面坐标）；scroll=True 先滚到视野中间。
    注意：不能用 document.images 的 image-item（会混入主图区的 5 张，且带热点的分组会丢掉 image-item 类导致索引漂移），
    改用 content_item 条目（.content-NoFxXN 下 class 含 content_item- 和 group 的元素），DOM 顺序/网格排序均与详情分组一致。"""
    return pg.frames[0].evaluate("""([idx, scroll])=>{
      const vis=e=>{const r=e.getBoundingClientRect(); const s=getComputedStyle(e); return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
      const wrap=document.querySelector('.content-NoFxXN') || document;
      const arr=[...wrap.querySelectorAll('[class*="content_item-"]')].filter(e=>/content_item-[A-Za-z0-9]+\\s+group/.test(e.className||'') && vis(e)).map(e=>{const r=e.getBoundingClientRect(); return {el:e, x:r.x, y:r.y, w:r.width, h:r.height};}).filter(o=>o.w>=60&&o.w<=140).sort((a,b)=> (Math.round(a.y/40)-Math.round(b.y/40)) || (a.x-b.x));
      const o=arr[idx]; if(!o) return null;
      if(scroll){ o.el.scrollIntoView({block:'center', inline:'center'}); }
      const r=o.el.getBoundingClientRect();
      return [r.x+r.width/2, r.y+r.height/2];
    }""", [idx, bool(scroll)])


def _boxes_snapshot(pg):
    """编辑器 frame 里当前所有热区框的页面坐标矩形（用于识别新加的框）。"""
    nup = _nup_frame(pg)
    if not nup:
        return []
    try:
        return nup.evaluate("""()=>[...document.querySelectorAll('.create-component-editor-container-hyperlink')].map(c=>{const r=c.getBoundingClientRect(); return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)];})""")
    except Exception:
        return []


def _box_state(nup, bi=None):
    return nup.evaluate("""(bi)=>{
      const all=[...document.querySelectorAll('.create-component-editor-container-hyperlink')];
      const c=document.querySelector('.create-component-editor-container-hyperlink[data-qn-hot="cur"]') || (bi!=null ? all[bi] : all[0]); if(!c) return null;
      const b=c.getBoundingClientRect(); const st=c.getAttribute('style')||'';
      const g=(k)=>{const m=st.match(new RegExp(k+':\\\\s*(-?[\\\\d.]+)px')); return m?parseFloat(m[1]):null;};
      return {left:g('left'), top:g('top'), w:g('width'), h:g('height'), page:[b.x,b.y,b.width,b.height]};
    }""", bi)


def _editor_save(pg, nup):
    """点装修编辑器右上角『保存』回到发布页；返回是否已退出编辑器。"""
    try:
        off = _nup_offset(pg)
        pt = nup.evaluate("""()=>{
          for(const c of document.querySelectorAll('span,button,a')){
            if((c.innerText||'').trim()!=='保存') continue;
            const r=c.getBoundingClientRect(); const s=getComputedStyle(c);
            if(r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none') return [r.x+r.width/2, r.y+r.height/2];
          }
          return null;
        }""")
        if pt:
            pg.mouse.click(off[0] + pt[0], off[1] + pt[1])
        else:
            return False
    except Exception:
        return False
    t0 = time.time()
    while time.time() - t0 < 15:
        pg.wait_for_timeout(700)
        if _nup_frame(pg) is None:
            pg.wait_for_timeout(800)
            return True
    return False


def _add_one_hotspot(pg, idx, link, log, rect=None):
    """对发布页第 idx 张（0 基）详情图添加试看热点链接并把热区调到 rect（缺省回退 HOT_RECT）。返回 (ok, reason)。"""
    hr = rect or HOT_RECT
    top = pg.frames[0]
    pt = _thumb_center(pg, idx, scroll=True)
    if not pt:
        return False, '找不到第 %d 张详情图缩略图' % (idx + 1)
    pg.wait_for_timeout(700)
    pt = _thumb_center(pg, idx, scroll=False) or pt
    cx, cy = pt[0], pt[1]

    # 1) 悬停缩略图 → 菜单「添加链接」
    opened = False
    for attempt in range(3):
        pg.mouse.move(cx, cy)
        pg.wait_for_timeout(650)
        pg.mouse.move(cx + 4, cy + 4)
        pg.wait_for_timeout(1300)
        pg.mouse.move(cx + 6, cy + 6)
        pg.wait_for_timeout(1200)
        mi = pg.locator('.next-menu-item', has_text='添加链接').first
        if mi.count():
            bb = mi.bounding_box()
            if bb:
                pg.mouse.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2)
                pg.wait_for_timeout(400)
                pg.mouse.click(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2)
                opened = True
                break
        log('  悬停菜单未出现，重试 %d/3' % (attempt + 1))
        pg.mouse.move(cx - 3, cy - 3)
        pg.wait_for_timeout(500)
        pt = _thumb_center(pg, idx, scroll=False)
        if pt:
            cx, cy = pt[0], pt[1]
    if not opened:
        return False, '悬停详情图后没出现「添加链接」菜单'

    # 2) 等「小工具」弹窗 iframe
    lf, t0 = None, time.time()
    while time.time() - t0 < 15:
        pg.wait_for_timeout(600)
        for f in pg.frames:
            if 'linkSelector' in (f.url or ''):
                lf = f
                break
        if lf:
            break
    if not lf:
        return False, '点「添加链接」后弹窗没有打开'
    pg.wait_for_timeout(1800)

    # 3) 填 mp4 链接（必须是 https，否则弹窗提示「请填写https头链接」）→ 点确定
    prev_boxes = []
    try:
        inp = None
        for _ in range(3):
            inp = lf.evaluate_handle("""()=>{
              const vis=e=>{const r=e.getBoundingClientRect(); const s=getComputedStyle(e); return r.width>100&&r.height>15&&s.visibility!=='hidden'&&s.display!=='none';};
              for(const i of document.querySelectorAll('input,textarea')) if(vis(i) && !['radio','checkbox','file','hidden'].includes(i.type)) return i;
              return null;
            }""").as_element()
            if inp:
                break
            pg.wait_for_timeout(800)
        if not inp:
            return False, '弹窗里找不到链接输入框'
        inp.click()
        pg.wait_for_timeout(400)
        inp.fill(link)
        pg.wait_for_timeout(1200)
        prev_boxes = _boxes_snapshot(pg)   # 记录弹窗确认前已有的热区框，稍后用它识别「新加的框」
        okc = lf.evaluate("""()=>{ for(const b of document.querySelectorAll('button')) if((b.innerText||'').trim()==='确定'){ b.click(); return true; } return false; }""")
        if not okc:
            return False, '弹窗里找不到「确定」按钮'
    except Exception as e:
        return False, '填链接弹窗操作失败：' + str(e)[:60]

    # 4) 等编辑器出现 & 新热区框生成（弹窗关闭）
    nup, t0 = None, time.time()
    while time.time() - t0 < 15:
        pg.wait_for_timeout(700)
        nup = _nup_frame(pg)
        if not nup:
            continue
        try:
            st = nup.evaluate("""()=>{const d=document.querySelector('.wde-tools-dialog'); if(!d) return 'none'; const r=d.getBoundingClientRect(); const s=getComputedStyle(d); return (r.width>0 && s.display!=='none' && s.visibility!=='hidden') ? 'open' : 'closed';}""")
        except Exception:
            st = 'open'
        if st in ('none', 'closed'):
            break
    else:
        return False, '点确定后热区框没有生成（弹窗未关闭）'
    pg.wait_for_timeout(900)

    # 5) 找到这张图上的新热区框 & 对应图片坐标，闭环拖拽到目标位置
    #    新框 = 与确认前快照（prev_boxes）对不上的框；再优先选中心落在第 idx 张图 img-mask 内的那个
    geo = nup.evaluate("""([idx, prev])=>{
      const masks=[...document.querySelectorAll('.img-mask')].map(m=>{const r=m.getBoundingClientRect(); return [r.x,r.y,r.width,r.height];}).filter(r=>r[2]>100);
      const m=masks[Math.min(idx, masks.length-1)] || null;
      const all=[...document.querySelectorAll('.create-component-editor-container-hyperlink')];
      const boxes=all.map((c,i)=>{const r=c.getBoundingClientRect(); return {i, page:[r.x,r.y,r.width,r.height]};});
      const isPrev=b=>prev.some(p=>Math.abs(p[0]-b.page[0])<=5 && Math.abs(p[1]-b.page[1])<=5 && Math.abs(p[2]-b.page[2])<=5 && Math.abs(p[3]-b.page[3])<=5);
      const inMask=b=>{ if(!m) return false; const cx=b.page[0]+b.page[2]/2, cy=b.page[1]+b.page[3]/2; return cx>=m[0] && cx<=m[0]+m[2] && cy>=m[1] && cy<=m[1]+m[3]; };
      const fresh=boxes.filter(b=>!isPrev(b));
      let pick = fresh.find(inMask) || fresh[fresh.length-1] || boxes.find(inMask) || null;
      if(!pick && boxes.length) pick=boxes[boxes.length-1];
      all.forEach(c=>c.removeAttribute('data-qn-hot'));
      if(pick){ const el=all[pick.i]; if(el){ el.setAttribute('data-qn-hot','cur'); try{ el.scrollIntoView({block:'center'}); }catch(e){} } }
      return {mask:m, nBoxes: boxes.length, nFresh: fresh.length, pick: pick? pick.i : -1};
    }""", [idx, prev_boxes])
    if not geo or geo.get('pick', -1) < 0 or not geo.get('mask'):
        return False, '编辑器里找不到新热区框或对应图片'
    bi = geo['pick']
    target = {'w': round(geo['mask'][2] * hr['w']), 'h': round(geo['mask'][3] * hr['h']),
              'left': round(geo['mask'][2] * hr['x']), 'top': round(geo['mask'][3] * hr['y'])}

    def _drag_box(kind, dx, dy):
        # kind: 'right' | 'bottom' | 'body'；在编辑器 frame 坐标系内取点并拖动
        off = _nup_offset(pg)
        if kind == 'body':
            cur = _box_state(nup, bi)
            if not cur:
                return
            p = [cur['page'][0] + cur['page'][2] / 2, cur['page'][1] + cur['page'][3] / 2]
        else:
            sel = '.right-corner.corner' if kind == 'right' else '.bottom-corner.corner'
            p = nup.evaluate("""([sel, bi])=>{
              const all=[...document.querySelectorAll('.create-component-editor-container-hyperlink')];
              const c=all[bi] || document.querySelector('.create-component-editor-container-hyperlink[data-qn-hot="cur"]'); if(!c) return null;
              const b=c.getBoundingClientRect(); const exp = sel.indexOf('right')>=0 ? [b.x+b.width, b.y+b.height/2] : [b.x+b.width/2, b.y+b.height];
              let best=null, bd=1e9;
              for(const e of document.querySelectorAll(sel)){ const r=e.getBoundingClientRect(); const cx=r.x+r.width/2, cy=r.y+r.height/2; const d=Math.abs(cx-exp[0])+Math.abs(cy-exp[1]); if(d<bd){ bd=d; best=[cx,cy]; } }
              return bd<=25 ? best : null;
            }""", [sel, bi])
        if not p:
            return
        sx, sy = off[0] + p[0], off[1] + p[1]
        pg.mouse.move(sx, sy)
        pg.wait_for_timeout(180)
        pg.mouse.down()
        pg.wait_for_timeout(120)
        steps = 8
        for k in range(1, steps + 1):
            pg.mouse.move(sx + dx * k / steps, sy + dy * k / steps)
            pg.wait_for_timeout(55)
        pg.wait_for_timeout(120)
        pg.mouse.up()
        pg.wait_for_timeout(650)

    converged = False
    for it in range(5):
        cur = _box_state(nup, bi)
        if not cur or cur['w'] is None:
            break
        dw = target['w'] - cur['w']
        dh = target['h'] - cur['h']
        dl = target['left'] - cur['left']
        dt = target['top'] - cur['top']
        if abs(dw) <= 3 and abs(dh) <= 3 and abs(dl) <= 3 and abs(dt) <= 3:
            converged = True
            break
        if abs(dw) > 3:
            _drag_box('right', dw, 0)
        if abs(dh) > 3:
            _drag_box('bottom', 0, dh)
        cur = _box_state(nup, bi)
        if cur and cur['w'] is not None:
            dl = target['left'] - cur['left']
            dt = target['top'] - cur['top']
            if abs(dl) > 3 or abs(dt) > 3:
                _drag_box('body', dl, dt)
    fin = _box_state(nup, bi) or {}
    rect_txt = 'left=%s top=%s w=%s h=%s' % (fin.get('left'), fin.get('top'), fin.get('w'), fin.get('h'))
    log('  热区调整：目标 %s · 实际 %s%s' % (target, rect_txt, '' if converged else '（未完全对齐）'))

    # 6) 保存编辑器回到发布页
    saved = _editor_save(pg, nup)
    if not saved:
        return False, '热区已加入但点「保存」后没有回到发布页'
    if not converged:
        return False, '热区位置未调到目标（%s）' % rect_txt
    return True, ''


def _hotspot_cancel(pg, log):
    """异常/失败后收拾现场：关掉弹窗或退出编辑器，尽量回到发布页。"""
    try:
        for f in pg.frames:
            if 'linkSelector' in (f.url or ''):
                try:
                    f.evaluate("""()=>{ for(const b of document.querySelectorAll('button')) if((b.innerText||'').trim()==='取消'){ b.click(); return true; } return false; }""")
                except Exception:
                    pass
                break
        pg.wait_for_timeout(1000)
        nup = _nup_frame(pg)
        if nup is not None:
            # 收起弹窗后已生成的框保留，点保存退出
            pg.wait_for_timeout(800)
            if not _editor_save(pg, nup):
                pg.keyboard.press('Escape')
                pg.wait_for_timeout(600)
        pg.wait_for_timeout(500)
    except Exception as e:
        log('收拾现场失败：' + str(e)[:60])


def add_trial_hotspots(pg, pid, details, log=None, only_videos=None):
    """按试看配置给详情图自动加试看热点（阶段 B）。返回 {planned, ok, failed, skipped, items, written_names}；任何单图失败不阻断上架。
    only_videos：传入文件名集合时只写这几个视频对应的热点（补挂阶段避免重复添加已写过的热点）。"""
    log = log or (lambda *a: None)
    plan = _hotspot_plan(pid, details)
    todo = [r for r in plan['items'] if only_videos is None or r['video_name'] in only_videos]
    res = {'planned': len(todo), 'ok': 0, 'failed': [], 'skipped': plan['skipped'], 'items': [], 'written_names': []}
    if not todo:
        if plan['skipped'] and only_videos is None:
            log('试看热点：没有可写入的（跳过 %d 个：%s）' % (len(plan['skipped']), '；'.join('%s %s' % (x['video_name'], x['reason']) for x in plan['skipped'])[:160]))
        return res
    dnames = [os.path.basename(f) for f in details]
    for rec in todo:
        idx = dnames.index(rec['detail_file'])
        log('试看热点：%s ← %s（第 %d 张图，%s）' % (rec['detail_file'], rec['video_name'], idx + 1, rec['link'][:60]))
        item = {'detail_file': rec['detail_file'], 'video_name': rec['video_name'], 'group': rec['group'], 'link': rec['link'], 'ok': False, 'reason': ''}
        try:
            ok, reason = _add_one_hotspot(pg, idx, rec['link'], log, rect=rec.get('rect'))
        except Exception as e:
            ok, reason = False, '%s: %s' % (type(e).__name__, str(e)[:100])
        if not ok:
            item['reason'] = reason
            log('  试看热点写入失败（不阻断上架）：' + reason)
            _hotspot_cancel(pg, log)
            res['failed'].append(item)
        else:
            item['ok'] = True
            res['ok'] += 1
            res['written_names'].append(rec['video_name'])
        res['items'].append(item)
    log('试看热点完成：计划 %d · 成功 %d · 失败 %d · 跳过 %d' % (res['planned'], res['ok'], len(res['failed']), len(res['skipped'])))
    return res


# --------------------------------------------------------------------------- #
#  品牌 / 店铺分类 / 上架时间
# --------------------------------------------------------------------------- #
def _fill_brand(pg, brand):
    """品牌是必填项：点开品牌下拉，选预设（默认 other → 选 other/其他）。"""
    brand = (brand or 'other').strip() or 'other'
    has = pg.evaluate("""()=>{ const l=[...document.querySelectorAll('label')].find(e=>e.textContent.trim()==='品牌'); if(!l) return false;
      const item=l.closest('.sell-catProp-item') || l.parentElement.parentElement; const i=item.querySelector('input'); if(!i) return false;
      i.scrollIntoView({block:'center'}); i.focus(); i.click(); return true; }""")
    if not has:
        log('发布页没有品牌字段，跳过')
        return None
    time.sleep(1.8)
    # 选项在 .info-content 里（如 other/其他）；按预设匹配
    want = brand.lower()
    rect = pg.evaluate("""(want)=>{
      const els=[...document.querySelectorAll('.info-content, [role=option], .next-menu-item')].filter(e=>{ const t=(e.textContent||'').replace(/\\s+/g,' ').trim(); if(!t) return false;
        if(want==='other' || want==='其他') return /other\\/其他/i.test(t) || t==='其他';
        return t.toLowerCase().includes(want); });
      if(!els.length) return null; const e=els[0]; e.scrollIntoView({block:'center'}); const r=e.getBoundingClientRect(); return {x:r.x+r.width/2, y:r.y+r.height/2, t:(e.textContent||'').trim()}; }""", want)
    if not rect:
        return f'品牌下拉里找不到预设「{brand}」，请在设置→发布里修改品牌预设'
    pg.mouse.click(rect['x'], rect['y'])
    time.sleep(1.4)
    val = pg.evaluate("""()=>{ const l=[...document.querySelectorAll('label')].find(e=>e.textContent.trim()==='品牌'); const item=l.closest('.sell-catProp-item')||l.parentElement.parentElement; return (item.querySelector('input')||{}).value||''; }""")
    if not val.strip():
        return f'品牌没有选上（预设「{brand}」）'
    log('已选品牌：' + val.strip())
    return None


def _fill_model(pg, model):
    """型号也是必填项（可自由输入，如「通用」）。"""
    model = (model or '通用').strip() or '通用'
    has = pg.evaluate("""()=>{ const l=[...document.querySelectorAll('label')].find(e=>e.children.length===0 && e.textContent.trim().replace('*','').trim()==='型号'); if(!l) return false;
      const item=l.closest('.sell-catProp-item') || l.parentElement.parentElement; const i=item.querySelector('input'); if(!i) return false;
      i.scrollIntoView({block:'center'}); i.focus(); i.click(); return true; }""")
    if not has:
        log('发布页没有型号字段，跳过')
        return None
    time.sleep(0.4)
    val = pg.evaluate("""(v)=>{ const l=[...document.querySelectorAll('label')].find(e=>e.children.length===0 && e.textContent.trim().replace('*','').trim()==='型号');
      const item=l.closest('.sell-catProp-item') || l.parentElement.parentElement; const i=item.querySelector('input');
      const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set; s.call(i, v);
      i.dispatchEvent(new Event('input', {bubbles:true})); i.dispatchEvent(new Event('change', {bubbles:true})); i.blur(); return i.value; }""", model)
    time.sleep(0.8)
    if not (val or '').strip():
        return '型号没有填上'
    log('已填型号：' + str(val).strip())
    return None


def _month_cat_name(existing):
    """按已有分类命名习惯生成当月分类名：有 4 位年 → 2026年12月；有 2 位年 → 26年12月；否则 26年12月。"""
    y, m = time.localtime().tm_year, time.localtime().tm_mon
    has4 = any(re.fullmatch(r'\d{4}年\d{1,2}月', x or '') for x in existing)
    has2 = any(re.fullmatch(r'\d{2}年\d{1,2}月', x or '') for x in existing)
    if has4 and not has2:
        return f'{y}年{m}月'
    return f'{y % 100:02d}年{m}月'


def _ensure_month_category(ctx, create=True):
    """店铺分类按月：检查店里的手工分类，没有当月分类就自动新增。返回 (name, created, err)。"""
    pg = ctx.new_page()
    try:
        try:
            pg.goto(SHOPCAT_URL, wait_until='domcontentloaded', timeout=45000)
        except Exception as e:
            return '', False, '打开店铺分类管理页失败：' + str(e)[:100]
        time.sleep(8)
        if 'login' in pg.url.lower():
            return '', False, '千牛登录已失效：请在发布页点「登录千牛」重新扫码'
        def names():
            return pg.evaluate("()=>[...document.querySelectorAll('input.J_CatName')].map(i=>i.value.trim()).filter(Boolean)")
        existing = names()
        target = _month_cat_name(existing)
        if target in existing:
            log(f'店铺分类已有当月分类：{target}')
            return target, False, None
        if not create:
            return target, False, None
        log(f'店铺分类缺当月分类，自动新增：{target}（现有：{"、".join(existing)}）')
        pg.click('#J_AddSupCatHD')
        time.sleep(1.8)
        # 新增行：排在最后一个空 input.J_CatName
        info = pg.evaluate("""()=>{ const ins=[...document.querySelectorAll('input.J_CatName')]; const empty=ins.filter(i=>!i.value.trim()); if(!empty.length) return null; const el=empty[empty.length-1]; el.scrollIntoView({block:'center'}); return {id: el.id, n: ins.length}; }""")
        if not info or not info.get('id'):
            return target, False, '点了「添加手工分类」但没出现新分类输入框'
        inp = pg.locator('#' + info['id'])
        inp.click()
        inp.fill(target)
        time.sleep(0.6)
        pg.click('#J_CatsSubmit_2')
        ok = False
        t0 = time.time()
        while time.time() - t0 < 30:
            time.sleep(1.5)
            try:
                if target in names():
                    ok = True
                    break
            except Exception:
                pass
        if not ok:
            # 保存后可能整页刷新，重进再看一次
            try:
                pg.goto(SHOPCAT_URL, wait_until='domcontentloaded', timeout=45000)
                time.sleep(6)
                if target in names():
                    ok = True
            except Exception:
                pass
        if not ok:
            return target, False, f'店铺分类「{target}」新增后没有保存成功'
        log(f'店铺分类已新增：{target}')
        return target, True, None
    finally:
        try:
            pg.close()
        except Exception:
            pass


def _select_shopcat(pg, name):
    """发布页「店铺中分类」勾选当月分类。"""
    try:
        sc = pg.locator('#sell-field-shopcat .sell-shop-category').first
        if not sc.count():
            log('发布页没有店铺分类控件，跳过')
            return None
        sc.scroll_into_view_if_needed()
        time.sleep(0.8)
        sc.click()
        time.sleep(1.8)
        node = pg.locator('li.sell-shop-category-tree-select-leaf-node', has_text=name).first
        if not node.count():
            # 可能被折叠/未加载，等一等
            time.sleep(2)
            node = pg.locator('li.sell-shop-category-tree-select-leaf-node', has_text=name).first
        if not node.count():
            return f'店铺分类下拉里找不到「{name}」'
        node.locator('.next-checkbox').first.click()
        time.sleep(1.0)
        chk = pg.evaluate("""(name)=>{ const li=[...document.querySelectorAll('li.sell-shop-category-tree-select-leaf-node')].find(e=>e.innerText.includes(name)); const i=li && li.querySelector('input'); return !!(i && i.checked); }""", name)
        if not chk:
            return f'店铺分类「{name}」没有勾选上'
        pg.keyboard.press('Escape')
        time.sleep(0.6)
        txt = ' '.join(pg.locator('#sell-field-shopcat').inner_text().split())
        if name not in txt:
            # 再点一下空白收起弹层，再看已选标签
            pg.mouse.click(30, 300)
            time.sleep(0.4)
            txt = ' '.join(pg.locator('#sell-field-shopcat').inner_text().split())
        if name not in txt:
            return f'店铺分类「{name}」已勾选但页面上没显示'
        log('已选店铺分类：' + name)
        return None
    except Exception as e:
        return '选店铺分类异常：' + str(e)[:120]


def _select_warehouse(pg):
    """上架时间选「放入仓库」。"""
    try:
        box = pg.locator('#sell-field-startTime')
        if not box.count():
            return '找不到「上架时间」选项（发布页可能改版）'
        lab = box.locator('label', has_text='放入仓库').first
        if not lab.count():
            return '找不到「放入仓库」选项'
        lab.scroll_into_view_if_needed()
        time.sleep(0.4)
        lab.click()
        time.sleep(0.8)
        ok = pg.evaluate("""()=>{ const w=document.querySelector('#sell-field-startTime'); const ls=[...w.querySelectorAll('label')].filter(l=>/放入仓库/.test(l.innerText)); return ls.some(l=>{ const i=l.querySelector('input[type=radio]'); return i && i.checked; }); }""")
        if not ok:
            return '「放入仓库」没有选中'
        log('上架时间已选：放入仓库')
        return None
    except Exception as e:
        return '选「放入仓库」异常：' + str(e)[:120]


def _page_msgs(pg):
    try:
        return pg.evaluate("""()=>{ const o=[]; document.querySelectorAll('.next-message, [class*=toast], [class*=Toast], [role=alert], .next-form-item-help, .item-msg, [class*=error]').forEach(e=>{ const t=(e.innerText||'').replace(/\\s+/g,' ').trim(); if(t && t.length<160) o.push(t); }); return [...new Set(o)].slice(0,12); }""")
    except Exception:
        return []


# --------------------------------------------------------------------------- #
#  列表检查（自动核对上架状态 / 草稿额度）
# --------------------------------------------------------------------------- #
def _parse_list(pg):
    return pg.evaluate("""()=>{
      const rows=[];
      document.querySelectorAll('tr').forEach(tr=>{
        const t=(tr.innerText||'').replace(/\\s+/g,' ').trim();
        if(t.length<15 || !/ID:\\s*\\d+/.test(t)) return;
        if(tr.querySelectorAll('td').length<4) return;
        const m=t.match(/ID:\\s*(\\d+)/); const id=m?m[1]:'';
        let title=t.split(/\\s*ID:\\s*\\d+/)[0].trim();
        let price='', stock='', status='';
        const pm=t.match(/¥\\s*([\\d.]+)/); if(pm) price=pm[1];
        if(/\\b出售中\\b/.test(t)) status='出售中'; else if(/\\b仓库中\\b/.test(t)) status='仓库中';
        if(/\\b草稿\\b/.test(t)) status='草稿';
        rows.push({id, title, price, status, raw:t.slice(0,220)});
      });
      const txt=document.body.innerText||'';
      const cnt=(kw)=>{ const m=txt.match(new RegExp(kw+'\\\\((\\\\d+)\\\\)')); return m?parseInt(m[1]):null; };
      return {rows, counts:{on_sale:cnt('出售中'), in_stock:cnt('仓库中'), draft:cnt('草稿')}};
    }""")


def check_listings():
    if not os.path.exists(STATE_FILE):
        return _fail('千牛未登录：请先在发布页点「登录千牛」扫码')
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True, args=UA_ARGS)
        ctx = browser.new_context(storage_state=STATE_FILE, viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        pg.set_default_timeout(30000)
        try:
            out = {'ok': True, 'checked_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'counts': {}, 'listings': {}}
            for key, url in (('on_sale', ON_SALE_URL), ('in_stock', IN_STOCK_URL), ('draft', DRAFT_LIST_URL)):
                try:
                    pg.goto(url, wait_until='domcontentloaded', timeout=45000)
                except Exception as e:
                    return _fail('打开发货列表失败（%s）：%s' % (key, str(e)[:100]))
                time.sleep(8)
                if 'login' in pg.url.lower():
                    return _fail('千牛登录已失效：请在发布页点「登录千牛」重新扫码')
                d = _parse_list(pg)
                for ck, cv in (d.get('counts') or {}).items():
                    if cv is not None:
                        out['counts'][ck] = cv
                out['listings'][key] = d.get('rows') or []
            log('列表检查：' + json.dumps(out['counts'], ensure_ascii=False) + ' | 出售中 %d 条 / 仓库 %d 条 / 草稿 %d 条' % (
                len(out['listings'].get('on_sale', [])), len(out['listings'].get('in_stock', [])), len(out['listings'].get('draft', []))))
            return _done(out)
        finally:
            try:
                ctx.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
#  主图视频上传 / 挂接 + 审核中先入库交错补挂
# --------------------------------------------------------------------------- #
def _main_video_req(pid):
    """主图视频成品规格检查：5–300 秒且比例 1:1/3:4/9:16 才能放进淘宝「商品视频」位。"""
    try:
        import video_edit as ve
        si = ve.showcase_info(pid)
        if not si.get('exists'):
            return None, ''
        rel = str(si.get('file') or '')
        ap = os.path.join(paths.get(pid).root, rel.replace('/', os.sep))
        pr = ve.probe(ap)
        if not pr.get('ok'):
            return None, '主图视频规格解析失败：' + (pr.get('error') or '')
        dur = float(pr.get('duration') or 0)
        w, h = int(pr.get('width') or 0), int(pr.get('height') or 0)
        ok_ratio = w > 0 and h > 0 and any(abs(w / h - r) < 0.03 for r in (1.0, 0.75, 9 / 16))
        if not (5 <= dur <= 300) or not ok_ratio:
            return None, f'主图视频时长 {dur:.1f}s / 尺寸 {w}x{h} 不符合商品视频要求（5秒–5分钟，1:1/3:4/9:16）'
        return {'rel': rel, 'name': si.get('name') or os.path.basename(rel), 'abs': ap, 'duration': dur}, ''
    except Exception as e:
        return None, '主图视频检测异常：' + str(e)[:80]


def _attach_main_video(pg, video_name, log):
    """在发布/编辑页「商品视频」位（#sell-field-auctionVideos）点上传视频 → 按文件名搜索并勾选已过审视频。
    返回 (ok, reason)。任何异常尽量关掉弹窗，不抛出中断上架。"""
    try:
        box = pg.locator('#sell-field-auctionVideos').first
        if not box.count():
            return False, '找不到商品视频上传位（#sell-field-auctionVideos）'
        box.scroll_into_view_if_needed()
        time.sleep(0.8)
        before_len = box.evaluate('el=>el.innerHTML.length')
        btn = box.locator('button', has_text=re.compile(r'^\s*上传视频\s*$')).first
        if not btn.count():
            btn = box.get_by_text('上传视频', exact=True).first
        if not btn.count():
            return False, '商品视频区域找不到「上传视频」按钮'
        btn.click()
        time.sleep(3)
        fr = None
        t0 = time.time()
        while time.time() - t0 < 20:
            loc = pg.locator('iframe[src*="videoSelector"]').first
            if loc.count():
                try:
                    h = loc.element_handle()
                    f = h.content_frame() if h else None
                    if f and f.locator('text=本地上传').count():
                        fr = f
                        break
                except Exception:
                    pass
            time.sleep(1)
        if not fr:
            pg.keyboard.press('Escape')
            return False, '选择视频弹窗（videoSelector）未打开'

        # 按唯一文件名搜索
        card = None
        safe = video_name.replace('"', '')
        for attempt in range(3):
            try:
                si = fr.locator('input[placeholder*="搜索视频名称"]').first
                if si.count():
                    si.fill(video_name)
                    si.press('Enter')
                    time.sleep(3)
                cards = fr.locator('[class*="VideoList--videoItem"], [class*="VideoList_videoItem"]')
                card = cards.filter(has=fr.locator(f'img[title="{safe}"]')).first
                if not card.count():
                    # 兜底：卡片内文本包含文件名（不含扩展名）
                    card = cards.filter(has_text=video_name).first
                if card.count():
                    break
            except Exception:
                pass
            time.sleep(3)
            card = None
        if not card or not card.count():
            pg.keyboard.press('Escape')
            time.sleep(1)
            return False, '视频选择弹窗里找不到已过审视频「%s」（可能仍在转码或审核中）' % video_name

        cb = card.locator('label.next-checkbox-wrapper').first
        if not cb.count():
            pg.keyboard.press('Escape')
            return False, '视频卡片找不到勾选框'
        cls = cb.get_attribute('class') or ''
        if 'disabled' in cls:
            pg.keyboard.press('Escape')
            return False, '视频卡片处于不可勾选状态（可能仍在转码/审核或规格不符）'
        cb.click()
        time.sleep(1.2)

        clicked = fr.evaluate("""()=>{
          const norm=s=>(s||'').replace(/\\s+/g,'');
          for(const b of document.querySelectorAll('button')){
            const t=norm(b.innerText);
            if(t.includes('确认上传') && /1/.test(t)){
              if(b.disabled || (b.className||'').toString().includes('disabled')) return false;
              b.click(); return true;
            }
          }
          return false;
        }""")
        if not clicked:
            pg.keyboard.press('Escape')
            time.sleep(1)
            return False, '点击「确认上传(1)」失败（按钮未就绪）'

        t0 = time.time()
        while time.time() - t0 < 25:
            time.sleep(1)
            try:
                dlg = pg.locator('.next-dialog.wde-select-sucai:visible, .next-dialog:visible iframe[src*="videoSelector"]').count()
            except Exception:
                dlg = 0
            if not dlg:
                break
        time.sleep(2)
        after_len = box.evaluate('el=>el.innerHTML.length')
        if after_len > before_len or '视频' in (box.inner_text() or ''):
            log('已把主图视频挂到「商品视频」位：' + video_name)
            return True, ''
        log('确认后未检测到弹窗异常，主图视频已提交选择：' + video_name)
        return True, ''
    except Exception as e:
        try:
            pg.keyboard.press('Escape')
            time.sleep(0.8)
        except Exception:
            pass
        return False, '%s: %s' % (type(e).__name__, str(e)[:120])


def _deferred_fp(pid):
    return paths.get(pid).data_path(DEFER_META)


def _load_deferred(pid):
    try:
        d = json.load(open(_deferred_fp(pid), encoding='utf-8'))
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return None


def _save_deferred(pid, meta):
    meta['pid'] = str(pid)
    meta['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    fp = _deferred_fp(pid)
    tmp = fp + '.tmp'
    json.dump(meta, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    os.replace(tmp, fp)


def _list_deferred(only_pending=True):
    out = []
    base = paths.PRODUCTS
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        if not name.isdigit():
            continue
        d = _load_deferred(name)
        if not d:
            continue
        if only_pending and not d.get('pending'):
            continue
        out.append(d)
    out.sort(key=lambda x: x.get('created_at') or '')
    return out


def _video_progress(pid, details, meta):
    """根据最新 video_links.json 评估补挂进度：
    返回 (need_edit, waiting_names, want_main, want_hot_set, unresolved, notes)。"""
    st = vs_mod._load_store(pid).get('videos') or {}
    want_main = False
    waiting, notes = [], []
    if meta.get('main_required') and not meta.get('main_done'):
        mrel = meta.get('main_rel') or ''
        ms = (st.get(mrel) or {}).get('status') or 'missing'
        if ms == 'approved':
            want_main = True
        elif ms in ('pending', 'missing'):
            waiting.append(meta.get('main_name') or mrel)
        else:
            notes.append('主图视频审核状态 %s，不再自动等待' % ms)
    want_hot = set()
    if meta.get('hot_required', True):
        for rec in _hotspot_plan(pid, details)['all']:
            bn = rec['video_name']
            if not rec['attachable'] or bn in (meta.get('hot_done_videos') or []):
                continue
            if rec['stt'] == 'approved':
                want_hot.add(bn)
            elif rec['stt'] in ('pending', 'missing'):
                if bn not in waiting:
                    waiting.append(bn)
            else:
                notes.append(f'试看视频 {bn} 状态 {rec["stt"]}，不再自动等待')
    unresolved = bool(want_main or want_hot or waiting)
    return bool(want_main or want_hot), waiting, want_main, want_hot, unresolved, notes


def _submit_form(pg, target, title, log, known_item_id='', known_draft_id=''):
    """点「提交宝贝信息（放入仓库）」或「保存草稿」。首次与补挂编辑共用。
    返回 (ok, info)；info 含 item_id / draft_id / edit_page_url / row / error / msgs。"""
    info = {'item_id': known_item_id or '', 'draft_id': known_draft_id or '', 'edit_page_url': '',
            'row': '', 'error': '', 'msgs': []}
    if target == 'warehouse':
        err = _select_warehouse(pg)
        if err:
            info['error'] = err
            return False, info
        btn = pg.get_by_role('button', name='提交宝贝信息')
        if not btn.count():
            info['error'] = '找不到「提交宝贝信息」按钮（发布页可能改版）'
            return False, info
        btn.scroll_into_view_if_needed()
        time.sleep(0.5)
        btn.click()
        log('已点击「提交宝贝信息」（放入仓库），等待保存…')
        ok = False
        t0 = time.time()
        errs = []
        while time.time() - t0 < 45:
            time.sleep(2.5)
            try:
                cur = pg.url
            except Exception:
                cur = ''
            left_pub = bool(cur and 'publish.htm' not in cur)
            if cur and re.search(r'[?&](?:itemId|item_num_id)=(\d+)', cur):
                info['item_id'] = info['item_id'] or re.search(r'[?&](?:itemId|item_num_id)=(\d+)', cur).group(1)
            if known_item_id:
                # 编辑已有商品：URL 可能不变（停留在 itemId=xxx），看成功提示或离开编辑页
                try:
                    t = pg.locator('body').inner_text()
                except Exception:
                    t = ''
                if left_pub or re.search(r'发布成功|提交成功|修改成功|已放入仓库', t or ''):
                    ok = True
                    break
            elif left_pub:
                ok = True
                break
            msgs = _page_msgs(pg)
            errs = [x for x in msgs if re.search(r'不能为空|请选择|必须|失败|错误|超限|已满|不合规|敏感|违法', x)]
            if not known_item_id:
                try:
                    t = pg.locator('body').inner_text()
                except Exception:
                    t = ''
                if '发布成功' in t or '提交成功' in t or '已放入仓库' in t or '已放入您的仓库' in t:
                    ok = True
                    break
            if errs:
                break
        if not ok:
            info['msgs'] = errs[:5]
            info['error'] = '提交到仓库失败：' + ('；'.join(errs[:3]) if errs else '页面没有出现成功提示，请到千牛「仓库中的宝贝」核对')
            return False, info
        time.sleep(4)
        if info['item_id']:
            info['edit_page_url'] = f'https://item.upload.taobao.com/sell/v2/publish.htm?itemId={info["item_id"]}&fromAIPublish=true'
        item_id = info['item_id']
        row_txt = ''
        if not item_id:
            # 首次上架：到仓库列表按标题匹配 ID
            try:
                pg.goto(IN_STOCK_URL, wait_until='domcontentloaded', timeout=45000)
                time.sleep(9)
                d = _parse_list(pg)
                nt = _norm(title)
                for r in d.get('rows') or []:
                    rn = _norm(r.get('title'))
                    if rn and (rn == nt or rn.startswith(nt[:24]) or nt.startswith(rn[:24])):
                        item_id = r.get('id') or ''
                        row_txt = r.get('raw') or ''
                        break
            except Exception:
                pass
            if item_id:
                info['item_id'] = item_id
                info['edit_page_url'] = f'https://item.upload.taobao.com/sell/v2/publish.htm?itemId={item_id}&fromAIPublish=true'
        info['row'] = row_txt
        log('已放入仓库' + (f'：商品 ID {item_id}' if item_id else '（未匹配到商品 ID，请手动核对）'))
        return True, info

    # draft
    btn = pg.get_by_role('button', name='保存草稿')
    if not btn.count():
        info['error'] = '找不到「保存草稿」按钮（发布页可能改版）'
        return False, info
    btn.scroll_into_view_if_needed()
    time.sleep(0.5)
    btn.click()
    time.sleep(7)
    page_txt = pg.evaluate("() => (document.body.innerText || '')")
    if '最大保存' in page_txt and ('草稿' in page_txt):
        msgs = pg.evaluate("""()=>{const o=[]; document.querySelectorAll('[class*=message],[class*=toast],[class*=Toast],[role=alert]').forEach(e=>{const t=(e.innerText||'').trim(); if(t && t.includes('最大保存')) o.push(t);}); return o;}""")
        if msgs:
            info['error'] = '草稿箱已满（淘宝限 10 条草稿），请先在千牛删除不用的草稿，或在设置→发布里把上架位置改成「上架到仓库」：' + msgs[0][:60]
            return False, info
    log('已点击「保存草稿」，核对草稿箱…')
    draft_id = known_draft_id or ''
    row_txt = ''
    if draft_id:
        # 编辑已有草稿：URL 带 dbDraftId 且无报错即可认为已保存
        errs = [x for x in _page_msgs(pg) if re.search(r'失败|错误|超限|已满', x)]
        if not errs:
            info['draft_id'] = draft_id
            info['edit_page_url'] = f'https://item.upload.taobao.com/sell/v2/publish.htm?dbDraftId={draft_id}'
            log(f'草稿已更新保存：ID {draft_id}')
            return True, info
    try:
        pg.goto(DRAFT_LIST_URL, wait_until='domcontentloaded', timeout=45000)
    except Exception as e:
        info['error'] = '保存后打开草稿箱失败：' + str(e)[:100]
        return False, info
    time.sleep(9)
    row = None
    try:
        t = pg.get_by_text(title, exact=False).first
        if t.count():
            row = t.locator('xpath=ancestor::tr[1]')
    except Exception:
        row = None
    draft_id = ''
    if row is not None:
        row_txt = ' '.join(row.inner_text().split())
        mm = re.search(r'ID:\s*(\d+)', row_txt)
        if mm:
            draft_id = mm.group(1)
    if not draft_id:
        info['error'] = '已点保存，但在草稿箱列表里没找到该标题的草稿，请手动打开千牛草稿箱核对'
        return False, info
    log('草稿箱核对通过：' + row_txt[:120])
    info['draft_id'] = draft_id
    info['row'] = row_txt
    info['edit_page_url'] = f'https://item.upload.taobao.com/sell/v2/publish.htm?dbDraftId={draft_id}'
    return True, info


def _write_qn_draft(P, pid, target, title, price_v, stock_v, style, mains, details, brand, model, shopcat_name, cat_id, cat_name, hot_res, info, main_attached=False):
    rec = {
        'ok': True, 'pid': pid, 'target': target,
        'draft_id': info.get('draft_id') or '', 'item_id': info.get('item_id') or '',
        'location': 'draft' if target == 'draft' else 'warehouse',
        'title': title, 'price': price_v, 'stock': stock_v, 'style': style,
        'mains': len(mains), 'details': len(details), 'brand': brand, 'model': model, 'shop_cat': shopcat_name,
        'saved_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'row': (info.get('row') or '')[:200],
        'edit_url': info.get('edit_page_url') or '', 'cat_id': cat_id, 'cat_name': cat_name,
        'hotspots': hot_res, 'main_video_attached': bool(main_attached),
    }
    try:
        json.dump(rec, open(P.data_path('qn_draft.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except Exception:
        pass
    return rec


# --------------------------------------------------------------------------- #
#  主流程：填发布页 → 保存草稿 / 放入仓库
# --------------------------------------------------------------------------- #
def run(pid, title=None, price=None, stock=None, target=None, brand=None, cat_id=None, cat_name=None, month_cat=None, model=None, hotspot=None, defer_video=True):
    if not re.fullmatch(r'\d{6,}', str(pid or '')):
        return _fail('缺少商品 id')
    if not os.path.exists(STATE_FILE):
        return _fail('千牛未登录：请在发布页点「登录千牛」扫码后再试')
    try:
        P = paths.get(pid, must_exist=True)
    except Exception as e:
        return _fail('商品不存在：' + str(e)[:80])
    st = config.load_settings()
    target = (target or st.get('qn_target') or 'draft').strip()
    if target not in ('draft', 'warehouse'):
        target = 'draft'
    cat_id = str(cat_id or st.get('qn_cat_id') or CAT_ID).strip()
    cat_name = str(cat_name or st.get('qn_cat_name') or CAT_NAME).strip()
    if not re.fullmatch(r'\d{5,}', cat_id):
        return _fail('类目 ID 不合法，请在设置→发布里重新选择商品类目预设')
    brand = (brand if brand is not None else st.get('qn_brand')) or 'other'
    model = (model if model is not None else st.get('qn_model')) or '通用'
    if month_cat is None:
        month_cat = bool(st.get('qn_month_cat', 1))
    if hotspot is None:
        hotspot = bool(st.get('qn_hotspot', 1))
    publish_url = 'https://item.upload.taobao.com/sell/v2/publish.htm?catId=' + cat_id
    title = _title_for(pid, title)
    if not title:
        return _fail('没有可用标题（请先制作生成标题候选，或手动填写标题）')
    try:
        price_v = round(float(price if price not in (None, '') else st.get('qn_price', 6.0)), 2)
    except Exception:
        price_v = 6.0
    if price_v <= 0:
        return _fail('一口价必须大于 0')
    try:
        stock_v = int(float(stock if stock not in (None, '') else st.get('qn_stock', 10000)))
    except Exception:
        stock_v = 10000
    if stock_v < 1:
        return _fail('总库存必须 ≥ 1')
    style, mains, details = _images(pid)
    if len(mains) < 1:
        return _fail('缺少 1:1 主图成品（output/<风格>/ordered/main_*.png），请先制作')
    if len(details) < 1:
        return _fail('缺少详情图成品（output/<风格>/ordered/detail_*.png），请先制作')
    log(f'商品 {pid} 风格={style} 主图={len(mains)} 详情图={len(details)} 价格={price_v} 库存={stock_v} 上架位置={target} 类目={cat_id} 品牌={brand} 型号={model}')
    log('标题：' + title)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True, args=UA_ARGS)
        ctx = browser.new_context(storage_state=STATE_FILE, viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        pg.set_default_timeout(30000)
        pg.on('dialog', lambda d: d.accept())
        try:
            # 0) 店铺分类（按月，缺了自动新增）
            shopcat_name = ''
            if month_cat:
                shopcat_name, created, err = _ensure_month_category(ctx, create=True)
                if err:
                    log('店铺分类准备失败：' + err)
                    # 不致命：继续发布，只是不加分类？为保证「上架时必须加入店铺分类」，直接失败提示
                    return _fail(err)

            # 0.5) 上架前：把主图视频与试看视频同步到视频空间并查一次审核状态（已过审的直接挂，还在审的不等）
            main_req, main_err = _main_video_req(pid)
            if main_err:
                log('主图视频提示：' + main_err)
            if defer_video:
                try:
                    vneed = vs_mod.needed_videos(pid, include_main=bool(main_req))
                    if vneed:
                        vpg = ctx.new_page()
                        try:
                            vpg.goto(vs_mod.VSPACE_URL, wait_until='domcontentloaded', timeout=60000)
                            vs_mod._wait_list(vpg)
                            if vs_mod._logged_in(vpg):
                                log('发布前先上传补缺并查一次视频审核状态（%d 个）…' % len(vneed))
                                vs_mod.batch_sync_on_page(vpg, {pid: vneed}, upload=True, upload_timeout=420)
                            else:
                                log('视频空间未登录，跳过自动上传视频（仍可先上架图片部分）')
                        finally:
                            vpg.close()
                except Exception as e:
                    log('视频空间预同步异常（不阻断上架）：' + str(e)[:120])

            try:
                pg.goto(publish_url, wait_until='domcontentloaded', timeout=45000)
            except Exception as e:
                return _fail('打开千牛发布页失败：' + str(e)[:120])
            time.sleep(8)
            if 'login' in pg.url.lower():
                return _fail('千牛登录已失效：请在发布页点「登录千牛」重新扫码')
            body0 = pg.locator('body').inner_text()[:500]
            if '扫码登录' in body0 or '请登录' in body0:
                return _fail('千牛登录已失效：请在发布页点「登录千牛」重新扫码')

            # 1) 标题
            ti = pg.locator('input[placeholder*="最多允许输入30个汉字"]').first
            ti.fill(title)
            time.sleep(0.6)
            log('已填标题')

            # 2) 品牌 + 型号（必填）
            err = _fill_brand(pg, brand)
            if err:
                return _fail(err)
            err = _fill_model(pg, model)
            if err:
                return _fail(err)

            # 3) 类目属性：案例展示（存在则填）
            m = pg.evaluate("""() => {
              const all=[...document.querySelectorAll('input')];
              const find=(lab)=>{ const els=[...document.querySelectorAll('label,span,div')].filter(e=>e.children.length===0 && e.textContent.trim().replace('*','').trim()===lab);
                for(const e of els){ let p=e.closest('div'); for(let k=0;k<6&&p;k++){ const i=p.querySelector('input'); if(i) return all.indexOf(i); p=p.parentElement; } } return -1; };
              return {price:find('一口价'), stock:find('总库存'), case_:find('案例展示')};
            }""")
            if m.get('case_', -1) >= 0:
                pg.locator('input').nth(m['case_']).fill('素材展示')
                time.sleep(0.3)

            # 4) 一口价（原生 setter + input 事件触发 React 更新）
            if m.get('price', -1) < 0:
                return _fail('找不到「一口价」输入框（发布页可能改版）')
            pr = pg.locator('input').nth(m['price'])
            pr.evaluate("e=>e.scrollIntoView({block:'center'})")
            time.sleep(0.8)
            pr.click()
            time.sleep(0.4)
            pg.evaluate("""([i, v])=>{
              const el=document.querySelectorAll('input')[i];
              const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
              s.call(el, v);
              el.dispatchEvent(new Event('input', {bubbles:true}));
              el.dispatchEvent(new Event('change', {bubbles:true}));
              el.blur();
            }""", [m['price'], f'{price_v:.2f}'])
            time.sleep(1.0)
            pv = (pr.input_value() or '').strip()
            if not pv or float(pv) <= 0:
                return _fail('一口价填写失败（读回为空）')
            log('已填一口价：' + pv)

            # 5) 总库存
            if m.get('stock', -1) < 0:
                return _fail('找不到「总库存」输入框（发布页可能改版）')
            sk = pg.locator('input').nth(m['stock'])
            sk.fill(str(stock_v))
            time.sleep(0.5)
            sv = (sk.input_value() or '').strip()
            if sv != str(stock_v):
                return _fail(f'总库存填写失败（读回 {sv!r}）')
            log('已填总库存：' + sv)

            # 6) 1:1 主图
            if pg.locator('text=上传图片').count() == 0:
                return _fail('找不到「上传图片」入口（发布页可能改版）')
            pg.locator('text=上传图片').first.click()
            time.sleep(6)
            if pg.locator('iframe[src*="crs-qn"]').count() == 0:
                return _fail('主图素材弹窗未打开')
            fl = pg.locator('iframe[src*="crs-qn"]').first.content_frame
            err = _upload_mains(pg, fl, mains)
            if err:
                return _fail(err)
            log(f'已上传并选中 {len(mains)} 张 1:1 主图')

            # 7) 宝贝详情图
            add_img = pg.locator('[class*="add_item"]').filter(has_text=re.compile(r'^图片$')).first
            if add_img.count() == 0:
                return _fail('找不到宝贝详情的「图片」添加按钮（发布页可能改版）')
            add_img.scroll_into_view_if_needed()
            time.sleep(0.5)
            add_img.click()
            time.sleep(6)
            if pg.locator('iframe[src*="crs-qn"]').count() == 0:
                return _fail('详情图素材弹窗未打开')
            fl = pg.locator('iframe[src*="crs-qn"]').first.content_frame
            err = _upload_details(pg, fl, details)
            if err:
                return _fail(err)
            log(f'已插入 {len(details)} 张详情图')

            # 7.4) 主图视频：已过审直接挂到「商品视频」位；还在审核的不等，先入库稍后补挂
            main_done = False
            main_required = bool(main_req)
            main_name = (main_req or {}).get('name') or ''
            main_rel = (main_req or {}).get('rel') or ''
            m_store = vs_mod._load_store(pid).get('videos') or {}
            if main_req:
                mrec = m_store.get(main_rel) or {}
                sig_now = vs_mod._local_sig(main_req['abs'])
                if mrec.get('status') == 'approved' and (not mrec.get('local_sig') or mrec.get('local_sig') == sig_now):
                    main_done, m_reason = _attach_main_video(pg, main_name, log)
                    if not main_done:
                        log('挂主图视频未成功（先继续上架，稍后补挂）：' + m_reason)
                else:
                    log(f'主图视频当前审核状态 {mrec.get("status") or "未上传"}，本次先不挂主图视频')

            # 7.5) 试看热点（阶段 B）：已过审的立即写；未过审的跳过（不阻断上架）
            hot_res = {'planned': 0, 'ok': 0, 'failed': [], 'skipped': [], 'items': [], 'written_names': []}
            if hotspot:
                try:
                    hot_res = add_trial_hotspots(pg, pid, details, log)
                except Exception as e:
                    log('试看热点写入异常（不阻断上架）：' + str(e)[:120])
                    _hotspot_cancel(pg, log)
                    hot_res['failed'] = [{'detail_file': '', 'video_name': '', 'group': '', 'link': '', 'ok': False, 'reason': str(e)[:100]}]
            else:
                log('试看热点：设置里已关闭，跳过')

            # 8) 店铺分类（当月）
            if month_cat and shopcat_name:
                err = _select_shopcat(pg, shopcat_name)
                if err:
                    return _fail(err)

            # 9) 上架位置 + 提交/保存（若有视频还在审核且开启交错补挂：先入库/存草稿，记待补任务）
            meta = {
                'pending': False, 'target': target, 'title': title,
                'item_id': '', 'draft_id': '', 'edit_page_url': '',
                'main_required': main_required, 'main_rel': main_rel, 'main_name': main_name,
                'main_done': bool(main_done), 'hot_required': bool(hotspot),
                'hot_done_videos': list(hot_res.get('written_names') or []),
                'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'notes': [],
            }
            _, waiting0, _, _, unresolved0, notes0 = _video_progress(pid, details, meta)
            meta['notes'] = notes0
            will_defer = bool(defer_video and unresolved0)
            ok_sub, info = _submit_form(pg, target, title, log)
            if not ok_sub:
                return _fail(info.get('error') or '提交失败', msgs=info.get('msgs') or [])
            meta['item_id'] = info.get('item_id') or ''
            meta['draft_id'] = info.get('draft_id') or ''
            meta['edit_page_url'] = info.get('edit_page_url') or ''
            meta['pending'] = will_defer
            if not meta['item_id'] and not meta['draft_id']:
                meta['pending'] = False  # 拿不到定位 ID 无法回头编辑，避免死循环
            _save_deferred(pid, meta)
            rec = _write_qn_draft(P, pid, target, title, price_v, stock_v, style, mains, details,
                                  brand, model, shopcat_name, cat_id, cat_name, hot_res, info, main_done)
            rec['deferred'] = meta['pending']
            rec['deferred_waiting'] = waiting0 if meta['pending'] else []
            rec['main_video_attached'] = bool(main_done)
            rec['main_video_name'] = main_name
            if meta['pending']:
                log('已先保存到%s（视频仍在审核：%s），已记入待补挂清单，审核通过后自动回头补齐' % (
                    '仓库' if target == 'warehouse' else '草稿箱', '、'.join(rec['deferred_waiting'])[:120]))
            return _done(rec)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return _fail(f'{type(e).__name__}: {str(e)[:160]}')
        finally:
            try:
                ctx.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


def replenish(pids=None, max_items=3):
    """回头补挂：检查待补商品的审核状态；有已过审但还没写上的主图视频/试看热点就打开原编辑页补上再保存。
    单次最多处理 max_items 个商品，便于前端循环/定时轮询不超时。返回 _done 结构。"""
    want_pids = list(dict.fromkeys(str(x) for x in (pids or []) if str(x or '').strip()))
    max_items = max(1, min(int(max_items or 3), 10))
    all_meta = _list_deferred(only_pending=True)
    if want_pids:
        meta_by_pid = {str(m.get('pid')): m for m in all_meta}
        tmp_todo = []
        for x in want_pids:
            m = meta_by_pid.get(str(x)) or _load_deferred(str(x))
            if m and (m.get('pending') or m.get('item_id') or m.get('draft_id')):
                tmp_todo.append(m)
        todo = tmp_todo[:max_items]
    else:
        todo = all_meta[:max_items]
    if not todo:
        return _done({'ok': True, 'replenished': 0, 'results': [], 'remaining': 0,
                      'message': '没有待补挂视频的商品'})
    if not os.path.exists(STATE_FILE):
        return _fail('千牛未登录：请先登录千牛')
    log('本次补挂检查 %d 个商品：%s' % (len(todo), ', '.join(str(m['pid']) for m in todo)))
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True, args=UA_ARGS)
        ctx = browser.new_context(storage_state=STATE_FILE, viewport={'width': 1440, 'height': 900},
                                  permissions=['clipboard-read', 'clipboard-write'])
        try:
            # 1) 统一去视频空间查一次审核状态（顺带补缺上传）
            need_map = {}
            for m in todo:
                pid = str(m['pid'])
                items = list(vs_mod.needed_videos(pid, include_main=False))
                if m.get('main_required') and not m.get('main_done') and m.get('main_rel'):
                    absp = os.path.join(paths.get(pid).root, m['main_rel'].replace('/', os.sep))
                    if os.path.isfile(absp):
                        items.append((m['main_rel'], absp, os.path.basename(absp)))
                need_map[pid] = items
            try:
                vpg = ctx.new_page()
                try:
                    vpg.goto(vs_mod.VSPACE_URL, wait_until='domcontentloaded', timeout=60000)
                    vs_mod._wait_list(vpg)
                    if vs_mod._logged_in(vpg):
                        vs_mod.batch_sync_on_page(vpg, need_map, upload=True, upload_timeout=360)
                    else:
                        log('视频空间未登录，按本地已记录状态尝试补挂')
                finally:
                    vpg.close()
            except Exception as e:
                log('视频空间状态检查失败（按本地记录继续）：' + str(e)[:120])

            # 2) 逐个商品：有已过审未写入的 → 打开编辑页补挂并保存；无则直接跳过
            for m in todo:
                pid = str(m['pid'])
                P = paths.get(pid)
                try:
                    style, mains, details = _images(pid)
                    need_edit, waiting, want_main, want_hot, unresolved, notes = _video_progress(pid, details, m)
                    merged_notes = list(dict.fromkeys((m.get('notes') or []) + notes))
                    if not need_edit:
                        m['pending'] = unresolved
                        m['notes'] = merged_notes
                        _save_deferred(pid, m)
                        results.append({'pid': pid, 'ok': True, 'edited': False, 'done': not unresolved,
                                        'pending': unresolved, 'waiting': waiting, 'notes': notes[-2:]})
                        continue
                    edit_url = m.get('edit_page_url') or ''
                    if not edit_url:
                        if m.get('item_id'):
                            edit_url = f'https://item.upload.taobao.com/sell/v2/publish.htm?itemId={m["item_id"]}&fromAIPublish=true'
                        elif m.get('draft_id'):
                            edit_url = f'https://item.upload.taobao.com/sell/v2/publish.htm?dbDraftId={m["draft_id"]}'
                    if not edit_url:
                        m['pending'] = False
                        _save_deferred(pid, m)
                        results.append({'pid': pid, 'ok': False, 'error': '缺少 item_id / draft_id，无法定位原商品编辑页'})
                        continue
                    log(f'回头补挂商品 {pid}：主图视频={"补" if want_main else "已处理/无"}，待写热点 {len(want_hot)} 个')
                    pg = ctx.new_page()
                    pg.set_default_timeout(30000)
                    pg.on('dialog', lambda d: d.accept())
                    try:
                        pg.goto(edit_url, wait_until='domcontentloaded', timeout=45000)
                        time.sleep(8)
                        if 'login' in pg.url.lower():
                            m['last_error'] = '千牛登录已失效，无法打开编辑页'
                            _save_deferred(pid, m)
                            results.append({'pid': pid, 'ok': False, 'pending': True, 'error': m['last_error']})
                            continue
                        # 详情图分组里原有的图片数量校验（避免索引错位加错图）
                        new_main_done = bool(m.get('main_done'))
                        new_hot_done = list(m.get('hot_done_videos') or [])
                        err_notes = []
                        hot_added = 0
                        main_just = False
                        if want_main:
                            ok_m, r_m = _attach_main_video(pg, m.get('main_name') or os.path.basename(m.get('main_rel') or ''), log)
                            if ok_m:
                                new_main_done = True
                                main_just = True
                            else:
                                err_notes.append('主图视频补挂失败：' + r_m)
                                log('  ' + err_notes[-1])
                        hr_written = []
                        if want_hot:
                            try:
                                hr = add_trial_hotspots(pg, pid, details, log, only_videos=want_hot)
                                hr_written = list(hr.get('written_names') or [])
                                for x in hr_written:
                                    if x not in new_hot_done:
                                        new_hot_done.append(x)
                                hot_added = len(hr_written)
                                for f in hr.get('failed') or []:
                                    err_notes.append('热点失败 %s：%s' % (f.get('video_name') or '', (f.get('reason') or '')[:50]))
                            except Exception as e:
                                err_notes.append('热点补挂异常：' + str(e)[:80])
                                _hotspot_cancel(pg, log)
                        ok_s, info = _submit_form(pg, m.get('target') or 'warehouse', m.get('title') or '',
                                                  log, known_item_id=m.get('item_id') or '',
                                                  known_draft_id=m.get('draft_id') or '')
                        if not ok_s:
                            m['last_error'] = info.get('error') or '补挂后保存失败'
                            m['notes'] = merged_notes
                            _save_deferred(pid, m)
                            log('  补挂后保存失败：' + m['last_error'])
                            results.append({'pid': pid, 'ok': False, 'pending': True, 'error': m['last_error']})
                            continue
                        # 保存成功才落盘已完成标记
                        m['main_done'] = new_main_done
                        m['hot_done_videos'] = new_hot_done
                        _, waiting2, _, _, unresolved2, notes2 = _video_progress(pid, details, m)
                        m['pending'] = unresolved2
                        m['notes'] = list(dict.fromkeys(merged_notes + notes2 + err_notes))
                        m.pop('last_error', None)
                        _save_deferred(pid, m)
                        try:
                            qd = json.load(open(P.data_path('qn_draft.json'), encoding='utf-8'))
                            qd['main_video_attached'] = bool(new_main_done)
                            qd['hot_videos_written'] = new_hot_done
                            qd['deferred_updated_at'] = m['updated_at']
                            json.dump(qd, open(P.data_path('qn_draft.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
                        except Exception:
                            pass
                        results.append({'pid': pid, 'ok': True, 'edited': True, 'done': not unresolved2,
                                        'pending': unresolved2, 'main_attached': main_just or new_main_done,
                                        'main_just_added': main_just, 'hot_added': hot_added,
                                        'waiting': waiting2, 'notes': err_notes})
                    finally:
                        try:
                            pg.close()
                        except Exception:
                            pass
                except Exception as e:
                    results.append({'pid': pid, 'ok': False, 'pending': True, 'error': '%s: %s' % (type(e).__name__, str(e)[:100])})
        finally:
            try:
                ctx.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass
    remaining = sum(1 for x in _list_deferred(only_pending=True) if not want_pids or str(x['pid']) in set(want_pids))
    done_cnt = sum(1 for r in results if r.get('done'))
    log('本轮补挂结束：处理 %d 个，已补齐 %d 个，剩余待审 %d 个' % (len(results), done_cnt, remaining))
    return _done({'ok': True, 'replenished': len(results), 'results': results, 'done': done_cnt, 'remaining': remaining})


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('pid', nargs='?', default=os.environ.get('VDEMO_PRODUCT', ''))
    ap.add_argument('--title', default=None)
    ap.add_argument('--price', default=None)
    ap.add_argument('--stock', default=None)
    ap.add_argument('--target', default=None)
    ap.add_argument('--brand', default=None)
    ap.add_argument('--model', default=None)
    ap.add_argument('--cat-id', default=None)
    ap.add_argument('--cat-name', default=None)
    ap.add_argument('--month-cat', default=None)
    ap.add_argument('--hotspot', default=None)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--replenish', nargs='*', default=None, help='补挂待审视频；不带 pid 处理全部待补商品，可指定若干 pid')
    ap.add_argument('--max-items', type=int, default=3)
    ap.add_argument('--no-defer-video', action='store_true', help='视频未过审也直接完成（不进入待补挂轮询）')
    a = ap.parse_args()
    if a.check:
        r = check_listings()
        sys.exit(0 if r.get('ok') else 1)
    if a.replenish is not None:
        r = replenish(pids=a.replenish or None, max_items=a.max_items)
        sys.exit(0 if r.get('ok') else 1)
    mc = None
    if a.month_cat is not None:
        mc = str(a.month_cat).lower() not in ('0', 'false', 'no', '')
    hs = None
    if a.hotspot is not None:
        hs = str(a.hotspot).lower() not in ('0', 'false', 'no', '')
    r = run(a.pid, a.title, a.price, a.stock, a.target, a.brand, a.cat_id, a.cat_name, mc, a.model, hs,
            defer_video=not a.no_defer_video)
    sys.exit(0 if r.get('ok') else 1)
