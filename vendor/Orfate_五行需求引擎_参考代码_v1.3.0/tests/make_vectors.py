# 生成测试用例：参考实现的输入与预期输出。任何移植版本须在全部用例上输出一致（数值容差 0.01）
import json,random,sys,os
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api import reading
random.seed(20261103)
PRODUCTS={
 'T-wood':{'wood':92,'fire':2,'earth':2,'metal':2,'water':2},'T-fire':{'wood':2,'fire':92,'earth':2,'metal':2,'water':2},
 'T-earth':{'wood':2,'fire':2,'earth':92,'metal':2,'water':2},'T-metal':{'wood':2,'fire':2,'earth':2,'metal':92,'water':2},
 'T-water':{'wood':2,'fire':2,'earth':2,'metal':2,'water':92},'T-woodfire':{'wood':60,'fire':38,'earth':1,'metal':0.5,'water':0.5},
 'T-metalwater':{'wood':0.5,'fire':0.5,'earth':4,'metal':55,'water':40},'T-mix3':{'wood':0.5,'fire':28.7,'earth':30.9,'metal':1.5,'water':38.4},
 'P-wood':{'wood':100,'fire':0,'earth':0,'metal':0,'water':0},'P-fire':{'wood':0,'fire':100,'earth':0,'metal':0,'water':0},
 'P-earth':{'wood':0,'fire':0,'earth':100,'metal':0,'water':0},'P-metal':{'wood':0,'fire':0,'earth':0,'metal':100,'water':0},
 'P-water':{'wood':0,'fire':0,'earth':0,'metal':0,'water':100},'T-mix4':{'wood':30,'fire':20,'earth':0,'metal':30,'water':20}}
PLACES=[(31.23,121.47,'Asia/Shanghai'),(22.32,114.17,'Asia/Hong_Kong'),(40.71,-74.0,'America/New_York'),(34.05,-118.24,'America/Los_Angeles'),
 (51.5,-0.13,'Europe/London'),(-33.87,151.21,'Australia/Sydney'),(-23.55,-46.63,'America/Sao_Paulo'),(-36.85,174.76,'Pacific/Auckland'),
 (35.68,139.69,'Asia/Tokyo'),(21.31,-157.86,'Pacific/Honolulu')]
