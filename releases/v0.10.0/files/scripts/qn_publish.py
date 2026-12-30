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
HOT_RECT = {'x': 0.22, 'y': 0.22, 'w': 0.56, 'h': 0.56}   # 与 render.py TRIAL_HOTSPOT 一致
BOX_SEL = '.create-component-editor-container-hyperlink'


def _hotspot_plan(pid, details):
    """按 preview.json / video_links.json / hot_videos.json 生成试看热点清单。
    items: 审核已通过、可写入的；skipped: 未通过 / 找不到对应详情图的（照常上架不带热点）。"""
    P = paths.get(pid)

    def rj(name):
        try:
            return json.load(open(P.data_path(name), encoding='utf-8')) or {}
        except Exception:
            return {}

    pv, vl, hv = rj('preview.json'), rj('video_links.json'), rj('hot_videos.json')
    videos = vl.get('videos') or {}
    vidx = {}
    for v in (hv.get('videos') or []):
        fn = os.path.basename(str(v.get('file') or ''))
        if fn and v.get('detail_index'):
            vidx.setdefault(fn, int(v['detail_index']))
    dnames = [os.path.basename(f) for f in details]
    items, skipped, seen = [], [], set()
    for g in (pv.get('groups') or []):
        for it in (g.get('items') or []):
            vf = str(it.get('video') or '').strip()
            if not vf:
                continue
            bn = os.path.basename(vf)
            if bn in seen:
                continue
            seen.add(bn)
            di = vidx.get(bn)
            info = videos.get(vf) or videos.get('assets/videos/' + bn) or {}
            rec = {'group': g.get('name') or '', 'video': vf, 'video_name': bn,
                   'detail_no': di or 0, 'detail_file': ('detail_%02d.png' % di) if di else '',
                   'link': '', 'status': '', 'reason': ''}
            if not di or rec['detail_file'] not in dnames:
                rec['status'] = 'skipped'
                rec['reason'] = '找不到对应试看详情图（detail_%02d.png）' % di if di else '找不到对应详情图编号'
                skipped.append(rec)
                continue
            stt = str(info.get('status') or '')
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
    return {'items': items, 'skipped': skipped}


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


def _add_one_hotspot(pg, idx, link, log):
    """对发布页第 idx 张（0 基）详情图添加试看热点链接并把热区调到 HOT_RECT。返回 (ok, reason)。"""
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
    target = {'w': round(geo['mask'][2] * HOT_RECT['w']), 'h': round(geo['mask'][3] * HOT_RECT['h']),
              'left': round(geo['mask'][2] * HOT_RECT['x']), 'top': round(geo['mask'][3] * HOT_RECT['y'])}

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


