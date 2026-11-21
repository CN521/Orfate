# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 候选出生时刻（R2 时间精度 · R3 经度范围）

时间精度 time_precision：
  exact   1 个候选：客户填写的时刻
  hour    该小时 :00、:15、:30、:45、:59（当地钟表时间，按现有排盘规则换算 UTC）
  approx  以客户时刻为中心 ±60 分钟（按绝对时间），每 15 分钟一个，共 9 个
  unknown 拒绝计算
经度范围 longitude_range=[最西, 最东]：每个时刻再取 最西、中心、最东 三个经度（MA 认可 2026-11-13：
  跨度内最多跨一个时辰交界，两端必落两侧；经度跨度 ≥ 30 度时报错拒算）。
补点（MA 认可 2026-11-13）：在每个经度上算出窗口内所有会改变命盘的交界时刻——时辰交界（真太阳时奇数整点，
  含 23:00 换日）、节气交接——两交界之间若没有任何网格点，就在该段中点补一个候选（权重 1），保证不漏命盘。
  夏令时切换不改变命盘本身（命盘只取决于绝对时刻），它只影响钟表时间到 UTC 的换算，已在网格换算中处理。
代表候选：exact 取唯一候选；hour 取 :30；approx 取客户时刻；经度一律取中心。
"""
from datetime import timedelta, timezone, datetime
from lunar_python import Solar
from paipan import to_utc, equation_of_time, BEIJING

PRECISIONS = ('exact', 'hour', 'approx')
MAX_LON_SPAN = 30.0


def _check(birth):
    p = birth.get('time_precision')
    if p == 'unknown':
        raise ValueError('time_precision 为 unknown：出生时间未知，引擎拒绝计算')
    if p not in PRECISIONS:
        raise ValueError('time_precision 必填，取值 exact / hour / approx')
    if birth.get('hour') is None:
        raise ValueError('hour 必填')
    if p == 'hour' and birth.get('minute') is not None:
        raise ValueError('time_precision 为 hour 时 minute 必须为 null')
    if p in ('exact', 'approx') and birth.get('minute') is None:
        raise ValueError(f'time_precision 为 {p} 时 minute 必填')
    lr = birth.get('longitude_range')
    if lr is not None:
        if len(lr) != 2 or lr[0] > lr[1]:
            raise ValueError('longitude_range 须为 [最西经度, 最东经度]')
        if lr[1] - lr[0] >= MAX_LON_SPAN:
            raise ValueError('longitude_range 跨度不得达到 30 度')


def _grid(birth):
    y, mo, d, h, mi, tz = birth['year'], birth['month'], birth['day'], birth['hour'], birth.get('minute'), birth['timezone']
    p = birth['time_precision']
    if p == 'exact':
        u = to_utc(y, mo, d, h, mi, tz); return [u], u
    if p == 'hour':
        g = [to_utc(y, mo, d, h, m, tz) for m in (0, 15, 30, 45, 59)]; return g, g[2]
    c = to_utc(y, mo, d, h, mi, tz)
    return [c + timedelta(minutes=k) for k in range(-60, 61, 15)], c


def _solar(u, lon):
    return u + timedelta(minutes=4 * lon + equation_of_time(u))


def _hour_boundaries(t0, t1, lon):
    """[t0, t1] 内真太阳时跨过奇数整点（时辰交界，含 23:00 换日）的绝对时刻"""
    out = []
    s0, s1 = _solar(t0, lon), _solar(t1, lon)
    mark = s0.replace(minute=0, second=0, microsecond=0)
    if mark.hour % 2 == 0: mark += timedelta(hours=1)
    while mark <= s1:
        if mark > s0:
            u = mark - timedelta(minutes=4 * lon)
            for _ in range(4):
                u = mark - timedelta(minutes=4 * lon + equation_of_time(u))
            if t0 < u < t1: out.append(u)
        mark += timedelta(hours=2)
    return out


def _jieqi_boundaries(t0, t1):
    out = []
    for yy in sorted({t0.astimezone(BEIJING).year, t1.astimezone(BEIJING).year}):
        for _, t in Solar.fromYmd(yy, 6, 1).getLunar().getJieQiTable().items():
            u = datetime(t.getYear(), t.getMonth(), t.getDay(), t.getHour(), t.getMinute(), t.getSecond(),
                         tzinfo=BEIJING).astimezone(timezone.utc)
            if t0 < u < t1 and u not in out: out.append(u)
    return out


def candidates(birth):
    """返回 (候选列表, 代表候选)。候选：{'utc', 'lon', 'kind': 'grid'|'supplement'}"""
    _check(birth)
    grid, rep_u = _grid(birth)
    lr = birth.get('longitude_range')
    lons = [birth['longitude']] if lr is None else list(dict.fromkeys([lr[0], birth['longitude'], lr[1]]))
    out = []
    for lon in lons:
        pts = sorted(grid)
        out += [{'utc': u, 'lon': lon, 'kind': 'grid'} for u in grid]
        if len(pts) > 1:
            t0, t1 = pts[0], pts[-1]
            bs = sorted(set(_hour_boundaries(t0, t1, lon) + _jieqi_boundaries(t0, t1)))
            edges = [t0] + bs + [t1]
            last = len(edges) - 2
            for i, (a, b) in enumerate(zip(edges, edges[1:])):
                covered = any(a < u < b or (i == 0 and u == t0) or (i == last and u == t1) for u in pts)
                if not covered:                                  # 段内没有任何网格点：在中点补一个候选
                    out.append({'utc': a + (b - a) / 2, 'lon': lon, 'kind': 'supplement'})
    rep = {'utc': rep_u, 'lon': birth['longitude'], 'kind': 'grid'}
    return out, rep