SPECIAL=[
 ('子初换日：真太阳时23点后算次日',dict(year=2024,month=3,day=10,hour=23,minute=40,latitude=39.9,longitude=116.4,timezone='Asia/Shanghai',gender='male')),
 ('中国1988年夏令时',dict(year=1988,month=7,day=1,hour=12,minute=0,latitude=39.9,longitude=116.4,timezone='Asia/Shanghai',gender='female')),
 ('纽约出生跨立春（立春前）',dict(year=2024,month=2,day=4,hour=3,minute=20,latitude=40.71,longitude=-74.0,timezone='America/New_York',gender='male')),
 ('纽约出生跨立春（立春后）',dict(year=2024,month=2,day=4,hour=3,minute=35,latitude=40.71,longitude=-74.0,timezone='America/New_York',gender='male')),
 ('南半球悉尼且处夏令时',dict(year=1990,month=1,day=1,hour=12,minute=0,latitude=-33.87,longitude=151.21,timezone='Australia/Sydney',gender='female')),
 ('知道几点不知分钟：稳健模式',dict(year=1990,month=1,day=1,hour=12,minute=None,latitude=-33.87,longitude=151.21,timezone='Australia/Sydney',gender='female')),
 ('夏令时回拨重复时刻取第一次',dict(year=2023,month=11,day=5,hour=1,minute=30,latitude=40.71,longitude=-74.0,timezone='America/New_York',gender='male')),
 ('未透露性别：只出本命',dict(year=1985,month=6,day=15,hour=9,minute=10,latitude=34.05,longitude=-118.24,timezone='America/Los_Angeles',gender=None)),
 ('起运前：当期只看流年',dict(year=2025,month=1,day=20,hour=10,minute=0,latitude=31.23,longitude=121.47,timezone='Asia/Shanghai',gender='male')),
 ('赤道以北（纬度0视为北半球）',dict(year=1975,month=5,day=5,hour=5,minute=5,latitude=0.0,longitude=-78.5,timezone='America/Guayaquil',gender='female')),
]
SPECIAL_V13=[
 ('大概时间±1小时：稳健模式',dict(year=1990,month=9,day=6,hour=16,minute=10,time_precision='approx',latitude=29.56,longitude=106.55,timezone='Asia/Shanghai',gender='female')),
 ('经度范围：重庆不选区县',dict(year=1990,month=9,day=6,hour=16,minute=None,time_precision='hour',latitude=29.56,longitude=106.55,longitude_range=[105.28,110.19],timezone='Asia/Shanghai',gender='female')),
 ('精确时间＋经度范围',dict(year=1990,month=9,day=6,hour=15,minute=0,time_precision='exact',latitude=29.56,longitude=106.55,longitude_range=[105.28,110.19],timezone='Asia/Shanghai',gender='male')),
 ('稳健模式＋窗口跨立春',dict(year=2024,month=2,day=4,hour=3,minute=27,time_precision='approx',latitude=40.71,longitude=-74.0,timezone='America/New_York',gender='male')),
 ('稳健模式＋窗口跨换日',dict(year=1995,month=6,day=10,hour=23,minute=0,time_precision='approx',latitude=40.71,longitude=-74.0,timezone='America/New_York',gender='female')),
 ('稳健模式＋南半球',dict(year=1980,month=7,day=20,hour=6,minute=None,time_precision='hour',latitude=-37.81,longitude=144.96,timezone='Australia/Melbourne',gender=None)),
]
CUSTOM=[('定制依据：选当下但未透露性别→回落本命',dict(year=1985,month=6,day=15,hour=9,minute=10,time_precision='exact',latitude=34.05,longitude=-118.24,timezone='America/Los_Angeles',gender=None),'current'),
        ('定制依据：选终身',dict(year=1988,month=5,day=8,hour=8,minute=15,time_precision='exact',latitude=-37.81,longitude=144.96,timezone='Australia/Melbourne',gender='male'),'natal')]
cases=[]
for name,b in SPECIAL: cases.append({'name':name,'birth':b})
for i in range(290):
    lat,lon,tz=random.choice(PLACES)
    b=dict(year=random.randint(1940,2010),month=random.randint(1,12),day=random.randint(1,28),hour=random.randint(0,23),
           minute=None if random.random()<0.3 else random.randint(0,59),latitude=lat,longitude=lon,timezone=tz,
           gender=random.choice(['male','female','male','female',None]))
    cases.append({'name':f'随机{i+1}','birth':b})
for c in cases:
    c['birth'].setdefault('time_precision','hour' if c['birth']['minute'] is None else 'exact')
for name,b in SPECIAL_V13: cases.append({'name':name,'birth':b})
WHEN='2026-11-03T00:00:00Z'
for c in cases: c['when_utc']=WHEN; c['expected']=reading(c['birth'],WHEN,PRODUCTS)
for name,b,cb in CUSTOM: cases.append({'name':name,'birth':b,'when_utc':WHEN,'custom_basis':cb,'expected':reading(b,WHEN,PRODUCTS,cb)})
ERRORS=[('时间未知：拒算',dict(year=1990,month=1,day=1,hour=12,minute=None,time_precision='unknown',latitude=40.71,longitude=-74.0,timezone='America/New_York',gender=None)),
        ('hour 档却填了分钟：拒算',dict(year=1990,month=1,day=1,hour=12,minute=5,time_precision='hour',latitude=40.71,longitude=-74.0,timezone='America/New_York',gender=None)),
        ('经度跨度达30度：拒算',dict(year=1990,month=1,day=1,hour=12,minute=5,time_precision='exact',latitude=40.71,longitude=-74.0,longitude_range=[-90,-60],timezone='America/New_York',gender=None))]
for name,b in ERRORS: cases.append({'name':name,'birth':b,'when_utc':WHEN,'expected_error':True})
json.dump({'engine_version':'1.3.0','products':PRODUCTS,'cases':cases},open(os.path.join(os.path.dirname(__file__),'vectors_v1.3.0.json'),'w'),ensure_ascii=False,indent=1)
print(len(cases),'条用例已生成')
