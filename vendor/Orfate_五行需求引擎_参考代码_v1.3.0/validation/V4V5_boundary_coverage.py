import sys,random,collections,datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0,'.')
from candidates import candidates
from paipan import paipan_utc, to_utc, BEIJING
from api import reading
from lunar_python import Solar
UTC=dt.timezone.utc
def dense(b):
    """逐分钟（×经度 0.02° 步长）枚举窗口内所有命盘"""
    lr=b.get('longitude_range'); lons=[b['longitude']] if not lr else [lr[0]+(lr[1]-lr[0])*i/200 for i in range(201)]
    if b['time_precision']=='hour': ts=[to_utc(b['year'],b['month'],b['day'],b['hour'],m,b['timezone']) for m in range(60)]
    elif b['time_precision']=='exact': ts=[to_utc(b['year'],b['month'],b['day'],b['hour'],b['minute'],b['timezone'])]
    else:
        c=to_utc(b['year'],b['month'],b['day'],b['hour'],b['minute'],b['timezone']); ts=[c+dt.timedelta(minutes=k) for k in range(-60,61)]
    return {paipan_utc(t,b['latitude'],lo)['八字'] for t in ts for lo in lons}
def engine(b):
    cs,_=candidates(b); return {paipan_utc(c['utc'],b['latitude'],c['lon'])['八字'] for c in cs}, sum(c['kind']=='supplement' for c in cs)
def alts_ok(b,D):
    g=reading(b,'2026-11-15T00:00:00Z'); pa=g['chart']['pillar_alternatives']
    return all(set(pa[i])=={x.split()[i] for x in D} for i in range(4))
st=collections.Counter(); rng=random.Random(7)
def run(tag,b):
    D=dense(b); G,sup=engine(b); st[tag+'·n']+=1; st[tag+'·补点']+=sup>0
    if not D<=G: st[tag+'·漏命盘']+=1; print('漏',tag,b,D-G)
    if not alts_ok(b,D): st[tag+'·四柱可能值错']+=1
    st[tag+'·多命盘']+=len(D)>1
loc=dict(latitude=40.71,longitude=-74.01,timezone='America/New_York',gender=None)
# 1 时辰交界：hour 档，随机生日，凑到奇数整点前后
for _ in range(60):
    y,m,d=rng.randint(1966,2001),rng.randint(1,12),rng.randint(1,28)
    run('时辰交界',dict(loc,year=y,month=m,day=d,hour=rng.choice([0,2,6,10,12,18,22]),minute=None,time_precision='hour'))
# 2 23:00 换日：approx 中心约在真太阳时 23:00
for _ in range(40):
    y,m,d=rng.randint(1966,2001),rng.randint(1,12),rng.randint(1,27)
    run('换日',dict(loc,year=y,month=m,day=d,hour=23,minute=rng.randint(0,59),time_precision='approx'))
# 3 节气交接：approx 窗口包住某个节气时刻
for _ in range(80):
    y=rng.randint(1966,2001); jq=list(Solar.fromYmd(y,6,1).getLunar().getJieQiTable().items()); name,t=rng.choice(jq)
    u=dt.datetime(t.getYear(),t.getMonth(),t.getDay(),t.getHour(),t.getMinute(),tzinfo=BEIJING).astimezone(UTC)+dt.timedelta(minutes=rng.randint(-55,55))
    L=u.astimezone(ZoneInfo('America/New_York'))
    run('节气交接',dict(loc,year=L.year,month=L.month,day=L.day,hour=L.hour,minute=L.minute,time_precision=rng.choice(['approx']) ))
# 4 节气紧贴时辰交界（最易漏）：在节气时刻附近找"真太阳时奇数整点距节气<15分钟"的经度
for _ in range(40):
    y=rng.randint(1966,2001); name,t=rng.choice(list(Solar.fromYmd(y,6,1).getLunar().getJieQiTable().items()))
    u=dt.datetime(t.getYear(),t.getMonth(),t.getDay(),t.getHour(),t.getMinute(),tzinfo=BEIJING).astimezone(UTC)
    from paipan import true_solar_time
    tst=true_solar_time(u,0); off=rng.uniform(-14,14)  # 让交界落在节气前后 14 分钟内
    target=(tst.replace(minute=0,second=0,microsecond=0)+dt.timedelta(hours=1 if tst.hour%2==0 else 0))
    lon=((target-tst).total_seconds()/60+off)/4; lon=((lon+180)%360)-180
    L=u.astimezone(UTC)
    run('节气贴时辰',dict(latitude=0.5,longitude=lon,timezone='UTC',gender=None,year=L.year,month=L.month,day=L.day,hour=L.hour,minute=L.minute,time_precision='approx'))
# 5 夏令时切换：纽约春拨快与秋回拨当天
for y in range(1987,2002):
    import calendar
    for mo,wk in ((4,1),(10,-1)) if y<2007 else ((3,2),(11,1)):
        days=[d for d in range(1,calendar.monthrange(y,mo)[1]+1) if dt.date(y,mo,d).weekday()==6]
        d=days[wk-1] if wk>0 else days[-1]
        run('夏令时',dict(loc,year=y,month=mo,day=d,hour=1,minute=30,time_precision='approx'))
        run('夏令时',dict(loc,year=y,month=mo,day=d,hour=1,minute=None,time_precision='hour'))
# V5 经度范围：重庆、新疆一类宽城市
for _ in range(60):
    y,m,d=rng.randint(1966,2001),rng.randint(1,12),rng.randint(1,28)
    base=dict(year=y,month=m,day=d,latitude=29.56,longitude=106.55,longitude_range=[105.28,110.19],timezone='Asia/Shanghai',gender=None)
    mode=rng.choice(['exact','hour','approx'])
    b=dict(base,hour=rng.randint(0,23),minute=None if mode=='hour' else rng.randint(0,59),time_precision=mode)
    run('经度范围·'+mode,b)
    # 经度只影响日时柱
    D=dense(b); st['经度范围·年月柱变化']+= len({x.split()[0]+x.split()[1] for x in D})>1 and mode=='exact'
tags=sorted({k.split('·n')[0] for k in st if k.endswith('·n')})
for t in tags: print(f"{t}: 用例 {st[t+'·n']}，多命盘 {st[t+'·多命盘']}，用到补点 {st[t+'·补点']}，漏命盘 {st[t+'·漏命盘']}，四柱可能值错 {st[t+'·四柱可能值错']}")
print('精确时间+经度范围下年/月柱变化：',st['经度范围·年月柱变化'])
