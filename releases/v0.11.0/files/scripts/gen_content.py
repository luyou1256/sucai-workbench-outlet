# -*- coding: utf-8 -*-
"""把采集到的商品信息 + 千问 VL 识别结果交给 DeepSeek 改写为自有文案（不是逐字照抄）。
换商品不用改代码：事实来自当前商品 products/<id>/data/{product,vl,hot_videos}.json。
"""
import os, sys, json, re, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai import deepseek_json
import paths

P = paths.get()
DATA = P.data

SYSTEM = "你是资深淘宝虚拟商品文案策划，擅长把同行素材信息改写成原创、合规、可读性强的商品文案。只输出 JSON。"

FORBID = '不出现“同款”“官网”“正版授权”“官方”等字样；不要出现任何明星、艺人、品牌姓名；不逐字照抄原图句子。'
LIMIT = '禁用极限词：最、第一、绝对、100%、永久、顶级、国家级、全网、唯一、秒杀、史无前例。'

# --------------------------------------------------------------------------- #
#  核心关键词（主图最醒目大字）：结合「原标题 + 主图/详情 VL 识别文字」选取
#  规则：2–6 字、必须是原标题里逐字出现的连续片段、不含年份/泛词/规格词/明星名；
#        在主图/画面文字里也出现过的候选优先（标题+画面双重印证）
# --------------------------------------------------------------------------- #
_KW_GENERIC = ('素材', '视频', '高清', '合集', '模板', '打包', '系列', '素材包', '背景', '背景视频', '背景素材',
               '舞台背景', '舞台素材', '歌曲', '配乐', '伴奏', '字幕', '原唱', '演出', '晚会', '舞台', '大屏',
               'ktv', 'psd', 'led', 'mv', 'mp3', 'mp4', '自动发货', '网盘', '版本', '可选', '音乐', '舞蹈',
               '预览', '成品', '效果', '无水印', '完整版', '高清版', '素材下载', '视频素材', '舞台演出')


def _kw_norm(s):
    return re.sub(r'[^0-9a-z\u4e00-\u9fff]+', '', str(s or '').lower())


def vl_main_texts(Px=None):
    """VL 识别出的主图文字（优先主图 main_*，其次全部），用于关键词双重印证。"""
    Px = Px or P
    fp = Px.data_path('vl.json')
    if not os.path.exists(fp):
        return []
    try:
        vl = json.load(open(fp, encoding='utf-8'))
    except Exception:
        return []
    out = []
    for k in sorted(vl):
        if not str(k).startswith('main_'):
            continue
        e = vl[k] or {}
        out += [str(x).strip() for x in (e.get('all_text') or []) if str(x).strip()]
    return out


def keyword_pool(title, texts=()):
    """从原标题切 2–6 字候选并打分：出现在画面文字 +6、标题开头 +5、长度 3–4 优先、泛词/规格词扣分。"""
    title = str(title or '')
    nt = _kw_norm(title)
    vb = _kw_norm(' '.join(str(x) for x in (texts or [])))
    segs = [x for x in re.split(r'[\s\W_]+', title) if x]
    best = {}

    def add(w, bonus=0):
        w = str(w or '').strip()
        if not (2 <= len(w) <= 6):
            return
        if re.fullmatch(r'[\d\W_]+', w) or re.search(r'20\d{2}', w):
            return
        lw = w.lower()
        if lw in _KW_GENERIC or w in _KW_GENERIC:
            return
        nw = _kw_norm(w)
        if not nw or nw not in nt:
            return
        sc = bonus
        sc += {2: 1, 3: 2, 4: 3, 5: 1, 6: 0}.get(len(w), 0)
        in_vl = bool(vb) and nw in vb
        if in_vl:
            sc += 6
        pos = nt.find(nw)
        if pos == 0:
            sc += 5
        elif 0 < pos <= 4:
            sc += 3
        elif pos > 0:
            sc += 1
        if re.fullmatch(r'[a-z0-9]+', lw):
            sc -= 2
        if len(w) > 2 and w[-2:] in _KW_GENERIC:
            sc -= 2
        prev = best.get(lw)
        if prev is None or sc > prev[0]:
            best[lw] = (sc, w, in_vl)

    for seg in segs:
        L = len(seg)
        for i in range(L):
            for ln in (2, 3, 4, 5, 6):
                if i + ln <= L:
                    add(seg[i:i + ln], bonus=(1 if i == 0 else 0))
    arr = sorted(best.values(), key=lambda x: (-x[0], -len(x[1]), x[1]))
    return [{'word': w, 'score': sc, 'in_vl': bool(in_vl)} for sc, w, in_vl in arr[:14]]


