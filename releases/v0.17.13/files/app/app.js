/* 虚拟商品素材工作台 · 统一前端（采集 / 编辑 / 发布） */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

let SETTINGS = {}, STYLES = [], PRODUCTS = [], PENDING = [], PENDING_COLLECT = [], JOB = {state: 'idle'}, TRASH = {entries: [], total: 0}, AI_CFG = {};
const ppChecked = new Set();
const pcChecked = new Set();
let pcPage = 1, ppPage = 1;
const PP_PANEL_PAGE_SIZE = 20;
let activePpTab = 'pending';
try{ const _svt = localStorage.getItem('v_activePpTab'); if(_svt === 'pending' || _svt === 'produce') activePpTab = _svt; }catch(_e){}
let QN_CATS = [];              // 商品类目预设（来自 /api/settings）
let WM_IMAGE_VER = 0;          // 全局图片水印版本（mtime ms，0=未上传）
let WM_PRESETS = {};          // 主图水印预设位置
let WM_DEFAULTS = {enabled:1, use_image:0, text:'原创素材 · 盗图必究', main_enabled:1, main_size:1.0, main_alpha:0.55, detail_enabled:1, detail_mode:'tile', detail_x:0.5, detail_y:0.5, detail_rot:-28, detail_size:1.0, detail_opacity:0.10, detail_gap:2.2};
let qnBusy = false;            // 千牛上架/存草稿进行中（约 1–2 分钟/个）
let qnLogin = {has_state: false, state_mtime: 0, login_running: false, counts: {}, checked_at: ''};
let qnPollTimer = null;
let qnChecking = false;        // 正在自动核对发布状态
let pubSel = new Set();        // 发布队列里勾选的商品 id
let pubFilter = 'unpub', pubQuery = ''; // 发布页分类：unpub 未发布 / pub 已发布 / all 全部
let curMod = 'collect';
let editFilter = 'all', editQuery = '';
if(editFilter === 'published') editFilter = 'all';
const expanded = new Set();
const pubOpen = new Set();
const pubCache = {};
let lastJobSig = '';
let restylePending = null;
let HEALTH = null;

function fmtBytes(n){
  n = Number(n) || 0;
  if(n < 1024) return n + ' B';
  if(n < 1048576) return (n / 1024).toFixed(1) + ' KB';
  if(n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
  return (n / 1073741824).toFixed(2) + ' GB';
}
function styleName(id){
  const s = (STYLES || []).find(x => x.id === id);
  if(s) return s.name;
  return ({warm:'暖色种草', business:'商务蓝', edu:'知识教程', tool:'工具类', smart:'智能'})[id] || id || '';
}
async function apiGet(path){
  try{ const r = await fetch(path, {cache: 'no-store'}); let j = null; try{ j = await r.json(); }catch(e){} return {status: r.status, j}; }
  catch(err){ return {status: 0, j: {ok: false, error: String(err)}}; }
}
async function apiPost(path, payload){
  try{
    const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload || {})});
    let j = null; try{ j = await r.json(); }catch(e){}
    return {status: r.status, j: j || {ok: false, error: 'HTTP ' + r.status}};
  }catch(err){ return {status: 0, j: {ok: false, error: String(err)}}; }
}

/* ---------- toast / modal / lightbox ---------- */
let toastTimer = null;
function toast(msg, cls, ms){
  const el = $('#toast'); el.textContent = msg; el.className = 'toast ' + (cls || '');
  el.classList.remove('hidden'); clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.add('hidden'), ms || 3800);
}
let modalResolve = null;
function showConfirm({title, html, okText, danger}){
  return new Promise(res => {
    modalResolve = res;
    $('#modalTitle').textContent = title || '确认';
    $('#modalBody').innerHTML = html || '';
    const ok = $('#modalOk'); ok.textContent = okText || '确认';
    $('#modal').classList.remove('hidden');
  });
}
function closeModal(v){
  $('#modal').classList.add('hidden');
  if(modalResolve){ const r = modalResolve; modalResolve = null; r(v); }
}
$('#modalCancel').addEventListener('click', () => closeModal(false));
$('#modalOk').addEventListener('click', () => closeModal(true));
$('#modal').addEventListener('click', e => { if(e.target === $('#modal')) closeModal(false); });
$('#lightbox').addEventListener('click', () => $('#lightbox').classList.add('hidden'));
function previewImg(src){ if(!src) return; $('#lightboxImg').src = src; $('#lightbox').classList.remove('hidden'); }
async function copyText(t){
  try{ await navigator.clipboard.writeText(t); toast('已复制', 'ok'); }
  catch(e){ toast('复制失败，请手动选中复制', 'err'); }
}
async function openFolder(pid, scope){
  const {status, j} = await apiPost('/api/open_folder', {pid, scope});
  if(j && j.ok){ toast('已打开文件夹：' + (j.path || ''), 'ok'); return; }
  if(status === 404 || status === 400){ toast((j && j.error) || '文件夹不存在（可能已清理）', 'err'); return; }
  // 无法调起资源管理器时，退化为浏览器内打开该目录页
  window.open(`/products/${encodeURIComponent(pid)}/${scope === 'collected' ? 'assets' : 'output'}/`, '_blank');
}

/* ---------- 导航 ---------- */
function switchMod(m){
  if(!['collect', 'edit', 'publish', 'cleanup', 'ledger'].includes(m)) m = 'collect';
  curMod = m;
  $$('#modNav button').forEach(b => b.classList.toggle('on', b.dataset.mod === m));
  $$('.mod').forEach(sec => sec.classList.toggle('hidden', sec.id !== 'mod-' + m));
  try{ history.replaceState(null, '', '#' + m); }catch(e){}
  if(m === 'collect') renderJob();
  if(m === 'edit'){ renderEditRows(); refreshProducts(); }
  if(m === 'publish'){
    fillSettings(); renderPublishList(); refreshProducts();
    checkQnState(false).then(() => { if(qnLogin.login_valid) checkPublished(false); });
  }
  if(m === 'cleanup'){ renderCleanup(); refreshProducts(); refreshTrash(); }
  if(m === 'ledger'){ loadLedger(); }
}
function updateEditCount(){
  const ec = $('#editCountInfo'); if(!ec) return;
  const total = PRODUCTS.filter(p => !p.published).length;
  const filtered = editFilter !== 'all' || !!(editQuery || '').trim();
  const shown = $$('#editList .pcard').filter(c => c.style.display !== 'none').length;
  if(editFilter === 'pending' && !(editQuery || '').trim()){
    ec.innerHTML = `待制作 <b>${shown}</b> 个商品`;
  } else {
    ec.innerHTML = `可编辑 <b>${total}</b> 个商品` + (filtered ? `<span class="sub">（筛选出 ${shown} 个）</span>` : '');
  }
}
function renderBadges(){
  const pb = $('#pubBadge');
  if(pb){
    const urgent = PRODUCTS.filter(p => p.urgent).length;
    if(urgent){ pb.textContent = urgent; pb.classList.remove('hidden'); } else pb.classList.add('hidden');
  }
  updateEditCount();
}
function updateNotices(){
  const st = SETTINGS || {};
  const days = st.remind_days || 7;
  const urgent = PRODUCTS.filter(p => p.urgent);
  const html = urgent.length ? `🕗 有 <b>${urgent.length}</b> 个商品已发布超过 ${days} 天，可清理本地文件（制作产物仍保留，随时可改）<button class="ghost sm" data-goto="cleanup">去清理 →</button>` : '';
  [['#editNotice'], ['#pubNotice']].forEach(([sel]) => {
    const el = $(sel); if(!el) return;
    if(html){ el.innerHTML = html; el.classList.remove('hidden'); } else { el.classList.add('hidden'); el.innerHTML = ''; }
  });
}

/* ---------- 数据刷新 ---------- */
async function refreshProducts(){
  const {j} = await apiGet('/api/products');
  if(!j || !j.ok) return;
  PRODUCTS = j.products || []; PENDING = j.pending_produce || [];
  if(Array.isArray(j.pending_collect)) PENDING_COLLECT = j.pending_collect;
  renderBadges(); updateNotices();
  renderColParsed(); renderCollectButtons();
  if(curMod === 'edit'){ renderEditRows(); }
  if(curMod === 'publish'){ renderPublishList(); }
  if(curMod === 'cleanup'){ renderCleanup(); }
}
async function refreshTrash(){
  const {j} = await apiGet('/api/trash');
  if(j && j.ok){ TRASH = j.trash || {entries: [], total: 0}; if(curMod === 'cleanup') renderCleanup(); }
}

/* ============================================================
   采集
   ============================================================ */
function fillAiSettings(){
  const q = (AI_CFG && AI_CFG.qwen) || {}, d = (AI_CFG && AI_CFG.deepseek) || {};
  const sv = (id, v) => { const el = $(id); if(el) el.value = v || ''; };
  sv('#aiQwenKey', ''); sv('#aiQwenModel', q.model);
  sv('#aiDsKey', ''); sv('#aiDsModel', d.model);
  const kq = $('#aiQwenKey'), kd = $('#aiDsKey');
  if(kq) kq.placeholder = q.has_key ? '已配置，留空不改' : '未配置，请填写 API Key';
  if(kd) kd.placeholder = d.has_key ? '已配置，留空不改' : '未配置，请填写 API Key';
}
function collectAiCfg(){
  const gv = id => (($(id) && $(id).value) || '').trim();
  return {
    qwen: {key: gv('#aiQwenKey'), model: gv('#aiQwenModel')},
    deepseek: {key: gv('#aiDsKey'), model: gv('#aiDsModel')}
  };
}
function fillSettings(){
  const scv = (id, v) => { const el = $(id); if(el) el.value = v; };
  scv('#setColGapMin', SETTINGS.col_gap_min != null ? SETTINGS.col_gap_min : 5);
  scv('#setColGapMax', SETTINGS.col_gap_max != null ? SETTINGS.col_gap_max : 12);
  scv('#setColRestMin', SETTINGS.col_rest_min != null ? SETTINGS.col_rest_min : 1);
  scv('#setColRestMax', SETTINGS.col_rest_max != null ? SETTINGS.col_rest_max : 3);
  $('#setBatch').value = SETTINGS.batch_limit;
  $('#setRemind').value = SETTINGS.remind_days;
  const qp = $('#setQnPrice'); if(qp) qp.value = SETTINGS.qn_price != null ? SETTINGS.qn_price : 6;
  const qs = $('#setQnStock'); if(qs) qs.value = SETTINGS.qn_stock != null ? SETTINGS.qn_stock : 10000;
  const pj = $('#setProjDir'); if(pj) pj.value = SETTINGS.project_dir || '';
  // 发布设置：上架位置 / 品牌 / 类目 / 店铺分类
  const qt = $('#setQnTarget'); if(qt) qt.value = SETTINGS.qn_target || 'draft';
  const qb = $('#setQnBrand'); if(qb) qb.value = SETTINGS.qn_brand || 'other';
  const qmod = $('#setQnModel'); if(qmod) qmod.value = SETTINGS.qn_model || '通用';
  const qm = $('#setQnMonthCat'); if(qm) qm.checked = SETTINGS.qn_month_cat == null ? true : !!Number(SETTINGS.qn_month_cat);
  const qhs = $('#setQnHotspot'); if(qhs) qhs.checked = SETTINGS.qn_hotspot == null ? true : !!Number(SETTINGS.qn_hotspot);
  const pg1 = $('#setPubGapMin'), pg2 = $('#setPubGapMax'), prE = $('#setPubRestEvery'), pr1 = $('#setPubRestMin'), pr2 = $('#setPubRestMax');
  if(pg1) pg1.value = SETTINGS.qn_pub_gap_min != null ? SETTINGS.qn_pub_gap_min : 5;
  if(pg2) pg2.value = SETTINGS.qn_pub_gap_max != null ? SETTINGS.qn_pub_gap_max : 12;
  if(prE) prE.value = SETTINGS.qn_pub_rest_every != null ? SETTINGS.qn_pub_rest_every : 10;
  if(pr1) pr1.value = SETTINGS.qn_pub_rest_min != null ? SETTINGS.qn_pub_rest_min : 1;
  if(pr2) pr2.value = SETTINGS.qn_pub_rest_max != null ? SETTINGS.qn_pub_rest_max : 3;
  const qc = $('#setQnCat');
  if(qc){
    const curId = SETTINGS.qn_cat_id || '201160807';
    const list = QN_CATS.length ? QN_CATS : [{id: '201160807', name: '商务/设计服务>>设计服务>>设计素材/源文件', label: '设计素材/源文件'}];
    const known = list.some(c => c.id === curId);
    qc.innerHTML = list.map(c => `<option value="${esc(c.id)}">${esc(c.label || c.name)}（${esc(c.id)}）</option>`).join('') +
      `<option value="__custom">自定义类目…</option>`;
    qc.value = known ? curId : '__custom';
    $('#setQnCatId').value = curId;
    $('#setQnCatName').value = SETTINGS.qn_cat_name || '';
    $('#setQnCatCustom').classList.toggle('hidden', known);
    $('#setQnCatHint').textContent = known ? (list.find(c => c.id === curId) || {}).name || '' : '请填写类目 ID 与类目名称（切换类目时页面「当前类目」显示的文字）';
  }
  updateQnTargetHint();
  fillAiSettings();
  fillWmSettings();
  const box = $('#setDefaultStyle');
  if(box){
    box.innerHTML = STYLES.map(s => `<label class="styleopt" title="${esc(s.desc || '')}">
        <input type="radio" name="defStyle" value="${esc(s.id)}" ${s.id === SETTINGS.default_style ? 'checked' : ''}>
        <span class="so-body"><b>${esc(s.name)}</b><i>${esc(s.desc || '')}</i></span></label>`).join('');
  }
  updateDefaultStyleInfo();
}
function wmSet(){ const w = SETTINGS.watermark || {}; return Object.assign({}, WM_DEFAULTS, w); }
function fillWmSettings(){
  const w = wmSet();
  const setV = (id, v)=>{ const el=$(id); if(el) el.value = v; };
  const setC = (id, v)=>{ const el=$(id); if(el) el.checked = !!Number(v); };
  setC('#setWmEnabled', w.enabled);
  setC('#setWmMain', w.main_enabled);
  setC('#setWmDetail', w.detail_enabled);
  setV('#setWmText', w.text || '');
  setV('#setWmMainAlpha', w.main_alpha);
  setV('#setWmMainSize', w.main_size);
  setC('#setWmUseImg', w.use_image);
  setV('#setWmMode', w.detail_mode || 'tile');
  setV('#setWmRot', w.detail_rot);
  setV('#setWmSize', w.detail_size);
  setV('#setWmOpa', w.detail_opacity);
  setV('#setWmGap', w.detail_gap);
  const st = $('#wmImgState');
  if(st) st.textContent = WM_IMAGE_VER ? ('已上传图片（' + new Date(WM_IMAGE_VER).toLocaleString() + '）') : '未上传图片';
}
function updateQnTargetHint(){
  const el = $('#qnTargetHint'); if(!el) return;
  const t = ($('#setQnTarget') && $('#setQnTarget').value) || 'draft';
  el.innerHTML = t === 'warehouse'
    ? '上架到<b>仓库中</b>：自动点「提交宝贝信息」并选「放入仓库」，商品进入千牛「仓库中的宝贝」，数量不限；按已上架处理（发布状态自动检测会标记为已上架）。需要时可到千牛手动上架出售。'
    : '上架到<b>草稿箱</b>：自动点「保存草稿」，不提交发布；淘宝草稿箱最多保存 <b>10 条</b>，超出的会被拦截。批量上架前会先核对当前草稿数并在超限时弹窗提示。';
}
function updateDefaultStyleInfo(previewId){
  const id = previewId || SETTINGS.default_style || 'warm';
  const s = STYLES.find(x => x.id === id) || {};
  const name = s.name || styleName(id);
  const el = $('#defStyleName');
  if(el) el.textContent = id === 'smart' ? `${name}（按商品自动选）` : name;
  const h = $('#defStyleHint');
  if(h){ h.textContent = ''; h.title = id === 'smart' ? '按标题/文案/画面文字自动匹配' : (s.desc || ''); }
  const sh = $('#styleHint');
  if(sh) sh.textContent = id === 'smart'
    ? '智能：按商品标题/文案/画面文字自动选一套（未命中明显特征时用暖色种草）。想指定风格就在编辑页该商品行单独改。'
    : `当前默认：${name}（${s.desc || ''}）；制作时只生成这一套图。`;
}
function setSetTab(tab){
  if(!$(`#setNav button[data-set-tab="${tab}"]`)) tab = 'collect';
  $$('#setNav button').forEach(b => b.classList.toggle('on', b.dataset.setTab === tab));
  $$('.setpane').forEach(p => p.classList.toggle('hidden', p.dataset.setPane !== tab));
}
function openSetDlg(tab){
  fillSettings();
  setSetTab(tab || 'collect');
  $('#setDlg').classList.remove('hidden');
  checkLogin(false);
  checkQnState(false);
}
function closeSetDlg(){ $('#setDlg').classList.add('hidden'); }
function cleanIdFromLine(line){
  let m = line.match(/[?&](?:id|itemId|item_id|item_id_str)=(\d+)/);
  if(m) return m[1];
  if(/^\d{6,}$/.test(line)) return line;
  m = line.match(/item\/(\d{6,})/); if(m) return m[1];
  m = line.match(/(?<!\d)(\d{9,14})(?!\d)/); if(m) return m[1];
  return '';
}
function parseIds(text){
  const ids = [], invalid = []; const seen = new Set();
  String(text || '').split(/\r?\n/).forEach(raw => {
    const line = raw.trim(); if(!line) return;
    const pid = cleanIdFromLine(line);
    if(!pid){ invalid.push(line); return; }
    if(seen.has(pid)) return; seen.add(pid); ids.push(pid);
  });
  return {ids, invalid};
}
// 按 CSV 规则切分（支持引号包裹、"" 转义、字段内换行）
function parseCsvRows(text){
  const rows = []; let row = [], cur = '', inQ = false;
  for(let i = 0; i < text.length; i++){
    const ch = text[i];
    if(inQ){
      if(ch === '"'){ if(text[i + 1] === '"'){ cur += '"'; i++; } else inQ = false; }
      else cur += ch;
    } else if(ch === '"' && cur === ''){
      inQ = true;
    } else if(ch === ','){
      row.push(cur); cur = '';
    } else if(ch === '\n' || ch === '\r'){
      if(ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cur); rows.push(row); row = []; cur = '';
    } else cur += ch;
  }
  if(cur !== '' || row.length){ row.push(cur); rows.push(row); }
  return rows;
}
function extractCsvLinks(text){
  const links = [], seen = new Set(); let skipped = 0;
  parseCsvRows(text).forEach(cells => {
    if(!cells.some(c => c.trim())) return;
    const clean = cells.map(c => c.trim());
    const found = new Set();
    // 1) 优先取单元格里的商品链接 id 参数或 item/xxx
    clean.forEach(c => {
      let m = c.match(/[?&](?:id|itemId|item_id|item_id_str)=(\d{6,})/);
      if(!m) m = c.match(/item\/(\d{6,})/);
      if(m) found.add(m[1]);
    });
    // 2) 没有链接时取纯数字单元格（商品 ID 列，6~15 位，避开价格/销量等短数字）
    if(!found.size){
      clean.forEach(c => { if(/^\d{6,15}$/.test(c)) found.add(c); });
    }
    if(!found.size){ skipped++; return; }
    found.forEach(pid => {
      if(seen.has(pid)) return; seen.add(pid);
      links.push('https://item.taobao.com/item.htm?id=' + pid);
    });
  });
  return {links, skipped};
}
function renderColParsed(){
  const ta = $('#colInput'); if(!ta) return;
  const text = ta.value;
  if(!text.trim()){ $('#colParsed').textContent = ''; return; }
  const {ids, invalid} = parseIds(text);
  const exist = new Set(PRODUCTS.map(p => p.id));
  const ex = ids.filter(i => exist.has(i)).length;
  $('#colParsed').innerHTML = `解析到 ${ids.length + invalid.length} 条：<b style="color:var(--green)">可采集 ${ids.length - ex}</b> · 已存在 ${ex} · 无效 ${invalid.length}`;
}
function jobBusy(){ return ['running', 'pausing', 'paused'].includes(JOB.state); }
function renderCollectButtons(){
  const st = JOB.state || 'idle';
  const busy = jobBusy();
  const queued = (JOB.items || []).some(i => i.state === 'queued');
  $('#btnCollect').disabled = busy;
  // 暂停 / 停止 常驻显示，无任务或不可用时置灰
  const pz = $('#btnPause');
  $('#btnStop').disabled = !busy;
  if(st === 'paused'){ pz.disabled = false; pz.textContent = '继续'; }
  else if(st === 'pausing'){ pz.disabled = true; pz.textContent = '暂停中…'; }
  else if(st === 'running' && queued){ pz.disabled = false; pz.textContent = '暂停'; }
  else { pz.disabled = true; pz.textContent = '暂停'; }
  const pb = $('#btnProduce');
  const show = !busy && PENDING.length > 0;
  pb.hidden = !show;
  pb.textContent = `开始制作（${PENDING.length}）`;
  renderPendingPanel(busy);
}
function panelPagerHtml(curPage, totalCount, attr){
  if(!totalCount) return '';
  const totalPages = Math.max(1, Math.ceil(totalCount / PP_PANEL_PAGE_SIZE));
  if(curPage > totalPages) curPage = totalPages;
  if(curPage < 1) curPage = 1;
  const nums = [];
  let st = Math.max(1, curPage - 2), en = Math.min(totalPages, curPage + 2);
  if(en - st < 4){ st = Math.max(1, Math.min(st, en - 4)); en = Math.min(totalPages, Math.max(en, st + 4)); }
  for(let p = st; p <= en; p++) nums.push(p);
  const btn = (p, label, on, dis) => `<button type="button" class="ghost sm${on ? ' on' : ''}" data-${attr}="${p}"${dis ? ' disabled' : ''}>${label}</button>`;
  const parts = [btn(Math.max(1, curPage - 1), '‹ 上一页', false, curPage <= 1)];
  if(st > 1){ parts.push(btn(1, '1', false, false)); if(st > 2) parts.push('<span class="lg-pageinfo">…</span>'); }
  nums.forEach(p => parts.push(btn(p, String(p), p === curPage, false)));
  if(en < totalPages){ if(en < totalPages - 1) parts.push('<span class="lg-pageinfo">…</span>'); parts.push(btn(totalPages, String(totalPages), false, false)); }
  parts.push(btn(Math.min(totalPages, curPage + 1), '下一页 ›', false, curPage >= totalPages));
  const shownN = totalCount ? Math.min(PP_PANEL_PAGE_SIZE, totalCount - (curPage - 1) * PP_PANEL_PAGE_SIZE) : 0;
  parts.push(`<span class="lg-pageinfo">第 ${curPage} / ${totalPages} 页（本页 ${shownN} 条，每页 ${PP_PANEL_PAGE_SIZE} 条）</span>`);
  return parts.join('');
}
function renderPanelPager(el, curPage, totalCount, attr){
  if(!el) return curPage;
  const html = panelPagerHtml(curPage, totalCount, attr);
  if(el.dataset.sig !== html){ el.innerHTML = html; el.dataset.sig = html; }
  return curPage;
}

