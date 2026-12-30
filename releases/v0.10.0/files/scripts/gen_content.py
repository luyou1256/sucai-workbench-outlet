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


def build_prompt(facts):
    return f"""{facts}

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
   - subtitle 副标题：6–10 字；hero_title 主视觉大标题：格式「4 位年份 + 空格 + 核心词」，核心词必须刚好 4 个字（如「2026 智能模板」），核心词不要带「素材/视频/高清」等泛词；hero_desc：14–20 字。
   - selling_points：4–6 个，每个 6–12 字。
   - versions：3–4 个（最多 4 个），name 不超过 6 字，desc 不超过 16 字，tag 不超过 4 字；按详情里真实出现的版本/款式写，没有就按规格/内容写 2–3 个。
   - scenes：4–6 个，每个 4–8 字；delivery：4 条，每条 12–18 字；notices：3–4 条，每条 12–22 字；faq：3–4 条，q 不超过 16 字，a 不超过 38 字。
   - stats 正好 4 项，依次是：版本/套数、文件/视频数、单条时长、清晰度：value 要短（时长统一写成 3:24 这种 m:ss 格式），unit 不超过 2 字（套/个/款/分钟等，时长和清晰度这一项 unit 留空），label 不超过 8 字。
6. 文案语气专业克制、不夸大，符合淘宝虚拟商品（自动发货、网盘交付、虚拟商品不退换、不提供软件教学）的合规表达。
7. 输出 JSON 结构（字段名不要改，除 hero_title 外字符串里不要换行符）：
{{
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


def _norm_content(data, product=None):
    """把 DeepSeek 输出卡到模板能承载的字数内（超长会直接截断），返回改动记录。"""
    notes = []
    year = ''
    m = re.search(r'(20\d{2})', str(data.get('hero_title') or '') + str(data.get('subtitle') or '')) \
        or re.search(r'(20\d{2})', str((product or {}).get('title') or ''))
    year = m.group(1) if m else time.strftime('%Y')
    ht = str(data.get('hero_title') or '').strip()
    core = re.sub(r'20\d{2}', '', ht).strip()
    core = re.sub(r'\s+', '', core)
    if len(core) > 4:
        for w in _GENERIC_TAIL:
            if core.endswith(w) and len(core) - len(w) >= 2:
                core = core[:-len(w)]
                if len(core) <= 4:
                    break
    if len(core) > 4:
        core = core[:4]
    if not core:
        core = '精选好物'
    ht_new = f'{year} {core}'
    if ht_new != ht:
        notes.append(f'hero_title: {ht!r} -> {ht_new!r}')
    data['hero_title'] = ht_new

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
    print('--- 给 DeepSeek 的事实材料（前 600 字）---')
    print(facts[:600])
    data = deepseek_json(SYSTEM, build_prompt(facts), temperature=0.7)
    product = json.load(open(P.data_path('product.json'), encoding='utf-8'))
    notes = _norm_content(data, product)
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


if __name__ == '__main__':
    if '--titles-only' in sys.argv:
        regenerate_titles()
    else:
        main()