def add_trial_hotspots(pg, pid, details, log=None):
    """按试看配置给详情图自动加试看热点（阶段 B）。返回 {planned, ok, failed, skipped, items}；任何单图失败不阻断上架。"""
    log = log or (lambda *a: None)
    plan = _hotspot_plan(pid, details)
    res = {'planned': len(plan['items']), 'ok': 0, 'failed': [], 'skipped': plan['skipped'], 'items': []}
    if not plan['items']:
        if plan['skipped']:
            log('试看热点：没有可写入的（跳过 %d 个：%s）' % (len(plan['skipped']), '；'.join('%s %s' % (x['video_name'], x['reason']) for x in plan['skipped'])[:160]))
        return res
    dnames = [os.path.basename(f) for f in details]
    for rec in plan['items']:
        idx = dnames.index(rec['detail_file'])
        log('试看热点：%s ← %s（第 %d 张图，%s）' % (rec['detail_file'], rec['video_name'], idx + 1, rec['link'][:60]))
        item = {'detail_file': rec['detail_file'], 'video_name': rec['video_name'], 'group': rec['group'], 'link': rec['link'], 'ok': False, 'reason': ''}
        try:
            ok, reason = _add_one_hotspot(pg, idx, rec['link'], log)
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
#  主流程：填发布页 → 保存草稿 / 放入仓库
# --------------------------------------------------------------------------- #
def run(pid, title=None, price=None, stock=None, target=None, brand=None, cat_id=None, cat_name=None, month_cat=None, model=None, hotspot=None):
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

            # 7.5) 试看热点（阶段 B）：试看详情图上自动加 mp4 链接热区；失败不阻断上架
            hot_res = {'planned': 0, 'ok': 0, 'failed': [], 'skipped': [], 'items': []}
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

            # 9) 上架位置 + 提交/保存
            if target == 'warehouse':
                err = _select_warehouse(pg)
                if err:
                    return _fail(err)
                btn = pg.get_by_role('button', name='提交宝贝信息')
                if btn.count() == 0:
                    return _fail('找不到「提交宝贝信息」按钮（发布页可能改版）')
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
                    if cur and 'publish.htm' not in cur:
                        ok = True
                        break
                    msgs = _page_msgs(pg)
                    errs = [x for x in msgs if re.search(r'不能为空|请选择|必须|失败|错误|超限|已满|不合规|敏感|违法', x)]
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
                    return _fail('提交到仓库失败：' + ('；'.join(errs[:3]) if errs else '页面没有出现成功提示，请到千牛「仓库中的宝贝」核对'), msgs=errs[:5])
                time.sleep(5)
                # 到仓库中列表核对，拿商品 ID
                item_id = ''
                row_txt = ''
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
                rec = {
                    'ok': True, 'pid': pid, 'target': 'warehouse', 'draft_id': '', 'item_id': item_id,
                    'location': 'warehouse', 'title': title, 'price': price_v, 'stock': stock_v, 'style': style,
                    'mains': len(mains), 'details': len(details), 'brand': brand, 'model': model, 'shop_cat': shopcat_name,
                    'saved_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'row': row_txt[:200],
                    'edit_url': (f'https://item.taobao.com/item.htm?id={item_id}' if item_id else ''),
                    'cat_id': cat_id, 'cat_name': cat_name, 'hotspots': hot_res,
                }
                try:
                    json.dump(rec, open(P.data_path('qn_draft.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
                except Exception:
                    pass
                log('已放入仓库' + (f'：商品 ID {item_id}' if item_id else '（未在仓库列表里按标题匹配到 ID，请手动核对）'))
                return _done(rec)
            else:
                btn = pg.get_by_role('button', name='保存草稿')
                if btn.count() == 0:
                    return _fail('找不到「保存草稿」按钮（发布页可能改版）')
                btn.scroll_into_view_if_needed()
                time.sleep(0.5)
                btn.click()
                time.sleep(7)
                page_txt = pg.evaluate("() => (document.body.innerText || '')")
                if '最大保存' in page_txt and ('草稿' in page_txt):
                    msgs = pg.evaluate("""()=>{const o=[]; document.querySelectorAll('[class*=message],[class*=toast],[class*=Toast],[role=alert]').forEach(e=>{const t=(e.innerText||'').trim(); if(t && t.includes('最大保存')) o.push(t);}); return o;}""")
                    if msgs:
                        return _fail('草稿箱已满（淘宝限 10 条草稿），请先在千牛删除不用的草稿，或在设置→发布里把上架位置改成「上架到仓库」：' + msgs[0][:60])
                log('已点击「保存草稿」，核对草稿箱…')
                try:
                    pg.goto(DRAFT_LIST_URL, wait_until='domcontentloaded', timeout=45000)
                except Exception as e:
                    return _fail('保存后打开草稿箱失败：' + str(e)[:100])
                time.sleep(9)
                row = None
                try:
                    t = pg.get_by_text(title, exact=False).first
                    if t.count():
                        row = t.locator('xpath=ancestor::tr[1]')
                except Exception:
                    row = None
                draft_id = ''
                row_txt = ''
                if row is not None:
                    row_txt = ' '.join(row.inner_text().split())
                    mm = re.search(r'ID:\s*(\d+)', row_txt)
                    if mm:
                        draft_id = mm.group(1)
                if not draft_id:
                    return _fail('已点保存，但在草稿箱列表里没找到该标题的草稿，请手动打开千牛草稿箱核对', title=title)
                log('草稿箱核对通过：' + row_txt[:120])
                rec = {
                    'ok': True, 'pid': pid, 'target': 'draft', 'draft_id': draft_id, 'item_id': '',
                    'location': 'draft', 'title': title, 'price': price_v, 'stock': stock_v, 'style': style,
                    'mains': len(mains), 'details': len(details), 'brand': brand, 'model': model, 'shop_cat': shopcat_name,
                    'saved_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'row': row_txt[:200],
                    'edit_url': f'https://item.upload.taobao.com/sell/v2/publish.htm?dbDraftId={draft_id}',
                    'cat_id': cat_id, 'cat_name': cat_name, 'hotspots': hot_res,
                }
                try:
                    json.dump(rec, open(P.data_path('qn_draft.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
                except Exception:
                    pass
                log(f'完成：草稿 ID {draft_id}')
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
    a = ap.parse_args()
    if a.check:
        r = check_listings()
        sys.exit(0 if r.get('ok') else 1)
    mc = None
    if a.month_cat is not None:
        mc = str(a.month_cat).lower() not in ('0', 'false', 'no', '')
    hs = None
    if a.hotspot is not None:
        hs = str(a.hotspot).lower() not in ('0', 'false', 'no', '')
    r = run(a.pid, a.title, a.price, a.stock, a.target, a.brand, a.cat_id, a.cat_name, mc, a.model, hs)
    sys.exit(0 if r.get('ok') else 1)