function switchPpTab(tab){
  if(tab !== 'pending' && tab !== 'produce') return;
  activePpTab = tab;
  try{ localStorage.setItem('v_activePpTab', tab); }catch(_e){}
  renderPendingPanel(jobBusy());
}
function fmtAddedTime(ts){
  try{
    const n = Number(ts);
    if(!Number.isFinite(n) || n <= 0) return '';
    const d = new Date(n * 1000);
    const p = v => String(v).padStart(2, '0');
    return `${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }catch(_e){ return ''; }
}
async function refreshPendingCollect(){
  const {j} = await apiGet('/api/pending_collect');
  if(j && j.ok && Array.isArray(j.items)){
    PENDING_COLLECT = j.items;
    const valid = new Set(PENDING_COLLECT.map(x => String(x.pid)));
    [...pcChecked].forEach(id => { if(!valid.has(id)) pcChecked.delete(id); });
    renderPendingPanel(jobBusy());
  }
}
function switchPpTabAndLoad(tab){
  switchPpTab(tab);
  refreshPendingCollect();
}
async function addToPendingList(text, label){
  if(!String(text || '').trim()){ toast('没有可加入的商品链接', 'err'); return null; }
  const {j} = await apiPost('/api/pending_collect/add', {text});
  if(!j || !j.ok){
    toast((j && j.error) || '加入待采集列表失败', 'err');
    return null;
  }
  PENDING_COLLECT = j.items || [];
  if(j.added > 0) pcPage = 1;
  activePpTab = 'pending';
  try{ localStorage.setItem('v_activePpTab', 'pending'); }catch(_e){}
  renderPendingPanel(jobBusy());
  toast(`${label || '导入'}：${j.added > 0 ? `新加入待采集 ${j.added} 个` : '没有新增待采集商品'}`
    + (j.dup || j.existing ? `（去重跳过 ${j.dup} / 已存在 ${j.existing}）` : '')
    + (j.invalid ? `，无效行 ${j.invalid}` : ''), j.added > 0 ? 'ok' : '', 5500);
  return j;
}
async function removePendingItems(pids, skipConfirm){
  const list = [...new Set((pids || []).map(String).filter(Boolean))];
  if(!list.length){ toast('请先勾选要移除的待采集宝贝', 'err'); return; }
  if(!skipConfirm && list.length >= 3){
    const ok = await showConfirm({title: `移除 ${list.length} 个待采集宝贝？`,
      html: '只是把它们从「待采集宝贝」列表里拿掉，<b>不会删除</b>任何已采集的本地文件。确认移除吗？', okText: '移除'});
    if(!ok) return;
  }
  const {j} = await apiPost('/api/pending_collect/remove', {pids: list});
  if(j && j.ok){
    PENDING_COLLECT = j.items || PENDING_COLLECT.filter(x => !list.includes(String(x.pid)));
    list.forEach(id => pcChecked.delete(id));
    renderPendingPanel(jobBusy());
    toast(`已从待采集列表移除 ${j.removed != null ? j.removed : list.length} 个`, 'ok');
  } else toast((j && j.error) || '移除失败', 'err');
}
async function clearPendingCollect(){
  if(!PENDING_COLLECT.length) return;
  const ok = await showConfirm({title: `清空待采集列表（${PENDING_COLLECT.length} 个）？`,
    html: '确认把「待采集宝贝」里还没采集的宝贝全部移除吗？<br>不会删除任何已经采集好的商品数据，需要时重新导入即可。', okText: '清空', danger: true});
  if(!ok) return;
  const {j} = await apiPost('/api/pending_collect/clear', {});
  if(j && j.ok){
    PENDING_COLLECT = j.items || [];
    pcChecked.clear();
    renderPendingPanel(jobBusy());
    toast('已清空待采集列表', 'ok');
  } else toast((j && j.error) || '清空失败', 'err');
}
function renderPendingPanel(busy){
  const panel = $('#ppPanel'); if(!panel) return;
  const validPp = new Set(PENDING);
  [...ppChecked].forEach(id => { if(!validPp.has(id)) ppChecked.delete(id); });
  const validPc = new Set(PENDING_COLLECT.map(x => String(x.pid)));
  [...pcChecked].forEach(id => { if(!validPc.has(id)) pcChecked.delete(id); });
  panel.hidden = false;

  $('#pcTabNum').textContent = PENDING_COLLECT.length;
  $('#ppTabNum').textContent = PENDING.length;
  $('#tabBtnPc').classList.toggle('on', activePpTab === 'pending');
  $('#tabBtnPp').classList.toggle('on', activePpTab === 'produce');
  $('#pcTool').classList.toggle('hidden', activePpTab !== 'pending');
  $('#ppTool').classList.toggle('hidden', activePpTab !== 'produce');
  $('#pcList').classList.toggle('hidden', activePpTab !== 'pending');
  $('#ppList').classList.toggle('hidden', activePpTab !== 'produce');
  const pcTotalPages = Math.max(1, Math.ceil(PENDING_COLLECT.length / PP_PANEL_PAGE_SIZE));
  const ppTotalPages = Math.max(1, Math.ceil(PENDING.length / PP_PANEL_PAGE_SIZE));
  if(pcPage > pcTotalPages) pcPage = pcTotalPages;
  if(pcPage < 1) pcPage = 1;
  if(ppPage > ppTotalPages) ppPage = ppTotalPages;
  if(ppPage < 1) ppPage = 1;
  $('#pcPager').classList.toggle('hidden', activePpTab !== 'pending' || !PENDING_COLLECT.length);
  $('#ppPager').classList.toggle('hidden', activePpTab !== 'produce' || !PENDING.length);

  if(activePpTab === 'pending'){
    const bN = (SETTINGS.batch_limit != null ? SETTINGS.batch_limit : 20);
    $('#ppHint').textContent = `已导入还没采集的商品（共 ${PENDING_COLLECT.length} 个；按每批 ${bN} 个自动分批采完，不会丢弃超出部分；失败或停止未跑的会留在这里）`;
    let rows;
    if(!PENDING_COLLECT.length){
      rows = '<div class="empty" style="padding:16px;text-align:center;color:var(--muted)">暂无待采集宝贝。点上方「导入 CSV / TXT」或粘贴链接后点「开始采集」，导入的链接会出现在这里。</div>';
    } else {
      const pageItems = PENDING_COLLECT.slice((pcPage - 1) * PP_PANEL_PAGE_SIZE, pcPage * PP_PANEL_PAGE_SIZE);
      rows = pageItems.map(it => {
        const pid = String(it.pid || '');
        const st = it.status || 'pending';
        const stPill = st === 'running' ? statusPill('采集中', 'warn')
          : (st === 'failed' ? statusPill('上次失败', 'bad') : statusPill('待采集', ''));
        const reasonHtml = (st === 'failed' && it.reason)
          ? `<div style="color:var(--red);font-size:12px;margin-top:3px">失败原因：${esc(it.reason)}</div>` : '';
        const linkTxt = it.link || ('https://item.taobao.com/item.htm?id=' + pid);
        const checked = pcChecked.has(pid);
        const tsTxt = fmtAddedTime(it.added_at);
        return `<div class="pprow" data-pcpid="${esc(pid)}">
          <input type="checkbox" data-pc-check="${esc(pid)}" ${checked ? 'checked' : ''} ${st === 'running' ? 'disabled' : ''} title="勾选后可点右上角「采集选中」或「移除选中」">
          <div class="ppthumb ph" style="display:flex;align-items:center;justify-content:center;font-size:18px;color:var(--gold)">链</div>
          <div class="pmain">
            <div class="ptitle"><span class="pid">${esc(pid)}</span><span class="muted" style="font-size:12px">${esc(linkTxt)}</span></div>
            <div class="pmeta">${stPill}${tsTxt ? ` <span>导入时间：${esc(tsTxt)}</span>` : ''}</div>
            ${reasonHtml}
          </div>
          <div class="pact">
            <button class="ghost sm danger" data-pc-rm="${esc(pid)}" ${st === 'running' ? 'disabled' : ''} title="只从待采集列表移除，不删本地文件">移除</button>
            <button class="ghost sm" data-pc-col="${esc(pid)}" ${busy || st === 'running' ? 'disabled' : ''}>采集这个</button>
          </div>
        </div>`;
      }).join('');
    }
    const listEl = $('#pcList');
    if(listEl.dataset.sig !== rows){ listEl.innerHTML = rows; listEl.dataset.sig = rows; }
    renderPanelPager($('#pcPager'), pcPage, PENDING_COLLECT.length, 'pcp');
    const selN = pcChecked.size;
    const totalN = PENDING_COLLECT.length;
    const btnAll = $('#btnPcToggleAll');
    btnAll.disabled = !totalN;
    btnAll.textContent = (totalN > 0 && selN === totalN) ? '取消全选' : '全选';
    btnAll.title = '勾选/取消当前标签下全部 ' + totalN + ' 个商品（跨所有分页生效）';
    const btnRm = $('#btnPcRemoveSel');
    btnRm.disabled = selN === 0;
    btnRm.textContent = selN ? `移除选中（${selN}）` : '移除选中';
    $('#btnPcClear').disabled = !totalN || !!busy;
    const btnSel = $('#btnPcCollectSel');
    btnSel.disabled = !!busy || selN === 0;
    btnSel.textContent = selN ? `采集选中（${selN}）` : '采集选中';
    const btnColAll = $('#btnPcCollectAll');
    btnColAll.disabled = !!busy || totalN === 0;
    btnColAll.textContent = totalN ? `采集全部（${totalN}）` : '采集全部';
    return;
  }

  $('#ppHint').textContent = `已采集素材、本机还没有成品的商品（共 ${PENDING.length} 个；可勾选后部分制作，决定不做的可勾选删除或点行内删除）`;
  let rows;
  if(!PENDING.length){
    rows = '<div class="empty" style="padding:16px;text-align:center;color:var(--muted)">暂无待制作宝贝。采集成功后商品会自动进入这里。</div>';
  } else {
    const pagePids = PENDING.slice((ppPage - 1) * PP_PANEL_PAGE_SIZE, ppPage * PP_PANEL_PAGE_SIZE);
    rows = pagePids.map(pid => {
      const p = PRODUCTS.find(x => x.id === pid) || {id: pid, title: pid};
      const checked = ppChecked.has(pid);
      const thumb = p.thumb ? `<img class="ppthumb" src="${esc(p.thumb)}" alt="" data-preview="${esc(p.thumb)}">` : `<div class="ppthumb ph">无图</div>`;
      const flags = [
        statusPill('待出成品', 'warn'),
        p.published ? statusPill('已标记上架（本机无成品）', '') : '',
        `<span>采集时间：${esc(p.collected_at || p.date || '未知')}</span>`,
        p.collected_cleaned ? `<span class="muted">采集资料已清理</span>` : '',
      ].filter(Boolean).join(' · ');
      return `<div class="pprow" data-pid="${esc(pid)}">
        <input type="checkbox" data-pp-check="${esc(pid)}" ${checked ? 'checked' : ''} ${busy ? 'disabled' : ''} title="勾选后可点右上角「制作选中」">
        ${thumb}
        <div class="pmain">
          <div class="ptitle" title="${esc(p.title || p.orig_title || '')}"><span class="pid">${esc(pid)}</span>${esc(p.title || p.orig_title || '（无标题）')}</div>
          <div class="pmeta">${flags}</div>
        </div>
        <div class="pact">
          <button class="ghost sm danger" data-pp-del="${esc(pid)}" ${busy ? 'disabled' : ''} title="把该商品移入清理页回收站，不做了可删">删除</button>
          <button class="ghost sm" data-pp-make="${esc(pid)}" ${busy ? 'disabled' : ''}>制作这个</button>
        </div>
      </div>`;
    }).join('');
  }
  const listEl = $('#ppList');
  if(listEl.dataset.sig !== rows){ listEl.innerHTML = rows; listEl.dataset.sig = rows; }
  renderPanelPager($('#ppPager'), ppPage, PENDING.length, 'ppg');
  const selN = ppChecked.size;
  const btnSel = $('#btnPpMakeSel');
  btnSel.disabled = !!busy || selN === 0;
  btnSel.textContent = selN ? `制作选中（${selN}）` : '制作选中';
  const btnDel = $('#btnPpDelSel');
  if(btnDel){
    btnDel.disabled = !!busy || selN === 0;
    btnDel.textContent = selN ? `删除选中（${selN}）` : '删除选中';
  }
  const allOn = PENDING.length > 0 && PENDING.every(id => ppChecked.has(id));
  const btnAll = $('#btnPpToggleAll');
  btnAll.disabled = !!busy;
  btnAll.textContent = allOn ? '取消全选' : '全选';
}
function statusPill(text, cls){ return `<span class="pill ${cls || ''}">${esc(text)}</span>`; }
function jobCounts(job){
  const items = job.items || [];
  const done = items.filter(i => i.state === 'done').length;
  const failed = items.filter(i => i.state === 'failed').length;
  const skipped = items.filter(i => i.state === 'skipped').length;
  const total = job.total || items.filter(i => i.state !== 'skipped').length;
  return {items, done, failed, skipped, total, processed: done + failed};
}
function renderJob(){
  const box = $('#jobBox'); const hint = $('#jobHint');
  if(!box) return;
  if(!JOB || JOB.state === 'idle' || !JOB.type){
    box.innerHTML = '<div class="empty">暂无任务。粘贴链接后点「开始采集」。</div>'; hint.textContent = ''; return;
  }
  const c = jobCounts(JOB);
  const typeTxt = {collect: '采集', produce: '制作（AI 二次创作）', restyle: '更换风格'}[JOB.type] || JOB.type;
  const stateTxt = {running: ['进行中', 'warn'], pausing: ['暂停中…', 'warn'], paused: ['已暂停', 'warn'], done: ['已完成', 'ok'], stopped: ['已停止', 'bad'], failed: ['失败', 'bad']}[JOB.state] || [JOB.state, ''];
  const pct = c.total ? Math.min(100, Math.round(c.processed / c.total * 100)) : (JOB.state === 'running' ? 5 : 100);
  const cur = JOB.current || (c.items.find(i => i.state === 'running') || null);
  const leftQ = c.items.filter(i => i.state === 'queued').length;
  let curLine = '';
  if(JOB.wait_info && JOB.state === 'running'){
    const leftNow = Math.max(0, JOB._wLeft != null ? JOB._wLeft - (Date.now() - (JOB._wTs || Date.now())) / 1000 : (JOB.wait_info.left || 0));
    curLine = `⏱ ${esc(JOB.wait_info.label || '间隔等待中')}：还需 <b id="jobWaitLeft">${fmtWaitLeft(leftNow)}</b> 后自动开始下一个（点「暂停」可暂停等待，点「停止」立即结束）`;
  } else if(JOB.state === 'running' || JOB.state === 'pausing'){
    curLine = `当前：<b>${esc(cur ? (cur.label || cur.pid) : '准备中')}</b>${cur && cur.stage ? ` · <span class="stage">${esc(cur.stage)}</span>` : ''}`;
  } else if(JOB.state === 'paused'){
    curLine = `已暂停：剩余 ${leftQ} 条排队中，点上方「继续」接着执行`;
  }
  const failed = c.items.filter(i => i.state === 'failed');
  let failHtml = '';
  if(failed.length){
    failHtml = `<div class="failbox"><h4>失败 ${failed.length} 条</h4>` + failed.map(it => `
      <div class="failitem"><span class="fid">${esc(it.pid || it.label || '')}</span><span class="freason">${esc(it.reason || '失败')}</span>
      <button class="ghost sm" data-retry="${esc(it.key)}">重试</button></div>`).join('') +
      (failed.length > 1 ? `<div style="text-align:right;margin-top:4px"><button class="ghost sm" data-retry="__all__">全部重试</button></div>` : '') + `</div>`;
  }
  const skipped = c.items.filter(i => i.state === 'skipped');
  let skipHtml = '';
  if(skipped.length){
    skipHtml = `<div class="skipbox">已跳过 ${skipped.length} 条：` + skipped.slice(0, 12).map(it =>
      `<span><b>${esc(it.pid || it.label || '')}</b> ${esc(it.reason || '')}</span>`).join('') + (skipped.length > 12 ? `<span>…等 ${skipped.length} 条</span>` : '') + `</div>`;
  }
  const progCls = JOB.type === 'produce' || JOB.state === 'done' ? 'bar green' : 'bar';
  let extra = '';
  if(JOB.type === 'collect' && ['done', 'stopped'].includes(JOB.state) && PENDING.length > 0){
    extra = `<div class="hint ok">采集结束，当前有 ${PENDING.length} 个待制作商品 → 点上方「开始制作（${PENDING.length}）」进入 AI 二次创作。</div>`;
  }
  if(JOB.type === 'produce' && ['done', 'stopped'].includes(JOB.state) && PENDING.length > 0 && c.failed === 0){
    extra = `<div class="hint ok">还有 ${PENDING.length} 个待制作商品，点「开始制作」继续。</div>`;
  }
  if(curLine && JOB.state === 'paused'){
    extra = `<div class="hint">当前商品已完成；剩余 ${leftQ} 条保持排队，不会被清除。点「继续」从下一条接着执行，或点「停止」结束本批。</div>`;
  }
  box.innerHTML = `
    <div class="progwrap">
      <div class="proghead"><b>${typeTxt}</b> ${statusPill(stateTxt[0], stateTxt[1])}
        <span class="hint">总进度 ${c.done}/${c.total}${c.failed ? ` · 失败 ${c.failed}` : ''}</span>
        ${JOB.items && JOB.items[0] && JOB.items[0].finished_at ? '' : ''}
      </div>
      <div class="${progCls}"><i style="width:${pct}%"></i></div>
      ${curLine ? `<div class="curline">${curLine}</div>` : ''}
      ${extra}
      ${failHtml}
      ${skipHtml}
    </div>`;
  hint.textContent = JOB.type === 'collect'
    ? `串行采集：每批 ${SETTINGS.batch_limit || 20} 个 · 商品间隔 ${SETTINGS.col_gap_min != null ? SETTINGS.col_gap_min : 5}–${SETTINGS.col_gap_max != null ? SETTINGS.col_gap_max : 12} 秒随机 · 批次休息 ${SETTINGS.col_rest_min != null ? SETTINGS.col_rest_min : 1}–${SETTINGS.col_rest_max != null ? SETTINGS.col_rest_max : 3} 分钟随机`
    : '串行执行，失败项可单独重试';
}
function fmtWaitLeft(sec){
  sec = Math.max(0, Math.round(sec));
  if(sec >= 60){ const m = Math.floor(sec / 60), r = sec % 60; return m ? `${m} 分 ${r} 秒` : `${r} 秒`; }
  return `${sec} 秒`;
}
function noteJobWait(job){
  if(job && job.wait_info){
    job._wTs = Date.now();
    job._wLeft = job.wait_info.left_exact != null ? Number(job.wait_info.left_exact) : Number(job.wait_info.left || 0);
  }
}
async function runCollectRequest(body, clearText){
  if(jobBusy()){ toast('当前已有任务在运行或暂停中，请先继续或停止', 'err'); return; }
  const {j} = await apiPost('/api/collect', body || {});
  if(!j || !j.ok){
    toast((j && j.error) || '提交失败', 'err');
    renderColParsed(); renderCollectButtons();
    if(j && Array.isArray(j.items)) PENDING_COLLECT = j.items;
    await refreshPendingCollect();
    return;
  }
  if(clearText) $('#colInput').value = '';
  if(j.job && j.job.pending_collect && Array.isArray(j.job.pending_collect)) PENDING_COLLECT = j.job.pending_collect;
  await refreshPendingCollect();
  JOB = j.job || {state: 'idle'}; noteJobWait(JOB); lastJobSig = '';
  renderJob(); renderCollectButtons();
  toast(`已开始采集 ${j.parsed ? j.parsed.new : ''} 个宝贝（超过每批数量的会自动分批接着采，不丢弃）`, 'ok', 5000);
  pollJob();
}
async function startCollect(){
  if(jobBusy()){ toast('当前已有任务在运行或暂停中，请先继续或停止', 'err'); return; }
  const text = $('#colInput').value.trim();
  const pids = (activePpTab === 'pending' && pcChecked.size > 0) ? [...pcChecked] : null;
  if(!text && !pids && !PENDING_COLLECT.length){
    toast('请先导入 CSV/TXT 或粘贴商品链接加入待采集列表', 'err');
    activePpTab = 'pending';
    renderPendingPanel(jobBusy());
    return;
  }
  const body = {};
  if(text) body.text = text;
  if(pids && pids.length) body.pids = pids;
  else body.from_pending = true;
  await runCollectRequest(body, !!text);
}
async function stopJob(){
  const ok = await showConfirm({title: '停止当前任务？', html: '正在运行的步骤会被中断，剩余项标记为已停止；失败的可以之后重试。', okText: '停止'});
  if(!ok) return;
  await apiPost('/api/job/stop', {});
  toast('已请求停止');
  pollJob();
}
async function togglePause(){
  const st = JOB.state;
  if(st === 'paused'){
    const {j} = await apiPost('/api/job/resume', {});
    if(!j || !j.ok){ toast((j && j.error) || '继续失败', 'err'); return; }
    JOB = j.job || JOB; lastJobSig = '';
    renderJob(); renderCollectButtons();
    toast('已继续执行', 'ok');
    pollJob();
  } else if(st === 'running'){
    const {j} = await apiPost('/api/job/pause', {});
    if(!j || !j.ok){ toast((j && j.error) || '暂停失败', 'err'); return; }
    JOB = j.job || JOB; lastJobSig = '';
    renderJob(); renderCollectButtons();
    toast('已请求暂停：当前商品完成后停下', 'ok');
    pollJob();
  }
}
async function retryJob(key){
  const payload = key === '__all__' ? {} : {keys: [key]};
  const {j} = await apiPost('/api/job/retry', payload);
  if(!j || !j.ok){ toast((j && j.error) || '重试失败', 'err'); return; }
  JOB = j.job; lastJobSig = ''; renderJob(); renderCollectButtons(); toast('已重新排队重试');
  pollJob();
}
async function startProduce(pids){
  const list = pids || PENDING;
  if(!list.length){ toast('没有待制作的商品', 'err'); return; }
  const names = list.map(id => { const p = PRODUCTS.find(x => x.id === id); return `<li><b>${id}</b> ${esc(p ? (p.orig_title || p.title || '') : '')}</li>`; }).join('');
  const ok = await showConfirm({
    title: `开始制作 ${list.length} 个商品？`,
    html: `<div>将对下列商品依次执行：<b>千问 VL 识别图片文字 → DeepSeek 文案 → 模板文案 → 试看配置 → 按选定风格出图 → 打包 → 工作台</b>。</div>
      <div class="hint" style="margin-top:8px">制作阶段会调用千问 VL（按图片计费，已有 vl.json 的图会自动跳过）与 DeepSeek（按 token 计费）。每个商品约 2–4 分钟，串行执行。</div>
      <ul>${names}</ul>`,
    okText: '开始制作'
  });
  if(!ok) return;
  await doProduce(pids);
}
async function doProduce(pids){
  const {j} = await apiPost('/api/produce', pids && pids.length ? {pids} : {});
  if(!j || !j.ok){
    toast((j && j.error) || '无法开始制作', 'err');
    return;
  }
  JOB = j.job; lastJobSig = ''; renderJob(); renderCollectButtons();
  if(curMod !== 'collect') switchMod('collect');
  pollJob();
}
let ppDeleting = false;
async function deletePendingProducts(pids){
  if(ppDeleting) return;
  const want = new Set(pids || []);
  const list = PENDING.filter(id => want.has(id));
  if(!list.length){ toast('请先勾选要删除的待制作商品', 'err'); return; }
  if(jobBusy()){ toast('正在采集或制作任务中，等任务结束后再删除', 'err'); return; }
  const pubOnes = list.filter(id => { const p = PRODUCTS.find(x => x.id === id); return p && p.published; });
  const items = list.slice(0, 15).map(id => {
    const p = PRODUCTS.find(x => x.id === id) || {};
    return `<li><b>${esc(id)}</b> ${esc(p.title || p.orig_title || '')}${p.published ? ' <span class="pill warn">已标记上架</span>' : ''}</li>`;
  }).join('') + (list.length > 15 ? `<li class="hint">…等共 ${list.length} 个</li>` : '');
  const pubWarn = pubOnes.length
    ? `<div style="margin-top:8px;color:var(--red)"><b>注意：其中 ${pubOnes.length} 个带「已标记上架」记录</b>，删除后也会从「发布 → 已发布」中移除（不影响淘宝/千牛店铺里的真实宝贝，只是工作台不再跟踪）。</div>`
    : '';
  const ok = await showConfirm({
    title: `删除 ${list.length} 个待制作商品？`,
    html: `<div>下列商品采集来不想做了，删除后将从采集、编辑、发布等列表中移除：</div>
      <ul style="max-height:220px;overflow:auto;margin:8px 0">${items}</ul>
      <div class="hint">整个商品文件夹先移入「清理」页底部的回收站，反悔可在回收站点「还原」；在回收站里点「清空回收站」后才会彻底删除、不可恢复。发货台账里已产生的历史记录不受影响。</div>
      ${pubWarn}`,
    okText: `确认删除（${list.length}）`,
    danger: true
  });
  if(!ok) return;
  ppDeleting = true;
  renderPendingPanel(true);
  try{
    const {j} = await apiPost('/api/products/delete', {pids: list});
    if(j && j.ok){
      (j.deleted || []).forEach(id => ppChecked.delete(id));
      list.forEach(id => { delete pubCache[id]; pubOpen.delete(id); });
      const fCnt = (j.failed || []).length;
      if(fCnt){
        toast(`已移入回收站 ${(j.deleted || []).length} 个；${fCnt} 个未删：${(j.failed[0] || {}).error || ''}`, 'err', 7000);
      } else {
        toast(`已删除 ${(j.deleted || []).length} 个待制作商品（已移入清理页回收站，可还原）`, 'ok', 5000);
      }
    } else {
      toast((j && j.error) || '删除失败', 'err', 6000);
    }
  }catch(e){
    toast('删除请求出错：' + (e && e.message || e), 'err');
  }finally{
    ppDeleting = false;
    await refreshProducts();
    renderPendingPanel(jobBusy());
  }
}
function gv(sel){ return (($(sel) && $(sel).value) || '').trim(); }
async function saveCollectSettings(){
  const ds = document.querySelector('input[name="defStyle"]:checked');
  const cgMin = +gv('#setColGapMin'), cgMax = +gv('#setColGapMax');
  const crMin = +gv('#setColRestMin'), crMax = +gv('#setColRestMax');
  const batchN = +gv('#setBatch');
  if(![cgMin, cgMax, crMin, crMax, batchN].every(x => Number.isFinite(x) && x >= 0)){
    toast('采集间隔和每批数量不能为空或负数', 'err'); return;
  }
  if(cgMax < cgMin){ toast('商品间隔上限不能小于下限', 'err'); return; }
  if(crMax < crMin){ toast('批次间隔上限不能小于下限', 'err'); return; }
  if(!(batchN >= 1) || !Number.isInteger(batchN)){ toast('每批采集数量需为 ≥ 1 的整数', 'err'); return; }
  const settings = {col_gap_min: cgMin, col_gap_max: cgMax, col_rest_min: crMin, col_rest_max: crMax, batch_limit: batchN};
  const pj = $('#setProjDir'); if(pj) settings.project_dir = pj.value.trim();
  if(ds) settings.default_style = ds.value;
  // 发布设置
  const qp = $('#setQnPrice'), qs = $('#setQnStock'), qt = $('#setQnTarget'), qb = $('#setQnBrand'), qmod = $('#setQnModel');
  const qm = $('#setQnMonthCat'), qc = $('#setQnCat');
  const remind = +($('#setRemind').value || 7);
  if(!(remind >= 1 && remind <= 365)){ toast('已发布提醒清理天数需在 1–365 之间', 'err'); return; }
  settings.remind_days = remind;
  if(qp && qp.value !== ''){ settings.qn_price = +qp.value; if(!(settings.qn_price > 0)){ toast('千牛一口价必须大于 0', 'err'); return; } }
  if(qs && qs.value !== ''){ settings.qn_stock = +qs.value; if(!(settings.qn_stock >= 1)){ toast('总库存必须 ≥ 1', 'err'); return; } }
  if(qt) settings.qn_target = qt.value === 'warehouse' ? 'warehouse' : 'draft';
  if(qb) settings.qn_brand = qb.value.trim() || 'other';
  if(qmod) settings.qn_model = qmod.value.trim() || '通用';
  if(qm) settings.qn_month_cat = qm.checked ? 1 : 0;
  const qhs = $('#setQnHotspot'); if(qhs) settings.qn_hotspot = qhs.checked ? 1 : 0;
  // 发布间隔
  const pgMin = +gv('#setPubGapMin'), pgMax = +gv('#setPubGapMax'), prEvery = +gv('#setPubRestEvery');
  const prMin = +gv('#setPubRestMin'), prMax = +gv('#setPubRestMax');
  const numsOk = [pgMin, pgMax, prEvery, prMin, prMax].every(x => Number.isFinite(x) && x >= 0);
  if(!numsOk){ toast('发布间隔的数字不能为空或负数', 'err'); return; }
  if(pgMax < pgMin){ toast('商品间隔上限不能小于下限', 'err'); return; }
  if(!(prEvery >= 1) || !Number.isInteger(prEvery)){ toast('「每发布 N 个商品」需为 ≥ 1 的整数', 'err'); return; }
  if(prMax < prMin){ toast('休息时长上限不能小于下限', 'err'); return; }
  settings.qn_pub_gap_min = pgMin; settings.qn_pub_gap_max = pgMax;
  settings.qn_pub_rest_every = prEvery; settings.qn_pub_rest_min = prMin; settings.qn_pub_rest_max = prMax;
  if(qc){
    let cid = qc.value, cname = '';
    if(cid === '__custom'){
      cid = gv('#setQnCatId'); cname = gv('#setQnCatName');
      if(!/^\d{5,}$/.test(cid)){ toast('自定义类目 ID 需为数字（5 位以上）', 'err'); return; }
      if(!cname){ toast('请填写自定义类目名称', 'err'); return; }
    } else {
      const c = QN_CATS.find(x => x.id === cid) || {};
      cname = c.name || gv('#setQnCatName');
    }
    settings.qn_cat_id = cid; settings.qn_cat_name = cname;
  }
  // 图片水印（全局）
  const wm = wmSet();
  const wmNum = (id, lo, hi, dflt)=>{ const v = +gv(id); return (Number.isFinite(v) && v >= lo && v <= hi) ? v : dflt; };
  settings.watermark = {
    enabled: $('#setWmEnabled') && $('#setWmEnabled').checked ? 1 : 0,
    use_image: $('#setWmUseImg') && $('#setWmUseImg').checked ? 1 : 0,
    text: (gv('#setWmText') || '').trim() || '原创素材 · 盗图必究',
    main_enabled: $('#setWmMain') && $('#setWmMain').checked ? 1 : 0,
    main_size: wmNum('#setWmMainSize', 0.5, 2.5, wm.main_size),
    main_alpha: wmNum('#setWmMainAlpha', 0.05, 0.95, wm.main_alpha),
    detail_enabled: $('#setWmDetail') && $('#setWmDetail').checked ? 1 : 0,
    detail_mode: ($('#setWmMode') && $('#setWmMode').value) || 'tile',
    detail_x: wm.detail_x, detail_y: wm.detail_y,
    detail_rot: wmNum('#setWmRot', -90, 90, wm.detail_rot),
    detail_size: wmNum('#setWmSize', 0.4, 3.0, wm.detail_size),
    detail_opacity: wmNum('#setWmOpa', 0.03, 0.9, wm.detail_opacity),
    detail_gap: wmNum('#setWmGap', 1.0, 8.0, wm.detail_gap)
  };
  const {j} = await apiPost('/api/settings', {settings});
  if(j && j.ok){
    SETTINGS = j.settings;
    // AI 接口配置（Key 留空 = 保持原值）
    const {j: ja} = await apiPost('/api/ai/config', {ai: collectAiCfg()});
    if(ja && ja.ok){ AI_CFG = ja.ai || AI_CFG; if(ja.health) renderHealth(ja.health); }
    else { fillSettings(); toast((ja && ja.error) || 'AI 接口配置保存失败', 'err'); return; }
    fillSettings();
    closeSetDlg();
    const n = (j.default_synced || []).length;
    toast(n ? `设置已保存，${n} 个待制作商品已同步为新默认模板` : '设置已保存', 'ok');
    refreshProducts(); updateNotices(); renderCleanup();
    if(curMod === 'publish'){ renderPublishList(); }
  } else toast((j && j.error) || '保存失败', 'err');
}
function shortTs(s){
  const m = String(s || '').match(/^\d{4}-(\d{2}-\d{2})[ T](\d{2}:\d{2})/);
  return m ? `${m[1]} ${m[2]}` : String(s || '');
}
let tbAlertedExpired = false;      // 淘宝失效已提醒（恢复登录后自动复位，避免反复弹窗刷屏）
let qnWasValid = null;             // 上一次千牛是否有效（用于「已登录 → 过期」转变时提醒一次）
let qnAlertedExpired = false;
let loginReqBusy = false;          // 防止手动检测重复并发
let tbScanTimer = null, tbScanPollBusy = false;
let tbScanSeenRunning = false, tbScanGraceUntil = 0, tbScanStartAt = 0, tbScanOkToasted = false, tbScanClosedTs = 0;

function showLogin(l){
  let txt = '未检测', cls = 'pill', hint = '', hcls = 'hint';
  const mins = (l && l.auto_interval) ? Math.max(1, Math.round(l.auto_interval / 60)) : 10;
  if(l){
    if(l.login_running){
      txt = '登录窗口打开中'; cls = 'pill warn';
      hint = '可扫码，也可在窗口里切「账号密码登录」；若窗口最小化/找不到，点下方「找回登录窗口」，卡住了点「关闭窗口」重开';
      hcls = 'hint warn';
      if(!tbScanTimer) startTbScanPoll();   // 页面中途刷新也能自动接管正在进行的扫码窗口
    }
    else if(l.logged_in === true){
      txt = l.text || '已登录'; cls = 'pill ok';
      hint = (l.checked_at ? '上次检测 ' + shortTs(l.checked_at) + ' · ' : '') + `每 ${mins} 分钟自动巡检`;
      hcls = 'hint ok';
      tbAlertedExpired = false;
    }
    else if(l.state === 'checking'){
      txt = l.text || '核对中…'; cls = 'pill warn';
      hint = '登录窗口已关闭，正在后台自动核对登录状态（约 10~30 秒），无需手动点检测…'; hcls = 'hint warn';
    }
    else if(l.state === 'unknown'){
      txt = l.text || '待检测'; cls = 'pill warn';
      hint = l.error || '点「检测登录态」确认'; hcls = 'hint warn';
    }
    else if(l.logged_in === false){
      txt = l.text || '未登录'; cls = (l.state === 'expired' ? 'pill warn' : 'pill bad');
      hint = (l.state === 'no_profile' ? '尚未扫码登录本机，点「设置」→ 扫码登录' : (l.error || '登录已失效，请到「设置」→ 扫码登录重新扫码')); hcls = 'hint err';
      if(l.state === 'expired' && !tbAlertedExpired && !tbScanTimer){
        tbAlertedExpired = true;
        toast('淘宝登录已失效：会影响商品采集，请到「设置 → 淘宝登录」点「扫码登录」重新扫码', 'err', 9000);
      }
    }
    else { txt = l.text || '检测失败'; cls = 'pill warn'; hint = l.error || ''; hcls = 'hint warn'; }
  }
  [['#loginState', '#loginHint'], ['#dlgLoginState', '#dlgLoginHint']].forEach(([s, h]) => {
    const e = $(s), hh = $(h);
    if(e){ e.textContent = txt; e.className = cls; }
    if(hh){
      hh.textContent = hint || (s === '#dlgLoginHint' ? `扫码成功后自动关闭窗口并更新状态；平时每 ${mins} 分钟自动巡检一次` : '');
      hh.className = hint ? hcls : 'hint';
    }
  });
  const runningNow = !!(l && l.login_running);
  const bLogin = $('#btnLogin'); if(bLogin) bLogin.textContent = runningNow ? '找回登录窗口' : '扫码登录';
  const bClose = $('#btnLoginClose'); if(bClose) bClose.hidden = !runningNow;
}
async function checkLogin(fresh){
  if(loginReqBusy) return;
  loginReqBusy = true;
  try{
    if(fresh){
      [['#loginState', '#dlgLoginState']].forEach(([s]) => { const e = $(s); if(e){ e.textContent = '检测中…'; e.className = 'pill warn'; } });
    }
    const {j} = await apiGet('/api/login/status' + (fresh ? '?fresh=1' : ''));
    if(j && j.ok){
      showLogin(j.login);
      if(fresh && j.login && j.login.notice) toast(j.login.notice, j.login.logged_in === true ? 'ok' : '');
    } else if(fresh){ showLogin({logged_in: null, text: '检测失败', error: '登录态检测请求失败'}); }
  } finally { loginReqBusy = false; }
}
function stopTbScanPoll(){ if(tbScanTimer){ clearInterval(tbScanTimer); tbScanTimer = null; } }
function startTbScanPoll(){
  if(tbScanTimer) return;
  tbScanSeenRunning = false; tbScanGraceUntil = 0; tbScanOkToasted = false; tbScanStartAt = Date.now(); tbScanClosedTs = 0;
  const tick = async () => {
    if(tbScanPollBusy) return;
    tbScanPollBusy = true;
    try{
      const {j} = await apiGet('/api/login/status');
      if(!j || !j.ok || !j.login) return;
      const l = j.login, running = !!l.login_running;
      if(running){
        tbScanSeenRunning = true; tbScanGraceUntil = 0; tbScanClosedTs = 0;
        showLogin(l);
        return;
      }
      if(!tbScanSeenRunning){
        // 刚点完按钮但子进程窗口还没拉起来：给 20 秒启动宽限期
        if(Date.now() - tbScanStartAt < 20000){ showLogin(Object.assign({}, l, {login_running: true})); return; }
        stopTbScanPoll(); showLogin(l);
        toast('扫码窗口未在运行，如需登录请再点一次「扫码登录」', 'err', 6000);
        return;
      }
      // 窗口已关闭：子进程正常退出前一定已完成检测并落盘 login_state.json（mtime 更新）。
      // 只要文件修改时间晚于本次关窗时刻，立即显示真实结果（成功或失败都不傻等）；未落盘才继续核对。
      if(!tbScanClosedTs) tbScanClosedTs = Date.now() / 1000;
      if(!tbScanGraceUntil) tbScanGraceUntil = Date.now() + 60000;
      const freshDone = !!(l.state_ok && l.state_mtime && l.state_mtime >= tbScanClosedTs - 1.5);
      if(freshDone || (l.logged_in === true && l.state === 'ok')){
        stopTbScanPoll();
        showLogin(l);
        if(l.logged_in === true && l.state === 'ok'){
          if(!tbScanOkToasted){ tbScanOkToasted = true; toast('淘宝登录成功，登录状态已自动更新', 'ok'); }
          checkHealth(false);
        } else {
          toast('登录窗口已关闭，本次未检测到有效登录态，可重新点「扫码登录」再试', 'err', 7000);
        }
        return;
      }
      showLogin(Object.assign({}, l, {text: '核对中…', state: 'checking', logged_in: null}));
      if(Date.now() >= tbScanGraceUntil){
        stopTbScanPoll();
        showLogin(l);
        toast('登录窗口已关闭，状态稍后自动更新；如已登录成功可点「检测登录态」复核', 'warn', 8000);
      }
    } finally { tbScanPollBusy = false; }
  };
  tbScanTimer = setInterval(tick, 2000);
  tick();
}

/* ---------- 部署环境自检 ---------- */
function renderHealth(h){
  HEALTH = h;
  const el = $('#healthState'), hint = $('#healthHint'), box = $('#healthBox');
  if(!el) return;
  if(!h){ el.textContent = '检测失败'; el.className = 'pill warn'; if(hint) hint.textContent = ''; return; }
  const bad = h.failed || 0, warn = h.warned || 0;
  if(bad){ el.textContent = `${bad} 项异常`; el.className = 'pill bad'; }
  else if(warn){ el.textContent = `基本正常 · ${warn} 项注意`; el.className = 'pill warn'; }
  else { el.textContent = `全部通过 ${h.passed}/${h.total}`; el.className = 'pill ok'; }
  if(hint) hint.textContent = h.checked_at ? h.checked_at.slice(11, 16) : '';
  if(!box) return;
  box.innerHTML = `<div class="hhead"><b>部署环境自检</b><span class="hint">共 ${h.total} 项 · 通过 ${h.passed} · 注意 ${h.warned} · 异常 ${h.failed}</span><span class="grow"></span><button class="ghost sm" id="btnHealthRecheck">重新检测</button></div>` +
    (h.items || []).map(it => `<div class="hrow ${esc(it.level || (it.ok ? 'ok' : 'bad'))}">
      <span class="hicon">${it.level === 'warn' ? '!' : (it.level === 'bad' ? '✗' : '✓')}</span>
      <span class="hname">${esc(it.name || '')}</span>
      <span class="hdetail">${esc(it.detail || '')}</span>
      ${it.hint ? `<span class="hhint">→ ${esc(it.hint)}</span>` : ''}
    </div>`).join('');
}
async function checkHealth(autoOpen){
  const {j} = await apiGet('/api/health');
  if(j && j.ok){
    renderHealth(j.health);
    if(autoOpen && j.health && j.health.failed){ const b = $('#healthBox'); if(b) b.classList.remove('hidden'); }
  } else renderHealth(null);
}

/* ============================================================
   编辑
   ============================================================ */
function statusOf(p){
  return ({pending: ['待制作', 'warn'], produced: ['已完成', 'ok'], published: ['已发布', 'blue'],
           cleaned: ['已清理', 'muted'], collecting: ['采集未完成', 'warn'], error: ['异常', 'bad']}[p.status]) || [p.status, ''];
}
function editRowHtml(p){
  const [stTxt, stCls] = statusOf(p);
  const sel = p.style || {};
  const mode = sel.mode || 'warm';
  const curPick = (mode === 'smart' ? (sel.resolved || 'warm') : mode);
  // 行内列出全部具体风格；「智能」作为默认模板/智能匹配选项
  const styleList = (STYLES || []).filter(s => s.id !== 'smart');
  if(!styleList.length) styleList.push({id: 'warm', name: '暖色种草'}, {id: 'business', name: '商务蓝'}, {id: 'edu', name: '知识教程'}, {id: 'tool', name: '工具类'}, {id: 'red', name: '中国红'}, {id: 'fresh', name: '清新绿'}, {id: 'ink', name: '古风水墨'});
  const opts = styleList.map(s =>
    `<option value="${s.id}" ${s.id === curPick ? 'selected' : ''}>${esc(s.name)}</option>`).join('');
  const styleTxt = `${sel.name || styleName(curPick)}${mode === 'smart' ? '（智能选择）' : ''}`;
  const meta = [
    statusPill(stTxt, stCls),
    (p.pending_produce && p.status !== 'pending') ? statusPill('待出成品', 'warn') : '',
    `<span class="pill" title="${esc(sel.reason || (mode === 'smart' ? '由采集前设置的默认模板「智能」自动选出' : ''))}">风格：${esc(styleTxt)}${sel.rendered && sel.rendered.length > 1 ? `（含 ${sel.rendered.length} 套）` : ''}</span>`,
    p.produced ? `<span>主图 ${p.produced_main_count || 0} 张 · 详情 ${p.produced_detail_count || 0} 张</span>` : `<span>原图 ${p.main_count || 0} 主图 / ${p.detail_count || 0} 详情</span>`,
    p.produced ? `<span>试看图 ${p.preview_slides || 0} 张 · 热点 ${p.preview_hotspots || 0}</span>` : '',
    p.published ? `<span>已发布${p.days_since_publish != null ? ` ${p.days_since_publish} 天前` : ''}</span>` : '',
    p.outputs_cleaned && !p.produced ? `<span class="muted">制作产物已清理</span>` : '',
    `<span>占用 ${fmtBytes(p.bytes && p.bytes.total)}</span>`,
  ].filter(Boolean).join(' · ');
  const thumb = p.thumb ? `<img class="thumb" src="${esc(p.thumb)}" alt="" data-preview="${esc(p.thumb)}">` : `<div class="thumb ph">无图</div>`;
  const running = jobBusy();
  let acts = `<select class="style-select" data-id="${esc(p.id)}" ${running ? 'disabled' : ''} title="该商品采用的风格：只生成选中的这一套；换风格只重出这一个商品的图">${opts}</select>`;
  if(p.produced){
    acts += `<button class="ghost sm" data-act="edit">${expanded.has(p.id) ? '收起 ▴' : '编辑 ▾'}</button>`;
    acts += `<button class="ghost sm" data-act="recalc" ${running ? 'disabled' : ''} title="按原标题 + 主图识别文字让 AI 重新选核心关键词，并重出图">⟳ 重算关键词</button>`;
  } else if(p.pending_produce){
    acts += `<button class="ghost sm" data-act="produce" ${running ? 'disabled' : ''}>制作</button>`;
  } else if(p.status === 'cleaned'){
    acts += `<button class="ghost sm" data-act="restyle" ${running ? 'disabled' : ''}>重新出图</button>`;
  } else if(p.status === 'collecting'){
    acts += `<span class="hint">等待采集完成…</span>`;
  }
  if(p.pending_produce && p.style && p.style.resolved){
    acts += `<span class="hint">${p.style.mode === 'smart' ? `智能待选（倾向 ${esc(p.style.name || '')}）` : `出图用：${esc(p.style.name || '')}`}</span>`;
  }
  return `
      ${thumb}
      <div class="pmain">
        <div class="ptitle" title="${esc(p.title || p.orig_title || '')}"><span class="pid">${esc(p.id)}</span>${esc(p.title || p.orig_title || '（无标题）')}</div>
        <div class="pmeta">${meta}</div>
        ${p.orig_title && p.title && p.orig_title !== p.title ? `<div class="porig">原商品：${esc(p.orig_title)}</div>` : ''}
      </div>
      <div class="pact">${acts}</div>`;
}
function ensureIframe(card, pid){
  const body = card.querySelector('.pbody');
  if(!body) return;
  if(body.dataset.loaded === '1' && body.dataset.pid === pid && body.querySelector('iframe')) return;
  body.dataset.loaded = '1'; body.dataset.pid = pid;
  body.innerHTML = `<div class="pbodybar"><span>正在编辑 <b>${esc(pid)}</b> · 修改保存后本行信息自动刷新；文字编辑/试看/标题直接影响出图和上架</span><span class="grow"></span>
      <button class="ghost sm" data-act="collapse">收起</button></div>
    <iframe src="/products/${encodeURIComponent(pid)}/workbench.html?embed=1&t=${Date.now()}"></iframe>`;
}
function reloadIframe(pid){
  const card = $(`#editList .pcard[data-id="${pid}"]`); if(!card) return;
  const ifr = card.querySelector('.pbody iframe'); if(ifr) ifr.src = `/products/${encodeURIComponent(pid)}/workbench.html?embed=1&t=${Date.now()}`;
}
function renderEditRows(){
  const wrap = $('#editList'); if(!wrap) return;
  const q = editQuery.trim().toLowerCase();
  const exist = new Set(PRODUCTS.map(p => p.id));
  $$('#editList .pcard').forEach(c => { if(!exist.has(c.dataset.id)){ c.remove(); expanded.delete(c.dataset.id); } });
  if(!PRODUCTS.length){ wrap.innerHTML = '<div class="panel"><div class="empty">还没有商品。到「采集」页粘贴链接开始采集。</div></div>'; updateEditCount(); return; }
  const oldEmpty = wrap.querySelector('.panel'); if(oldEmpty) oldEmpty.remove();
  let prev = null;
  PRODUCTS.forEach(p => {
    let card = wrap.querySelector(`.pcard[data-id="${p.id}"]`);
    if(!card){
      card = document.createElement('div'); card.className = 'pcard'; card.dataset.id = p.id;
      card.innerHTML = '<div class="prow"></div><div class="pbody"></div>';
    }
    if(prev){ if(prev.nextElementSibling !== card) prev.after(card); } else if(wrap.firstElementChild !== card){ wrap.prepend(card); }
    prev = card;
    let show = true;
    if(q && !(p.id.includes(q) || String(p.title || '').toLowerCase().includes(q) || String(p.orig_title || '').toLowerCase().includes(q))) show = false;
    // 已发布商品一般不进编辑页；但「待制作」筛选里允许出现「已标记上架、本机还没出成品」的商品，跟采集页待制作口径一致
    if(p.published && !(editFilter === 'pending' && p.pending_produce)) show = false;
    if(editFilter === 'produced' && !p.produced) show = false;
    if(editFilter === 'pending' && !p.pending_produce) show = false;
    if(editFilter === 'cleaned' && !(p.outputs_cleaned && !p.produced)) show = false;
    card.style.display = show ? '' : 'none';
    card.querySelector('.prow').innerHTML = editRowHtml(p);
    const open = expanded.has(p.id) && p.produced && show;
    if(!p.produced) expanded.delete(p.id);
    if(!show){ card.classList.remove('open'); return; }
    card.classList.toggle('open', open);
    if(open) ensureIframe(card, p.id);
    else { const b = card.querySelector('.pbody'); if(b && b.dataset.loaded === '1'){ b.innerHTML = ''; delete b.dataset.loaded; delete b.dataset.pid; } }
  });
  updateEditCount();
  // 空过滤提示
  const anyVisible = $$('#editList .pcard').some(c => c.style.display !== 'none');
  const emptyEl = $('#editList .noresult');
  const allPub = PRODUCTS.length > 0 && PRODUCTS.every(p => p.published);
  const emptyTxt = allPub ? '当前商品都已标记为已发布。如需重新编辑，请到「发布 → 已发布」点「改回未发布」。' : '没有符合条件的商品';
  if(!anyVisible && !emptyEl){ wrap.insertAdjacentHTML('beforeend', `<div class="panel noresult"><div class="empty">${emptyTxt}</div></div>`); }
  if(!anyVisible && emptyEl && emptyEl.textContent !== emptyTxt){ emptyEl.querySelector('.empty').textContent = emptyTxt; }
  if(anyVisible && emptyEl) emptyEl.remove();
}
async function changeStyle(pid, mode){
  const p = PRODUCTS.find(x => x.id === pid);
  const before = p ? (p.style || {}).mode : '';
  const {j} = await apiPost('/api/style', {pid, style: mode});
  if(!j || !j.ok){
    toast((j && j.error) || '切换风格失败', 'err');
    renderEditRows();
    return;
  }
  if(j.queued){
    restylePending = {pid, mode: j.mode};
    toast(`正在按「${styleName(j.resolved)}」重新出图，只出这一套，约 30–60 秒…`);
    await refreshProducts(); pollJob();
  } else {
    toast(j.reason || '已保存风格', 'ok');
    await refreshProducts();
    if(expanded.has(pid)) reloadIframe(pid);
  }
}
function restyleMode(p){
  const st = (p && p.style) || {};
  return (st.mode && st.mode !== 'smart') ? st.mode : (st.resolved || 'warm');
}
async function produceOne(pid){
  await doProduce([pid]);
}

/* ============================================================
   发布
   ============================================================ */
function qnTarget(){ return SETTINGS.qn_target === 'warehouse' ? 'warehouse' : 'draft'; }
function qnLocLabel(loc){ return loc === 'warehouse' ? '已上架 · 仓库中' : (loc === 'on_sale' ? '已上架 · 出售中' : '已发布'); }
function pubEligible(p){
  if(!p || !p.has_product || p.status === 'pending' || p.status === 'cleaned') return false;
  return !!((p.style && p.style.rendered || []).includes(p.style && p.style.resolved));
}
function pubVisible(p){
  if(pubFilter === 'unpub' && p.published) return false;
  if(pubFilter === 'pub' && !p.published) return false;
  if(pubQuery.trim()){
    const q = pubQuery.trim().toLowerCase();
    const s = ((p.id || '') + ' ' + (p.title || '') + ' ' + (p.orig_title || '')).toLowerCase();
    if(!s.includes(q)) return false;
  }
  return true;
}
function pubQueueEligible(p){ return pubVisible(p) && !p.published && pubEligible(p); }
function pubRowHtml(p){
  const [stTxt, stCls] = statusOf(p);
  const sel = p.style || {};
  const meta = [
    statusPill(stTxt, stCls),
    p.published ? `<span class="pill ok" title="${esc(p.published_item_id ? '商品 ID ' + p.published_item_id : '')}">${esc(qnLocLabel(p.published_location))} ${esc((p.published_at || '').slice(0, 10))}${p.days_since_publish != null ? `（${p.days_since_publish} 天前）` : ''}</span>` : '',
    p.published && p.published_style ? `<span class="pill">上架风格：${esc(styleName(p.published_style))}</span>` : '',
    `<span class="pill">当前风格：${esc(sel.name || '')}</span>`,
    p.collected_cleaned
      ? `<button type="button" class="pill plink" data-folder="collected" title="点击打开采集资料文件夹">采集资料已清理</button>`
      : `<button type="button" class="pill plink" data-folder="collected" title="点击打开采集资料文件夹">采集资料 ${fmtBytes(p.bytes && p.bytes.collected)}</button>`,
    p.outputs_cleaned && !p.produced
      ? `<button type="button" class="pill plink bad" data-folder="outputs" title="点击打开制作产物文件夹">制作产物已清理</button>`
      : (p.produced ? `<button type="button" class="pill plink" data-folder="outputs" title="点击打开制作产物文件夹">制作产物 ${fmtBytes(p.bytes && p.bytes.outputs)}</button>` : ''),
    p.urgent ? `<span class="pill warn">已超过 ${p.remind_days || SETTINGS.remind_days || 7} 天，建议清理</span>` : '',
    (p.qn_draft && p.qn_draft.draft_id) ? `<span class="pill ok" title="千牛草稿 ID ${esc(p.qn_draft.draft_id)} · 保存于 ${esc(p.qn_draft.saved_at || '')}，核对后手动提交发布">千牛草稿 ${esc(p.qn_draft.draft_id)}${p.qn_draft.price ? ' · ¥' + esc(String(p.qn_draft.price)) : ''}</span>` : '',
    (p.qn_draft && p.qn_draft.item_id && !p.published) ? `<span class="pill blue" title="上次上架到千牛生成的商品 ID：${esc(p.qn_draft.item_id)}（重新上架会生成新 ID，不覆盖旧宝贝）">上次上架 ID ${esc(p.qn_draft.item_id)}</span>` : '',
  ].filter(Boolean).join(' ');
  const thumb = p.thumb ? `<img class="thumb" src="${esc(p.thumb)}" alt="" data-preview="${esc(p.thumb)}">` : `<div class="thumb ph">无图</div>`;
  const open = pubOpen.has(p.id);
  const tgt = qnTarget();
  const tgtLabel = tgt === 'warehouse' ? '上架到仓库' : '存千牛草稿';
  let acts = '';
  if(p.has_product) acts += `<button class="ghost sm" data-pub-act="detail">${open ? '收起清单 ▴' : '上架清单 ▾'}</button>`;
  if(p.status === 'pending') acts += `<button class="ghost sm" data-pub-act="produce">去制作</button>`;
  if(p.status === 'cleaned') acts += `<button class="ghost sm" data-pub-act="restyle" ${jobBusy() ? 'disabled' : ''}>重新出图</button>`;
  if(pubEligible(p) && !(tgt === 'warehouse' && p.published)){
    acts += `<button class="ghost sm" data-pub-act="qn-draft" ${qnBusy ? 'disabled' : ''} title="${tgt === 'warehouse' ? '自动打开千牛发布页填好全部信息后点「提交宝贝信息」并选「放入仓库」（不点立刻上架，进仓库中的宝贝）' : '自动打开千牛发布页填好信息后点「保存草稿」（不提交发布）'}">${qnBusy ? '上架中…' : tgtLabel}</button>`;
  }
  if(p.published) acts += `<button class="ghost sm pub-unmark" data-pub-act="unpublish" title="在淘宝/千牛删除该商品后，点此把它改回未发布">改回未发布</button>`;
  else if(p.has_product) acts += `<button class="primary" style="padding:3px 12px;font-size:12px" data-pub-act="publish">标记为已发布</button>`;
  const checked = pubSel.has(p.id) ? 'checked' : '';
  return `<div class="prow"><label class="pubchk" title="勾选后可用「上架已勾选」批量上架"><input type="checkbox" data-pub-check="${esc(p.id)}" ${checked} ${pubEligible(p) && !p.published ? '' : 'disabled'}></label>${thumb}
      <div class="pmain">
        <div class="ptitle"><span class="pid">${esc(p.id)}</span>${esc(p.title || p.orig_title || '（无标题）')}</div>
        <div class="pmeta">${meta}</div>
      </div>
      <div class="pact">${acts}</div>
    </div>`;
}
function pubPaneHtml(d){
  const p = d;
  const titles = (d.titles || []).map(t => `
    <div class="titlecand">
      <div class="tc-main"><div class="tc-title">${esc(t.title)}</div>
        <div class="tc-meta">${t.bytes} 字节 / 60${t.valid ? '' : ' · ⚠超长'}${t.recommended ? ' · ★ 推荐' : ''}${t.reason ? ' · ' + esc(t.reason) : ''}</div></div>
      <button class="ghost sm" data-copy-title="${esc(t.title)}">复制</button>
    </div>`).join('') || '<div class="empty">还没有标题（需先制作完成）</div>';
  const sg = d.style_guide;
  let mainsHtml = '<div class="empty">制作产物已清理，无主图文件</div>';
  let detailsHtml = '';
  if(sg){
    mainsHtml = `<div class="filelist">${sg.mains.map(m => `<div class="fl"><span class="no">${String(m.no || '').padStart(2, '0')}</span><span class="fn">${esc(m.title)}</span><span class="arn">${esc(m.arcname)}</span>${m.exists ? `<a href="${esc(m.url)}" target="_blank" data-preview="${esc(m.url)}">查看</a>` : '<span class="hint err">文件不存在</span>'}</div>`).join('')}</div>`;
    detailsHtml = `<div class="filelist">${sg.details.map(x => `<div class="fl"><span class="no">${String(x.no || '').padStart(2, '0')}</span><span class="fn">${esc(x.title)}${x.common ? ' <span class="hint">（通用·复用）</span>' : ''}</span><span class="arn">${esc(x.arcname)}</span>${x.exists ? `<a href="${esc(x.url)}" target="_blank" data-preview="${esc(x.url)}">查看</a>` : '<span class="hint err">文件不存在</span>'}</div>` +
      (x.hotspots || []).map(h => `<div class="hotmap">↳ 试看热点 ${h.no || ''}：${esc(h.label || '')} → 本地视频 <span class="mono">${esc(h.video_abs || h.video)}</span>${h.video_exists ? '' : ' <span class="hint err">（本地视频已清理）</span>'}${h.w ? ` · 热区（左 ${Math.round(h.x * 100)}% · 上 ${Math.round(h.y * 100)}% · 宽 ${Math.round(h.w * 100)}% · 高 ${Math.round(h.h * 100)}%）` : ''}</div>`).join('')
    ).join('')}</div>`;
  }
  const packBar = `<div style="margin-bottom:10px;display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button class="ghost sm" data-pack-folder="1">📦 打包下载（整理成文件夹并自动打开）</button><span class="hint">含主图 + 详情图 + 主图视频（如有），不打 ZIP 压缩包，上架免解压</span></div>`;
  const pv = (d.preview || []).map(g => `
    <div class="fl" style="display:flex;gap:8px;align-items:baseline;padding:3px 0;border-bottom:1px dashed var(--line)">
      <span class="no" style="font-family:Consolas,monospace;color:var(--dim);flex:0 0 22px">${String(g.no).padStart(2, '0')}</span>
      <div style="flex:1;min-width:0">
        <div style="font-size:12.5px;color:var(--text2)">${esc(g.name)}${g.spec ? ` · ${esc(g.spec)}` : ''}</div>
        ${(g.items || []).map(it => `<div class="mono">画面「${esc(it.label)}」→ 本地视频：${esc(it.video_abs || it.video)}${it.video_exists ? '' : ' <span class="hint err">（文件已不存在）</span>'}</div>`).join('')}
      </div>
    </div>`).join('') || '<div class="empty">该商品没有试看视频/试看图</div>';
  const steps = (d.steps || []).map(s => `<li>${esc(s)}</li>`).join('');
  return `<div class="pubpane">
    <div class="subcard"><h4>标题候选 <span class="hint">复制后粘贴到宝贝标题（58–60 字节最佳）</span></h4>${titles}</div>
    ${packBar}
    <div class="pubgrid">
      <div class="subcard"><h4>主图（${sg ? sg.mains.length : 0} 张 · 1440×1440）</h4>${mainsHtml}</div>
      <div class="subcard"><h4>详情图（${sg ? sg.details.length : 0} 张 · 1440 宽）</h4>${detailsHtml || '<div class="empty">制作产物已清理</div>'}</div>
    </div>
    <div class="subcard"><h4>试看视频 ↔ 试看图映射 <span class="hint">新版编辑器：鼠标移到试看图 → 添加链接 → 粘贴 mp4 → 拖热区框；热点自动写入待接入（当前上架不带热点）</span></h4>${pv}</div>
    <div class="subcard" id="vsCard-${esc(p.id)}">${vsCardHtml(p.id)}</div>
    <div class="subcard"><h4>上架步骤</h4><ol class="steps">${steps}</ol></div>
  </div>`;
}
/* ---------- 试看视频 → 淘宝视频空间（上传 + 审核轮询） ---------- */
const vsState = {};      // pid -> /api/video/status 返回
const vsTimers = {};     // pid -> 轮询定时器
function vsSummaryText(s){
  if(!s || !s.total) return '';
  const parts = [`通过 ${s.approved}/${s.total}`];
  if(s.pending) parts.push(`审核中 ${s.pending}`);
  if(s.rejected) parts.push(`不通过 ${s.rejected}`);
  if(s.timeout) parts.push(`超时按不通过 ${s.timeout}`);
  if(s.missing) parts.push(`未上传 ${s.missing}`);
  return parts.join(' · ');
}
function vsStatusPill(v){
  if(v.status === 'approved') return '<span class="pill ok">审核通过</span>';
  if(v.status === 'rejected') return `<span class="pill bad" title="${esc(v.error || '审核不通过')}">审核不通过</span>`;
  if(v.status === 'timeout') return `<span class="pill bad" title="${esc(v.error || '审核超过 2 小时仍未通过，按不通过处理')}">审核超时（按不通过）</span>`;
  if(v.status === 'pending') return '<span class="pill warn">审核中</span>';
  return '<span class="pill muted">未上传</span>';
}
function vsCardHtml(pid){
  const st = vsState[pid];
  if(!st) return '<h4>试看视频上传（淘宝视频空间）</h4><div class="empty">正在读取试看视频状态…</div>';
  if(!st.summary || !st.summary.total) return '<h4>试看视频上传（淘宝视频空间）</h4><div class="empty">该商品没有试看视频（试看设置为空），无需上传</div>';
  const running = st.running;
  const rows = st.videos.map(v => `<div class="vsrow">
      <span class="vsname mono" title="${esc(v.file)}">${esc(v.name)}${v.group ? `<span class="hint"> · ${esc(v.group)}</span>` : ''}</span>
      ${vsStatusPill(v)}
      ${v.status === 'approved' && v.link ? `<button class="linkbtn" data-vs-copy="${esc(v.link)}" title="点击复制 mp4 链接：${esc(v.link)}">复制 mp4 链接</button>` : ''}
      <span class="vshint hint">${v.status === 'approved' && v.checked_at ? '通过于 ' + esc(String(v.checked_at).slice(5, 16)) : (v.status === 'pending' && v.uploaded_at ? '上传于 ' + esc(String(v.uploaded_at).slice(5, 16)) : '')}${v.status === 'rejected' && v.error ? ' · ' + esc(v.error) : ''}${v.status === 'timeout' && v.error ? ' · ' + esc(v.error) : ''}${!v.local_exists ? ' · 本地文件不存在' : ''}</span>
    </div>`).join('');
  return `<h4 class="vsh4">试看视频上传（淘宝视频空间） <span class="hint">${esc(vsSummaryText(st.summary))}</span>
      <span class="grow"></span>
      <button class="ghost sm" data-vs-act="watch" ${running ? 'disabled' : ''}>${running && st.mode === 'watch' ? '上传/审核检测中…' : '上传并检测审核'}</button>
      <button class="ghost sm" data-vs-act="check" ${running ? 'disabled' : ''}>${running && st.mode === 'check' ? '检测中…' : '刷新审核状态'}</button>
    </h4>
    ${rows}
    <div class="hint vstip">${running ? '后台任务运行中：' + esc(st.message || '检查中…') : '审核通过后自动记录 mp4 链接；上传后超过 2 小时仍审核中按不通过处理（需更换视频重传）；未通过前上架不带试看热点。'}</div>`;
}
function paintVsCard(pid){
  const el = document.querySelector(`#vsCard-${pid}`);
  if(el) el.innerHTML = vsCardHtml(pid);
}
function vsStopPoll(pid, wasApprovedAll){
  if(vsTimers[pid]){ clearInterval(vsTimers[pid]); delete vsTimers[pid]; }
  if(wasApprovedAll === true) toast('试看视频全部审核通过', 'ok');
  else if(wasApprovedAll === false) toast('试看视频审核检测完成（仍有未通过/审核中）', 'ok');
}
async function loadVideoStatus(pid, afterJob){
  const {j} = await apiGet('/api/video/status?pid=' + encodeURIComponent(pid));
  if(!j || !j.ok) return;
  vsState[pid] = j;
  paintVsCard(pid);
  if(j.running){ vsPoll(pid); return; }
  if(vsTimers[pid]){
    const all = !!(j.summary && j.summary.total && j.summary.approved === j.summary.total);
    vsStopPoll(pid, afterJob ? all : null);
  }
}
function vsPoll(pid){
  if(vsTimers[pid]) return;
  vsTimers[pid] = setInterval(async () => {
    const {j} = await apiGet('/api/video/status?pid=' + encodeURIComponent(pid));
    if(!j || !j.ok) return;
    vsState[pid] = j;
    paintVsCard(pid);
    if(!j.running){
      const all = !!(j.summary && j.summary.total && j.summary.approved === j.summary.total);
      vsStopPoll(pid, all);
    }
  }, 2500);
}
async function startVideoJob(pid, mode){
  const {j} = await apiPost('/api/video/start', {pid, mode});
  if(!j || !j.ok){ toast((j && j.error) || '启动试看视频任务失败', 'err'); return; }
  if(j.skipped){ toast(j.message || '该商品没有试看视频', 'ok'); loadVideoStatus(pid); return; }
  toast(mode === 'check' ? '正在检查视频审核状态…' : '开始上传并检测审核（后台运行，可离开本页）', 'ok');
  await loadVideoStatus(pid);
}
function togglePubSelAll(){
  if(qnBusy) return;
  const eligible = PRODUCTS.filter(pubQueueEligible);
  if(!eligible.length) return;
  const allSel = eligible.every(p => pubSel.has(p.id));
  eligible.forEach(p => { if(allSel) pubSel.delete(p.id); else pubSel.add(p.id); });
  document.querySelectorAll('#pubList [data-pub-check]').forEach(cb => {
    const id = cb.dataset.pubCheck;
    if(!cb.disabled) cb.checked = pubSel.has(id);
  });
  syncPubBatchButtons();
}
function syncPubBatchButtons(){
  const eligible = PRODUCTS.filter(pubQueueEligible);
  // 只保留当前可见分类中仍可上架且未发布商品的勾选，防止隐藏商品被批量发出
  [...pubSel].forEach(id => { const p = PRODUCTS.find(x => x.id === id); if(!p || !pubQueueEligible(p)) pubSel.delete(id); });
  const bAll = $('#btnPubBatchAll'), bSel = $('#btnPubBatchSel'), bSelAll = $('#btnPubSelAll');
  const pubTab = pubFilter === 'pub';
  if(bAll){ bAll.disabled = qnBusy || pubTab || !eligible.length; bAll.title = pubTab ? '当前在「已发布」分类，批量上架请在「未发布」分类操作' : ''; }
  if(bSel){ bSel.disabled = qnBusy || pubTab || !pubSel.size; bSel.textContent = `上架已勾选（${pubSel.size}）`; bSel.title = pubTab ? '当前在「已发布」分类，批量上架请在「未发布」分类操作' : ''; }
  updateDeferredBtn();
  if(bSelAll){
    const allSel = !!eligible.length && eligible.every(p => pubSel.has(p.id));
    bSelAll.disabled = qnBusy || pubTab || !eligible.length;
    bSelAll.textContent = allSel ? '取消全选' : '全选';
    bSelAll.title = pubTab ? '当前在「已发布」分类，无需批量上架' : (allSel ? '取消勾选当前分类所有可上架的商品' : '勾选当前分类所有可上架的商品');
  }
  const hint = $('#pubQueueHint');
  if(hint) hint.innerHTML = `上架位置：<b>${qnTarget() === 'warehouse' ? '仓库中（放入仓库，不限数量，算已上架）' : '草稿箱（最多 10 条）'}</b> · 批量上架只处理当前「未发布」分类里可上架的商品`;
}
function renderPublishList(){
  const wrap = $('#pubList'); if(!wrap) return;
  const nPub = PRODUCTS.filter(p => p.published).length;
  const cnts = {unpub: PRODUCTS.length - nPub, pub: nPub, all: PRODUCTS.length};
  $$('#pubFilter button[data-pf]').forEach(b => {
    const bb = b.querySelector('b'); if(bb) bb.textContent = cnts[b.dataset.pf] != null ? cnts[b.dataset.pf] : 0;
  });
  const shown = PRODUCTS.filter(pubVisible);
  const showHint = $('#pubShowHint');
  if(showHint) showHint.textContent = pubTabTip(shown.length);
  if(!PRODUCTS.length){ wrap.innerHTML = '<div class="empty" style="padding:24px">还没有商品。</div>'; syncPubBatchButtons(); return; }
  if(!shown.length){
    wrap.innerHTML = `<div class="empty" style="padding:28px">${pubQuery.trim() ? '没有匹配搜索条件的商品' : (pubFilter === 'pub' ? '还没有已发布的商品' : (pubFilter === 'unpub' ? '没有未发布的商品（全部都已发布）' : '没有商品'))}</div>`;
    syncPubBatchButtons(); return;
  }
  wrap.innerHTML = shown.map(p => {
    const open = pubOpen.has(p.id);
    let pane = '';
    if(open){
      const c = pubCache[p.id];
      pane = c ? pubPaneHtml(c) : '<div class="pubpane"><div class="empty">正在加载上架清单…</div></div>';
      if(!c) loadPubDetail(p.id);
    }
    return `<div class="pcard pubcard ${open ? 'open' : ''}" data-id="${esc(p.id)}">
      ${pubRowHtml(p)}
      <div class="pbody">${pane}</div>
    </div>`;
  }).join('');
  syncPubBatchButtons();
}
function pubTabTip(n){
  if(pubFilter === 'pub') return `已发布 ${n} 个 · 在淘宝删除宝贝后可点「改回未发布」`;
  if(pubFilter === 'unpub') return `未发布 ${n} 个 · 当前可上架 ${PRODUCTS.filter(pubQueueEligible).length} 个`;
  return `共显示 ${n} 个`;
}
async function loadPubDetail(pid){
  const {j} = await apiGet('/api/product?id=' + encodeURIComponent(pid));
  if(!j || !j.ok){ toast((j && j.error) || '加载清单失败', 'err'); return; }
  pubCache[pid] = j.product;
  if(curMod === 'publish' && pubOpen.has(pid)){
    const card = $(`#pubList .pubcard[data-id="${pid}"] .pbody`);
    if(card) card.innerHTML = pubPaneHtml(j.product);
  }
  loadVideoStatus(pid);
}
async function togglePubDetail(pid){
  if(pubOpen.has(pid)){
    pubOpen.delete(pid);
    renderPublishList();
  } else {
    pubOpen.add(pid);
    delete pubCache[pid];
    renderPublishList();
  }
}
function qnStateText(){
  const st = {txt: '未检测', cls: 'pill', hint: '', loginTxt: '登录千牛', showLogin: true};
  const pad = n => String(n).padStart(2, '0');
  const d = new Date((qnLogin.state_mtime || 0) * 1000);
  const s = (qnLogin.state_mtime && !isNaN(d.getTime())) ? `${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}` : '';
  const valid = qnLogin.login_valid !== undefined ? !!qnLogin.login_valid : !!qnLogin.has_state;
  if(qnLogin.login_running){
    st.txt = '等待扫码…'; st.cls = 'pill warn'; st.hint = '请在弹出的 Chrome 窗口扫码登录'; st.showLogin = false;
  } else if(!valid){
    if(qnLogin.has_state && (qnLogin.login_state === 'expired' || qnLogin.login_text === '登录已过期')){
      st.txt = '登录已过期'; st.cls = 'pill warn'; st.hint = (s ? `文件更新于 ${s} · ` : '') + '点「重新登录」扫码'; st.loginTxt = '重新登录';
    } else {
      st.txt = '未登录'; st.cls = 'pill bad'; st.hint = '点「登录千牛」扫码后可用自动上架'; st.loginTxt = '登录千牛';
    }
    st.showLogin = true;
  } else {
    st.txt = '已登录'; st.cls = 'pill ok'; st.hint = s ? `更新于 ${s}` : ''; st.loginTxt = '重新登录'; st.showLogin = true;
  }
  [['#colQnState', '#colQnHint', '#btnColQnLogin'], ['#pubQnState', '#pubQnHint', '#btnPubQnLogin'], ['#dlgQnState', '#dlgQnHint', '#btnDlgQnLogin']].forEach(([s, h, b]) => {
    const e = $(s), hh = $(h), bb = $(b);
    if(e){ e.textContent = st.txt; e.className = st.cls; }
    if(hh){ hh.textContent = st.hint || (s === '#dlgQnHint' ? '点「登录千牛」打开卖家中心扫码，登录后自动保存' : ''); hh.className = st.hint ? (st.cls === 'pill ok' ? 'hint ok' : (st.cls === 'pill bad' ? 'hint err' : 'hint')) : 'hint'; }
    if(bb){ bb.textContent = st.loginTxt; bb.classList.toggle('hidden', !st.showLogin); }
  });
  renderChkState();
  syncPubBatchButtons();
}
function renderChkState(){
  const el = $('#pubChkState'), hint = $('#pubChkHint');
  if(!el) return;
  const c = qnLogin.counts || {};
  const valid = qnLogin.login_valid !== undefined ? !!qnLogin.login_valid : !!qnLogin.has_state;
  if(!valid){ el.textContent = '需登录千牛'; el.className = 'pill muted'; if(hint) hint.textContent = '登录后自动核对出售中 / 仓库中宝贝'; return; }
  if(qnChecking){ el.textContent = '检测中…'; el.className = 'pill warn'; if(hint) hint.textContent = '正在读取千牛 出售中 / 仓库中 / 草稿 列表'; return; }
  if(qnLogin.checked_at && (c.on_sale != null || c.in_stock != null || c.draft != null)){
    el.textContent = '已核对'; el.className = 'pill ok';
    if(hint) hint.textContent = `出售中 ${c.on_sale != null ? c.on_sale : '?'} · 仓库中 ${c.in_stock != null ? c.in_stock : '?'} · 草稿 ${c.draft != null ? c.draft : '?'} · ${(qnLogin.checked_at || '').slice(11, 16)}`;
  } else { el.textContent = '未检测'; el.className = 'pill'; if(hint) hint.textContent = ''; }
}
async function checkQnState(showToast){
  const {j} = await apiGet('/api/qn/status');
  if(j && j.ok){
    const prev = qnLogin.state_mtime || 0;
    const lv = j.login_valid !== undefined ? !!j.login_valid : !!j.has_state;
    const prevValid = qnWasValid;
    qnLogin = {has_state: !!j.has_state, login_valid: lv, login_state: j.login_state || '', login_text: j.login_text || '',
               state_mtime: j.state_mtime || 0, login_running: !!j.login_running,
               counts: j.counts || qnLogin.counts || {}, checked_at: j.checked_at || qnLogin.checked_at || ''};
    qnStateText();
    qnWasValid = lv;
    if(lv){ qnAlertedExpired = false; }
    else if(prevValid === true && !qnLogin.login_running && !qnAlertedExpired){
      qnAlertedExpired = true;
      toast('千牛登录已过期：发布/上架核对会受影响，请到「发布」或「设置 → 千牛登录」点「登录千牛」重新扫码', 'err', 9000);
    }
    if(!qnLogin.login_running && qnLogin.login_valid && prev && qnLogin.state_mtime > prev){ toast('千牛登录成功', 'ok'); }
    if(showToast && !qnLogin.login_valid && !qnLogin.login_running) toast(qnLogin.login_state === 'expired' ? '千牛登录态已过期：点「登录千牛」重新扫码' : '千牛还没登录：点「登录千牛」扫码', 'err');
  }
  if(qnLogin.login_running && !qnPollTimer){
    qnPollTimer = setInterval(async () => {
      await checkQnState(false);
      if(!qnLogin.login_running){
        clearInterval(qnPollTimer); qnPollTimer = null;
        if(qnLogin.login_valid){ toast('千牛登录成功，开始核对发布状态…', 'ok'); checkPublished(false); checkLogin(false); }
      }
    }, 2000);
  }
}
async function qnLoginStart(){
  const {j} = await apiPost('/api/qn/login', {});
  if(!j || !j.ok){ toast((j && j.error) || '启动登录窗口失败', 'err'); return; }
  qnLogin.login_running = true; qnStateText();
  toast('已打开千牛卖家中心登录窗口：请用手机淘宝/千牛扫码，登录成功后窗口会自动关闭');
  if(!qnPollTimer){
    qnPollTimer = setInterval(async () => {
      await checkQnState(false);
      if(!qnLogin.login_running){
        clearInterval(qnPollTimer); qnPollTimer = null;
        if(qnLogin.login_valid){ toast('千牛登录成功，开始核对发布状态…', 'ok'); checkPublished(false); checkLogin(false); }
      }
    }, 2000);
  }
}
async function checkPublished(showToast){
  if(qnChecking || qnBusy) return;
  const {j0} = await apiGet('/api/qn/status');
  if(j0 && j0.ok && !j0.has_state){
    qnLogin.has_state = false; qnStateText();
    if(showToast) toast('千牛未登录：先点「登录千牛」扫码', 'err');
    return;
  }
  qnChecking = true; renderChkState();
  try{
    const {j} = await apiPost('/api/qn/check_published', {manual: !!showToast});
    if(j && j.ok){
      qnLogin.counts = j.counts || {}; qnLogin.checked_at = j.checked_at || '';
      const c = qnLogin.counts || {};
      const upd = (j.updated || []).length;
      if(showToast || upd) toast(`发布状态已核对：出售中 ${c.on_sale != null ? c.on_sale : '?'} · 仓库中 ${c.in_stock != null ? c.in_stock : '?'} · 草稿 ${c.draft != null ? c.draft : '?'}${upd ? `；新标记已上架 ${upd} 个` : ''}`, upd ? 'ok' : undefined);
      if(upd){ Object.keys(pubCache).forEach(k => delete pubCache[k]); await refreshProducts(); if(curMod === 'publish') renderPublishList(); }
      else if(curMod === 'publish') syncPubBatchButtons();
    } else {
      if(showToast) toast((j && j.error) || '发布状态检测失败', 'err');
    }
  } finally {
    qnChecking = false; renderChkState();
  }
}
/* ---------- 待审视频交错补挂 ---------- */
const deferredInfo = {items: [], count: 0};
const deferredPoll = {timer: null, pids: new Set(), deadline: 0, running: false};

function updateDeferredBtn(){
  const b = $('#btnPubReplenish'); if(!b) return;
  const n = deferredInfo.count || 0;
  b.textContent = n ? `补挂待审视频（${n}）` : '补挂待审视频';
  b.disabled = qnBusy;
  b.title = n
    ? '以下商品有视频仍在审核：' + deferredInfo.items.map(x => x.pid).join('、') + '。点击立即检测审核状态，通过的自动打开原商品编辑页补齐。'
    : '检测待审的主图视频/试看视频；审核通过的商品自动打开原商品编辑页补齐视频与热点链接';
}

async function refreshDeferredState(){
  try{
    const {j} = await apiGet('/api/qn/deferred');
    if(j && j.ok){
      deferredInfo.items = j.items || [];
      deferredInfo.count = Number(j.count) || 0;
      updateDeferredBtn();
    }
  }catch(e){}
}

async function runReplenishOnce(pids, maxItems){
  const body = {max_items: maxItems || 3};
  if(pids && pids.length) body.pids = pids;
  const {status, j} = await apiPost('/api/qn/replenish_videos', body);
  if(status === 409 || (j && j.busy)) return {ok: false, busy: true, error: (j && j.error) || '后台忙'};
  return j || {ok: false, error: '补挂请求失败'};
}

async function syncDeferredIds(keepSet){
  const {j} = await apiGet('/api/qn/deferred');
  if(j && j.ok){
    deferredInfo.items = j.items || [];
    deferredInfo.count = Number(j.count) || 0;
    updateDeferredBtn();
    if(keepSet){
      const still = new Set((j.items || []).map(x => String(x.pid)));
      [...keepSet].forEach(id => { if(!still.has(String(id))) keepSet.delete(id); });
    }
  }
}

function startDeferredPoller(pids, minutes){
  (pids || []).forEach(x => deferredPoll.pids.add(String(x)));
  deferredPoll.deadline = Math.max(deferredPoll.deadline, Date.now() + (minutes || 20) * 60000);
  if(deferredPoll.timer) return;
  const tick = async () => {
    if(deferredPoll.running){ deferredPoll.timer = setTimeout(tick, 5000); return; }
    if(!deferredPoll.pids.size || Date.now() > deferredPoll.deadline || qnBusy){
      if(deferredPoll.pids.size && Date.now() <= deferredPoll.deadline && qnBusy){
        deferredPoll.timer = setTimeout(tick, 10000); return;
      }
      deferredPoll.timer = null;
      deferredPoll.deadline = 0;
      await refreshDeferredState();
      return;
    }
    deferredPoll.running = true;
    try{
      const arr = [...deferredPoll.pids];
      const res = await runReplenishOnce(arr.slice(0, 3), 3);
      if(res && res.ok){
        (res.results || []).forEach(r => {
          if(r.done || r.pending === false) deferredPoll.pids.delete(String(r.pid));
          if(r.done && r.edited) toast(`商品 ${r.pid} 的待审主图视频/试看热点已补齐并保存`, 'ok');
        });
        if(res.message === '没有待补挂视频的商品') deferredPoll.pids.clear();
        await syncDeferredIds(deferredPoll.pids);
        if((res.results || []).some(r => r.edited)){
          await refreshProducts();
          if(curMod === 'publish') renderPublishList();
        }
      } else if(res && !res.busy){
        console.warn('补挂轮询异常：', res.error);
      }
    }catch(e){}
    deferredPoll.running = false;
    if(deferredPoll.pids.size && Date.now() <= deferredPoll.deadline){
      deferredPoll.timer = setTimeout(tick, 25000);
    } else {
      deferredPoll.timer = null;
      deferredPoll.deadline = 0;
      await refreshDeferredState();
      if(deferredPoll.pids.size){
        toast('部分视频仍在审核，自动补挂已到时限；稍后审核通过可点「补挂待审视频」继续补齐', '');
        deferredPoll.pids.clear();
      }
    }
  };
  deferredPoll.timer = setTimeout(tick, 3000);
}

async function manualReplenish(){
  if(qnBusy){ toast('正在上架中，请等本轮上架结束后再点补挂', 'err'); return; }
  await refreshDeferredState();
  if(!deferredInfo.count){
    toast('当前没有待补挂的视频（只有「视频还在审核而先入库/存草稿」的商品会进入补挂）');
    return;
  }
  qnBusy = true; updateDeferredBtn(); renderPublishList();
  toast('正在检查待审视频审核状态…');
  try{
    const res = await runReplenishOnce(null, 3);
    if(res && res.ok){
      const edited = (res.results || []).filter(r => r.edited);
      const doneN = (res.results || []).filter(r => r.done).length;
      const errs = (res.results || []).filter(r => r.ok === false);
      let msg = `本次检查 ${res.replenished || 0} 个：补挂并保存 ${edited.length} 个，已全部补齐 ${doneN} 个`;
      if(res.remaining) msg += `；还有 ${res.remaining} 个视频仍在审核，可稍后继续点本按钮`;
      toast(msg, errs.length ? 'err' : (edited.length ? 'ok' : ''));
      if(errs.length) showConfirm({title: '部分商品补挂未成功', html: `<ul>${errs.map(e => `<li><b class="mono">${esc(e.pid)}</b>：${esc(e.error || '失败')}</li>`).join('')}</ul>`, okText: '知道了'});
      await refreshProducts();
      if(curMod === 'publish') renderPublishList();
    } else {
      toast((res && res.error) || '补挂失败', 'err');
    }
  }finally{
    qnBusy = false;
    await refreshDeferredState();
    renderPublishList();
  }
}

function hotText(hs){
  if(!hs) return '';
  const plan = Number(hs.planned) || 0, ok = Number(hs.ok) || 0;
  const fails = hs.failed || [];
  if(!plan && !fails.length) return '';
  if(fails.length){
    return `试看热点 ${ok}/${plan}（${fails.length} 张未写入：${fails.map(f => (f.detail_file || '未知图') + ' ' + (f.reason || '失败')).join('；')}）`;
  }
  return `试看热点 ${ok}/${plan}`;
}
async function qnRunOne(pid, payload){
  const target = qnTarget();
  const body = Object.assign({pid, target}, payload || {});
  const {j} = await apiPost('/api/qn/draft', body);
  return j || {ok: false, error: '请求失败'};
}
async function qnDraft(pid){
  if(qnBusy) return;
  const p = PRODUCTS.find(x => x.id === pid) || {};
  const cands = p.titles || [];
  const defTitle = ((cands.find(t => t.recommended) || cands[0] || {}).title) || p.title || p.orig_title || '';
  const opts = cands.map(t => `<option value="${esc(t.title)}" ${t.title === defTitle ? 'selected' : ''}>${esc(t.title)}（${t.bytes}字节${t.recommended ? ' · 推荐' : ''}${t.valid === false ? ' · 超长' : ''}）</option>`).join('');
  const tgt = qnTarget();
  const isWh = tgt === 'warehouse';
  const catName = SETTINGS.qn_cat_name || '设计素材/源文件';
  const qd0 = p.qn_draft || {};
  let oldWarn = '';
  if(qd0.item_id){
    oldWarn = `<div style="margin-top:8px;padding:8px 10px;border:1px solid var(--line3);border-radius:8px;color:var(--red)">提示：本商品上次上架到过仓库（商品 ID <b>${esc(qd0.item_id)}</b>）。本次上架会<b>新建商品并生成新 ID</b>，不会覆盖旧宝贝；若旧宝贝还在千牛仓库里，请先删除以免重复铺货。</div>`;
  } else if(qd0.draft_id){
    oldWarn = `<div style="margin-top:8px;padding:8px 10px;border:1px solid var(--line3);border-radius:8px;color:var(--red)">提示：本商品上次保存过草稿（草稿 ID <b>${esc(qd0.draft_id)}</b>）。再次存草稿会<b>新建一条草稿</b>，不会提交或删除旧草稿，请注意草稿箱 10 条上限。</div>`;
  }
  const html = `<div style="text-align:left;min-width:420px;max-width:640px">
      <div><b>${esc(pid)}</b> ${esc(p.title || p.orig_title || '')}</div>
      ${cands.length ? `<label style="display:block;margin-top:8px">标题候选<select id="qnDTitleSel" style="width:100%">${opts}</select></label>` : ''}
      <label style="display:block;margin-top:6px">宝贝标题（可修改，最多 30 个汉字 / 60 字符）<input id="qnDTitle" type="text" maxlength="60" style="width:100%;box-sizing:border-box" value="${esc(defTitle)}"></label>
      <div style="display:flex;gap:10px;margin-top:6px">
        <label style="flex:1">一口价（元）<input id="qnDPrice" type="number" min="0.01" step="0.01" style="width:100%;box-sizing:border-box" value="${esc(String(SETTINGS.qn_price != null ? SETTINGS.qn_price : 6))}"></label>
        <label style="flex:1">总库存（件）<input id="qnDStock" type="number" min="1" step="1" style="width:100%;box-sizing:border-box" value="${esc(String(SETTINGS.qn_stock != null ? SETTINGS.qn_stock : 10000))}"></label>
      </div>
      <div class="hint" style="margin-top:8px">将自动打开千牛发布页填写：标题、品牌（${esc(SETTINGS.qn_brand || 'other')}）/ 型号（${esc(SETTINGS.qn_model || '通用')}）、1:1 主图（01→N）、宝贝详情图（按「预览编辑」保存顺序）、一口价、总库存${Number(SETTINGS.qn_month_cat) !== 0 ? '、当月店铺分类' : ''}${SETTINGS.qn_hotspot == null || Number(SETTINGS.qn_hotspot) !== 0 ? '、试看热点（已通过审核的试看视频自动写热点）' : ''}，然后${isWh ? '选「放入仓库」并点「提交宝贝信息」——<b>进千牛「仓库中的宝贝」，不会立刻出售</b>，计入已上架。' : '点「保存草稿」——<b>不会点提交发布</b>，但草稿箱最多 10 条。'}全程约 1–2 分钟，期间请勿关闭后台服务。</div>
      <div class="hint">类目预设：${esc(catName)}；发货时间（48小时内）、运费模板、支付信息沿用发布页默认。${qnLogin.has_state ? '' : '<b style="color:var(--red)"> 当前未登录千牛，请先点「登录千牛」。</b>'}</div>
      ${oldWarn}
    </div>`;
  const ok = await showConfirm({title: isWh ? '上架到仓库？' : '存千牛草稿？', html, okText: isWh ? '开始上架到仓库' : '开始自动填草稿'});
  if(!ok) return;
  const title = (($('#qnDTitle') && $('#qnDTitle').value) || '').trim();
  const price = +($('#qnDPrice') && $('#qnDPrice').value);
  const stock = +($('#qnDStock') && $('#qnDStock').value);
  if(!title){ toast('标题不能为空', 'err'); return; }
  if(!(price > 0)){ toast('一口价必须大于 0', 'err'); return; }
  if(!(stock >= 1)){ toast('总库存必须 ≥ 1', 'err'); return; }
  qnBusy = true; renderPublishList();
  toast(isWh ? '正在自动填写千牛发布页并上架到仓库（约 1–2 分钟），请稍候…' : '正在自动填写千牛发布页并保存草稿（约 1–2 分钟），请稍候…');
  try{
    const j = await qnRunOne(pid, {title, price, stock});
    if(j && j.ok){
      const ht = hotText(j.hotspots); const htTxt = ht ? ` · ${ht}` : '';
      const hotFail = j.hotspots && (j.hotspots.failed || []).length;
      const mvTxt = j.main_video_attached ? ' · 主图视频已挂' : '';
      if(j.deferred){
        toast(`已先${isWh ? '上架到仓库' : '存千牛草稿'}（主图/热点视频仍在审核${j.deferred_waiting ? '：' + j.deferred_waiting.join('、') : ''}），后台将每 25 秒自动检测，审核通过自动补齐`, 'ok');
        startDeferredPoller([pid], 20);
        refreshDeferredState();
      } else if(isWh){
        const idTxt = j.item_id ? `：商品 ID ${j.item_id}（仓库中）` : '（已提交，请到仓库中的宝贝核对）';
        toast(`已上架到仓库${idTxt}，已记为已上架${mvTxt}${htTxt}`, hotFail ? '' : 'ok');
      } else {
        toast(`已存千牛草稿：ID ${j.draft_id}（¥${j.price} / 库存 ${j.stock}）${mvTxt}${htTxt}，请到千牛草稿箱核对后手动提交发布`, hotFail ? '' : 'ok');
      }
    } else {
      toast((j && j.error) || (isWh ? '上架到仓库失败' : '存千牛草稿失败'), 'err');
      if(j && /登录/.test(j.error || '')) checkQnState(false);
    }
  } finally {
    qnBusy = false;
    delete pubCache[pid];
    await refreshProducts();
    if(curMod === 'publish') renderPublishList();
    checkPublished(false);
  }
}
function pubGapCfg(){
  const num = (v, d) => { const x = Number(v); return Number.isFinite(x) && x >= 0 ? x : d; };
  const gMin = num(SETTINGS.qn_pub_gap_min, 5), gMax = Math.max(gMin, num(SETTINGS.qn_pub_gap_max, 12));
  const rEvery = Math.max(1, Math.round(num(SETTINGS.qn_pub_rest_every, 10)));
  const rMin = num(SETTINGS.qn_pub_rest_min, 1), rMax = Math.max(rMin, num(SETTINGS.qn_pub_rest_max, 3));
  return {gMin, gMax, rEvery, rMin, rMax};
}
function randMs(minSec, maxSec){
  const a = Math.max(0, minSec) * 1000, b = Math.max(a, maxSec * 1000);
  return Math.round(a + Math.random() * (b - a));
}
async function waitWithToast(ms, label){
  const end = Date.now() + ms;
  while(Date.now() < end){
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    const mm = Math.floor(left / 60), ss = left % 60;
    toast(`${label}：还剩 ${mm ? mm + ' 分 ' : ''}${ss} 秒…`);
    await new Promise(r => setTimeout(r, Math.min(1000, Math.max(100, end - Date.now()))));
  }
}
async function batchPublish(mode){
  if(qnBusy) return;
  if(!qnLogin.has_state){ toast('千牛未登录：先点「登录千牛」扫码', 'err'); return; }
  const eligible = PRODUCTS.filter(pubQueueEligible);
  const list = mode === 'sel' ? eligible.filter(p => pubSel.has(p.id)) : eligible;
  if(!list.length){ toast(mode === 'sel' ? '还没有勾选可上架的未发布商品' : '当前分类没有可上架的未发布商品（需制作完成且有成品图）', 'err'); return; }
  // 也支持已上架到仓库但想再上架？过滤掉仓库模式下已上架的
  const tgt = qnTarget();
  const isWh = tgt === 'warehouse';
  const todo = isWh ? list.filter(p => !p.published) : list;
  if(!todo.length){ toast('勾选/队列里的商品都已上架', 'ok'); return; }
  // 草稿箱模式：先核对当前草稿数，超过 10 条上限弹窗提示
  if(!isWh){
    let draftN = (qnLogin.counts && qnLogin.counts.draft != null) ? Number(qnLogin.counts.draft) : null;
    if(draftN == null || !qnLogin.checked_at){
      toast('正在读取千牛草稿箱数量…');
      await checkPublished(false);
      draftN = (qnLogin.counts && qnLogin.counts.draft != null) ? Number(qnLogin.counts.draft) : null;
    }
    if(draftN == null){
      const ok0 = await showConfirm({title: '读不到草稿箱数量', html: `未能读取到千牛草稿箱当前条数，无法确认是否超出 10 条上限。草稿箱最多保存 <b>10 条</b>草稿，超出会被淘宝拦截失败。<br>建议到「设置 → 发布」把上架位置改成<b>仓库中</b>（不限数量），或稍后重试。`, okText: '仍要继续'});
      if(!ok0) return;
    } else if(draftN + todo.length > 10){
      const left = Math.max(0, 10 - draftN);
      const okGo = await showConfirm({
        title: '草稿箱数量超出上限',
        html: `<div>上架位置当前是<b>草稿箱</b>，淘宝草稿箱最多保存 <b>10 条</b>。</div>
          <div style="margin-top:8px">当前草稿箱已有 <b>${draftN}</b> 条，本次要上架 <b>${todo.length}</b> 个，还剩 <b>${left}</b> 个名额，会超出 <b>${draftN + todo.length - 10}</b> 个，超出的会被淘宝拦截失败。</div>
          <div class="hint" style="margin-top:8px">建议：到「设置 → 发布」把上架位置改成<b>仓库中（放入仓库）</b>——不限数量，且算已上架；或者先到千牛删除不用的旧草稿、减少勾选数量后再上架。</div>`,
        okText: '去设置改上架位置'
      });
      if(okGo) openSetDlg('publish');
      return;
    }
  }
  const names = todo.map((p, i) => `<li><b class="mono">${esc(p.id)}</b> ${esc((p.title || p.orig_title || '').slice(0, 34))}</li>`).join('');
  const gc = pubGapCfg();
  const rests = todo.length > gc.rEvery ? Math.floor((todo.length - 1) / gc.rEvery) : 0;
  const avgGap = (gc.gMin + gc.gMax) / 2, avgRest = (gc.rMin + gc.rMax) / 2;
  const estMin = Math.max(1, Math.round(todo.length * 1.6 + Math.max(0, todo.length - 1) * (avgGap / 60 - 0) + rests * (avgRest - 0.03)));
  const ok = await showConfirm({
    title: isWh ? `批量上架到仓库（${todo.length} 个）？` : `批量存千牛草稿（${todo.length} 个）？`,
    html: `<div>将依次自动上架以下商品（每个约 1–2 分钟，预计共约 ${estMin} 分钟，期间请勿关闭服务）：</div>
      <ul>${names}</ul>
      <div class="hint">统一用：一口价 ¥${esc(String(SETTINGS.qn_price != null ? SETTINGS.qn_price : 6))} · 总库存 ${esc(String(SETTINGS.qn_stock != null ? SETTINGS.qn_stock : 10000))} · 品牌 ${esc(SETTINGS.qn_brand || 'other')} / 型号 ${esc(SETTINGS.qn_model || '通用')} · 标题取各商品推荐候选 · 上架到<b>${isWh ? '仓库中（放入仓库）' : '草稿箱（保存草稿）'}</b>。</div>
      ${(todo.some(p => p.qn_draft && (p.qn_draft.item_id || p.qn_draft.draft_id))) ? `<div class="hint" style="color:var(--red)">注意：本次有 ${todo.filter(p => p.qn_draft && (p.qn_draft.item_id || p.qn_draft.draft_id)).length} 个商品存在上次上架或草稿记录，重发将新建宝贝/草稿并生成新 ID，请先确认旧宝贝/旧草稿已清理。</div>` : ''}
      <div class="hint">发布间隔：商品之间随机等待 <b>${gc.gMin}–${gc.gMax} 秒</b>；每发布 <b>${gc.rEvery} 个</b>商品后随机休息 <b>${gc.rMin}–${gc.rMax} 分钟</b>（可在 设置 → 发布 修改）。<br>主图视频与试看热点：上架前自动把视频传至淘宝视频空间；已过审的立即挂主图视频/写试看热点，<b>仍在审核的不空等——先入库（或存草稿）继续上架下一个，每上架好一个回头检测一次，审核通过自动打开原商品编辑页补齐链接</b>。</div>`,
    okText: isWh ? '开始批量上架' : '开始批量存草稿'
  });
  if(!ok) return;
  qnBusy = true; renderPublishList();
  const okIds = [], fails = [], hotNotes = [], repDone = [];
  const deferredIds = new Set();
  let okSinceRest = 0;
  try{
    for(let i = 0; i < todo.length; i++){
      const p = todo[i];
      // 发布间隔：每成功发布 rEvery 个后休息；否则与上一个间隔随机秒数（第一个不等）
      if(i > 0){
        if(okSinceRest >= gc.rEvery){
          okSinceRest = 0;
          const rms = randMs(gc.rMin * 60, gc.rMax * 60);
          if(rms > 0) await waitWithToast(rms, `已发布 ${i} 个，休息`);
        } else {
          const gms = randMs(gc.gMin, gc.gMax);
          if(gms > 0) await waitWithToast(gms, `发布间隔等待`);
        }
      }
      const cands = p.titles || [];
      const title = ((cands.find(t => t.recommended) || cands[0] || {}).title) || p.title || p.orig_title || '';
      toast(`正在上架 ${i + 1}/${todo.length}：${p.id}（约 1–2 分钟/个）…`);
      try{
        const j = await qnRunOne(p.id, title ? {title} : {});
        if(j && j.ok){
          okIds.push(p.id); pubSel.delete(p.id);
          okSinceRest++;
          if(j.deferred) deferredIds.add(String(p.id));
          if(j.hotspots && ((j.hotspots.failed || []).length || Number(j.hotspots.planned) > 0)) hotNotes.push({id: p.id, text: hotText(j.hotspots), fail: !!(j.hotspots.failed || []).length});
          if(!isWh) qnLogin.counts = Object.assign({}, qnLogin.counts, {draft: (Number(qnLogin.counts.draft) || 0) + 1});
        } else {
          fails.push({id: p.id, error: (j && j.error) || '失败'});
        }
      }catch(e){ fails.push({id: p.id, error: String(e)}); }

      // 上架好下一个后，回头检测前面先入库的商品：审核通过的补齐主图视频与试看热点再继续
      if(i >= 1 && deferredIds.size){
        toast(`检测待审视频：为前面先入库的 ${deferredIds.size} 个商品补挂已审核通过的视频…`);
        try{
          const rr = await runReplenishOnce([...deferredIds], 3);
          if(rr && rr.ok){
            (rr.results || []).forEach(r => {
              if(r.done || r.pending === false){
                deferredIds.delete(String(r.pid));
                if(r.edited) repDone.push({id: r.pid, main: r.main_attached, hot: r.hot_added || 0});
              }
            });
            await syncDeferredIds(deferredIds);
            if((rr.results || []).some(r => r.edited)){
              await refreshProducts();
              if(curMod === 'publish') renderPublishList();
            }
          }
        }catch(e){}
      }
    }
  } finally {
    qnBusy = false;
    await refreshProducts();
    if(curMod === 'publish') renderPublishList();
    checkPublished(false);
    await refreshDeferredState();
  }
  const stillDef = [...deferredIds];
  if(stillDef.length) startDeferredPoller(stillDef, 20);
  const hotHtml = hotNotes.length ? `<div style="margin-top:8px"><b>试看热点：</b><ul>${hotNotes.map(h => `<li><b class="mono">${esc(h.id)}</b>：${esc(h.text)}</li>`).join('')}</ul></div>` : '';
  const repHtml = (repDone.length || stillDef.length) ? `<div style="margin-top:8px"><b>视频审核补挂：</b><ul>${repDone.map(r => `<li><b class="mono">${esc(r.id)}</b>：已回头补齐${r.main ? '主图视频' : ''}${r.hot ? ' ' + r.hot + ' 个试看热点' : ''}</li>`).join('')}${stillDef.length ? `<li>仍在审核：${stillDef.map(esc).join('、')}（已在后台每 25 秒自动继续补挂 20 分钟；也可稍后点「补挂待审视频」）</li>` : ''}</ul></div>` : '';
  const hotBad = hotNotes.some(h => h.fail);
  if(fails.length || hotBad || stillDef.length){
    showConfirm({title: `批量上架完成：成功 ${okIds.length}，失败 ${fails.length}${hotNotes.length ? '，热点未写入 ' + hotNotes.filter(h => h.fail).length + ' 个' : ''}${stillDef.length ? '，待审补挂 ' + stillDef.length + ' 个' : ''}`,
      html: `${fails.length ? `<ul>${fails.map(f => `<li><b class="mono">${esc(f.id)}</b>：${esc(f.error)}</li>`).join('')}</ul>` : ''}${hotHtml}${repHtml}`, okText: '知道了'});
  } else {
    const hotTxt = hotNotes.length ? `；${hotNotes.map(h => `${h.id} ${h.text}`).join('，')}` : '';
    toast(`批量上架完成：成功 ${okIds.length} 个${isWh ? '（已放入仓库，记为已上架）' : '（已存草稿）'}${hotTxt}`, 'ok');
  }
}
async function markPublish(pid, publish){
  if(!publish){
    const ok0 = await showConfirm({
      title: '改回未发布？',
      html: `点确定后商品 <b>${esc(pid)}</b> 会改回「未发布」，并立即重新出现在「编辑」页，可直接修改图片和文案。<br>本地素材与制作产物不会删除；上次留下的「千牛商品/草稿 ID」蓝标与未完成的待补挂任务会一并清掉（原记录备份到 .bak 文件）。<br><span class="hint">改回后会受到保护：切换页面、登录千牛或上架结束时的自动核对<b>不会</b>把它偷偷标回已发布；只有你手动点「重新检测」且千牛里仍有该宝贝时才可能再标回。<br><b>若要重新上架</b>，建议先在千牛删除旧的仓库/出售中宝贝：重新上架会生成<b>新的商品 ID</b>，不会覆盖旧宝贝。</span>`,
      okText: '确认改回未发布'
    });
    if(!ok0) return;
  }
  if(publish){
    const p = PRODUCTS.find(x => x.id === pid);
    if(p && p.status === 'pending'){
      toast('商品还没制作完成，先制作再标记发布', 'err'); return;
    }
    const ok = await showConfirm({
      title: '标记为已发布？',
      html: `商品 <b>${esc(pid)}</b> 将记录发布时间和采用风格（${esc(p ? (p.style && p.style.name) || '' : '')}）。<br>标记后即可直接清理采集资料；本地制作产物保留，满 ${SETTINGS.remind_days || 7} 天后提醒清理。`,
      okText: '标记已发布'
    });
    if(!ok) return;
  }
  const action = publish ? 'publish' : 'unpublish';
  const {j} = await apiPost('/api/publish', {pid, action});
  if(!j || !j.ok){ toast((j && j.error) || '操作失败', 'err'); return; }
  toast(publish ? '已标记为已发布' : '已改回未发布，可回「编辑」页修改（旧 ID 蓝标已清）', 'ok');
  delete pubCache[pid];
  await refreshProducts();
}
function dayLabel(d){
  if(!d) return '未知日期';
  const wd = ['日', '一', '二', '三', '四', '五', '六'];
  const dt = new Date(d + 'T00:00:00');
  return isNaN(dt) ? d : `${d} 周${wd[dt.getDay()]}`;
}
async function restoreTrash(name){
  if(!name) return;
  const ok = await showConfirm({
    title: '从回收站还原？',
    html: '将把该批文件移回原商品目录。若原位置已有同名文件/目录，会整体拒绝并列出冲突项，不会覆盖你现有的文件。',
    okText: '执行还原'
  });
  if(!ok) return;
  const {j} = await apiPost('/api/trash/restore', {name});
  if(!j || !j.ok){ toast((j && j.error) || '还原失败', 'err'); return; }
  toast(`已还原 ${j.restored || 1} 项内容到原位置`, 'ok');
  await refreshProducts();
  await refreshTrash();
}
function renderCleanup(){
  const box = $('#cleanBox'); if(!box) return;
  const totAll = PRODUCTS.reduce((a, p) => a + ((p.bytes && p.bytes.total) || 0), 0);
  const totCol = PRODUCTS.reduce((a, p) => a + ((p.bytes && p.bytes.collected) || 0), 0);
  const totOut = PRODUCTS.reduce((a, p) => a + ((p.bytes && p.bytes.outputs) || 0), 0);

  // 按采集日期分组：日期倒序；同一天内按采集时间倒序
  const groups = {};
  PRODUCTS.forEach(p => { const d = p.date || ''; (groups[d] = groups[d] || []).push(p); });
  const dayKeys = Object.keys(groups).sort((a, b) => String(b).localeCompare(String(a)));

  const dayHtml = dayKeys.map(d => {
    const items = groups[d].slice().sort((x, y) => String(y.collected_at || '').localeCompare(String(x.collected_at || '')));
    const cleanable = items.filter(p => p.can_clean_collected || p.can_clean_outputs);
    const colCnt = items.filter(p => p.can_clean_collected).length;
    const outCnt = items.filter(p => p.can_clean_outputs).length;
    const dCol = items.reduce((a, p) => a + (p.can_clean_collected ? ((p.bytes && p.bytes.collected) || 0) : 0), 0);
    const dOut = items.reduce((a, p) => a + (p.can_clean_outputs ? ((p.bytes && p.bytes.outputs) || 0) : 0), 0);
    const dTot = dCol + dOut;
    const rows = items.map(p => {
      const colHas = (p.bytes && p.bytes.collected) || 0;
      const outHas = (p.bytes && p.bytes.outputs) || 0;
      const colTxt = p.collected_cleaned ? '<span class="pill ok">已清理</span>'
        : (!p.can_clean_collected && !colHas ? '<span class="pill">无</span>' : `<span class="pill">未清理 ${fmtBytes(colHas)}</span>`);
      const outTxt = p.outputs_cleaned ? '<span class="pill ok">已清理</span>'
        : (!p.can_clean_outputs && !outHas ? '<span class="pill">无</span>' : `<span class="pill">未清理 ${fmtBytes(outHas)}</span>`);
      const pubPill = p.published
        ? `<span class="pill ok">已上架${p.published_at ? ' ' + esc(p.published_at.slice(0, 10)) : ''}</span>`
        : '<span class="pill warn">未上架</span>';
      return `<div class="clrow" data-id="${esc(p.id)}">
        <div class="clmain">
          <div class="ctitle"><span class="cid">${esc(p.id)}</span>${esc(p.title || p.orig_title || '')}</div>
          <div class="cmeta">
            ${pubPill}
            <span class="resrow"><button type="button" class="lablink" data-folder="collected" data-fid="${esc(p.id)}" title="点击打开采集资料文件夹">采集资料</button>${colTxt}</span>
            <span class="resrow"><button type="button" class="lablink" data-folder="outputs" data-fid="${esc(p.id)}" title="点击打开制作产物文件夹">制作产物</button>${outTxt}</span>
          </div>
        </div>
        <div class="clact">
          <button class="ghost sm" data-clean="collected" ${p.can_clean_collected ? '' : 'disabled'} title="移入回收站：采集资料 assets/（原图、视频）、抓包 cap_*.json">清理采集资料</button>
          <button class="ghost sm" data-clean="outputs" ${p.can_clean_outputs ? '' : 'disabled'} title="移入回收站：制作产物 output/（主图/详情 PNG、ZIP）、workbench.html">清理制作产物</button>
          <button class="ghost sm danger" data-clean="all" ${p.has_product ? '' : 'disabled'} title="整件商品全部文件移入回收站">整件删除</button>
        </div>
      </div>`;
    }).join('');
    return `<div class="daygrp" data-day="${esc(d)}">
      <div class="dayhd">
        <b>${esc(dayLabel(d))}</b>
        <span class="hint">${items.length} 个商品 · 可清理 ${fmtBytes(dTot)}（采集资料 ${fmtBytes(dCol)} / 制作产物 ${fmtBytes(dOut)}）</span>
        <span class="grow"></span>
        <button class="ghost sm" data-day-clean="${esc(d)}" data-day-scope="collected" ${colCnt ? '' : 'disabled'} title="清理这一天 ${colCnt} 个商品的采集资料（原图、视频、抓包），约 ${fmtBytes(dCol)}">清理原图</button>
        <button class="ghost sm" data-day-clean="${esc(d)}" data-day-scope="outputs" ${outCnt ? '' : 'disabled'} title="清理这一天 ${outCnt} 个商品的制作产物（PNG/ZIP/编辑页），约 ${fmtBytes(dOut)}">清理制作</button>
        <button class="ghost sm" data-day-clean="${esc(d)}" data-day-scope="" ${cleanable.length ? '' : 'disabled'} title="清理这一天所有可清理的采集资料与制作产物">清理全天</button>
      </div>
      ${rows}
    </div>`;
  }).join('') || '<div class="empty">还没有商品</div>';

  const tr = TRASH.entries || [];
  const trashHtml = tr.length ? tr.map(e => {
    const sc = {collected: '采集资料', outputs: '制作产物', all: '整件商品'}[e.scope] || e.scope;
    return `<div class="filelist"><div class="fl"><span class="no">·</span><span class="fn"><b>${esc(e.pid || e.name)}</b> · ${esc(sc)} <span class="hint">${esc(e.moved_at || '')}</span></span><button type="button" class="ghost sm" data-restore-trash="${esc(e.name)}">还原</button><span class="arn">${fmtBytes(e.released)}</span></div></div>`;
  }).join('') : '<div class="empty">回收站为空</div>';
  box.innerHTML = `
    <div class="sumrow">
      <div class="stat"><span>全部商品占用</span><b>${fmtBytes(totAll)}</b></div>
      <div class="stat"><span>采集资料（原图/视频/抓包）</span><b>${fmtBytes(totCol)}</b></div>
      <div class="stat"><span>制作产物（PNG/ZIP/编辑页）</span><b>${fmtBytes(totOut)}</b></div>
      <div class="stat"><span>回收站</span><b>${fmtBytes(TRASH.total)}</b></div>
    </div>
    <div class="dleg"><span class="pill ok">已上架</span> 清理直接生效；<span class="pill warn">未上架</span> 清理前弹窗确认。点击「采集资料 / 制作产物」可打开对应文件夹；文件先移入回收站，点「还原」可移回原位置（原位置有同名文件时不会覆盖）。清理「采集资料」后原图/原视频会移出商品目录，重新出图前请先还原；清空回收站后不可恢复。</div>
    ${dayHtml}
    <div class="trashbox">
      <h4>回收站 ${TRASH.total ? `<span class="hint">${tr.length} 项 · ${fmtBytes(TRASH.total)}</span><button class="ghost sm danger" id="btnEmptyTrash">清空回收站</button>` : ''}
        <span class="hint">清理文件先到这里，确认无误再清空（清空后不可恢复）</span></h4>
      ${trashHtml}
    </div>`;
}
async function doCleanup(pid, scope){
  const p = PRODUCTS.find(x => x.id === pid) || {id: pid, bytes: {}};
  const scopeTxt = {collected: '采集资料', outputs: '制作产物', all: '整件商品'}[scope] || scope;
  const bytes = scope === 'all' ? ((p.bytes && p.bytes.total) || 0) : ((p.bytes && p.bytes[scope]) || 0);
  // 已上架：采集资料 / 制作产物直接清理；未上架或整件删除：先弹窗二次确认
  if(scope === 'all' || !p.published){
    const detail = {
      collected: '移入回收站：采集资料 assets/origin（原图）、assets/videos（试看/主图视频）、抓包 cap_*.json；保留文案与制作产物。',
      outputs: '移入回收站：制作产物 output/（主图/详情 PNG、ZIP 包）、编辑页 workbench.html；保留文案配置与采集资料，可随时重新出图。',
      all: '把该商品全部本地文件（采集资料 + 制作产物 + 文案/标题配置）移入回收站。'
    }[scope] || '';
    const ok = await showConfirm({
      title: `清理${scopeTxt}？`,
      html: `<div><b>${esc(pid)}</b> ${p.published ? '<span class="pill ok">已上架</span>' : '<span class="pill warn">未上架</span>'} ${esc(p.title || p.orig_title || '')}</div>
        <div style="margin-top:6px">${detail}</div>
        <div class="hint" style="margin-top:8px">释放约 ${fmtBytes(bytes)}（清空回收站后生效）</div>`,
      okText: '确认清理', danger: true
    });
    if(!ok) return false;
  }
  const {j} = await apiPost('/api/cleanup', {pid, scope});
  if(!j || !j.ok){ toast((j && j.error) || '清理失败', 'err'); return false; }
  toast(`已清理${scopeTxt}，移入回收站 ${fmtBytes(j.released)}`, 'ok');
  delete pubCache[pid];
  if(scope === 'all' || scope === 'outputs'){ expanded.delete(pid); pubOpen.delete(pid); }
  await refreshProducts(); await refreshTrash();
  if(curMod === 'edit') renderEditRows();
  return true;
}
async function cleanupDay(date, scope){
  // scope 为空 = 清理全天（采集资料 + 制作产物）；collected = 清理原图；outputs = 清理制作
  const scLabel = {collected: '当天原图', outputs: '当天制作'}[scope] || '全天';
  const items = PRODUCTS.filter(p => (p.date || '') === date);
  const targets = [];
  items.forEach(p => {
    if((!scope || scope === 'collected') && p.can_clean_collected) targets.push({p, scope: 'collected'});
    if((!scope || scope === 'outputs') && p.can_clean_outputs) targets.push({p, scope: 'outputs'});
  });
  if(!targets.length){ toast('这一天没有可清理的资源'); return; }
  const total = targets.reduce((a, t) => a + ((t.p.bytes && t.p.bytes[t.scope]) || 0), 0);
  const unpub = items.filter(p => !p.published && targets.some(t => t.p === p));
  const what = {collected: '采集资料：原图、视频、抓包', outputs: '制作产物：PNG/ZIP/编辑页'}[scope] || '采集资料 + 制作产物';
  if(unpub.length){
    const ok = await showConfirm({
      title: `清理${scLabel}（${date || '未知日期'}）？`,
      html: `<div>将清理 <b>${targets.length}</b> 项（${what}），约 ${fmtBytes(total)}。</div>
        <div style="margin-top:6px">其中 <b>${unpub.length}</b> 个商品<b>尚未上架</b>：<span class="mono">${unpub.map(p => esc(p.id)).join('、')}</span></div>
        <div class="hint" style="margin-top:8px">已上架的直接清理；未上架的确认后一并清理。文件先移入回收站，清空后不可恢复。</div>`,
      okText: `确认清理${scLabel}`, danger: true
    });
    if(!ok) return;
  }
  let done = 0, failed = 0, released = 0;
  for(const t of targets){
    const {j} = await apiPost('/api/cleanup', {pid: t.p.id, scope: t.scope});
    if(j && j.ok){
      done++; released += (j.released || 0); delete pubCache[t.p.id];
      if(t.scope === 'outputs'){ expanded.delete(t.p.id); pubOpen.delete(t.p.id); }
    } else failed++;
  }
  toast(failed ? `清理完成：成功 ${done} 项，失败 ${failed} 项` : `已清理 ${done} 项，移入回收站 ${fmtBytes(released)}`, failed ? 'err' : 'ok');
  await refreshProducts(); await refreshTrash();
}
async function emptyTrash(){
  const ok = await showConfirm({title: '清空回收站？', html: `将永久删除回收站内 <b>${(TRASH.entries || []).length}</b> 项（共 ${fmtBytes(TRASH.total)}），<b style="color:var(--red)">不可恢复</b>。`, okText: '永久清空', danger: true});
  if(!ok) return;
  const {j} = await apiPost('/api/trash/empty', {});
  if(!j || !j.ok){
    let msg = (j && j.error) || '清空失败';
    if(j && j.freed) msg += `（本次已释放 ${fmtBytes(j.freed)}）`;
    toast(msg, 'err');
    await refreshTrash(); await refreshProducts();
    return;
  }
  toast('回收站已清空，释放 ' + fmtBytes(j.freed), 'ok');
  await refreshTrash(); await refreshProducts();
}

/* ============================================================
   轮询任务
   ============================================================ */
async function pollJob(){
  const {j} = await apiGet('/api/job');
  if(!j || !j.ok) return;
  const next = j.job || {state: 'idle'};
  const prevState = JOB.state, prevId = JOB.id, prevType = JOB.type;
  if(Array.isArray(j.pending_collect)) PENDING_COLLECT = j.pending_collect;
  if(Array.isArray(next.pending_produce)) PENDING = next.pending_produce;
  noteJobWait(next);
  JOB = next;
  const sig = JOB.id + '|' + JOB.state + '|' + (JOB.items || []).map(it => it.state + (it.stage || '')).join(',') + '|' + (JOB.current ? (JOB.current.stage || '') : '')
    + '|w:' + (JOB.wait_info ? JOB.wait_info.kind + ':' + JOB.wait_info.label : 'none')
    + '|pc:' + PENDING_COLLECT.map(x => String(x.pid) + ':' + (x.status || '')).join(',');
  if(sig !== lastJobSig){
    lastJobSig = sig;
    if(curMod === 'collect') renderJob();
    renderCollectButtons();
    if(curMod === 'edit') renderEditRows();
    if(curMod === 'publish' && ['running', 'pausing'].includes(JOB.state)) renderPublishList();
  }
  const prevActive = ['running', 'pausing'].includes(prevState);
  const nowActive = ['running', 'pausing'].includes(JOB.state);
  if(prevState !== 'paused' && JOB.state === 'paused'){
    const left = (JOB.items || []).filter(it => it.state === 'queued').length;
    toast(`已暂停，剩余 ${left} 条排队中，点「继续」接着执行`, 'ok');
  }
  if(prevActive && !nowActive && JOB.state !== 'paused'){
    await refreshProducts();
    const failed = (JOB.items || []).filter(it => it.state === 'failed');
    if(JOB.type === 'collect'){
      if(curMod === 'collect') renderJob();
      if(JOB.state === 'stopped') toast('采集任务已停止');
      else if(failed.length) toast(`采集完成，${failed.length} 个失败，可重试`, 'err');
      else if(PENDING.length) toast(`采集完成，有 ${PENDING.length} 个商品可制作`, 'ok');
      else toast('采集完成', 'ok');
    } else if(JOB.type === 'produce'){
      const okN = (JOB.items || []).filter(it => it.state === 'done').length;
      if(failed.length){
        toast(`制作完成 ${okN} 个，${failed.length} 个失败（已列出原因，可重试）`, 'err');
        if(curMod === 'collect') renderJob(); else switchMod('collect');
      } else {
        toast(`全部制作完成（${okN} 个），已进入编辑页`, 'ok');
        switchMod('edit');
      }
    } else if(JOB.type === 'restyle'){
      const it = (JOB.items || [])[0] || {};
      if(JOB.state === 'done' && !failed.length){
        toast(`已按「${styleName(it.style || '')}」重新出图完成`, 'ok');
        if(it.pid && expanded.has(it.pid)) reloadIframe(it.pid);
        if(it.pid && pubOpen.has(it.pid)){ delete pubCache[it.pid]; loadPubDetail(it.pid); }
      } else if(failed.length){
        toast('换风格失败：' + (failed[0].reason || ''), 'err');
      }
      restylePending = null;
      if(curMod === 'edit') renderEditRows();
    }
  } else if(!prevActive && nowActive){
    if(prevId !== JOB.id || prevType !== JOB.type){
      if(curMod === 'edit') renderEditRows();
      if(curMod === 'collect') renderJob();
    }
    refreshProducts();
  }
}

/* ============================================================
   事件绑定
   ============================================================ */
function bindEvents(){
  $('#modNav').addEventListener('click', e => {
    const b = e.target.closest('button[data-mod]'); if(b) switchMod(b.dataset.mod);
  });
  document.addEventListener('click', e => {
    const g = e.target.closest('[data-goto]'); if(g) switchMod(g.dataset.goto);
  });
  // 全局预览灯箱
  document.addEventListener('click', e => {
    const t = e.target.closest('[data-preview]');
    if(t && t.tagName !== 'A'){ e.preventDefault(); previewImg(t.dataset.preview); }
  });

  /* 采集 */
  $('#btnSaveSet').addEventListener('click', saveCollectSettings);
  $('#btnPickProjDir').addEventListener('click', async () => {
    const b = $('#btnPickProjDir'); const old = b.textContent; b.disabled = true; b.textContent = '选择中…';
    const cur = ($('#setProjDir').value || '').trim();
    const {j} = await apiPost('/api/project_dir/pick', {initial: cur});
    b.disabled = false; b.textContent = old;
    if(j && j.ok && j.path){ $('#setProjDir').value = j.path; toast('已选择，点「保存设置」生效', 'ok'); }
    else if(j && j.ok && j.canceled){ /* 用户取消 */ }
    else toast((j && j.error) || '无法打开文件夹选择框，请直接粘贴路径', 'err');
  });
  $('#btnOpenProjDir').addEventListener('click', async () => {
    const cur = ($('#setProjDir').value || '').trim();
    const {j} = await apiPost('/api/project_dir/open', {dir: cur});
    if(j && j.ok) toast('已打开项目目录', 'ok');
    else toast((j && j.error) || '尚未设置项目目录', 'err');
  });
  $('#btnSyncProjDir').addEventListener('click', async () => {
    const cur = ($('#setProjDir').value || '').trim();
    const b = $('#btnSyncProjDir'); const old = b.textContent; b.disabled = true; b.textContent = '同步中…';
    const {j} = await apiPost('/api/project_dir/sync', {dir: cur});
    b.disabled = false; b.textContent = old;
    if(j && j.ok){
      SETTINGS.project_dir = j.dir || cur; fillSettings();
      toast(`已同步 ${j.items.length} 个商品（复制 ${j.copied} 个文件）`, 'ok');
    } else toast((j && j.error) || '同步失败', 'err');
  });
  $('#btnOpenSet').addEventListener('click', () => openSetDlg('collect'));
  const wmPick = $('#btnWmImgPick'), wmFile = $('#wmImgFile');
  if(wmPick && wmFile){
    wmPick.addEventListener('click', () => wmFile.click());
    wmFile.addEventListener('change', () => {
      const f = wmFile.files && wmFile.files[0]; if(!f) return;
      const rd = new FileReader();
      rd.onload = async () => {
        const {j} = await apiPost('/api/watermark/image', {data: String(rd.result || '')});
        wmFile.value = '';
        if(j && j.ok){
          WM_IMAGE_VER = j.ver || Date.now();
          fillWmSettings();
          const ck = $('#setWmUseImg'); if(ck) ck.checked = true;
          toast('图片水印已上传；再点「保存设置」设为今后新商品的默认（不影响已出图商品）', 'ok');
        } else toast((j && j.error) || '图片水印上传失败', 'err');
      };
      rd.readAsDataURL(f);
    });
  }
  const wmClr = $('#btnWmImgClear');
  if(wmClr) wmClr.addEventListener('click', async () => {
    if(!confirm('清除已上传的图片水印？')) return;
    const {j} = await apiPost('/api/watermark/image', {remove: true});
    if(j && j.ok){
      WM_IMAGE_VER = 0;
      const ck = $('#setWmUseImg'); if(ck) ck.checked = false;
      fillWmSettings();
      toast('图片水印已清除，再点「保存设置」生效', 'ok');
    } else toast((j && j.error) || '清除失败', 'err');
  });
  $('#btnSetDlgClose').addEventListener('click', closeSetDlg);
  $('#btnSetDlgCancel').addEventListener('click', closeSetDlg);
  $('#setDlg').addEventListener('click', e => { if(e.target === $('#setDlg')) closeSetDlg(); });
  $('#setNav').addEventListener('click', e => {
    const b = e.target.closest('button[data-set-tab]'); if(b) setSetTab(b.dataset.setTab);
  });
  $('#setQnTarget').addEventListener('change', updateQnTargetHint);
  $('#setQnCat').addEventListener('change', () => {
    const v = $('#setQnCat').value;
    const custom = v === '__custom';
    $('#setQnCatCustom').classList.toggle('hidden', !custom);
    if(custom){
      $('#setQnCatHint').textContent = '请填写类目 ID 与类目名称（切换类目时页面「当前类目」显示的文字）';
    } else {
      const c = QN_CATS.find(x => x.id === v) || {};
      $('#setQnCatId').value = v; $('#setQnCatName').value = c.name || '';
      $('#setQnCatHint').textContent = c.name || '';
    }
  });
  ['#btnColQnLogin', '#btnPubQnLogin', '#btnDlgQnLogin'].forEach(sel => {
    const b = $(sel); if(b) b.addEventListener('click', qnLoginStart);
  });
  $('#setDefaultStyle').addEventListener('change', e => {
    const r = e.target.closest('input[name="defStyle"]'); if(r) updateDefaultStyleInfo(r.value);
  });
  $('#btnHealthDetail').addEventListener('click', () => $('#healthBox').classList.toggle('hidden'));
  $('#healthBox').addEventListener('click', e => { if(e.target.closest('#btnHealthRecheck')) checkHealth(false); });
  $('#colInput').addEventListener('input', renderColParsed);
  $('#btnImport').addEventListener('click', () => $('#txtFile').click());
  $('#txtFile').addEventListener('change', async e => {
    const f = e.target.files && e.target.files[0]; if(!f) return;
    const buf = await f.arrayBuffer();
    let txt = new TextDecoder('utf-8').decode(buf);
    if(/\uFFFD/.test(txt)){ try{ txt = new TextDecoder('gbk').decode(buf); }catch(err){} }
    e.target.value = '';
    await addToPendingList(txt, 'TXT ' + f.name);
  });
  $('#btnImportCsv').addEventListener('click', () => $('#csvFile').click());
  $('#csvFile').addEventListener('change', async e => {
    const f = e.target.files && e.target.files[0]; if(!f) return;
    const buf = await f.arrayBuffer();
    let txt = new TextDecoder('utf-8').decode(buf);
    if(/\uFFFD/.test(txt)){ try{ txt = new TextDecoder('gbk').decode(buf); }catch(err){} }
    if(txt.charCodeAt(0) === 0xFEFF) txt = txt.slice(1);
    const {links, skipped} = extractCsvLinks(txt);
    e.target.value = '';
    if(!links.length){
      toast('CSV 里没识别出商品链接或商品 ID（请确认表格里有链接列或商品 ID 列）', 'err', 6000);
      return;
    }
    await addToPendingList(links.join('\n'), `CSV ${f.name}` + (skipped ? `（表头/空行 ${skipped}）` : ''));
  });
  $('#ppList').addEventListener('click', e => {
    const bd = e.target.closest('[data-pp-del]');
    if(bd && !bd.disabled){ deletePendingProducts([bd.dataset.ppDel]); return; }
    const b = e.target.closest('[data-pp-make]');
    if(b && !b.disabled) startProduce([b.dataset.ppMake]);
  });
  $('#ppList').addEventListener('change', e => {
    const cb = e.target.closest('[data-pp-check]'); if(!cb) return;
    if(cb.checked) ppChecked.add(cb.dataset.ppCheck); else ppChecked.delete(cb.dataset.ppCheck);
    renderPendingPanel(jobBusy());
  });
  $('#btnPpToggleAll').addEventListener('click', () => {
    if(PENDING.length > 0 && PENDING.every(id => ppChecked.has(id))) ppChecked.clear();
    else { ppChecked.clear(); PENDING.forEach(id => ppChecked.add(id)); }
    renderPendingPanel(jobBusy());
  });
  $('#btnPpMakeSel').addEventListener('click', () => {
    if(!ppChecked.size){ toast('请先勾选要制作的商品', 'err'); return; }
    startProduce([...ppChecked]);
  });
  $('#pcPager').addEventListener('click', e => {
    const b = e.target.closest('[data-pcp]');
    if(!b || b.disabled) return;
    const p = parseInt(b.getAttribute('data-pcp') || '1', 10) || 1;
    pcPage = Math.max(1, p);
    renderPendingPanel(jobBusy());
  });
  $('#ppPager').addEventListener('click', e => {
    const b = e.target.closest('[data-ppg]');
    if(!b || b.disabled) return;
    const p = parseInt(b.getAttribute('data-ppg') || '1', 10) || 1;
    ppPage = Math.max(1, p);
    renderPendingPanel(jobBusy());
  });
  $('#tabBtnPc').addEventListener('click', () => switchPpTabAndLoad('pending'));
  $('#tabBtnPp').addEventListener('click', () => switchPpTab('produce'));
  $('#pcList').addEventListener('change', e => {
    const cb = e.target.closest('[data-pc-check]'); if(!cb) return;
    if(cb.checked) pcChecked.add(cb.dataset.pcCheck); else pcChecked.delete(cb.dataset.pcCheck);
    renderPendingPanel(jobBusy());
  });
  $('#pcList').addEventListener('click', e => {
    const rm = e.target.closest('[data-pc-rm]');
    if(rm && !rm.disabled){ removePendingItems([rm.dataset.pcRm], true); return; }
    const col = e.target.closest('[data-pc-col]');
    if(col && !col.disabled){ runCollectRequest({pids: [col.dataset.pcCol]}); }
  });
  $('#btnPcToggleAll').addEventListener('click', () => {
    const allIds = PENDING_COLLECT.map(x => String(x.pid));
    if(allIds.length && allIds.every(id => pcChecked.has(id))) allIds.forEach(id => pcChecked.delete(id));
    else allIds.forEach(id => pcChecked.add(id));
    renderPendingPanel(jobBusy());
  });
  $('#btnPcRemoveSel').addEventListener('click', () => {
    if(!pcChecked.size){ toast('请先勾选要移除的待采集宝贝', 'err'); return; }
    removePendingItems([...pcChecked]);
  });
  $('#btnPcClear').addEventListener('click', clearPendingCollect);
  $('#btnPcCollectSel').addEventListener('click', () => {
    if(!pcChecked.size){ toast('请先勾选要采集的宝贝', 'err'); return; }
    runCollectRequest({pids: [...pcChecked]});
  });
  $('#btnPcCollectAll').addEventListener('click', () => runCollectRequest({from_pending: true}));

  $('#btnPpDelSel').addEventListener('click', () => {
    if(ppDeleting) return;
    if(!ppChecked.size){ toast('请先勾选要删除的商品', 'err'); return; }
    deletePendingProducts([...ppChecked]);
  });
  $('#btnClearInput').addEventListener('click', () => { $('#colInput').value = ''; renderColParsed(); });
  $('#btnCollect').addEventListener('click', startCollect);
  $('#btnPause').addEventListener('click', togglePause);
  $('#btnStop').addEventListener('click', stopJob);
  $('#btnProduce').addEventListener('click', () => startProduce());
  $('#jobBox').addEventListener('click', e => {
    const b = e.target.closest('[data-retry]'); if(b){ retryJob(b.dataset.retry); }
  });
  $('#btnLoginCheck').addEventListener('click', () => checkLogin(true));
  $('#btnLogin').addEventListener('click', async () => {
    const {j} = await apiPost('/api/login/start', {});
    if(j && j.ok){
      toast(j.msg || '已打开淘宝登录窗口，扫码后自动更新状态', 'ok', 6000);
      checkLogin(false);
      startTbScanPoll();
    } else toast((j && j.error) || '无法打开登录窗口', 'err', 7000);
  });
  $('#btnLoginClose').addEventListener('click', async () => {
    const ok = await showConfirm({title: '关闭当前登录窗口？', html: '将关闭正在进行的淘宝登录窗口（如果正在收验证码没收到，可关掉后重新打开再试）。', okText: '关闭登录窗口'});
    if(!ok) return;
    const {j} = await apiPost('/api/login/close', {});
    toast((j && j.msg) || '正在关闭登录窗口并核对登录状态', 'ok');
    // 不停掉轮询：继续跟踪窗口关闭与后端自动核对过程（已运行则沿用原计时器）
    if(tbScanTimer){ tbScanSeenRunning = true; }
    else { startTbScanPoll(); tbScanSeenRunning = true; }
    checkLogin(false);
  });

  /* 编辑 */
  $('#editSearch').addEventListener('input', e => { editQuery = e.target.value; renderEditRows(); });
  $('#editFilter').addEventListener('click', e => {
    const b = e.target.closest('button[data-f]'); if(!b) return;
    editFilter = b.dataset.f;
    $$('#editFilter button').forEach(x => x.classList.toggle('on', x === b));
    renderEditRows();
  });
  $('#pubFilter').addEventListener('click', e => {
    const b = e.target.closest('button[data-pf]'); if(!b || qnBusy) return;
    pubFilter = b.dataset.pf;
    pubSel.clear();
    $$('#pubFilter button').forEach(x => x.classList.toggle('on', x === b));
    renderPublishList();
  });
  $('#pubSearch').addEventListener('input', e => { pubQuery = e.target.value; renderPublishList(); });
  $('#editList').addEventListener('click', async e => {
    const card = e.target.closest('.pcard'); if(!card) return;
    const pid = card.dataset.id;
    const act = e.target.closest('[data-act]');
    if(!act) return;
    const a = act.dataset.act;
    if(a === 'edit'){
      if(expanded.has(pid)){ expanded.delete(pid); } else { expanded.clear(); expanded.add(pid); }
      renderEditRows();
    } else if(a === 'recalc'){
      if(!confirm(`重算 ${pid} 的核心关键词？\n\n会按原标题和主图识别文字让 AI 重新选核心词（规则兜底），并重新生成该商品的所有图片（约 30–60 秒）；主图/详情封面会按新词重置文案。`)) return;
      act.disabled = true; act.textContent = '重算中…';
      toast('正在重算关键词并重新出图，约 30–60 秒…');
      const {j, status} = await apiPost('/api/keyword/recalc', {pid});
      if(j && j.ok){
        toast(`核心关键词：${j.core_keyword}${j.reason ? '（' + j.reason + '）' : ''}`, 'ok');
        await refreshProducts();
        if(expanded.has(pid)) reloadIframe(pid);
        renderEditRows();
      } else {
        toast('重算失败：' + ((j && j.error) || ('HTTP ' + status)), 'err');
        renderEditRows();
      }
    } else if(a === 'collapse'){
      expanded.delete(pid); renderEditRows();
    } else if(a === 'full' || a === 'full2'){
      window.open(`/products/${encodeURIComponent(pid)}/workbench.html`, '_blank');
    } else if(a === 'produce'){
      produceOne(pid);
    } else if(a === 'restyle'){
      const p = PRODUCTS.find(x => x.id === pid); if(!p) return;
      changeStyle(pid, restyleMode(p));
    }
  });
  $('#editList').addEventListener('change', e => {
    const sel = e.target.closest('.style-select'); if(!sel) return;
    const pid = sel.dataset.id;
    const p = PRODUCTS.find(x => x.id === pid);
    if(p){
      const st = p.style || {};
      const cur = (st.mode === 'smart' ? (st.resolved || 'warm') : (st.mode || 'warm'));
      if(sel.value === cur) return;
      const target = (STYLES || []).find(s => s.id === sel.value);
      const msg = `确定把风格切换为「${target ? target.name : sel.value}」？\n\n切换后会重新生成该商品的主图/详情图（只出这一套，约 30–60 秒），已改的文字和排序保留。`;
      if(!confirm(msg)){ sel.value = cur; return; }
    }
    changeStyle(pid, sel.value);
  });
  window.addEventListener('message', e => {
    const d = e.data || {};
    if(d.type === 'wb-saved'){ refreshProducts(); }
  });

  /* 发布 */
  $('#btnPubOpenSet').addEventListener('click', () => openSetDlg('publish'));
  $('#btnPubRecheck').addEventListener('click', () => {
    if(!qnLogin.has_state){ toast('千牛未登录：先点「登录千牛」扫码', 'err'); return; }
    checkPublished(true);
  });
  $('#btnPubSelAll').addEventListener('click', togglePubSelAll);
  $('#btnPubBatchAll').addEventListener('click', () => batchPublish('all'));
  $('#btnPubBatchSel').addEventListener('click', () => batchPublish('sel'));
  const bRep = $('#btnPubReplenish'); if(bRep) bRep.addEventListener('click', manualReplenish);
  refreshDeferredState();
  setInterval(() => { if(!qnBusy) refreshDeferredState(); }, 60000);
  $('#pubList').addEventListener('change', e => {
    if(e.target && e.target.id === 'qnDTitleSel'){
      const t = $('#qnDTitle'); if(t) t.value = e.target.value;
      return;
    }
    const cb = e.target && e.target.closest ? e.target.closest('[data-pub-check]') : null;
    if(cb){
      const id = cb.dataset.pubCheck;
      if(cb.checked) pubSel.add(id); else pubSel.delete(id);
      syncPubBatchButtons();
    }
  });
  $('#pubList').addEventListener('click', async e => {
    const card = e.target.closest('.pubcard'); if(!card) return;
    const pid = card.dataset.id;
    const b = e.target.closest('[data-pub-act]');
    const cp = e.target.closest('[data-copy-title]');
    if(cp){ copyText(cp.dataset.copyTitle); return; }
    const pf = e.target.closest('[data-pack-folder]');
    if(pf){
      pf.disabled = true; const ot = pf.textContent; pf.textContent = '整理中…';
      const {j} = await apiPost('/api/package', {pid, open: true});
      pf.disabled = false; pf.textContent = ot;
      if(j && j.ok){
        toast(`已整理到文件夹并自动打开：主图 ${j.mains} 张、详情 ${j.details} 张` + (j.video ? '、主图视频 1 个' : '') + ' → ' + j.dir, 'ok');
      } else {
        toast('打包失败：' + ((j && j.error) || '未知错误'), 'err');
      }
      return;
    }
    const vsc = e.target.closest('[data-vs-copy]');
    if(vsc){ copyText(vsc.dataset.vsCopy); return; }
    const vsa = e.target.closest('[data-vs-act]');
    if(vsa){ if(!vsa.disabled) startVideoJob(pid, vsa.dataset.vsAct); return; }
    const fl = e.target.closest('[data-folder]');
    if(fl){ openFolder(pid, fl.dataset.folder); return; }
    if(!b) return;
    const a = b.dataset.pubAct;
    if(a === 'detail') togglePubDetail(pid);
    else if(a === 'publish') markPublish(pid, true);
    else if(a === 'unpublish') markPublish(pid, false);
    else if(a === 'qn-draft') qnDraft(pid);
    else if(a === 'produce') doProduce([pid]);
    else if(a === 'restyle'){
      const p = PRODUCTS.find(x => x.id === pid); if(!p) return;
      changeStyle(pid, restyleMode(p));
    }
  });
  $('#cleanBox').addEventListener('click', async e => {
    if(e.target.closest('#btnEmptyTrash')){ emptyTrash(); return; }
    const rb = e.target.closest('[data-restore-trash]');
    if(rb){ restoreTrash(rb.dataset.restoreTrash); return; }
    const fl = e.target.closest('[data-folder]');
    if(fl){ openFolder(fl.dataset.fid, fl.dataset.folder); return; }
    const db = e.target.closest('[data-day-clean]');
    if(db){ if(!db.disabled) cleanupDay(db.dataset.dayClean, db.dataset.dayScope || ''); return; }
    const row = e.target.closest('.clrow'); if(!row) return;
    const b = e.target.closest('[data-clean]'); if(!b || b.disabled) return;
    doCleanup(row.dataset.id, b.dataset.clean);
  });
  document.addEventListener('keydown', e => {
    if(e.key === 'Escape'){
      if(!$('#modal').classList.contains('hidden')) closeModal(false);
      if(!$('#setDlg').classList.contains('hidden')) closeSetDlg();
      $('#lightbox').classList.add('hidden');
    }
  });
}

/* ============================================================
   在线更新（GitHub 更新仓库）：启动自动查一次 + 顶栏「检查更新」+ 首页顶部「发现新版 · 立即升级」横幅
   ============================================================ */
let updBusy = false, updApplying = false;
let updState = { cur: '', latest: '', pid: '', notes: '', released: '' };
const UPD_BTN_TEXT = '⟳ 检查更新';
function updDismissed(ver){
  try{ return sessionStorage.getItem('updDismissed') === String(ver); }catch(e){ return false; }
}
function hideUpdBanner(){
  const bar = $('#updBanner'); if(bar) bar.classList.add('hidden');
}
function dismissUpdate(ver){
  try{ sessionStorage.setItem('updDismissed', String(ver)); }catch(e){}
  hideUpdBanner();
}
function paintUpdate(text, clickable){
  const pill = $('#updatePill');
  if(pill){
    if(!text){ pill.classList.add('hidden'); pill.textContent = ''; }
    else { pill.classList.remove('hidden'); pill.disabled = !clickable; pill.textContent = text; }
  }
  const bar = $('#updBanner');
  if(bar && !bar.classList.contains('hidden')){
    const go = $('#updGo'); if(go){ go.disabled = !clickable; go.textContent = clickable ? '立即升级' : (text || '处理中…'); }
    const st = $('#updStat'); if(st) st.textContent = (!clickable && text) ? '' : '';
  }
}
function showUpdBanner(j){
  const bar = $('#updBanner'); if(!bar) return;
  if(updDismissed(j.latest)){ bar.classList.add('hidden'); return; }
  const note = String(j.notes || '').split('\n').map(x => x.trim()).filter(Boolean).join(' · ');
  bar.innerHTML = `<div class="updbar-in">
      <span class="uico">↑</span>
      <b>发现新版本 v${esc(j.latest)}</b>
      ${j.released ? `<span class="udate">${esc(j.released)} 发布</span>` : ''}
      <span class="unote" title="${esc(j.notes || '')}">${esc(note)}</span>
      <span class="grow"></span>
      <button class="ubtn" id="updGo">立即升级</button>
      <button class="uclose" id="updClose" title="稍后提醒">×</button>
    </div>`;
  bar.classList.remove('hidden');
  $('#updGo').addEventListener('click', confirmUpgrade);
  $('#updClose').addEventListener('click', () => dismissUpdate(updState.latest));
}
async function confirmUpgrade(){
  if(updApplying || !updState.latest) return;
  const okGo = await showConfirm({
    title: '发现新版本 v' + updState.latest,
    html: `<div>当前版本 <b>v${esc(updState.cur)}</b> → 新版本 <b>v${esc(updState.latest)}</b>${updState.released ? `（${esc(updState.released)} 发布）` : ''}</div>`
      + (updState.notes ? `<div style="margin-top:8px;white-space:pre-wrap">${esc(updState.notes)}</div>` : '')
      + `<div class="hint" style="margin-top:8px">只下载有改动的程序文件（先校验再覆盖，旧文件备份在 products/_update_backup/）；不会动你的设置、API Key、商品数据和登录状态。改到服务端代码时会自动重启服务。</div>`,
    okText: '立即升级'
  });
  if(okGo) await applyUpdate();
}
async function checkUpdate(force){
  if(updBusy || updApplying) return;
  updBusy = true;
  const btn = $('#updateBtn');
  if(btn){ btn.disabled = true; if(force) btn.textContent = '检查中…'; }
  try{
    const {j} = await apiGet('/api/update-check' + (force ? '?force=1' : ''));
    if(!j || !j.ok){
      if(force) toast((j && j.msg) || '检查更新失败', 'err');
      return;
    }
    updState.cur = j.current || ''; updState.latest = j.latest || '';
    updState.pid = String(j.pid || ''); updState.notes = j.notes || ''; updState.released = j.released || '';
    if(j.has_update){
      paintUpdate('发现 v' + j.latest + ' · 立即更新', true);
      showUpdBanner(j);
      if(force) await confirmUpgrade();
    } else {
      paintUpdate('', false);
      hideUpdBanner();
      if(force) toast('已是最新版本（v' + (j.current || '') + '）', 'ok');
    }
  }catch(e){
    if(force) toast('检查更新失败：' + (e && e.message ? e.message : e), 'err');
  }finally{
    updBusy = false;
    if(btn){ btn.disabled = false; btn.textContent = UPD_BTN_TEXT; }
  }
}
async function applyUpdate(){
  if(updApplying || !updState.latest) return;
  updApplying = true;
  paintUpdate('正在下载更新…', false);
  const oldPid = updState.pid;
  let r = null;
  try{
    r = (await apiPost('/api/update-apply', {version: updState.latest})).j;
  }catch(e){ r = {ok: true}; }   // 服务可能已经在重启把连接掐了，交给下面轮询判断
  if(r && r.ok === false){
    toast((r.msg || '更新失败'), 'err');
    updApplying = false;
    paintUpdate('发现 v' + updState.latest + ' · 立即更新', true);
    return;
  }
  if(r && r.restart === false){
    paintUpdate('更新完成，刷新中…', false);
    setTimeout(() => location.reload(), 400);
    return;
  }
  paintUpdate('更新完成，重启中…', false);
  pollRestarted(oldPid, Date.now());
}
async function pollRestarted(oldPid, t0){
  try{
    const resp = await fetch('/api/update-ping?t=' + Date.now(), {cache: 'no-store'});
    if(resp.ok){
      const d = await resp.json();
      if(d && d.ok && String(d.pid) !== oldPid){ location.reload(); return; }
    }
  }catch(e){ /* 服务正在重启，连接不上是正常的 */ }
  if(Date.now() - t0 > 30000){
    toast('更新文件已写入，但服务没有自动重启：请关掉窗口重新双击「启动工作台.bat」', 'err');
    updApplying = false;
    return;
  }
  setTimeout(() => pollRestarted(oldPid, t0), 1500);
}
function bindUpdateUI(){
  const btn = $('#updateBtn'), pill = $('#updatePill');
  if(btn) btn.addEventListener('click', () => checkUpdate(true));
  if(pill) pill.addEventListener('click', confirmUpgrade);
  apiGet('/api/ping').then(({j}) => {
    if(j && j.ok && j.version){
      const vb = $('#verBadge'); if(vb) vb.textContent = j.version;
    }
  });
  // 启动自动查一次：没新版不显示；断网/被墙查不到也不弹窗打扰
  setTimeout(() => { if(!updApplying) checkUpdate(false); }, 1200);
}


/* ---------- 发货台账 ---------- */
let LG = {shops: ['主店'], items: [], messages: []};
let lgShop = '', lgStock = 'all', lgQuery = '', lgLoading = false;
let lgPage = 1, lgLastMsgIdx = -1;
const LG_PAGE_SIZE = 20;
const lgOpen = new Set();
const LG_DEFAULT_MSGS = [
  '您好！您购买的资料已经整理好啦～\n百度网盘链接：{url}\n提取码：{code}\n收到后请及时保存到自己网盘，下载有问题随时喊我哦。',
  '亲，感谢购买！资料下载地址在下面，请查收：\n{url}\n提取码：{code}\n小提示：建议先转存再下载，链接失效可联系我补发。',
  '您好，您的宝贝已发货～\n资料网盘：{url}（提取码：{code}）\n文件较大，推荐用电脑端下载更稳定，祝您使用顺利！',
  '亲，资料给您发过来啦：\n链接：{url}\n密码：{code}\n记得及时转存哈，如有解压或使用问题欢迎留言～',
  '您好，感谢支持！\n本次购买的素材已放在百度网盘：\n{url}\n提取码：{code}\n下载后请核对文件数量，有任何问题随时联系我处理。',
];

async function loadLedger(){
  if(lgLoading) return;
  lgLoading = true;
  const {j} = await apiGet('/api/ledger');
  lgLoading = false;
  if(!j || !j.ok){ toast((j && j.error) || '台账加载失败', 'err'); return; }
  LG.shops = j.shops || ['主店'];
  LG.items = j.items || [];
  LG.messages = (Array.isArray(j.messages) && j.messages.length) ? j.messages : LG_DEFAULT_MSGS.slice();
  renderLedger();
}

function lgFiltered(){
  const q = lgQuery.trim().toLowerCase();
  return LG.items.filter(r => {
    if(lgShop && (r.shop || '主店') !== lgShop) return false;
    if(lgStock === 'unstocked' && r.stocked) return false;
    if(lgStock === 'stocked' && !r.stocked) return false;
    if(lgStock === 'ordered' && !(Number(r.orders) > 0)) return false;
    if(q){
      const hay = [r.local_title, r.local_item_id, r.up_title, r.kw, r.pan_url, r.pid].map(x => String(x || '').toLowerCase()).join(' ');
      if(!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderLedger(){
  const shopSel = $('#lgShopFilter');
  if(shopSel){
    const opts = ['<option value="">全部店铺</option>'].concat(LG.shops.map(s => `<option value="${esc(s)}"${s === lgShop ? ' selected' : ''}>${esc(s)}</option>`));
    shopSel.innerHTML = opts.join('');
  }
  const dl = $('#lgShopList');
  if(dl) dl.innerHTML = LG.shops.map(s => `<option value="${esc(s)}"></option>`).join('');
  $$('#lgStockFilter button').forEach(b => b.classList.toggle('on', b.dataset.ls === lgStock));
  const list = lgFiltered();
  const totalPages = Math.max(1, Math.ceil(list.length / LG_PAGE_SIZE));
  if(lgPage > totalPages) lgPage = totalPages;
  if(lgPage < 1) lgPage = 1;
  const pageItems = list.slice((lgPage - 1) * LG_PAGE_SIZE, lgPage * LG_PAGE_SIZE);
  const unstockedAll = LG.items.filter(r => !r.stocked).length;
  const hint = $('#lgHint');
  if(hint) hint.textContent = `共 ${LG.items.length} 行${list.length !== LG.items.length ? '（筛选出 ' + list.length + ' 行）' : ''} · 未补货 ${unstockedAll} 个`;
  const pager = $('#lgPager');
  if(pager) pager.innerHTML = LG.items.length ? lgPagerHtml(totalPages, list.length) : '';
  const wrap = $('#lgTableWrap');
  if(!wrap) return;
  if(!LG.items.length){
    wrap.innerHTML = '<div class="lg-empty">台账还是空的。<br>点上方「同步已上架商品」把已上架的宝贝自动带进来，或点「+ 手动添加」新建一行。</div>';
    return;
  }
  const head = `<colgroup><col style="width:21%"><col style="width:20%"><col style="width:15%"><col style="width:25%"><col style="width:11%"><col style="width:8%"></colgroup>
    <thead><tr><th>本地商品</th><th>上家商品</th><th>商品关键词</th><th>网盘链接</th><th>补货 / 出单</th><th>操作</th></tr></thead>`;
  const rows = pageItems.map(r => lgRowHtml(r)).join('');
  wrap.innerHTML = `<table class="lg-table">${head}<tbody>${rows || '<tr><td colspan="6"><div class="lg-empty">当前筛选条件下没有匹配的记录</div></td></tr>'}</tbody></table>`;
}

function lgPagerHtml(totalPages, totalCount){
  const nums = [];
  let s = Math.max(1, lgPage - 2), e = Math.min(totalPages, lgPage + 2);
  if(e - s < 4){ s = Math.max(1, Math.min(s, e - 4)); e = Math.min(totalPages, Math.max(e, s + 4)); }
  for(let p = s; p <= e; p++) nums.push(p);
  const btn = (p, label, on, dis) => `<button type="button" class="ghost sm${on ? ' on' : ''}" data-lgp="${p}"${dis ? ' disabled' : ''}>${label}</button>`;
  const parts = [btn(Math.max(1, lgPage - 1), '‹ 上一页', false, lgPage <= 1)];
  if(s > 1){ parts.push(btn(1, '1', false, false)); if(s > 2) parts.push('<span class="lg-pageinfo">…</span>'); }
  nums.forEach(p => parts.push(btn(p, String(p), p === lgPage, false)));
  if(e < totalPages){ if(e < totalPages - 1) parts.push('<span class="lg-pageinfo">…</span>'); parts.push(btn(totalPages, String(totalPages), false, false)); }
  parts.push(btn(Math.min(totalPages, lgPage + 1), '下一页 ›', false, lgPage >= totalPages));
  parts.push(`<span class="lg-pageinfo">第 ${lgPage} / ${totalPages} 页（本页 ${totalCount ? Math.min(LG_PAGE_SIZE, totalCount - (lgPage - 1) * LG_PAGE_SIZE) : 0} 条，每页 ${LG_PAGE_SIZE} 条）</span>`);
  return parts.join('');
}

function lgLocalHref(r){
  if(r.local_item_id) return 'https://item.taobao.com/item.htm?id=' + encodeURIComponent(r.local_item_id);
  return r.local_url || '';
}

function lgRowHtml(r){
  const rid = esc(r.row_id);
  const lh = lgLocalHref(r);
  const upUrl = (r.up_url || '').trim();
  const ownBtn = lh
    ? `<a class="ghost sm lg-linkbtn" href="${esc(lh)}" target="_blank" rel="noopener">自家宝贝</a>`
    : `<button type="button" class="ghost sm" disabled title="未填写自家宝贝 ID 或链接">自家宝贝</button>`;
  const prevBtn = (r.workbench_exists && r.pid)
    ? `<button type="button" class="ghost sm" data-lg-act="preview" data-row="${rid}" title="打开本地商品工作台预览素材">本地预览</button>`
    : `<button type="button" class="ghost sm" disabled title="本地预览页不存在或已清理">本地预览</button>`;
  const buyBtn = upUrl
    ? `<a class="ghost sm lg-linkbtn lg-buy" href="${esc(upUrl)}" target="_blank" rel="noopener" title="打开上家商品页采购${r.up_shop ? '\n上家店：' + esc(r.up_shop) : ''}">去采购 ↗</a>`
    : `<button type="button" class="ghost sm" disabled title="${r.up_shop ? '上家店：' + esc(r.up_shop) : '未填写上家链接'}">去采购</button>`;
  const open = lgOpen.has(r.row_id);
  const localTip = (r.local_title || '（未填写标题）') + (r.note ? '\n备注：' + r.note : '') + (r.pid ? '\n本地素材：' + r.pid : '');
  const upTip = (r.up_title || '（未填写上家标题）') + (r.up_shop ? '\n上家店：' + r.up_shop : '') + (r.pid ? '\n本地素材：' + r.pid : '（手动记录）');
  const mainTr = `<tr class="lg-row" data-row="${rid}">
    <td>
      <div class="lg-title" title="${esc(localTip)}">${esc(r.local_title || '（未填写标题）')}</div>
      <div class="lg-subbtns">
        ${ownBtn}${prevBtn}
        <span class="lg-price" title="本店售价（可直接修改，失焦保存）">¥<input data-lf="local_price" value="${esc(r.local_price)}"></span>
      </div>
    </td>
    <td>
      <div class="lg-title" title="${esc(upTip)}">${esc(r.up_title || '（未填写上家标题）')}</div>
      <div class="lg-subbtns" title="${esc(upTip)}">${buyBtn}<span class="lg-upprice" title="上家采购价">¥${esc(r.up_price || '-')}</span></div>
    </td>
    <td>
      <input class="lg-kw" data-lf="kw" value="${esc(r.kw)}" placeholder="输入替代货源关键词" spellcheck="false">
      <div class="lg-subbtns"><button type="button" class="ghost sm" data-lg-act="search_kw" data-row="${rid}" title="按关键词打开淘宝搜索">搜货源 ↗</button></div>
    </td>
    <td>
      <input class="lg-pan" data-lf="pan_url" value="${esc(r.pan_url)}" placeholder="粘贴百度网盘链接，失焦自动保存" spellcheck="false">
      <div class="lg-subbtns">
        <input class="lg-code" data-lf="pan_code" value="${esc(r.pan_code)}" placeholder="提取码" title="网盘提取码（没有可留空）" spellcheck="false">
        <button type="button" class="ghost sm" data-lg-act="copy_url" data-row="${rid}">复制链接</button>
        <button type="button" class="ghost sm" data-lg-act="copy_msg" data-row="${rid}">复制发货话术</button>
      </div>
    </td>
    <td>
      <button type="button" class="lg-stock-btn ${r.stocked ? 'is-on' : 'is-off'}" data-lg-act="toggle_stock" data-row="${rid}" title="点击切换补货状态">${r.stocked ? '已补货' : '未补货'}</button>
      <div class="lg-orders" title="出单计数：每有一单付款点 +1">
        <button type="button" data-lg-act="order_dec" data-row="${rid}">−</button>
        <b>${Number(r.orders) || 0}</b>
        <button type="button" data-lg-act="order_inc" data-row="${rid}">+</button>
      </div>
    </td>
    <td><button type="button" class="ghost sm" data-lg-act="expand" data-row="${rid}">${open ? '收起' : '详情'}</button></td>
  </tr>`;
  if(!open) return mainTr;
  const detTr = `<tr class="lg-det-td"><td colspan="6">
    <div class="lg-grid">
      <label class="lg-f"><span>所属店铺（可下拉选或输入新店名）</span><input data-lf="shop" list="lgShopList" value="${esc(r.shop || '主店')}"></label>
      <label class="lg-f"><span>自家千牛宝贝 ID</span><input data-lf="local_item_id" value="${esc(r.local_item_id)}" spellcheck="false"></label>
      <label class="lg-f"><span>自家宝贝链接（填了 ID 优先按 ID 打开；也可手填其它链接）</span><input data-lf="local_url" value="${esc(r.local_url)}" placeholder="https://item.taobao.com/item.htm?id=..." spellcheck="false"></label>
      <label class="lg-f"><span>上家商品标题</span><input data-lf="up_title" value="${esc(r.up_title)}"></label>
      <label class="lg-f"><span>上家商品链接（去采购跳转地址）</span><input data-lf="up_url" value="${esc(r.up_url)}" spellcheck="false"></label>
      <label class="lg-f"><span>上家采购价 / 上家店名</span>
        <div style="display:flex;gap:6px"><input data-lf="up_price" style="width:90px" value="${esc(r.up_price)}"><input data-lf="up_shop" value="${esc(r.up_shop)}" placeholder="上家店名"></div>
      </label>
      <label class="lg-f"><span>备用采购链接（上家下架后找到的新货源）</span>
        <div style="display:flex;gap:6px"><input data-lf="alt_url" value="${esc(r.alt_url)}" spellcheck="false">${r.alt_url ? `<a class="ghost sm lg-linkbtn" href="${esc(r.alt_url)}" target="_blank" rel="noopener">打开</a>` : ''}</div>
      </label>
      <label class="lg-f" style="grid-column:1/-1"><span>备注（如：上家常缺货 / 买家要解压密码 / 不同规格价格）</span><input data-lf="note" value="${esc(r.note)}"></label>
    </div>
    <div class="lg-det-actions">
      <button type="button" class="primary sm" data-lg-act="save_row" data-row="${rid}">保存本行</button>
      <span class="hint">提示：网盘链接、提取码、关键词、上家信息为同货源共享，修改后该货源下所有店铺行同步生效。</span>
      <span class="grow"></span>
      <button type="button" class="ghost sm lg-del" data-lg-act="del_row" data-row="${rid}">删除本行</button>
    </div>
  </td></tr>`;
  return mainTr + detTr;
}

function lgCollectRowPayload(rid){
  const r = LG.items.find(x => x.row_id === rid);
  if(!r) return null;
  const p = {action: 'save_item', row_id: rid};
  const tr = $(`#lgTableWrap tr.lg-row[data-row="${CSS.escape(rid)}"]`);
  if(!tr) return p;
  // 收集主行与紧随其后的展开行里的全部 data-lf 输入框当前值
  const nodes = [tr];
  if(tr.nextElementSibling && tr.nextElementSibling.classList.contains('lg-det-td')) nodes.push(tr.nextElementSibling);
  nodes.forEach(nd => {
    nd.querySelectorAll('[data-lf]').forEach(el => { p[el.dataset.lf] = el.value; });
  });
  return p;
}

async function lgSaveRowPayload(payload, silent){
  const {j} = await apiPost('/api/ledger', payload);
  if(!j || !j.ok){ toast((j && j.error) || '保存失败', 'err'); return null; }
  if(j.items && Array.isArray(j.items) && payload.row_id){
    const byId = {};
    j.items.forEach(n => { byId[n.row_id] = n; });
    const seen = new Set();
    const next = [];
    LG.items.forEach(x => {
      if(byId[x.row_id]){
        next.push(Object.assign({}, byId[x.row_id], {workbench_exists: x.workbench_exists}));
        seen.add(x.row_id);
      } else {
        next.push(x);
      }
    });
    j.items.forEach(n => { if(!seen.has(n.row_id)) next.push(n); });
    LG.items = next;
  } else if(j.row){
    const idx = LG.items.findIndex(x => x.row_id === j.row.row_id);
    if(idx >= 0) LG.items[idx] = Object.assign({}, LG.items[idx], j.row);
  }
  if(!silent) toast('已保存', 'ok');
  renderLedger();
  return j;
}

async function lgCopy(text, okMsg){
  if(!text){ toast('没有可复制的链接，请先填写网盘链接', 'err'); return; }
  let ok = false;
  try{ await navigator.clipboard.writeText(text); ok = true; }catch(e){}
  if(!ok){
    const ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try{ ok = document.execCommand('copy'); }catch(e){}
    document.body.removeChild(ta);
  }
  toast(ok ? (okMsg || '已复制，可直接粘贴发货') : '复制失败，请手动选中链接复制', ok ? 'ok' : 'err');
}

function lgBuildMsg(r, tpl){
  const url = (r.pan_url || '').trim();
  const code = (r.pan_code || '').trim();
  const pool = (LG.messages && LG.messages.length) ? LG.messages : LG_DEFAULT_MSGS;
  let text = String(tpl != null ? tpl : pool[0] || '');
  const hasUrlTag = text.includes('{url}');
  const hasCodeTag = text.includes('{code}');
  text = text.split('{url}').join(url).split('{code}').join(code);
  if(!hasUrlTag) text += '\n百度网盘：' + url;
  if(!hasCodeTag && code) text += '\n提取码：' + code;
  if(!code){
    text = text.replace(/[（(][^（）()\n]{0,6}[:：]\s*[）)]/g, '');
    text = text.split('\n').filter(line => !/^\s*(提取码|提取密码|密码|网盘密码)\s*[:：]?\s*$/.test(line)).join('\n');
  }
  return text.replace(/\n{3,}/g, '\n\n').trim();
}

function lgPickMsgIndex(){
  const n = (LG.messages && LG.messages.length) ? LG.messages.length : LG_DEFAULT_MSGS.length;
  if(n <= 1) return 0;
  let i = Math.floor(Math.random() * n);
  if(i === lgLastMsgIdx) i = (i + 1 + Math.floor(Math.random() * (n - 1))) % n;
  lgLastMsgIdx = i;
  return i;
}

let lgMsgDraft = [];
function openLgMsgDlg(){
  lgMsgDraft = ((LG.messages && LG.messages.length) ? LG.messages : LG_DEFAULT_MSGS).slice();
  renderLgMsgList();
  $('#lgMsgDlg').classList.remove('hidden');
  const listBox = $('#lgMsgList');
  if(listBox) listBox.scrollTop = 0;
}
function renderLgMsgList(){
  const box = $('#lgMsgList');
  if(!box) return;
  box.innerHTML = lgMsgDraft.map((m, i) => `
    <div class="lgmsgitem">
      <div class="lgmsgitem-h">
        <span>话术模板 ${i + 1}</span>
        <button type="button" class="ghost sm lg-del" data-lgmsg-del="${i}"${lgMsgDraft.length <= 1 ? ' disabled' : ''}>删除</button>
      </div>
      <textarea data-lgmsg-idx="${i}" spellcheck="false" placeholder="输入发货话术，可用 {url} 和 {code} 占位">${esc(m)}</textarea>
    </div>`).join('');
}
function lgCollectMsgDraft(){
  const arr = [];
  $$('#lgMsgList textarea[data-lgmsg-idx]').forEach(ta => { arr[Number(ta.dataset.lgmsgIdx)] = ta.value; });
  return arr;
}

function bindLedgerEvents(){
  const shopSel = $('#lgShopFilter');
  if(shopSel) shopSel.addEventListener('change', () => { lgShop = shopSel.value; lgPage = 1; renderLedger(); });
  const sf = $('#lgStockFilter');
  if(sf) sf.addEventListener('click', e => {
    const b = e.target.closest('[data-ls]'); if(!b) return;
    lgStock = b.dataset.ls; lgPage = 1; renderLedger();
  });
  const sq = $('#lgSearch');
  if(sq) sq.addEventListener('input', () => { lgQuery = sq.value; lgPage = 1; renderLedger(); });

  $('#lgInfoBtn')?.addEventListener('click', () => {
    $('#lgInfoText')?.classList.toggle('hidden');
  });
  $('#btnLgMsgSet')?.addEventListener('click', openLgMsgDlg);
  $('#btnLgMsgClose')?.addEventListener('click', () => $('#lgMsgDlg').classList.add('hidden'));
  $('#lgMsgDlg')?.addEventListener('click', e => { if(e.target === $('#lgMsgDlg')) $('#lgMsgDlg').classList.add('hidden'); });
  $('#btnLgMsgAdd')?.addEventListener('click', () => {
    lgMsgDraft = lgCollectMsgDraft();
    lgMsgDraft.push('您好，您购买的资料下载链接如下：\n{url}\n提取码：{code}\n请查收并及时保存，祝使用愉快！');
    renderLgMsgList();
    const tas = $$('#lgMsgList textarea');
    if(tas.length) tas[tas.length - 1].focus();
  });
  $('#btnLgMsgReset')?.addEventListener('click', async () => {
    const ok = await showConfirm({title: '恢复默认 5 条话术？', html: '当前弹窗里未保存的修改会被替换为内置的 5 条默认话术（点「保存话术」后才正式生效）。', okText: '恢复默认'});
    if(!ok) return;
    lgMsgDraft = LG_DEFAULT_MSGS.slice();
    renderLgMsgList();
  });
  $('#btnLgMsgSave')?.addEventListener('click', async () => {
    const list = lgCollectMsgDraft().map(s => String(s || '').trim()).filter(Boolean);
    if(!list.length){ toast('至少需要保留 1 条非空话术', 'err'); return; }
    const {j} = await apiPost('/api/ledger', {action: 'save_messages', messages: list});
    if(!j || !j.ok){ toast((j && j.error) || '保存话术失败', 'err'); return; }
    LG.messages = j.messages || list;
    $('#lgMsgDlg').classList.add('hidden');
    toast(`已保存 ${LG.messages.length} 条发货话术，复制时将随机轮换`, 'ok');
  });
  $('#lgMsgList')?.addEventListener('click', e => {
    const b = e.target.closest('[data-lgmsg-del]');
    if(!b) return;
    lgMsgDraft = lgCollectMsgDraft();
    lgMsgDraft.splice(Number(b.dataset.lgmsgDel), 1);
    if(!lgMsgDraft.length) lgMsgDraft = ['您好，资料链接：\n{url}\n提取码：{code}'];
    renderLgMsgList();
  });
  $('#lgPager')?.addEventListener('click', e => {
    const b = e.target.closest('[data-lgp]');
    if(!b || b.disabled) return;
    lgPage = Number(b.dataset.lgp) || 1;
    renderLedger();
    $('#lgTableWrap')?.scrollIntoView({behavior: 'smooth', block: 'start'});
  });

  $('#btnLgSync')?.addEventListener('click', async () => {
    toast('正在同步已上架商品…', 'ok');
    const {j} = await apiPost('/api/ledger', {action: 'sync'});
    if(!j || !j.ok){ toast((j && j.error) || '同步失败', 'err'); return; }
    toast(`同步完成：新增 ${j.added || 0} 条，更新 ${j.updated || 0} 条（共检查 ${j.scanned || 0} 个已上架商品）`, 'ok');
    await loadLedger();
  });
  $('#btnLgAdd')?.addEventListener('click', async () => {
    const {j} = await apiPost('/api/ledger', {action: 'add_manual', shop: lgShop || (LG.shops[0] || '主店')});
    if(!j || !j.ok){ toast((j && j.error) || '新增失败', 'err'); return; }
    LG.shops = Array.from(new Set(LG.shops.concat([j.row.shop || '主店'])));
    LG.items.unshift(j.row);
    lgOpen.add(j.row.row_id);
    lgShop = ''; lgStock = 'all'; lgQuery = ''; lgPage = 1;
    if(sq) sq.value = '';
    renderLedger();
    toast('已新建一行，请在右侧填入上家链接、关键词和网盘信息', 'ok');
  });
  $('#btnLgAddShop')?.addEventListener('click', async () => {
    const inp = $('#lgNewShop');
    const name = (inp.value || '').trim();
    if(!name){ toast('请先输入新店铺名称', 'err'); return; }
    const {j} = await apiPost('/api/ledger', {action: 'add_shop', name});
    if(!j || !j.ok){ toast((j && j.error) || '新建店铺失败', 'err'); return; }
    LG.shops = j.shops || LG.shops;
    inp.value = '';
    lgShop = name;
    lgPage = 1;
    renderLedger();
    toast(`已添加店铺「${name}」，当前正在筛选该店铺`, 'ok');
  });
  $('#btnLgImport')?.addEventListener('click', () => $('#lgImportFile')?.click());
  $('#lgImportFile')?.addEventListener('change', async e => {
    const f = e.target.files && e.target.files[0];
    if(!f) return;
    e.target.value = '';
    let obj = null;
    try{ obj = JSON.parse(await f.text()); }catch(err){ toast('文件不是有效的 JSON 备份', 'err'); return; }
    const {j} = await apiPost('/api/ledger', {action: 'import', data: obj});
    if(!j || !j.ok){ toast((j && j.error) || '导入失败', 'err'); return; }
    toast(`导入完成：新增 ${j.added || 0} 条，合并更新 ${j.updated || 0} 条`, 'ok');
    await loadLedger();
  });

  const wrap = $('#lgTableWrap');
  if(!wrap) return;
  wrap.addEventListener('change', e => {
    const el = e.target.closest('[data-lf]');
    if(!el) return;
    const tr = el.closest('tr[data-row]') || el.closest('tr.lg-det-td')?.previousElementSibling;
    const rid = tr ? tr.dataset.row : null;
    const p = rid && lgCollectRowPayload(rid);
    if(p) lgSaveRowPayload(p, false);
  });
  wrap.addEventListener('keydown', e => {
    if(e.key === 'Enter' && e.target.matches('input[data-lf]')){ e.preventDefault(); e.target.blur(); }
  });
  wrap.addEventListener('click', async e => {
    const b = e.target.closest('[data-lg-act]');
    if(!b) return;
    const act = b.dataset.lgAct, rid = b.dataset.row;
    const r = LG.items.find(x => x.row_id === rid);
    if(act === 'expand'){
      if(lgOpen.has(rid)) lgOpen.delete(rid); else lgOpen.add(rid);
      renderLedger(); return;
    }
    if(!r) return;
    if(act === 'preview'){
      window.open(`/products/${encodeURIComponent(r.pid)}/workbench.html`, '_blank');
    } else if(act === 'search_kw'){
      const kwEl = b.closest('td')?.querySelector('[data-lf="kw"]');
      const kw = (kwEl ? kwEl.value : r.kw || '').trim();
      if(!kw){ toast('请先填写搜索关键词', 'err'); return; }
      window.open('https://s.taobao.com/search?q=' + encodeURIComponent(kw), '_blank');
    } else if(act === 'copy_url'){
      const urlEl = b.closest('td')?.querySelector('[data-lf="pan_url"]');
      lgCopy((urlEl ? urlEl.value : r.pan_url || '').trim(), '已复制网盘链接');
    } else if(act === 'copy_msg'){
      const td = b.closest('td');
      const urlEl = td?.querySelector('[data-lf="pan_url"]');
      const codeEl = td?.querySelector('[data-lf="pan_code"]');
      const url = (urlEl ? urlEl.value : r.pan_url || '').trim();
      if(!url){ toast('请先填写网盘链接再复制话术', 'err'); return; }
      const mi = lgPickMsgIndex();
      const tpl = (LG.messages && LG.messages[mi]) || LG_DEFAULT_MSGS[mi % LG_DEFAULT_MSGS.length];
      const msgText = lgBuildMsg({pan_url: url, pan_code: (codeEl ? codeEl.value : r.pan_code || '').trim()}, tpl);
      const totalMsg = (LG.messages && LG.messages.length) || 1;
      lgCopy(msgText, `已复制话术（第 ${mi + 1}/${totalMsg} 条，随机轮换），直接粘贴给买家`);
    } else if(act === 'toggle_stock'){
      const p = lgCollectRowPayload(rid) || {action: 'save_item', row_id: rid};
      p.stocked = !r.stocked;
      await lgSaveRowPayload(p, true);
      toast(p.stocked ? '已标记为「已补货」（多店同货源同步生效）' : '已标记为「未补货」', 'ok');
    } else if(act === 'order_inc' || act === 'order_dec'){
      const delta = act === 'order_inc' ? 1 : -1;
      const {j} = await apiPost('/api/ledger', {action: 'bump_order', row_id: rid, delta});
      if(!j || !j.ok){ toast((j && j.error) || '更新失败', 'err'); return; }
      const idx = LG.items.findIndex(x => x.row_id === rid);
      if(idx >= 0) LG.items[idx] = Object.assign({}, LG.items[idx], j.row);
      renderLedger();
    } else if(act === 'save_row'){
      const p = lgCollectRowPayload(rid);
      if(p) await lgSaveRowPayload(p, false);
    } else if(act === 'del_row'){
      const ok = await showConfirm({
        title: '删除这条台账记录？',
        html: `只删除发货台账里的这一行，<b>不会</b>删除淘宝店铺商品，也不会删除本地商品文件。<br>如果删除后该货源没有其它店铺行，网盘与关键词记录也会一并清掉。`,
        okText: '确认删除', danger: true
      });
      if(!ok) return;
      const {j} = await apiPost('/api/ledger', {action: 'delete_item', row_id: rid});
      if(!j || !j.ok){ toast((j && j.error) || '删除失败', 'err'); return; }
      LG.items = LG.items.filter(x => x.row_id !== rid);
      lgOpen.delete(rid);
      renderLedger();
      toast('已删除台账行', 'ok');
    }
  });
}

async function init(){
  bindEvents();
  bindLedgerEvents();
  bindUpdateUI();
  const r = await apiGet('/api/settings');
  if(r.j && r.j.ok){ SETTINGS = r.j.settings; STYLES = r.j.styles || []; AI_CFG = r.j.ai || {}; QN_CATS = r.j.qn_cat_presets || []; WM_PRESETS = r.j.wm_presets || {}; WM_IMAGE_VER = r.j.wm_image_ver || 0; fillSettings(); if(r.j.health) renderHealth(r.j.health); }
  const hist = (location.hash || '').replace('#', '');
  curMod = ['collect', 'edit', 'publish', 'cleanup', 'ledger'].includes(hist) ? hist : 'collect';
  switchMod(curMod);
  await refreshProducts();
  await refreshTrash();
  checkLogin(false);
  checkQnState(false);
  checkHealth(true);
  const {j} = await apiGet('/api/job');
  if(j && j.ok){ JOB = j.job || {state: 'idle'}; }
  renderJob(); renderCollectButtons();
  setInterval(pollJob, 1600);
  setInterval(() => {
    if(JOB && JOB.wait_info && JOB._wTs){
      const el = $('#jobWaitLeft');
      if(el){
        const left = Math.max(0, (JOB._wLeft || 0) - (Date.now() - JOB._wTs) / 1000);
        el.textContent = fmtWaitLeft(left);
      }
    }
  }, 1000);
  // 登录状态自动守护：每 20 秒同步本地缓存/后端巡检结果，每 60 秒校验千牛 Cookie 有效期；
  // 切回工作台标签页时立即同步一次（后端每 10 分钟做一次淘宝无头真实检测）。
  setInterval(() => { if(!document.hidden && !tbScanTimer) checkLogin(false); }, 20000);
  setInterval(() => { if(!document.hidden) checkQnState(false); }, 60000);
  document.addEventListener('visibilitychange', () => {
    if(!document.hidden){ if(!tbScanTimer) checkLogin(false); checkQnState(false); }
  });
}
init();
