# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 第二环节：命盘判断（参考实现）

输入：四柱八字字符串，如 "庚辰 甲申 丙寅 壬辰"（年 月 日 时）
输出：格局分支（化气 / 从格 / 从儿 / 专旺 / 调候 / 扶抑）、日主强弱、
      一个用神 + 喜神 + 忌神（五行字），以及每一步走了哪条规则（供报告叙事）

依据：单一学派——任铁樵《滴天髓阐微》。每条规则的出处见《需求引擎规范》规则出处表；
      代码注释中【任】标示对应的任注篇章或命例编号（命例编号为语料仓库抽取序号）。

判断顺序（模拟命理先生）：
  ① 理清干支关系（合、会、冲，哪些字被合化、被冲伤）
  ② 化气 → 从格 → 从儿 → 专旺/从旺 → 调候 → 扶抑（先看特殊格局，不成则按常法）
  ③ 扶抑：任式计分判强弱（只分强、弱两档）
  ④ 病药取用神
"""
import math

# ======================== 基础表 ========================
GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
GE = {g: "木木火火土土金金水水"[i] for i, g in enumerate(GAN)}            # 天干五行
ZE = {z: "水土木木土火火土金金土水"[i] for i, z in enumerate(ZHI)}        # 地支本气五行
CANG = {'子': ['癸'], '丑': ['己', '辛', '癸'], '寅': ['甲', '丙', '戊'], '卯': ['乙'],   # 地支藏干：本气、中气、余气
        '辰': ['戊', '癸', '乙'], '巳': ['丙', '庚', '戊'], '午': ['丁', '己'], '未': ['己', '乙', '丁'],
        '申': ['庚', '壬', '戊'], '酉': ['辛'], '戌': ['戊', '丁', '辛'], '亥': ['壬', '甲']}
SHENG = {'木': '火', '火': '土', '土': '金', '金': '水', '水': '木'}            # 我生
KE = {'木': '土', '土': '水', '水': '火', '火': '金', '金': '木'}               # 我克
SHENG_BY = {v: k for k, v in SHENG.items()}                                   # 生我
KE_BY = {v: k for k, v in KE.items()}                                         # 克我
CHONG = [set('子午'), set('丑未'), set('寅申'), set('卯酉'), set('辰戌'), set('巳亥')]
LIUHE = {frozenset('子丑'): '土', frozenset('寅亥'): '木', frozenset('卯戌'): '火',
         frozenset('辰酉'): '金', frozenset('巳申'): '水', frozenset('午未'): '火'}
SANHE = {'水': '申子辰', '木': '亥卯未', '火': '寅午戌', '金': '巳酉丑'}
SANHUI = {'木': '寅卯辰', '火': '巳午未', '金': '申酉戌', '水': '亥子丑'}
GANHE = {frozenset('甲己'): '土', frozenset('乙庚'): '金', frozenset('丙辛'): '水',
         frozenset('丁壬'): '木', frozenset('戊癸'): '火'}
WANGZHI = '子卯午酉'
ZAO = '巳午未戌'                                                              # 燥土所在
ROLES = ('比劫', '印', '食伤', '财', '官杀')


def rel(dm, e):
    """五行 e 对日主五行 dm 而言是哪一类十神"""
    if e == dm: return '比劫'
    if SHENG[e] == dm: return '印'
    if SHENG[dm] == e: return '食伤'
    if KE[dm] == e: return '财'
    return '官杀'


def dist(a, b):
    """两字的距离档：1 紧贴、2 隔位、3 远隔。a、b 为 (行, 列)，行 0 天干 1 地支，列 0 年 1 月 2 日 3 时"""
    (ra, ca), (rb, cb) = a, b
    dc = abs(ca - cb)
    if dc == 0: return 1
    if ra == rb: return {1: 1, 2: 2}.get(dc, 3)
    return 2 if dc == 1 else 3


# ======================== 命盘 ========================
class Chart:
    # ---- 强弱计分权重（任〈衰旺〉："八字虽以月令为重"；"天干得一比肩，不如地支得一余气墓库"）----
    W_MONTH = 3.0      # 月令
    W_BRANCH = 2.0     # 年、日、时支（本气）
    W_STEM = 1.0       # 年、月、时干
    W_ROOT = 1.5       # 克泄之支中藏有日主之中气、余气根
    W_JU = 3.0         # 三会、三合全局（任〈方局〉）
    WANGJI = 2.0       # 生扶合计达克泄耗合计的此倍数，为"旺极"（任〈衰旺〉：旺极者宜泄）

    def __init__(s, bazi):
        p = bazi.split()
        s.bazi = bazi
        s.g = [x[0] for x in p]; s.z = [x[1] for x in p]       # 四干、四支
        s.dm_g = s.g[2]; s.dm = GE[s.dm_g]; s.mz = s.z[1]       # 日主天干、日主五行、月支
        s.log = []
        s.zhit = [0.0] * 4       # 各支受损程度（冲为主，合绊折半）
        s.zhua = [None] * 4      # 各支合化后的五行
        s.zabs = [None] * 4      # 各支所属的同五行全局（按局论，藏干不再单独作用）
        s.resolve()

    # ======================== ① 干支关系 ========================
    def resolve(s):
        """理清地支三会、三合、六合、半合与冲。【任】〈合局〉〈地支〉；规范 J01–J06"""
        z = s.z; rels = []
        for kind, tab in (('三会', SANHUI), ('三合', SANHE)):
            for e, t in tab.items():
                idx = []
                for ch in t:
                    cand = [i for i in range(4) if z[i] == ch and i not in idx]
                    if cand: idx.append(cand[0])
                if len(idx) == 3: rels.append((kind, e, tuple(sorted(idx))))
        for i in range(4):
            for j in range(i + 1, 4):
                if j - i > 2: continue                         # 年时远隔，不论合冲
                pr = {z[i], z[j]}
                if pr in CHONG: rels.append(('冲', None, (i, j)))
                f = frozenset(pr)
                if f in LIUHE: rels.append(('六合', LIUHE[f], (i, j)))
                for e, t in SANHE.items():
                    if len(pr) == 2 and pr <= set(t) and (pr & set(WANGZHI)) \
                            and not any(r[0] in ('三合', '三会') and r[1] == e for r in rels):
                        rels.append(('半合', e, (i, j)))      # 半合须含旺支（子午卯酉）
        s.rels = rels
        chong = [r for r in rels if r[0] == '冲']
        for kind, e, idx in [r for r in rels if r[0] != '冲']:
            broken = any(set(c[2]) & set(idx) and 1 in c[2] and 1 not in idx for c in chong)   # 月令来冲，局被冲破
            mem = [(1, i) for i in idx]
            near = (max(idx) - min(idx)) <= len(idx) - 1
            no_root = all(not any(ZE[z[k]] == ZE[z[i]] for k in range(4) if k not in idx)
                          for i in idx if ZE[z[i]] != e)
            if kind in ('三会', '三合'):
                # 三合三会化：化神当令或月令生之、化神透干、贴近、无克破、无冲破、异五行成员无根且无两干相牵
                lingok = (ZE[s.mz] == e or SHENG[ZE[s.mz]] == e)
                tou = any(GE[x] == e for x in s.g)
                pull = any(sum(1 for x in s.g if GE[x] == ZE[z[i]]) >= 2 for i in idx if ZE[z[i]] != e)
                hua = lingok and tou and near and not s.breaker(e, mem) and not broken and no_root and not pull
            elif kind == '半合':
                hua = False                                     # 半合只牵绊不化
            else:
                hua = s.elem_strong(e) and near and not s.breaker(e, mem) and not broken and no_root and ZE[s.mz] == e
            for i in idx:
                if ZE[z[i]] != e:
                    if hua: s.zhua[i] = e
                    else: s.zhit[i] += 0.5                       # 合而不化：牵绊，折半受损
                elif kind in ('三会', '三合'):
                    s.zabs[i] = e                               # 同五行成员按局论
            s.log.append(f"{kind}{''.join(z[i] for i in idx)}→{e}{'化' if hua else '不化'}")
        M = ZE[s.mz]
        for _, _, (i, j) in chong:
            if s.zhua[i] or s.zhua[j]: continue
            h = 1.0 if j - i == 1 else 0.5                       # 隔一位之冲减半
            ei, ej = ZE[z[i]], ZE[z[j]]
            if ei == ej: continue                                # 辰戌丑未朋冲不损本气
            if KE[ei] == ej: s.zhit[j] += h * (0.5 if ej == M else 1.0)    # 克方胜；被克方当令则受半伤
            elif KE[ej] == ei: s.zhit[i] += h * (0.5 if ei == M else 1.0)
            else: s.zhit[i] += h; s.zhit[j] += h
            s.log.append(f"冲{z[i]}{z[j]}")

    def breaker(s, e, members_pos):
        """克化神之字：紧贴某成员，且为地支本气或有本/中气根的天干（被他干合住者不算）"""
        ke = KE_BY[e]
        for k in range(4):
            if (0, k) in members_pos: continue
            if GE[s.g[k]] == ke and any(dist((0, k), m) == 1 for m in members_pos):
                if any(frozenset((s.g[k], s.g[j])) in GANHE and abs(j - k) == 1 and (0, j) not in members_pos
                       for j in range(4) if j != k): continue
                r = s.stem_root_raw(k)
                if r and r[0] <= 1: return True
        for i in range(4):
            if (1, i) in members_pos: continue
            if ZE[s.z[i]] == ke and any(dist((1, i), m) == 1 for m in members_pos): return True
        return False

    def elem_strong(s, e):
        """化神有力：当令或月令生之，或透干且有本/中气根"""
        if ZE[s.mz] == e or SHENG[ZE[s.mz]] == e: return True
        tou = any(GE[x] == e for x in s.g)
        root = any(GE[c] == e and lv <= 1 for zz in s.z for lv, c in enumerate(CANG[zz]))
        return tou and root

    def chong_hits(s):
        """只计冲造成的受损（不含合绊），用于判断月令是否被冲坏"""
        h = [0.0] * 4; M = ZE[s.mz]
        for _, _, (i, j) in [r for r in s.rels if r[0] == '冲']:
            if s.zhua[i] or s.zhua[j]: continue
            w = 1.0 if j - i == 1 else 0.5; ei, ej = ZE[s.z[i]], ZE[s.z[j]]
            if ei == ej: continue
            if KE[ei] == ej: h[j] += w * (0.5 if ej == M else 1.0)
            elif KE[ej] == ei: h[i] += w * (0.5 if ei == M else 1.0)
            else: h[i] += w; h[j] += w
        return h

    # ======================== 基础查询 ========================
    def zelem(s, i): return s.zhua[i] or ZE[s.z[i]]

    def hidden(s, i):
        """支中可用之藏干 [(干, 层0本1中2余, 有效)]；化后只剩化神；按局论者只取本气。巳中庚不计（规范 J07）"""
        if s.zhua[i]: return [('化' + s.zhua[i], 0, True)]
        out = []
        for lv, c in enumerate(CANG[s.z[i]]):
            if s.zabs[i] and lv > 0: continue
            out.append((c, lv, not (s.z[i] == '巳' and c == '庚')))
        return out

    def hel(s, c): return c[1] if c.startswith('化') else GE[c]

    def hidden_ke(s, i, c):
        """藏干受制：宿主受损、盖头、宿主本气所克；日支本气须受损两次才算（规范 J09）"""
        e = s.hel(c)
        if i == 2 and CANG[s.z[i]][0] == c and not s.zhua[i]: return s.zhit[i] >= 1.5
        if s.zhit[i] > 0: return True
        if GE[s.g[i]] == KE_BY[e]: return True
        hb = CANG[s.z[i]][0]
        return (not s.zhua[i]) and GE[hb] == KE_BY[e] and hb != c

    def stem_root_raw(s, col, e=None):
        e = e or GE[s.g[col]]; best = None
        for i in range(4):
            for lv, c in enumerate(CANG[s.z[i]]):
                if GE[c] == e and (best is None or lv < best[0]): best = (lv, i)
        return best

    def stem_root_tier(s, col, e=None):
        """天干通根档位：3 强 2 中 1 微 0 无。远隔减一档、自坐加一档、宿主受损扣减；湿土根作废（规范 J08）"""
        e = e or GE[s.g[col]]; best = 0
        for i in range(4):
            t = 0
            for c, lv, ok in s.hidden(i):
                if s.hel(c) == e and ok: t = max(t, 3 - lv)
            if t == 0: continue
            if dist((0, col), (1, i)) == 3: t -= 1
            if i == col: t = min(t + 1, 3)
            t -= s.zhit[i]
            if e == '土' and s.z[i] in '辰丑' and not s.zhua[i] and rel(e, ZE[s.mz]) == '官杀' and s.mz in '寅卯' \
                    and abs(i - 1) <= 1 and not any(GE[x] in '金火' for x in s.g) and not any(ZE[x] in '金火' for x in s.z):
                t = 0
            best = max(best, t)
        return max(best, 0)

    def stem_ke(s, col, any_dist=False):
        """天干受克：紧贴或隔位之干克之，或截脚（规范 J09）"""
        e = GE[s.g[col]]
        for k in range(4):
            if k != col and GE[s.g[k]] == KE_BY[e] and (dist((0, col), (0, k)) <= 2 or any_dist): return True
        return ZE[s.z[col]] == KE_BY[e] and not s.zhua[col]

    def stem_active(s, k):
        """透干且未失效（无根又受克者失效）"""
        return not (s.stem_root_tier(k) == 0 and s.stem_ke(k))

    def count_roles(s):
        """十神计数：三干（不含日主）＋四支本气（化后、按局论后）"""
        cnt = {r: 0 for r in ROLES}
        for k in (0, 1, 3): cnt[rel(s.dm, GE[s.g[k]])] += 1
        for i in range(4): cnt[rel(s.dm, s.zabs[i] or s.zelem(i))] += 1
        return cnt

    def in_ju(s, i, e):
        """该支已入他五行之全局：其藏干为局所摄（【任】294 例"支全火局，绝无一毫生扶之意"）"""
        return any(kind in ('三合', '三会') and ee != e and i in idx for kind, ee, idx in s.rels)

    def solid_roots(s, k):
        """天干之实根：本/中气、宿主未受损、未化、未入他局（规范 J10）"""
        e = GE[s.g[k]]; out = []
        for i in range(4):
            if s.zhua[i] or s.zhit[i] >= 1 or s.in_ju(i, e): continue
            for lv, c in enumerate(CANG[s.z[i]][:2]):
                if GE[c] == e and not (s.zabs[i] and lv > 0): out.append(i)
        return out

    def zaotu(s, typ, k):
        """燥土不生金（【任】99 例"火炎土燥"）：夏月金日主，燥土之印不算生扶；印居三位以上不论（规范 J11）"""
        if s.count_roles()['印'] >= 3: return False
        if s.mz not in '巳午未': return False
        if s.z[k] in ZAO: return True
        if typ == '干' and s.dm == '金' and GE[s.g[k]] == '土':
            rs = [i for i in range(4) if not s.zhua[i] and any(GE[c] == '土' for c in CANG[s.z[i]][:2])]
            if rs and all(s.z[i] in ZAO for i in rs): return True
        return False

    def sea_f(s, e):
        """旺相休囚：被月令所克（死）者力减半，其余不折（【任】〈衰旺〉；规范 S02）"""
        M = s.zabs[1] or s.zelem(1)
        return 0.5 if KE[M] == e else 1.0

    # ======================== ② 特殊格局各门 ========================
    def gate_huaqi(s):
        """化气。【任】〈化象〉〈假化〉；规范 G01"""
        for k in (1, 3):
            f = frozenset((s.dm_g, s.g[k]))
            if f not in GANHE: continue
            e = GANHE[f]
            if e == s.dm: continue                                      # 化神即日主本五行，不论化
            ben = [i for i in range(4) if not s.zhua[i] and any(GE[c] == e for c in CANG[s.z[i]][:2])]
            if not (ZE[s.mz] == e or SHENG[ZE[s.mz]] == e or len(ben) >= 2): continue
            if s.breaker(e, [(0, 2), (0, k)]): continue
            if sum(1 for x in s.g if x == s.dm_g) > 1 or sum(1 for x in s.g if x == s.g[k]) > 1: continue   # 争合妒合
            yin = SHENG_BY[s.dm]
            if any(not s.zhua[i] and not s.zabs[i] and ZE[s.z[i]] == yin for i in range(4)): continue     # 日主有本气印
            if any(not s.zhua[i] and not s.zabs[i] and ZE[s.z[i]] == s.dm and dist((0, 2), (1, i)) <= 2 for i in range(4)): continue
            far = [i for i in range(4) if not s.zhua[i] and ZE[s.z[i]] == s.dm and dist((0, 2), (1, i)) == 3]
            real = not far
            act = [kk for kk in (0, 1, 3) if kk != k and rel(s.dm, GE[s.g[kk]]) in ('比劫', '印') and s.stem_active(kk)]
            # 以下为收紧条件（规范 G01）：首个成立的合一旦被否决即不论化，不再看另一侧之合
            if not real and act: return None                             # 远处有本气根又有比印透干：不化
            if s.zelem(1) != e:                                          # 月令非化神本气
                if act: return None
                if any(not s.zhua[i] and any(GE[c] == s.dm for c in CANG[s.z[i]][:2]) for i in range(4)): return None
            if any(kind in ('三合', '三会') and rel(s.dm, ee) in ('比劫', '印') for kind, ee, idx in s.rels): return None
            return {'branch': '化气', 'hua': e, 'sub': '真化' if real else '假化', 'youyu': real and ZE[s.mz] == e}
        return None

    def supports(s):
        """生扶日主之字（不含日主之根）：天干比劫印、地支藏干之印；燥土之印不算"""
        out = []
        for k in (0, 1, 3):
            r_ = rel(s.dm, GE[s.g[k]])
            if r_ == '比劫' or (r_ == '印' and not (s.dm == '金' and s.zaotu('干', k))): out.append(('干', k, s.g[k]))
        for i in range(4):
            for c, lv, ok in s.hidden(i):
                if ok and rel(s.dm, s.hel(c)) == '印' and not (s.dm == '金' and s.zaotu('支', i)): out.append(('支', i, c))
        return out

    def sup_state(s, sp):
        """生扶之字的状态：(失效, 受制)。有实根者受克不算无力（规范 J10）"""
        typ, k, c = sp
        if typ == '干':
            if s.stem_root_tier(k) > 0 and s.solid_roots(k): return False, False
            root = s.stem_root_tier(k)
            return (root == 0 and s.stem_ke(k)), s.stem_ke(k, any_dist=(root == 0))
        lv = CANG[s.z[k]].index(c) if c in CANG[s.z[k]] else 2
        if lv <= 1 and s.zhit[k] < 1 and not s.zhua[k] and not s.in_ju(k, s.hel(c)): return False, False
        kz = s.hidden_ke(k, c)
        return (s.zhit[k] > 0 and kz), kz

    def has_source(s, sp):
        """生扶之字有源：紧贴处有生它之字且未受制（只追一层）"""
        typ, k, c = sp; e = s.hel(c); src = SHENG_BY[e]; pos = (0, k) if typ == '干' else (1, k)
        for kk in range(4):
            if e == '金' and src == '土' and (s.zaotu('干', kk) or s.zaotu('支', kk)): continue
            if GE[s.g[kk]] == src and (0, kk) != pos and dist(pos, (0, kk)) == 1 and not s.stem_ke(kk): return True
            if s.zelem(kk) == src and (1, kk) != pos and dist(pos, (1, kk)) == 1 and s.zhit[kk] == 0: return True
        return False

    def gate_cong(s):
        """从格（真从、假从、假从(C)、势从）。【任】〈从象〉〈假从〉；规范 G02"""
        if rel(s.dm, s.zelem(1)) not in ('食伤', '财', '官杀'): return None
        follow = rel(s.dm, s.zelem(1))
        root = s.stem_root_tier(2)
        if root > 1:
            cnt = s.count_roles(); raw = s.stem_root_raw(2)
            if follow in ('财', '官杀') and cnt['比劫'] == 0 and cnt['印'] == 0 and raw and raw[0] >= 1 \
                    and not (cnt['食伤'] > 0 and cnt['官杀'] > 0):
                return {'branch': '从格', 'sub': '势从', 'follow': follow}
            return None
        st = [(sp,) + s.sup_state(sp) for sp in s.supports()]
        if root == 0 and all(inv for _, inv, _ in st): return {'branch': '从格', 'sub': '真从', 'follow': follow}
        surv = [sp for sp, inv, kz in st if not kz]
        if not surv: return {'branch': '从格', 'sub': '假从', 'follow': follow}
        fl = [(dist((0, sp[1]) if sp[0] == '干' else (1, sp[1]), (0, 2)) <= 2, s.has_source(sp)) for sp in surv]
        if any(n and sr for n, sr in fl): return None
        if all(not n and not sr for n, sr in fl): return {'branch': '从格', 'sub': '假从(C)', 'follow': follow}
        return None                                                     # 存疑：按主流默认不从

    def gate_conger(s):
        """从儿。【任】〈顺局〉"从儿不管身强弱"；规范 G03"""
        cnt = s.count_roles()
        A = cnt['食伤'] >= 3 and cnt['食伤'] == max(cnt.values()) and list(cnt.values()).count(cnt['食伤']) == 1
        B = rel(s.dm, s.zelem(1)) == '食伤' and cnt['食伤'] + cnt['财'] >= 5
        if not (A or B): return None
        if rel(s.dm, s.zelem(1)) in ('官杀', '印'): return None
        yin = [k for k in (0, 1, 3) if rel(s.dm, GE[s.g[k]]) == '印']
        if any(k in (1, 3) for k in yin) or len(yin) >= 2: return None             # 邻干之印透、二印透：不从
        if any(not s.zhua[i] and not s.zabs[i] and rel(s.dm, ZE[s.z[i]]) == '印' and s.zhit[i] == 0 for i in range(4)): return None
        if sum(1 for i in range(4) if not s.zhua[i] and ZE[s.z[i]] == s.dm) >= 2: return None
        has_ben = any(not s.zhua[i] and ZE[s.z[i]] == s.dm for i in range(4))
        if has_ben and any(rel(s.dm, GE[s.g[k]]) == '比劫' and s.stem_active(k) for k in (0, 1, 3)): return None
        if rel(s.dm, ZE[s.mz]) == '比劫' and not any(kind in ('三合', '三会') and 1 in idx and e != s.dm for kind, e, idx in s.rels): return None
        for k in (0, 1, 3):
            r = rel(s.dm, GE[s.g[k]])
            if r == '印' and s.stem_active(k) and (k in (1, 3) or s.stem_root_tier(k) >= 1): return None
            if r == '官杀' and s.stem_root_tier(k) >= 2: return None
        ju = any(kind in ('三合', '三会') and rel(s.dm, e) == '食伤' for kind, e, idx in s.rels)
        if not ju and cnt['财'] == 0 and not any(rel(s.dm, GE[c]) == '财' for zz in s.z for c in CANG[zz]): return None
        return {'branch': '从儿'}

    def gate_zhuanwang(s):
        """专旺（用秀、从强）与从旺。【任】〈方局〉〈八格〉一行得气；规范 G04"""
        e = s.dm; zs = set(s.z); ke = KE_BY[e]
        form = sum(1 for x in s.z if x in '辰戌丑未') >= 3 if e == '土' else (set(SANHUI[e]) <= zs or set(SANHE[e]) <= zs)
        ling = ZE[s.mz] in (e, SHENG_BY[e])
        clean = not any(GE[x] == ke for x in s.g) and not any(s.hel(c) == ke and lv < 2 for i in range(4) for c, lv, ok in s.hidden(i))
        if form and ling and clean:
            xiu = any(rel(s.dm, GE[s.g[k]]) == '食伤' for k in (0, 1, 3))
            return {'branch': '专旺', 'sub': '用秀' if xiu else '从强'}
        cnt = s.count_roles()
        if ling and cnt['比劫'] + cnt['印'] == 7: return {'branch': '专旺', 'sub': '从旺'}
        if ling and cnt['比劫'] + cnt['印'] == 6:
            odd = [k for k in (0, 1, 3) if rel(s.dm, GE[s.g[k]]) not in ('比劫', '印')]
            if len(odd) == 1 and s.stem_root_tier(odd[0]) == 0: return {'branch': '专旺', 'sub': '从旺'}
        return None

    def hannuan(s):
        """寒暖计数：冬三月寒2、夏三月暖2；金水干支与湿土计寒，木火干支与燥土计暖；全局各计2"""
        h = w = 0
        if s.mz in '亥子丑': h += 2
        if s.mz in '巳午未': w += 2
        for c in s.g:
            h += GE[c] in '金水'; w += GE[c] in '木火'
        for i, x in enumerate(s.z):
            e = s.zelem(i)
            if (not s.zhua[i] and x in '辰丑') or e in '金水': h += 1
            elif (not s.zhua[i] and x in '未戌') or e in '木火': w += 1
        for kind, e, idx in s.rels:
            if kind in ('三合', '三会'): h += 2 * (e in '金水'); w += 2 * (e in '木火')
        return h, w

    def gate_tiaohou(s, TH=3):
        """调候为急。【任】〈寒暖〉〈燥湿〉；规范 G05"""
        if s.mz not in '亥子丑巳午未': return None
        h, w = s.hannuan(); winter = s.mz in '亥子丑'; net = (h - w) if winter else (w - h)
        if net < TH: return None
        god = '火' if winter else '水'; gen = SHENG_BY[god]
        present = any(GE[x] == god for x in s.g) or any(s.hel(c) == god and lv < 2 for i in range(4) for c, lv, ok in s.hidden(i))
        yq = any(lv < 2 and ok and (s.hel(c) == god or (s.hel(c) == gen and present)) for i in range(4) for c, lv, ok in s.hidden(i))
        sub = ('冬' if winter else '夏') + ('有气' if yq else '无气')
        if yq:
            st = s.strength()
            if winter and s.dm == '木': pass                                   # 寒木向阳
            elif rel(s.dm, god) in ('比劫', '印'):
                if st == '身强': return None                                    # 调候之神扶身，身已强则不取
            else:
                tou = [k for k in (0, 1, 3) if GE[s.g[k]] == god]
                if winter and s.dm in '金水':                                   # 【任】取火者必要木火齐来，又要日元旺相
                    rooted = any(s.stem_root_tier(k) >= 1 for k in tou)
                    wood = any(GE[c] == gen and lv < 2 for zz in s.z for lv, c in enumerate(CANG[zz])) or any(GE[x] == gen for x in s.g)
                    if not tou or not (st != '身弱' or rooted or (len(tou) >= 2 and wood)): return None
                elif st == '身弱': return None
        elif not winter:
            tu = sum(1 for x in s.g if GE[x] in '土金') + sum(1 for x in s.z if ZE[x] in '土金' or x in '辰丑')
            if not (s.dm == '火' and tu <= 1): return None                     # 夏季无气顺暖，只限火日主且土金不多
        return {'branch': '调候', 'sub': sub, 'net': net}

    # ======================== ③ 扶抑：任式计分判强弱 ========================
    def tally(s):
        """返回 (生扶分, 克泄耗分)。除日主外七字逐一计分，受冲损之支不计。【任】〈衰旺〉〈方局〉；规范 S01"""
        dm = s.dm; fu = yi = 0.0
        m = rel(dm, s.zabs[1] or s.zelem(1)); hit = s.chong_hits()[1] >= 1
        if m in ('比劫', '印'):
            if not hit: fu += s.W_MONTH                                  # 得令（月令被冲坏则不算）
        else: yi += s.W_MONTH
        for i in (0, 2, 3):
            if s.zhit[i] >= 1: continue
            e = s.zabs[i] or s.zelem(i); w = s.W_BRANCH * s.sea_f(e)
            if rel(dm, e) in ('比劫', '印'): fu += w                     # 得地
            else:
                yi += w
                if not s.zhua[i] and not s.zabs[i] and any(GE[g] == dm and lv > 0 and not (s.z[i] == '巳' and g == '庚')
                                                           for lv, g in enumerate(CANG[s.z[i]])):
                    fu += s.W_ROOT * s.sea_f(dm)                         # 克泄之支中藏有日主之根
        for k in (0, 1, 3):
            e = GE[s.g[k]]; w = s.W_STEM * s.sea_f(e)
            if rel(dm, e) in ('比劫', '印'):
                if s.stem_active(k): fu += w                             # 得势（失效之干不算）
            else: yi += w
        for kind, e, idx in s.rels:
            if kind in ('三会', '三合'):
                if rel(dm, e) in ('比劫', '印'): fu += s.W_JU
                else: yi += s.W_JU
        return fu, yi

    def strength(s):
        """只分身强、身弱两档；势均力敌以月令定（规范 S03）"""
        fu, yi = s.tally()
        if fu != yi: return '身强' if fu > yi else '身弱'
        return '身强' if rel(s.dm, s.zabs[1] or s.zelem(1)) in ('比劫', '印') else '身弱'

    def _act(s, role):
        """某十神是否有可用之字（透干有效，或地支本气未受损；燥土之印不算）"""
        if any(rel(s.dm, GE[s.g[k]]) == role and s.stem_active(k) and not (role == '印' and s.zaotu('干', k)) for k in (0, 1, 3)): return True
        return any(not s.zhua[i] and rel(s.dm, s.zabs[i] or ZE[s.z[i]]) == role and s.zhit[i] < 1
                   and not (role == '印' and s.zaotu('支', i)) for i in range(4))

    def gate_fuyi(s):
        """扶抑。先查杀重（【任】〈官杀〉332、120、36、35、236 例：杀重身轻，有印化之，无印食制；规范 G06）"""
        if rel(s.dm, s.zelem(1)) == '官杀' and s.count_roles()['官杀'] >= 3:
            if s._act('印'): return {'branch': '扶抑', 'sub': '身弱', 'how': '杀重·有印化杀'}
            if s._act('食伤'): return {'branch': '扶抑', 'sub': '制杀', 'how': '杀重·无印食制'}
            return {'branch': '扶抑', 'sub': '身弱', 'how': '杀重·无印无食'}
        st = s.strength(); fu, yi = s.tally()
        if st == '身弱' and rel(s.dm, s.zelem(1)) == '官杀' and s.count_roles()['官杀'] == 2 and not s._act('印') and s._act('食伤'):
            return {'branch': '扶抑', 'sub': '制杀', 'how': '杀当令·无印食制'}
        return {'branch': '扶抑', 'sub': st, 'how': f'生扶{fu:g}对克泄耗{yi:g}'}

    def judge(s):
        """按先生次序逐门判断，第一门成立即定格局"""
        for gate in (s.gate_huaqi, s.gate_cong, s.gate_conger, s.gate_zhuanwang, s.gate_tiaohou, s.gate_fuyi):
            r = gate()
            if r:
                r['gate'] = gate.__name__; return r

    # ======================== ④ 病药取用神 ========================
    def role_power(s):
        """十神力量，与强弱计分同一口径：月令3、其余地支2（中余气按 0.75）、天干1（无根虚浮×0.5、受制×0.6）、
        全局3、被月令所克者减半；受冲损之支不计（规范 Y06）"""
        pw = {r: 0.0 for r in ROLES}; dm = s.dm
        for i in range(4):
            if s.zhit[i] >= 1: continue
            base = s.W_MONTH if i == 1 else s.W_BRANCH
            if s.zhua[i] or s.zabs[i]:
                e = s.zabs[i] or s.zhua[i]; pw[rel(dm, e)] += base * s.sea_f(e); continue
            for lv, g in enumerate(CANG[s.z[i]]):
                if s.z[i] == '巳' and g == '庚': continue
                e = GE[g]; w = base if lv == 0 else base * 0.75
                pw[rel(dm, e)] += w * s.sea_f(e)
        for k in (0, 1, 3):
            e = GE[s.g[k]]
            w = s.W_STEM * (1.0 if s.stem_root_tier(k) >= 1 else 0.5) * (1.0 if s.stem_active(k) else 0.6)
            pw[rel(dm, e)] += w * s.sea_f(e)
        for kind, e, idx in s.rels:
            if kind in ('三会', '三合'): pw[rel(dm, e)] += s.W_JU
        return pw

    def el(s, role):
        """某十神对应的五行"""
        return [e for e in '木火土金水' if rel(s.dm, e) == role][0]

    def yongshen(s, r=None):
        """一个用神 + 喜神 + 忌神，并给出取用依据（报告叙事用）。【任】〈衰旺〉"旺则宜泄宜伤，衰则喜帮喜助"等；规范 Y01–Y05"""
        r = r or s.judge(); b = r['branch']; sub = r.get('sub', ''); E = s.el; pw = s.role_power()

        guard = None
        if b == '扶抑':                                   # 寒暖护持（【任】〈寒暖〉；规范 Y05）：常法取用时，冬月火不为忌、夏月水不为忌
            guard = '火' if s.mz in '亥子丑' else '水' if s.mz in '巳午未' else None

        def out(y, x, j, why):
            return dict(用=y, 喜=[e for e in x if e != y], 忌=[e for e in j if e not in (y,) + tuple(x) and e != guard], 依据=why)
        if b == '化气':
            H = r['hua']
            if r.get('youyu'): return out(SHENG[H], [H], [KE_BY[H], SHENG_BY[KE_BY[H]]], '化气有余，泄其秀')
            return out(H, [SHENG_BY[H]], [KE_BY[H]], '化气，用化神')
        if b == '从格':
            f = r.get('follow', '')
            if f == '食伤': return out(E('食伤'), [E('财')], [E('印'), E('比劫')], '从势于食伤')
            if f == '财': return out(E('财'), [E('食伤')], [E('比劫'), E('印')], '从财')
            return out(E('官杀'), [E('财')], [E('印'), E('比劫'), E('食伤')], '从杀')
        if b == '从儿': return out(E('食伤'), [E('财')], [E('印'), E('官杀')], '从儿，顺食伤之势')
        if b == '专旺':
            if sub == '用秀': return out(E('食伤'), [E('比劫')], [E('官杀'), E('印')], '专旺用秀')
            if sub == '从强': return out(E('印'), [E('比劫')], [E('财'), E('官杀')], '从强，顺生扶之势')
            return out(E('比劫'), [E('印')], [E('官杀'), E('财')], '从旺')
        if b == '调候':
            god = '火' if sub[0] == '冬' else '水'
            if sub.endswith('无气'):
                god = '金' if sub[0] == '冬' else '木'
                return out(god, [SHENG[god]], [KE_BY[god]], '寒暖无救，顺其气')
            gen = SHENG_BY[god]; st = s.strength()
            bad = {'身弱': ('财', '官杀'), '身强': ('印', '比劫')}[st]
            xi = [gen] if rel(s.dm, gen) not in bad else []
            return out(god, xi, [KE_BY[god]], '调候为急')
        if sub == '制杀': return out(E('食伤'), [E('比劫')], [E('官杀'), E('财')], '杀重无印，食神制杀')
        if sub == '身弱':
            dis = max(('食伤', '财', '官杀'), key=lambda k: pw[k])          # 病：最旺之克泄耗
            if dis == '财': return out(E('比劫'), [E('印')], [E('财'), E('食伤')], '财多身弱，比劫分财')
            if dis == '官杀': return out(E('印'), [E('比劫')], [E('官杀'), E('财')], '杀旺身弱，用印化杀')
            return out(E('印'), [E('比劫')], [E('食伤'), E('财')], '泄重身弱，用印制伤')
        S_ = pw['比劫'] + pw['印']; O_ = pw['食伤'] + pw['财'] + pw['官杀']; mr = rel(s.dm, s.zelem(1))
        if S_ >= s.WANGJI * O_: return out(E('食伤'), [E('财')], [E('官杀'), E('印')], '旺极宜泄不宜克（任：顺其旺势）')
        if pw['印'] > pw['比劫']: return out(E('财'), [E('食伤')], [E('印'), E('官杀')], '印旺身强，用财损印')
        if mr == '官杀' or (mr not in ('食伤', '财') and pw['官杀'] > pw['食伤']):
            return out(E('官杀'), [E('财')], [E('比劫'), E('印'), E('食伤')], '比劫旺，用官杀制劫')
        if mr == '财': return out(E('财'), [E('食伤')], [E('比劫'), E('印')], '比劫旺，用月令之财')
        return out(E('食伤'), [E('财')], [E('比劫'), E('印')], '比劫旺，用食伤泄秀')