def _kw_valid(w, title):
    w = str(w or '').strip()
    if not (2 <= len(w) <= 6):
        return False
    if re.search(r'20\d{2}', w) or re.fullmatch(r'[\d\W_]+', w):
        return False
    if w.lower() in _KW_GENERIC or w in _KW_GENERIC:
        return False
    nw = _kw_norm(w)
    return bool(nw) and nw in _kw_norm(title)


def _pick_keyword(data, title, pool):
    """模型给的 core_keyword → 模型备选 → 候选池最高分（画面文字印证优先）→ 兜底。"""
    title = str(title or '')
    cand = []
    for src in (str((data or {}).get('core_keyword') or ''),):
        if src.strip():
            cand.append(src.strip())
    for c in (data or {}).get('keyword_candidates') or []:
        if isinstance(c, dict) and str(c.get('word') or '').strip():
            cand.append(str(c['word']).strip())
        elif isinstance(c, str) and c.strip():
            cand.append(c.strip())
    for w in cand:
        if _kw_valid(w, title):
            return w
        # 模输出带「《》」/空格也能容忍
        w2 = _kw_norm(w)
        if _kw_valid(w2, title):
            return w2
    for c in pool or []:
        if _kw_valid(c.get('word'), title):
            return c['word']
    # 最后兜底：原标题第一段 2–4 字
    segs = [x for x in re.split(r'[\s\W_]+', title) if x and not re.fullmatch(r'[\d\W_]+', x) and not re.search(r'20\d{2}', x)]
    for seg in segs:
        if len(seg) >= 2:
            return seg[:4]
    return '精选好物'


def _norm_kw_cands(data, title, pool):
    out = []
    seen = set()
    for c in ((data or {}).get('keyword_candidates') or []):
        if isinstance(c, dict):
            w, r = str(c.get('word') or '').strip(), str(c.get('reason') or '').strip()
        elif isinstance(c, str):
            w, r = str(c).strip(), ''
        else:
            continue
        if not w or w in seen:
            continue
        seen.add(w)
        out.append({'word': w, 'reason': r[:60]})
        if len(out) >= 4:
            break
    for c in (pool or []):
        if c['word'] not in seen and _kw_valid(c['word'], title):
            out.append({'word': c['word'], 'reason': '标题候选（%s）' % ('主图文字出现' if c.get('in_vl') else '标题切分')})
            seen.add(c['word'])
        if len(out) >= 6:
            break
    return out


