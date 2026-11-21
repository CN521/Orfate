# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 第四环节：当期需求构成（参考实现）

当期 = 命盘（本命需求）＋ 某一日期所处的大运、流年。
MA 已定口径：
  · 方向锁定：喜忌档终身不变，运岁不改喜忌；当期需求构成只在"用"与"喜"之间调整，
    不会出现本命需求中没有的行
  · 运岁只决定"防御"：运岁带来忌神（或仇神）时，加重能制住它、或化解它的那一方
  · 大运干支一体、地支为重；起运前只看流年；未透露性别者不排大运，只给本命推荐
量化：
  运岁各字权重：大运干 1、大运支 1.5、流年干 1、流年支 1.5（起运前只有流年两字）
  运岁压力 D = 忌神字权重 + 仇神字权重×0.5，除以总权重 → 0~1
  防御行：在用、喜中找能克制来犯忌神者；没有则找能把它化掉（忌生之）者；再没有则为用神
  调整量 = 调整系数 20 × D：从另一方移给防御行；用神份额不低于 50，喜神份额不低于 10
  迫切等级：D < 0.3 平稳；0.3–0.7 宜调；≥ 0.7 需急调（≥0.7 即运岁七成以上为忌，如大运干支俱忌又逢流年一字忌）
"""
from datetime import datetime, timezone, timedelta
from lunar_python import Solar
from judge import GE, ZE, KE, KE_BY, SHENG
from demand import WUXING

W_GAN, W_ZHI = 1.0, 1.5
SHIFT = 20.0
BEIJING = timezone(timedelta(hours=8))


def liunian_ganzhi(when_utc):
    """某一时刻所在的流年干支（以立春交接时刻为界）"""
    bj = when_utc.astimezone(BEIJING)
    return Solar.fromYmdHms(bj.year, bj.month, bj.day, bj.hour, bj.minute, 0).getLunar().getYearInGanZhiExact()


def next_lichun_utc(when_utc):
    """目标时刻之后的下一个立春交接时刻（UTC）"""
    bj = when_utc.astimezone(BEIJING)
    for y in (bj.year, bj.year + 1):
        t = Solar.fromYmd(y, 6, 1).getLunar().getJieQiTable()['立春']
        lc = datetime(t.getYear(), t.getMonth(), t.getDay(), t.getHour(), t.getMinute(), t.getSecond(), tzinfo=BEIJING)
        if lc > bj: return lc.astimezone(timezone.utc)


def valid_until(paipan_result, when_utc):
    """当期需求构成的有效期：下一个立春与下一次大运交接（含起运）中较早者，UTC ISO 字符串"""
    cands = [next_lichun_utc(when_utc)]
    d = when_utc.strftime('%Y-%m-%d')
    for step in (paipan_result.get('大运') or {}).get('序列', []):
        for b in (step['起始日期'], step['结束日期'][:10]):
            if b > d:
                cands.append(datetime.fromisoformat(b).replace(tzinfo=timezone.utc)); break
    return min(cands).strftime('%Y-%m-%dT%H:%M:%SZ')


def current_dayun(paipan_result, when_utc):
    """当下所在的大运干支；未起运或未排大运返回 None"""
    dy = paipan_result.get('大运')
    if not dy: return None
    d = when_utc.strftime('%Y-%m-%d')
    for step in dy['序列']:
        if step['起始日期'] <= d < step['结束日期'][:10]: return step['干支']
    return None


def period_pressure(tier, paipan_result, when_utc):
    """某一命盘在目标时刻的运岁压力（v1.3.0 拆出，规则不变）。返回 (D, 各来犯行的压力, 流年, 大运)"""
    ln = liunian_ganzhi(when_utc); dy = current_dayun(paipan_result, when_utc)
    pieces = [(GE[ln[0]], W_GAN, '流年干'), (ZE[ln[1]], W_ZHI, '流年支')]
    if dy: pieces = [(GE[dy[0]], W_GAN, '大运干'), (ZE[dy[1]], W_ZHI, '大运支')] + pieces
    total = sum(w for _, w, _ in pieces)
    press = {}
    for e, w, _ in pieces:
        k = 1.0 if tier[e] == '忌' else 0.5 if tier[e] == '仇' else 0.0
        if k: press[e] = press.get(e, 0) + w * k
    return sum(press.values()) / total, press, ln, dy


def adjust(vec, y, xi, press, D):
    """在用神 y 与喜神 xi 之间按运岁压力调整需求构成（v1.3.0 拆出，规则不变）。返回 (调整后构成, 防御行)"""
    vec = dict(vec); guard = y
    if press:
        foe = max(press, key=press.get)                          # 主要来犯之行
        cands = [y] + xi
        zhi = [e for e in cands if KE[e] == foe]                 # 能克制它的
        hua = [e for e in cands if SHENG[foe] == e]              # 能化它的（它所生者）
        guard = (zhi or hua or [y])[0]
    shift = SHIFT * D
    if shift and xi:
        x = xi[0]
        if guard == y:
            mv = min(shift, vec[x] - 10.0); vec[y] += mv; vec[x] -= mv
        else:
            mv = min(shift, vec[y] - 50.0); vec[y] -= mv; vec[x] += mv
    return vec, guard


def level_of(D):
    return '平稳' if D < 0.3 else '宜调' if D < 0.7 else '需急调'


def current_demand(natal, paipan_result, when_utc):
    """natal：demand.natal_demand 的结果；paipan_result：paipan.paipan 的结果；when_utc：目标时刻（带时区）"""
    if paipan_result.get('大运') is None:
        return None                                              # 未透露性别：只给本命推荐
    tier = natal['喜忌档']
    D, press, ln, dy = period_pressure(tier, paipan_result, when_utc)
    y = [e for e in WUXING if tier[e] == '用'][0]
    xi = [e for e in WUXING if tier[e] == '喜']
    vec, guard = adjust(natal['需求构成'], y, xi, press, D)
    return {
        '日期': when_utc.strftime('%Y-%m-%d'), '大运': dy or '未起运', '流年': ln,
        '运岁压力': round(D, 3), '迫切等级': level_of(D), '防御行': guard if press else None,
        '需求构成': {e: round(v, 2) for e, v in vec.items()},
        '有效期': valid_until(paipan_result, when_utc),
    }
