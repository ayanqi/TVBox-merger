"""V8: 资源站级去重，备用资源完整保留。"""
import json,re
from urllib.parse import urlsplit,parse_qsl
from clean_rules import signature
ALIASES={}
for name,hosts in {'森林':'slapibf.com beiyong.slapibf.com','无尽':'api.wujinapi.com api.wujinapi.me api.wujinapi.net api.wujinapi.cc','光速':'api.guangsuapi.com','量子':'cj.lziapi.com lzizy1.com','非凡':'ffzy.tv ffzy5.tv cj.ffzyapi.com','暴风':'bfzyapi.com','红牛':'www.hongniuzy2.com hongniuzy2.com api.hnzy2.com','豪华':'haohuazy.com hhzyapi.com','百度':'api.apibdzy.com','虎牙':'huyazy.net www.huyaapi.com','极速':'jszyapi.com','新浪':'api.xlzy.com api.xinlangapi.com','闪电':'api.sdzy.com xsd.sdzyapi.com sdzyapi.com','如意':'api.ryzy.com cj.rycjapi.com','索尼':'suonizy.net suoniapi.com','优质':'api.yzzy.com api.1080zyku.com','卧龙':'collect.wolongzyw.com','快看':'www.kuaikan-api.com','360':'360zy.com'}.items():
    ALIASES.update({h:name for h in hosts.split()})

def provider(s):
    u=s.get('api','')
    if str(s.get('type')) in ('0','1') and isinstance(u,str) and u.startswith(('http://','https://')):
        p=urlsplit(u); h=p.hostname or ''
        if h in ALIASES: return ('provider',ALIASES[h])
        # 未知资源站仅合并标准 CMS 接口；保留其他查询参数。
        if '/provide/vod' in p.path:
            return ('cms',h,p.path.split('/provide/vod')[0],tuple((k,v) for k,v in parse_qsl(p.query) if (k,v)!=('ac','list')))
        return ('cms-exact',p.scheme,h,p.path.rstrip('/'),p.query)
    return ('other',signature({k:v for k,v in s.items() if k not in ('name','key','searchable','quickSearch','filterable','timeout')}))

def dedup_sites(d,report,policy=None):
    policy=policy or {}; groups={}; backups=[]; output=[]
    for s in d.get('sites',[]):
        if not isinstance(s,dict): continue
        groups.setdefault(provider(s),[]).append(s)
    tool=re.compile(r'^(?:配置中心|Token设置|应用商店|使用说明|网盘配置|接口配置)$',re.I)
    for key,items in groups.items():
        def score(s):
            u=str(s.get('api','')); return (not bool(s.get('status') is False),str(s.get('type'))=='1',u.startswith('https://'),not ('/from/' in u or '?' in u or '/at/' in u),s.get('searchable')==1,s.get('filterable')==1,s.get('quickSearch')==1,not bool(s.get('playUrl')))
        primary=max(items,key=score); output.append(primary)
        for s in items:
            if s is not primary: backups.append({'provider':str(key[1]) if key[0]=='provider' else key[0],'primary':primary.get('key'),'entry':s})
        name=re.sub(r'[\W_]+','',str(primary.get('name','')))
        if tool.fullmatch(name) or primary.get('key') in policy.get('disable_search_keys',[]):
            primary.update(searchable=0,quickSearch=0,filterable=0)
    d['sites']=output; report['provider_backups']=len(backups)
    report['provider_counts']={k[1]:len(v) for k,v in groups.items() if k[0]=='provider'}
    return backups