def build_facts(P=None):
    """product.json + vl.json + hot_videos.json → 给 DeepSeek 的事实材料（文本）。"""
    P = P or globals()['P']
    product = json.load(open(P.data_path('product.json'), encoding='utf-8'))
    vl_path = P.data_path('vl.json')
    vl = json.load(open(vl_path, encoding='utf-8')) if os.path.exists(vl_path) else {}
    hv_path = P.data_path('hot_videos.json')
    hv = json.load(open(hv_path, encoding='utf-8')).get('videos', []) if os.path.exists(hv_path) else []

    out = ['【原商品信息（仅作事实参考，禁止照抄原句）】']
    out.append(f"标题：{product.get('title', '')}")
    out.append(f"价格：{product.get('price', '')} 元" + (f"｜销量：{product.get('sales')}" if product.get('sales') else ''))
    if product.get('shop'):
        out.append(f"店铺名：{product['shop']}（只作参考，绝不要写进文案）")
    mv = product.get('main_video') or {}
    if mv.get('duration_sec') or mv.get('dimension'):
        out.append(f"主图视频：{mv.get('dimension') or '视频'}，时长 {mv.get('duration_sec') or '?'} 秒")
    details = product.get('details') or []
    n_hot = sum(1 for d in details for h in (d.get('hot_areas') or []) if h.get('type') == 'video')
    out.append(f"统计：主图 {len(product.get('main_images') or [])} 张，详情图 {len(details)} 张，详情页试看视频 {n_hot} 个")

    def _tx(e, n=14):
        t = [str(x).strip() for x in (e.get('all_text') or []) if str(x).strip()]
        return ' / '.join(t[:n])

    mains = sorted(k for k in vl if k.startswith('main_'))
    if mains:
        out.append('主图文字：')
        for k in mains[:8]:
            e = vl[k] or {}
            wm = e.get('watermark') or {}
            s = _tx(e, 10) or '（无可读文字）'
            if wm.get('has'):
                s += f" [注意：检出疑似水印/店铺名：{wm.get('text', '')}]"
            out.append(f'- {k}：{s}')
    dets = sorted(k for k in vl if k.startswith('detail_'))
    if dets:
        out.append('详情图文字（按详情顺序，已截断）：')
        for k in dets[:30]:
            e = vl[k] or {}
            s = _tx(e, 12)
            if not s:
                continue
            wm = e.get('watermark') or {}
            if wm.get('has'):
                s += f" [注意：检出疑似水印/店铺名：{wm.get('text', '')}]"
            out.append(f'- {k}：{s}')
    # VL 抽出来的结构化规格（分辨率/时长/格式/数量/文件列表/适用场景）
    info = {}
    for k in sorted(vl):
        it = (vl[k] or {}).get('info') or {}
        for kk, vv in it.items():
            if vv and vv not in ('', [], None):
                info.setdefault(kk, [])
                if vv not in info[kk]:
                    info[kk].append(vv)
    if info:
        out.append('画面里出现的规格信息（可能有出入，按多数一致的写）：')
        for kk, vv in info.items():
            out.append(f'- {kk}：' + json.dumps(vv, ensure_ascii=False)[:300])
    # 详情页版本名/画面名（VL 的 role 字段）
    roles = []
    for k in sorted(vl):
        r = (vl[k] or {}).get('role')
        if r and r not in roles:
            roles.append(r)
    if roles:
        out.append('各图在详情里的角色：' + '、'.join(map(str, roles[:20])))
    hv_txt = [f"{v.get('file', '').split('/')[-1]}({v.get('size', 0) // 1048576}MB)" for v in hv[:12]]
    if hv_txt:
        out.append('已下载的试看视频文件：' + '、'.join(hv_txt))
    return '\n'.join(out)


