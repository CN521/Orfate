# 验证报告补充项：V2 逐条表、V3 三种规则对照、V9 典型命盘白话、V10 最坏情况、MA 验收口径
# 用法：在 v1.3.0 目录下 python3 validation/V12_extras.py > validation/V12_extras.out
import sys, json, random, collections, time, datetime as dt
sys.path.insert(0, '.')
from api import reading
from candidates import candidates
from paipan import paipan_utc
from demand import natal_demand
from judge import Chart, GE, CANG, rel
from composition import chart_composition
E = '木火土金水'; EN = dict(zip(['wood', 'fire', 'earth', 'metal', 'water'], E)); TZ = {'yong': '用', 'xi': '喜', 'xian': '闲', 'chou': '仇', 'ji': '忌', 'uncertain': '不定'}
WHEN = '2026-11-15T00:00:00Z'

def yong_of(t): return [EN[k] for k, v in t.items() if v == 'yong'][0]

# ---------- V2 逐条 ----------
print('### V2')
V = json.load(open('validation/vectors_v1.2.0.json'))
for c in V['cases']:
    if c['birth']['minute'] is not None: continue
    e = c['expected']; g = reading(dict(c['birth'], time_precision='hour'), c['when_utc'], V['products'])
    ey = yong_of(e['judgement']['tiers'])
    gy = None if g['no_recommendation'] else yong_of({k: v for k, v in g['judgement']['tiers_exclusion'].items()})
    top12 = e['recommend_natal']['ranked'][0]['sku'] if e['recommend_natal']['ranked'] else '-'
    top13 = '-' if g['no_recommendation'] or not g['recommend_natal']['ranked'] else g['recommend_natal']['ranked'][0]['sku']
    alts = ' '.join('/'.join(x) for x in g['chart']['pillar_alternatives'])
    print(json.dumps({'name': c['name'], 'v12_bazi': e['chart']['bazi'], 'v12_yong': ey, 'n': g['candidates']['count'],
                      'charts': g['candidates']['distinct_charts'], 'alts': alts, 'no_rec': g['no_recommendation'],
                      'v13_yong': gy, 'v12_top': top12, 'v13_top': top13,
                      'v12_top_excluded_in_v13': (top12 != '-' and not g['no_recommendation'] and top12 in [x['sku'] for x in g['recommend_natal']['excluded']]),
                      'tiers_display': ''.join(EN[k] + TZ[v] for k, v in g['judgement']['tiers_display'].items())}, ensure_ascii=False))

# ---------- V3 三种合成规则下无推荐比例（正式候选） ----------
print('### V3rules')
rng = random.Random(20261115); st = collections.Counter()
for i in range(1000):
    t = dt.datetime(rng.randint(1966, 2001), rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59))
    base = dict(year=t.year, month=t.month, day=t.day, latitude=40.71, longitude=-74.01, timezone='America/New_York', gender=None)
    s = t + dt.timedelta(minutes=rng.randint(-60, 60))
    for mode, b in (('hour', dict(base, hour=t.hour, minute=None)), ('approx', dict(base, year=s.year, month=s.month, day=s.day, hour=s.hour, minute=s.minute))):
        cs, _ = candidates(dict(b, time_precision=mode)); n = len(cs)
        T = [natal_demand(paipan_utc(c['utc'], 40.71, c['lon'])['八字'])['喜忌档'] for c in cs]
        rules = {
            '现行（无仇忌且多数用喜）': [e for e in E if all(x[e] not in ('仇', '忌') for x in T) and sum(x[e] in ('用', '喜') for x in T) * 2 > n],
            '宽松（无忌且多数用喜）': [e for e in E if all(x[e] != '忌' for x in T) and sum(x[e] in ('用', '喜') for x in T) * 2 > n],
            '严格（全部候选用喜）': [e for e in E if all(x[e] in ('用', '喜') for x in T)]}
        st[mode, 'n'] += 1
        for k, v in rules.items(): st[mode, k] += not v
for m in ('hour', 'approx'):
    print(m, {k: f"{100 * st[m, k] / st[m, 'n']:.1f}%" for (mm, k) in list(st) if mm == m and k != 'n'})

