# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 第一环节：排盘（参考实现）

输入：客户提供的出生年月日时分（当地钟表时间）、出生地经纬度与时区、性别（可不填）
输出：四柱八字、计算过程中的关键时间、大运序列

依据与约定（均为 MA 已定口径，编号对应《需求引擎规范》P01–P09）：
  1. 一切以客户提供的信息为准，不做任何时间区间或候选盘推测。
  2. 分钟未知时，取该小时的 30 分。
  3. 真太阳时 = 世界时(UTC) + 经度×4分钟 + 均时差（NOAA 公式）。
  4. 年柱、月柱按"节气交接的绝对时刻"判断（与出生地无关，是同一瞬间）；
     日柱、时柱按出生地真太阳时判断；真太阳时 23:00 起即算次日（子初换日）。
  5. 南半球（纬度 < 0）：月支换成对冲之支，月干不变；年、日、时柱不变；大运从换后的月柱推。
  6. 大运：阳年生男、阴年生女顺排，反之逆排；起运岁数按出生到前/后一个"节"的时间折算
     （三天折一年）。未填性别者不排大运（只做本命推荐）。

所用开源库：lunar_python（6tail 出品的 lunar 系列，Java/JS/Python 等多语言同源，MIT 许可）。
  注意：该库内部的节气时刻是北京时间（UTC+8）。因此年柱、月柱必须把出生的绝对时刻先换成
  北京时间再交给它判断；若直接把海外出生地的当地时间交给它，节气边界会错位十几个小时。
"""
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from lunar_python import Solar

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
JIAZI = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]          # 六十甲子
CHONG = {z: ZHI[(i + 6) % 12] for i, z in enumerate(ZHI)}       # 对冲之支：子↔午 等
BEIJING = timezone(timedelta(hours=8))


def equation_of_time(utc_dt):
    """均时差（分钟），NOAA 近似公式，误差约 1 分钟以内。"""
    doy = utc_dt.timetuple().tm_yday
    ndays = 366 if (utc_dt.year % 4 == 0 and (utc_dt.year % 100 != 0 or utc_dt.year % 400 == 0)) else 365
    hour = utc_dt.hour + utc_dt.minute / 60 + utc_dt.second / 3600
    g = 2 * math.pi / ndays * (doy - 1 + (hour - 12) / 24)
    return 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                     - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))


def to_utc(year, month, day, hour, minute, tz_name):
    """当地钟表时间 → UTC。时区用 IANA 名称（如 America/New_York），自动含历史时区与夏令时。
    夏令时回拨造成的重复时刻取第一次出现（fold=0）；拨快造成的不存在时刻按拨快前的时区换算。"""
    local = datetime(year, month, day, hour, minute, tzinfo=ZoneInfo(tz_name))
    return local.astimezone(timezone.utc)


def true_solar_time(utc_dt, longitude):
    """真太阳时（以无时区的 datetime 表示出生地的太阳时刻）。经度东正西负。"""
    minutes = 4 * longitude + equation_of_time(utc_dt)
    return (utc_dt + timedelta(minutes=minutes)).replace(tzinfo=None)


def paipan(year, month, day, hour, minute, latitude, longitude, tz_name, gender=None):
    """
    排盘主函数（按当地钟表时间）。
      minute：整数；未知时传 None（按 30 分处理；v1.3.0 起对外由 time_precision="hour" 的稳健模式取代）
      gender：'男' / '女' / None（None 表示未透露，不排大运）
    返回 dict，字段见文末说明。
    """
    if minute is None:
        minute = 30
    return paipan_utc(to_utc(year, month, day, hour, minute, tz_name), latitude, longitude, gender)


def paipan_utc(utc, latitude, longitude, gender=None):
    """排盘核心（v1.3.0 拆出）：以出生的绝对时刻（UTC）为输入，规则与 paipan() 完全相同。
    稳健模式的候选时刻都以 UTC 表示，直接调用本函数。"""

    # ---- 年柱、月柱：按绝对时刻（换成北京时间交给库判断节气）----
    bj = utc.astimezone(BEIJING)
    solar_bj = Solar.fromYmdHms(bj.year, bj.month, bj.day, bj.hour, bj.minute, bj.second)
    ec_bj = solar_bj.getLunar().getEightChar()
    year_gz, month_gz = ec_bj.getYear(), ec_bj.getMonth()

    # ---- 日柱、时柱：按出生地真太阳时，子初换日 ----
    tst = true_solar_time(utc, longitude)
    solar_tst = Solar.fromYmdHms(tst.year, tst.month, tst.day, tst.hour, tst.minute, tst.second)
    ec_tst = solar_tst.getLunar().getEightChar()
    ec_tst.setSect(1)                     # 流派1：23:00 起日柱即换为次日
    day_gz, hour_gz = ec_tst.getDay(), ec_tst.getTime()

    # ---- 南半球：月支对冲，月干不变 ----
    southern = latitude < 0
    if southern:
        month_gz = month_gz[0] + CHONG[month_gz[1]]

    # ---- 大运 ----
    dayun = None
    if gender in ('男', '女'):
        g = 1 if gender == '男' else 0
        yun = ec_bj.getYun(g, 1)          # 起运岁数：三天折一年（流派1，按天数与时辰数计）
        forward = yun.isForward()
        start = (yun.getStartYear(), yun.getStartMonth(), yun.getStartDay())
        start_solar = yun.getStartSolar()  # 起运的公历日期
        m_idx = JIAZI.index(month_gz)
        step = 1 if forward else -1
        seq = []
        y0, mo0, d0 = start_solar.getYear(), start_solar.getMonth(), start_solar.getDay()

        def ymd(y):                       # 起运日为 2 月 29 日时，非闰年按 2 月 28 日
            leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
            return f"{y:04d}-{mo0:02d}-{(28 if (mo0 == 2 and d0 == 29 and not leap) else d0):02d}"
        for n in range(1, 9):             # 排八步大运（80 年），每步十年，自起运日起算
            gz = JIAZI[(m_idx + step * n) % 60]
            seq.append({'干支': gz, '起始日期': ymd(y0 + 10 * (n - 1)), '结束日期': ymd(y0 + 10 * n) + '（不含）'})
        dayun = {'顺排': forward, '起运': f"出生后{start[0]}年{start[1]}个月{start[2]}天",
                 '起运公历日期': start_solar.toYmd(), '序列': seq}

    return {
        '四柱': [year_gz, month_gz, day_gz, hour_gz],
        '八字': f"{year_gz} {month_gz} {day_gz} {hour_gz}",
        '南半球': southern,
        '出生UTC': utc.strftime('%Y-%m-%d %H:%M'),
        '真太阳时': tst.strftime('%Y-%m-%d %H:%M'),
        '大运': dayun,
    }