def build_prompt(facts, pool=None):
    pool_txt = ""
    if pool:
        lines = []
        for i, c in enumerate(pool[:10], 1):
            lines.append(f"{i}. {c['word']}（{c['score']}分{' · 主图文字出现 ✔' if c.get('in_vl') else ''}）")
        pool_txt = "\n【关键词候选池（从原标题切分并打分，仅供参考；✔ 表示该词在主图/画面识别文字里也出现过）】\n" + "\n".join(lines) + "\n"
    return f"""{facts}{pool_txt}

请基于以上事实，为我们的新链接生成一套原创文案。要求：
1. {FORBID}
2. {LIMIT}
3. 标题 3 个候选（淘宝标题上限 60 字节，按 GBK 口径汉字 2 字节、英文/数字 1 字节）：
   - 每条必须尽量凑满 60 字节，目标 58–60 字节（29–30 个汉字）；低于 56 字节视为不合格，过长的会被截断。
   - 以原商品标题里最核心的 3–5 个搜索词为主体（商品/内容是什么、规格），再适当补充与本商品真实相关的关联词/长尾词把长度凑满：用途场景、适用人群、同义近义词、版本数/时长/分辨率/格式、交付方式（自动发货、网盘）等。
   - 关联词必须真实相关、读起来像真人写的标题：不硬塞无关词，不重复堆砌同一个词，不堆标点/符号，不出现店铺名、品牌名、明星名与违禁词。
   - 3 个候选角度错开（如：核心词+用途、核心词+规格、核心词+场景/人群），reason 说明关键词组合思路。
4. 其余文案必须按 VL 识别出的真实内容写；VL 没有提到的信息（版本数、时长、分辨率、文件数）不要编造，宁可不写或写宽泛表述（如「多版本合集」「高清画质」）。
5. 模板是固定版式，字数必须严格控制（超长会压字/溢出，系统会直接丢弃超长字段）：
   - subtitle 副标题：6–10 字；hero_desc：14–20 字。
   - **core_keyword 核心关键词（主图最醒目的大字，最重要）**：2–6 个字，必须是买家搜索时最可能输入的主体词/专名（例：标题「天地龙鳞 配乐字幕伴奏版…」→「天地龙鳞」；标题「刘德华恭喜发财歌曲伴奏2026…」→「恭喜发财」）。规则：① 必须逐字出现在【原标题】里（可忽略空格），是原标题的连续片段，不许自己造词或拼接不相邻的两段（不能把「天地龙鳞」拆/拼成「龙鳞配乐」）；② 不要带年份/规格/泛词（素材、视频、高清、模板、合集、伴奏、配乐、字幕、舞台、LED、PSD、KTV、版本、网盘等）；③ 不得含明星、艺人、品牌名；④ 优先选候选池里分数高、且在主图/画面文字里也出现（✔）的词；⑤ 宁可选 2–3 字短词（如「恭喜发财」是 4 字，按实际来），不要为了凑 4 字加字。
   - hero_title 格式「4 位年份 + 空格 + core_keyword」（如「2026 天地龙鳞」），年份只作辅助信息、视觉上次于核心词。
   - selling_points：4–6 个，每个 6–12 字。
   - versions：3–4 个（最多 4 个），name 不超过 6 字，desc 不超过 16 字，tag 不超过 4 字；按详情里真实出现的版本/款式写，没有就按规格/内容写 2–3 个。
   - scenes：4–6 个，每个 4–8 字；delivery：4 条，每条 12–18 字；notices：3–4 条，每条 12–22 字；faq：3–4 条，q 不超过 16 字，a 不超过 38 字。
   - stats 正好 4 项，依次是：版本/套数、文件/视频数、单条时长、清晰度：value 要短（时长统一写成 3:24 这种 m:ss 格式），unit 不超过 2 字（套/个/款/分钟等，时长和清晰度这一项 unit 留空），label 不超过 8 字。
6. 文案语气专业克制、不夸大，符合淘宝虚拟商品（自动发货、网盘交付、虚拟商品不退换、不提供软件教学）的合规表达。
7. 输出 JSON 结构（字段名不要改，除 hero_title 外字符串里不要换行符）：
{{
 "core_keyword": "2–6字核心关键词",
 "keyword_reason": "为什么选它（结合标题与主图文字，30字内）",
 "keyword_candidates": [{{"word": "备选核心词", "reason": "一句话理由"}}],
 "title_candidates": [{{"title": "...", "reason": "..."}}, {{"title": "...", "reason": "..."}}, {{"title": "...", "reason": "..."}}],
 "title_recommended": 0,
 "subtitle": "副标题，6–10字",
 "hero_title": "2026 四字核心词",
 "hero_desc": "主图一句话说明，14–20字",
 "selling_points": ["4–6 个短卖点，每个 6–12 字"],
 "stats": [{{"value": "6", "unit": "套", "label": "版本合集"}}, {{"value": "10", "unit": "个", "label": "高清文件"}}, {{"value": "3:24", "unit": "", "label": "单条时长"}}, {{"value": "1080P", "unit": "", "label": "高清画质"}}],
 "versions": [{{"name": "...", "desc": "...", "tag": "..."}}, ... 3–4 个],
 "scenes": ["4–6 个使用场景，每个 4–8 字"],
 "delivery": ["4 条发货/售后说明，每条 12–18 字"],
 "notices": ["3–4 条购买须知，每条 12–22 字"],
 "faq": [{{"q": "...", "a": "..."}}, ... 3–4 条],
 "rewrite_notes": ["说明你改写了哪些点、规避了哪些风险词"]
}}
"""


def _clip(s, n):
    s = str(s or '').strip()
    return s if len(s) <= n else s[:n]


# 标题长度：淘宝上限 60 字节（GBK 口径：汉字/全角 2 字节，ASCII 1 字节）；目标 58–60，下限 56
TITLE_MIN, TITLE_MAX = 56, 60
_TITLE_RULE = ('每条标题目标 58–60 字节（淘宝口径：汉字 2 字节、英文/数字 1 字节，即 29–30 个汉字），'
               f'并尽量凑满 60 字节；低于 {TITLE_MIN} 字节或超过 {TITLE_MAX} 字节都不合格')


def title_bytes(s):
    return sum(1 if ord(ch) <= 0x7f else 2 for ch in str(s or '').strip())