# ---------- V9 典型命盘白话：逐字贡献 ----------
print('### V9')
POS = ['年', '月', '日', '时']
def breakdown(bazi):
    c = Chart(bazi); r = c.judge(); rows = []
    for i in range(4):
        if c.zhit[i] >= 1: rows.append((POS[i] + '支', c.z[i], '-', 0.0, '受冲损不计')); continue
        base = c.W_MONTH if i == 1 else c.W_BRANCH
        if c.zhua[i] or c.zabs[i]:
            e = c.zabs[i] or c.zhua[i]; rows.append((POS[i] + '支', c.z[i], e, base * c.sea_f(e), '合化/入局')); continue
        for lv, g in enumerate(CANG[c.z[i]]):
            if c.z[i] == '巳' and g == '庚': continue
            e = GE[g]; w = base if lv == 0 else base * 0.75
            rows.append((POS[i] + '支', c.z[i] + '藏' + g, e, w * c.sea_f(e), '月令' if i == 1 and lv == 0 else ''))
    for k in (0, 1, 2, 3):
        e = GE[c.g[k]]
        act = 1.0 if (k == 2 or c.stem_active(k)) else 0.6
        w = c.W_STEM * (1.0 if c.stem_root_tier(k) >= 1 else 0.5) * act * c.sea_f(e)
        rows.append((POS[k] + '干', c.g[k], e, w, ('日主 ' if k == 2 else '') + ('有根' if c.stem_root_tier(k) >= 1 else '无根')))
    for kind, e, idx in c.rels:
        if kind in ('三会', '三合'): rows.append(('全局', kind, e, c.W_JU, ''))
    return r, rows, chart_composition(bazi)
P = json.load(open('population_v1.3.0.json'))['people']
picked = {}
for p in P:
    bz = ' '.join([None] * 0) or None
    rr = reading(p['birth'], WHEN); bz = rr['chart']['bazi']; br = Chart(bz).judge()['branch']
    top = max(p['chart_composition'], key=p['chart_composition'].get); v = p['chart_composition'][top]
    key = br if br in ('化气', '从格', '从儿', '专旺') else ('土最多' if top == 'earth' else '其他')
    if key not in picked: picked[key] = bz
    if len(picked) >= 6: break
picked.setdefault('墨尔本示例', '戊辰 丁亥 癸亥 丙辰')
for key, bz in picked.items():
    r, rows, comp = breakdown(bz)
    print(json.dumps({'kind': key, 'bazi': bz, 'branch': r['branch'], 'comp': comp, 'rows': [[a, b, c_, round(d, 3), e] for a, b, c_, d, e in rows]}, ensure_ascii=False))
# 地支藏干中各行出现次数（解释"土最多"）
cnt = collections.Counter(GE[g] for z in '子丑寅卯辰巳午未申酉戌亥' for g in CANG[z])
print('藏干中各行出现次数', {e: cnt[e] for e in E}, '本气为土的地支', [z for z in '子丑寅卯辰巳午未申酉戌亥' if GE[CANG[z][0]] == '土'])

# ---------- V10 最坏情况 ----------
print('### V10')
rng = random.Random(10); worst = (0, 0, None); cmax = 0
prods = {f'S{j:02d}': {'wood': 20, 'fire': 20, 'earth': 20, 'metal': 20, 'water': 20} for j in range(50)}
for i in range(150):
    b = dict(year=rng.randint(1966, 2001), month=rng.randint(1, 12), day=rng.randint(1, 28), hour=rng.randint(0, 23), minute=rng.randint(0, 59),
             latitude=29.56, longitude=106.55, longitude_range=[105.28, 110.19], timezone='Asia/Shanghai', gender='female', time_precision='approx')
    t = time.perf_counter(); g = reading(b, WHEN, prods); d = time.perf_counter() - t
    cmax = max(cmax, g['candidates']['count'])
    if d > worst[0]: worst = (d, g['candidates']['count'], g['candidates']['distinct_charts'])
print(f'approx×经度三点 150 例：候选最多 {cmax}；最慢 {worst[0]:.3f}s（候选 {worst[1]}，不同命盘 {worst[2]}）')

# ---------- MA 验收口径 ----------
print('### ACCEPT')
PURE = {f'P-{k}': {kk: (100.0 if kk == k else 0.0) for kk in EN} for k in EN}
st = collections.Counter()
for p in P[:3000]:
    g = reading(p['birth'], WHEN, PURE); st['exact·n'] += 1
    st['exact·有定制目标'] += g['custom_brief'] is not None
    st['exact·本命推荐非空'] += bool(g['recommend_natal']['ranked'])
    st['exact·本命首推为用神纯款'] += g['recommend_natal']['ranked'][0]['sku'] == 'P-' + [k for k, v in g['judgement']['tiers'].items() if v == 'yong'][0]
rng = random.Random(20261115)
for i in range(1000):
    t = dt.datetime(rng.randint(1966, 2001), rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59))
    base = dict(year=t.year, month=t.month, day=t.day, latitude=40.71, longitude=-74.01, timezone='America/New_York', gender='female')
    s = t + dt.timedelta(minutes=rng.randint(-60, 60))
    for mode, b in (('hour', dict(base, hour=t.hour, minute=None)), ('approx', dict(base, year=s.year, month=s.month, day=s.day, hour=s.hour, minute=s.minute))):
        g = reading(dict(b, time_precision=mode), WHEN, PURE); st[mode + '·n'] += 1
        if g['no_recommendation']: continue
        st[mode + '·有定制目标'] += g['custom_brief'] is not None
        st[mode + '·本命推荐非空'] += bool(g['recommend_natal']['ranked'])
        st[mode + '·当期推荐非空'] += bool(g['recommend_current'] and g['recommend_current']['ranked'])
print(dict(st))
