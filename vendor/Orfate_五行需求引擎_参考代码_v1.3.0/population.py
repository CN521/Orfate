# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 模拟目标客群（R7）

用途：产品构成的设计预检、定制及格线的可行性预检。这是【模拟口径】，真实客户数据积累后将由真实分布替代。
口径：出生年 1966–2001 均匀；日期、时刻均匀；全部按 exact 精度；性别 男/女各 45%、未透露 10%（只有本命）。
出生地权重（本对话定，2026-11-13）：美国 80%（按主要都市区人口加权）、其余 20%（加拿大、欧洲、澳洲与新西兰、东亚与东南亚），
含南半球（悉尼、墨尔本、奥克兰、圣保罗）。
用法：python population.py [人数=10000] [参考日期=今日 YYYY-MM-DD] [种子=20261113] → population_v1.3.0.json
"""
import json, random, sys, calendar
from datetime import datetime, timezone

CITIES = [  # (名称, 纬度, 经度, 时区, 权重%)
    ('New York', 40.71, -74.01, 'America/New_York', 14), ('Los Angeles', 34.05, -118.24, 'America/Los_Angeles', 10),
    ('Chicago', 41.88, -87.63, 'America/Chicago', 7), ('Dallas', 32.78, -96.80, 'America/Chicago', 5),
    ('Houston', 29.76, -95.37, 'America/Chicago', 5), ('Washington', 38.91, -77.04, 'America/New_York', 5),
    ('Miami', 25.76, -80.19, 'America/New_York', 5), ('Philadelphia', 39.95, -75.17, 'America/New_York', 4),
    ('Atlanta', 33.75, -84.39, 'America/New_York', 4), ('Boston', 42.36, -71.06, 'America/New_York', 4),
    ('Phoenix', 33.45, -112.07, 'America/Phoenix', 3), ('San Francisco', 37.77, -122.42, 'America/Los_Angeles', 4),
    ('Seattle', 47.61, -122.33, 'America/Los_Angeles', 4), ('Denver', 39.74, -104.99, 'America/Denver', 3),
    ('Minneapolis', 44.98, -93.27, 'America/Chicago', 3),
    ('Toronto', 43.65, -79.38, 'America/Toronto', 2), ('Vancouver', 49.28, -123.12, 'America/Vancouver', 1),
    ('London', 51.51, -0.13, 'Europe/London', 4), ('Paris', 48.86, 2.35, 'Europe/Paris', 2),
    ('Berlin', 52.52, 13.40, 'Europe/Berlin', 1), ('Madrid', 40.42, -3.70, 'Europe/Madrid', 1),
    ('Sydney', -33.87, 151.21, 'Australia/Sydney', 2), ('Melbourne', -37.81, 144.96, 'Australia/Melbourne', 1),
    ('Auckland', -36.85, 174.76, 'Pacific/Auckland', 1), ('Sao Paulo', -23.55, -46.63, 'America/Sao_Paulo', 1),
    ('Shanghai', 31.23, 121.47, 'Asia/Shanghai', 1), ('Hong Kong', 22.32, 114.17, 'Asia/Hong_Kong', 1),
    ('Tokyo', 35.68, 139.69, 'Asia/Tokyo', 1), ('Singapore', 1.35, 103.82, 'Asia/Singapore', 1),
]
assert sum(c[4] for c in CITIES) == 100


def generate(n=10000, ref_date=None, seed=20261113):
    from api import reading
    rng = random.Random(seed)
    ref = ref_date or datetime.now(timezone.utc).strftime('%Y-%m-%d')
    when = ref + 'T00:00:00Z'
    names = [c for c in CITIES]; weights = [c[4] for c in CITIES]
    people = []
    for i in range(n):
        name, lat, lon, tz, _ = rng.choices(names, weights)[0]
        y = rng.randint(1966, 2001); mo = rng.randint(1, 12); d = rng.randint(1, calendar.monthrange(y, mo)[1])
        h, mi = rng.randint(0, 23), rng.randint(0, 59)
        g = rng.choices(['male', 'female', None], [45, 45, 10])[0]
        birth = {'year': y, 'month': mo, 'day': d, 'hour': h, 'minute': mi, 'time_precision': 'exact',
                 'latitude': lat, 'longitude': lon, 'timezone': tz, 'gender': g}
        r = reading(birth, when)
        people.append({'id': i + 1, 'city': name, 'birth': birth,
                       'tiers': r['judgement']['tiers_exclusion'], 'natal_demand': r['natal_demand'],
                       'current_demand': None if r['current_demand'] is None else r['current_demand']['composition'],
                       'chart_composition': r['chart_composition']['center']})
    return {'engine_version': '1.3.0', 'seed': seed, 'reference_date': ref, 'size': n,
            'note': '模拟口径：日后由真实客户分布替代', 'people': people}


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
    ref = sys.argv[2] if len(sys.argv) > 2 else None
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 20261113
    data = generate(n, ref, seed)
    json.dump(data, open('population_v1.3.0.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f"已生成 {n} 人，参考日期 {data['reference_date']}，种子 {seed}")