def _fill_titles(facts, cands, product, rounds=2):
    """太短(<56)或超长(>60)的标题交回模型改写：保留原角度，补关联词凑到 58–60 字节。"""
    product = product or {}
    for _ in range(rounds):
        bad = [(i, c) for i, c in enumerate(cands)
               if not (TITLE_MIN <= title_bytes(c.get('title')) <= TITLE_MAX)]
        if not bad:
            break
        listing = '\n'.join(
            f"- 第{k+1}条（当前 {title_bytes(c.get('title'))} 字节 / {len(str(c.get('title') or ''))} 字）：{c.get('title')}"
            for k, (_, c) in enumerate(bad))
        user = f"""{facts}

【原标题】{product.get('title', '')}

下面这些淘宝标题候选长度不合规（{_TITLE_RULE}）：
{listing}

请逐条改写：
1. {FORBID}
2. {LIMIT}
3. 保留每条原有的核心词和角度：太短的补充与本商品真实相关的关联词/长尾词，把长度凑到 58–60 字节——可从用途场景、适用人群、同义近义词、版本数/时长/分辨率/格式、交付方式（自动发货、网盘）里选；太长的删减到 60 字节以内。关联词要真实相关、读起来通顺，不重复堆砌同一个词，不堆标点/符号，不出现店铺名、品牌、明星名。
4. 只输出 JSON：{{"titles": ["第1条改写后的标题", ...]}}，顺序与上面列出的一致，共 {len(bad)} 条，不要附加说明或字节数标注。"""
        try:
            d = deepseek_json(SYSTEM, user, temperature=0.5)
        except Exception as e:
            print('  标题长度修正调用失败:', e)
            break
        arr = d.get('titles') if isinstance(d.get('titles'), list) else []
        changed = 0
        for (i, c), nt in zip(bad, arr):
            nt = str(nt or '').strip()
            if not nt:
                continue
            ob, nb = title_bytes(c.get('title')), title_bytes(nt)
            if nb > TITLE_MAX:
                continue
            if ob < TITLE_MIN and nb < ob:
                continue   # 补字反而更短，不接受
            c['title'] = nt
            changed += 1
        if not changed:
            break
    return cands


def _finalize_titles(facts, cands, product):
    cands = _fill_titles(facts, [c for c in (cands or []) if isinstance(c, dict)], product)
    fixed = []
    for c in cands:
        t = str(c.get('title', '')).strip()
        b = title_bytes(t)
        c['title'] = t
        c['bytes'] = b
        c['valid'] = b <= TITLE_MAX
        fixed.append(c)
    return fixed


def _fresh_titles(facts, product, avoid=None):
    avoid_txt = ''
    if avoid:
        avoid_txt = '\n【不要与这些已有标题重复】' + ' / '.join(avoid)
    user = f"""{facts}

【原标题】{product.get('title', '')}

请为我们的新链接写 3 个淘宝搜索标题候选（原创，不照抄原标题）。要求：
1. {FORBID}
2. {LIMIT}
3. {_TITLE_RULE}。
4. 以原商品标题里最核心的 3–5 个搜索词为主体，再适当补充与本商品真实相关的关联词/长尾词把长度凑满：用途场景、适用人群、同义近义词、版本数/时长/分辨率/格式、交付方式（自动发货、网盘）等；关联词要真实相关、通顺可读，不重复堆砌同一个词，不堆标点/符号，不出现店铺名、品牌、明星名。{avoid_txt}
5. 3 个候选角度错开（如：核心词+用途、核心词+规格、核心词+场景/人群），reason 说明关键词组合思路。
6. 只输出 JSON：{{"title_candidates": [{{"title": "...", "reason": "..."}}, ... 共 3 条]}}"""
    d = deepseek_json(SYSTEM, user, temperature=0.7)
    out = []
    for c in (d.get('title_candidates') or [])[:3]:
        if isinstance(c, dict) and str(c.get('title') or '').strip():
            out.append({'title': str(c['title']).strip(), 'reason': str(c.get('reason') or '').strip()})
    return out


def regenerate_titles():
    """只重写标题候选（不动其他文案）：给已有商品把标题加长、补关联词。"""
    facts = build_facts(P)
    product = json.load(open(P.data_path('product.json'), encoding='utf-8'))
    cp = P.data_path('content.json')
    content = json.load(open(cp, encoding='utf-8'))
    old = [str(t.get('title') or '').strip() for t in content.get('title_candidates') or []]
    cands = _fresh_titles(facts, product, avoid=old)
    if not cands:
        print('标题生成失败（模型未返回）')
        return content
    fixed = _finalize_titles(facts, cands, product)
    content['title_candidates'] = fixed
    content['title_recommended'] = min(int(content.get('title_recommended') or 0), len(fixed) - 1)
    json.dump(content, open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    tp = P.data_path('titles.json')
    if os.path.exists(tp):
        os.replace(tp, P.data_path('titles.json.bak'))
        print('注意：已有 titles.json（人工改过的标题）已改名为 titles.json.bak，不再覆盖新标题')
    print(f"[{P.pid}] 标题已重写：")
    for c in fixed:
        flag = '' if TITLE_MIN <= c['bytes'] <= TITLE_MAX else ' ⚠偏短/超长'
        print(f"  [{c['bytes']}字节] {c['title']}{flag}")
    return content


_GENERIC_TAIL = ('舞台背景', '背景视频', '舞台素材', '视频素材', '歌曲', '素材', '视频', '高清', '合集', '模板', '系列', '打包')


def _norm_content(data, product=None, pool=None):
    """把 DeepSeek 输出卡到模板能承载的字数内（超长会直接截断），返回改动记录。"""
    notes = []
    year = ''
    m = re.search(r'(20\d{2})', str(data.get('hero_title') or '') + str(data.get('subtitle') or '')) \
        or re.search(r'(20\d{2})', str((product or {}).get('title') or ''))
    year = m.group(1) if m else time.strftime('%Y')
    title = str((product or {}).get('title') or '')
    kw = _pick_keyword(data, title, pool or [])
    data['core_keyword'] = kw
    hy = str(data.get('hero_title') or '').strip()
    data['keyword_reason'] = _clip(data.get('keyword_reason'), 60)
    data['keyword_candidates'] = _norm_kw_cands(data, title, pool or [])
    ht_new = f'{year} {kw}'
    if ht_new != hy:
        notes.append(f'hero_title: {hy!r} -> {ht_new!r}')
    data['hero_title'] = ht_new
    core = kw

    data['subtitle'] = _clip(data.get('subtitle'), 10) or core
    data['hero_desc'] = _clip(data.get('hero_desc'), 20)

    sp = [_clip(x, 12) for x in (data.get('selling_points') or []) if str(x).strip()][:6]
    data['selling_points'] = sp

    vers = []
    for v in (data.get('versions') or [])[:4]:
        if not isinstance(v, dict):
            continue
        nm = _clip(v.get('name'), 6)
        if not nm:
            continue
        vers.append({'name': nm, 'desc': _clip(v.get('desc'), 16), 'tag': _clip(v.get('tag'), 4)})
    data['versions'] = vers

    data['scenes'] = [_clip(x, 8) for x in (data.get('scenes') or []) if str(x).strip()][:6]
    data['delivery'] = [_clip(x, 18) for x in (data.get('delivery') or []) if str(x).strip()][:4]
    data['notices'] = [_clip(x, 22) for x in (data.get('notices') or []) if str(x).strip()][:4]
    faq = []
    for q in (data.get('faq') or [])[:4]:
        if isinstance(q, dict) and str(q.get('q')).strip():
            faq.append({'q': _clip(q.get('q'), 16), 'a': _clip(q.get('a'), 38)})
    data['faq'] = faq
    _pad_stats(data, product or {})
    # 时长统一 m:ss
    st = data['stats']
    d0, d1 = str(st[2].get('value') or ''), str(st[2].get('unit') or '')
    mm = re.search(r'(\d+)\D{0,2}分\D{0,2}(\d+)', d0 + d1) or re.search(r'(\d+):(\d{2})', d0)
    if mm and ':' not in d0:
        st[2]['value'], st[2]['unit'] = f'{int(mm.group(1))}:{int(mm.group(2)):02d}', ''
    for s in st:
        s['value'] = _clip(s.get('value'), 8)
        s['unit'] = _clip(s.get('unit'), 3)
        s['label'] = _clip(s.get('label'), 8)
    return notes


def _pad_stats(data, product):
    """stats 不足 4 项时用已有文案/商品数据补位（dyn() 依赖 4 个位置）。"""
    st = data.get('stats') or []
    st = [s for s in st if isinstance(s, dict) and s.get('value')][:4]
    defaults = [{'value': str(len(data.get('versions') or []) or ''), 'unit': '套', 'label': '版本合集'},
                {'value': '', 'unit': '个', 'label': '视频文件'},
                {'value': '', 'unit': '', 'label': '单条时长'},
                {'value': '', 'unit': '', 'label': '画质'}]
    while len(st) < 4:
        d = defaults[len(st)]
        # 已有文案里同一位置缺就留空字符串占位（dyn() 会退回默认）
        st.append(d)
    data['stats'] = st


def main():
    facts = build_facts(P)
    product = json.load(open(P.data_path('product.json'), encoding='utf-8'))
    pool = keyword_pool(product.get('title') or '', vl_main_texts(P))
    print('--- 给 DeepSeek 的事实材料（前 600 字）---')
    print(facts[:600])
    data = deepseek_json(SYSTEM, build_prompt(facts, pool), temperature=0.7)
    notes = _norm_content(data, product, pool=pool)
    print('核心关键词:', data.get('core_keyword'), '| 候选池前 3:', [c['word'] for c in pool[:3]])
    if notes:
        print('字数收敛:', '；'.join(notes[:6]))
    # 标题长度：尽量凑满 60 字节（目标 58–60，≥56），太短的自动补关联词
    fixed = _finalize_titles(facts, data.get('title_candidates') or [], product)
    data['title_candidates'] = fixed
    json.dump(data, open(P.data_path('content.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    bad = [c['bytes'] for c in fixed if c['bytes'] > TITLE_MAX]
    short = [c['bytes'] for c in fixed if c['bytes'] < TITLE_MIN]
    print(f"[{P.pid}] content.json <- {len(fixed)} 个标题候选，字节数 {[c['bytes'] for c in fixed]}"
          + (f"；{len(bad)} 个超 60 字节请在工作台改" if bad else '')
          + (f"；{len(short)} 个仍不足 56 字节（可提关联词）" if short else ''))
    print('下一步：python scripts/gen_tpl.py  （按新商品生成模板文案 data/tpl.json）')
    print('换商品已有独立目录，不用手动清 texts/titles/preview；本商品里人工改过的值只在 products/%s/data/' % P.pid)
    return data


def _keyword_only_prompt(title, texts, pool):
    NL = chr(10)
    lines = []
    for i, c in enumerate(pool[:12], 1):
        mark = ' · 主图文字出现 ✔' if c.get('in_vl') else ''
        lines.append('%d. %s（%s分%s）' % (i, c['word'], c['score'], mark))
    ttxt = ' / '.join([str(x) for x in (texts or [])][:24]) or '（无）'
    return (
        '【原标题】' + str(title or '') + NL
        + '【主图/画面识别文字】' + ttxt + NL + NL
        + '【关键词候选池（从原标题切分并打分，仅供参考）】' + NL + (NL.join(lines)) + NL + NL
        + '请选出 1 个 core_keyword（主图最醒目的大字，最重要）：' + NL
        + '- 2–6 个字，是买家搜索最可能输入的主体词/专名；必须逐字出现在原标题里，是原标题的连续片段，不许造词或拼接不相邻的两段（不能把「天地龙鳞」拆/拼成「龙鳞配乐」）；' + NL
        + '- 不要带年份/规格/泛词（素材、视频、高清、模板、合集、伴奏、配乐、字幕、舞台、LED、PSD、KTV、版本、网盘等）；不得含明星、艺人、品牌名；' + NL
        + '- 优先候选池里分数高、且在主图/画面文字里也出现（✔）的词；宁短勿凑字。' + NL
        + '只输出 JSON：{"core_keyword": "...", "keyword_reason": "30字内", "keyword_candidates": [{"word": "...", "reason": "一句话"}]}'
    )


def _clean_old_core(Px, old_core, new_core):
    """重算关键词后，清掉 tpl.json / texts.json 里写死旧核心词的主图/详情封面覆盖键（回退到动态默认）。"""
    oc = re.sub(r'\s+', '', str(old_core or ''))
    if not oc or oc == str(new_core or '') or len(oc) < 2:
        return []
    pats = set()
    if len(oc) >= 3:
        for i in range(len(oc) - 1):
            g = oc[i:i + 2]
            if g in _KW_GENERIC or g.lower() in _KW_GENERIC:
                continue
            pats.add(g)
    else:
        pats.add(oc)
    pats.add(oc)
    cleaned = []
    for fname in ('tpl.json', 'texts.json'):
        fp = Px.data_path(fname)
        if not os.path.exists(fp):
            continue
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        hit = False
        for k in list(d.keys()):
            if not (str(k).startswith('main01.') or str(k).startswith('dhero.')):
                continue
            blob = json.dumps(d[k], ensure_ascii=False)
            if any(pt in blob for pt in pats):
                del d[k]
                cleaned.append(fname + ':' + str(k))
                hit = True
        if hit:
            json.dump(d, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return cleaned


def set_keyword(pid, kw, reason='人工修改'):
    """人工指定核心关键词（工作台「核心关键词」字段保存时调用）。写 content.json 并清理写死旧词的主图覆盖。"""
    Px = paths.get(pid, must_exist=True) if pid else P
    kw = re.sub(r'\s+', '', str(kw or ''))
    if len(kw) < 1 or len(kw) > 8:
        raise ValueError('核心关键词需为 1–8 个字')
    cp = Px.data_path('content.json')
    content = json.load(open(cp, encoding='utf-8'))
    old_core = str(content.get('core_keyword') or '').strip() or re.sub(r'20\d{2}', '', str(content.get('hero_title') or '')).strip()
    year = ''
    try:
        product = json.load(open(Px.data_path('product.json'), encoding='utf-8'))
    except Exception:
        product = {}
    m = (re.search(r'(20\d{2})', str(product.get('title') or ''))
         or re.search(r'(20\d{2})', str(content.get('hero_title') or ''))
         or re.search(r'(20\d{2})', json.dumps(content, ensure_ascii=False)))
    year = m.group(1) if m else time.strftime('%Y')
    content['core_keyword'] = kw
    content['keyword_reason'] = reason
    content['hero_title'] = '%s %s' % (year, kw)
    json.dump(content, open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    cleaned = _clean_old_core(Px, old_core, kw)
    return {'ok': True, 'core_keyword': kw, 'old_core': old_core, 'cleaned': cleaned}


def recalc_keyword(pid=None, verbose=True):
    """对单个商品重算核心关键词（标题 + 主图/详情 VL 文字 → DeepSeek 选词 → 校验/兜底）。
    写 content.json（core_keyword / keyword_reason / keyword_candidates / hero_title），
    清理 tpl.json、texts.json 里写死旧词的覆盖键。返回 dict。"""
    Px = paths.get(pid, must_exist=True) if pid else P
    product = json.load(open(Px.data_path('product.json'), encoding='utf-8'))
    title = str(product.get('title') or '')
    cp = Px.data_path('content.json')
    content = json.load(open(cp, encoding='utf-8'))
    old_core = re.sub(r'20\d{2}', '', str(content.get('hero_title') or '')).strip()
    texts = vl_main_texts(Px)
    pool = keyword_pool(title, texts)
    d = {}
    err = ''
    try:
        d = deepseek_json(SYSTEM, _keyword_only_prompt(title, texts, pool), temperature=0.2)
    except Exception as e:
        err = str(e)[:80]
    kw = _pick_keyword(d, title, pool)
    reason = _clip(d.get('keyword_reason') or ('' if d else '规则兜底（AI 未返回）'), 60)
    cands = _norm_kw_cands(d, title, pool)
    year = ''
    m = re.search(r'(20\d{2})', title) or re.search(r'(20\d{2})', str(content.get('hero_title') or ''))
    year = m.group(1) if m else time.strftime('%Y')
    content['core_keyword'] = kw
    content['keyword_reason'] = reason
    content['keyword_candidates'] = cands
    content['hero_title'] = '%s %s' % (year, kw)
    json.dump(content, open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    cleaned = _clean_old_core(Px, old_core, kw)
    res = {'pid': Px.pid, 'ok': True, 'title': title, 'core_keyword': kw, 'old_core': old_core,
           'reason': reason, 'candidates': cands, 'cleaned': cleaned,
           'pool': [{'word': c['word'], 'score': c['score'], 'in_vl': c['in_vl']} for c in pool[:8]],
           'ai_error': err}
    if verbose:
        print('[%s] 核心关键词：%s（旧：%s）| %s' % (Px.pid, kw, old_core or '-', reason))
        print('  候选池前 5:', ['%s(%s%s)' % (c['word'], c['score'], '✔' if c['in_vl'] else '') for c in pool[:5]])
        if cleaned:
            print('  已清理旧词覆盖:', ', '.join(cleaned[:10]))
        if err:
            print('  AI 失败，走规则兜底:', err)
    return res


if __name__ == '__main__':
    _argv = sys.argv[1:]
    if '--titles-only' in _argv:
        regenerate_titles()
    elif '--keyword' in _argv:
        _i = _argv.index('--keyword')
        _arg = _argv[_i + 1] if _i + 1 < len(_argv) and not _argv[_i + 1].startswith('--') else None
        recalc_keyword(_arg)
    elif '--keyword-all' in _argv:
        for _pid in paths.list_products():
            try:
                recalc_keyword(_pid)
            except Exception as _e:
                print('[%s] 失败：%s' % (_pid, _e))
    else:
        main()
