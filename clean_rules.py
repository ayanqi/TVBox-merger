"""规则分类、保守去重及依赖继承。"""
import copy, json, re
from urllib.parse import urljoin

def signature(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)

def unique(items):
    seen=set(); out=[]
    for x in items:
        k=signature(x)
        if k not in seen: seen.add(k); out.append(x)
    return out

def prepare(config, source, report):
    # 修改：在合并前继承各仓库的 JAR，避免全局 JAR 覆盖原依赖。
    c=copy.deepcopy(config)
    def resolve(v):
        if isinstance(v,str) and v.startswith(('./','../','/')) and source.startswith(('http://','https://')):
            return urljoin(source,v)
        return v
    if 'spider' in c: c['spider']=resolve(c['spider'])
    for s in c.get('sites',[]):
        if not isinstance(s,dict): continue
        if str(s.get('api','')).startswith('csp_') and not s.get('jar') and c.get('spider'):
            s['jar']=c['spider']
        for k in ('jar','api','ext'):
            if k in s: s[k]=resolve(s[k])
        if str(s.get('api','')).startswith('csp_') and not s.get('jar'):
            report.setdefault('warnings',[]).append({'source':source,'site':s.get('key'),'reason':'CSP 无明确 JAR'})
        if str(s.get('jar','')).startswith(('./','../','/')):
            report.setdefault('warnings',[]).append({'source':source,'site':s.get('key'),'reason':'本地 JAR 相对路径需人工确认'})
    return c

def clean(config, report):
    # 修改：DoH 仅保留 DNS，代理与映射分别归类；未知结构保留报告。
    d=copy.deepcopy(config); events=report.setdefault('rule_cleanup',[])
    rules=list(d.get('rules',[])); dns={}; proxy=list(d.get('proxy',[])); hosts=list(d.get('hosts',[])); out=[]
    for r in d.get('doh',[]):
        if isinstance(r,dict) and isinstance(r.get('url'),str) and r['url'].startswith('https://') and 'hosts' not in r:
            r=dict(r); r['url']=r['url'].replace('https://dns.quad9.net/dns-quer','https://dns.quad9.net/dns-query') if r['url']=='https://dns.quad9.net/dns-quer' else r['url']
            key=str(r.get('name') or r['url']).casefold()
            if key in dns:
                if dns[key]['url']==r['url']: dns[key]['ips']=unique(dns[key].get('ips',[])+r.get('ips',[]))
                else: events.append({'doh_conflict':r,'kept':dns[key]})
            else: dns[key]=r
        elif isinstance(r,dict) and ('hosts' in r or 'host' in r): rules.append(r); events.append({'moved_from_doh':r.get('name')})
        else: events.append({'invalid_doh':r})
    if 'doh' in d: d['doh']=list(dns.values())
    had_rule_proxy=False; seen=set(); groups={}
    for r in rules:
        if not isinstance(r,dict): out.append(r); continue
        if r.get('name')=='proxy' and isinstance(r.get('hosts'),list): proxy+=r['hosts']; had_rule_proxy=True; continue
        r=copy.deepcopy(r)
        for k in ('hosts','regex','script','disable','rules'):
            if isinstance(r.get(k),list): r[k]=unique(r[k])
        # 仅过滤明确的高风险广告表达式，不触碰普通嗅探或 AI 算法。
        name=str(r.get('name','')); hs=r.get('hosts',[])
        if isinstance(r.get('regex'),list):
            keep=[]
            for s in r['regex']:
                bad=isinstance(s,str) and (('[a-z0-9]{18,}' in s) or ('卧龙' in name and '#EXT-X-DISCONTINUITY' in s) or ('magnet' in hs and s in {'com','cn','top','最新','更新','直播','更多','社区','社區'}))
                if bad: events.append({'removed_risky_regex':s,'name':name})
                else: keep.append(s)
            if not keep and r['regex']: continue
            r['regex']=keep
        # 相同算法及相同作用域才合并排除项；AI 与 AI2 不视为重复。
        ai=r.get('rules'); is_ai=isinstance(ai,list) and len(ai)==1 and isinstance(ai[0],dict) and ai[0].get('regexp') in ('AI','AI2')
        if is_ai:
            key=signature({k:v for k,v in r.items() if k not in ('name','disable')})
            if key in groups: groups[key]['disable']=unique(groups[key].get('disable',[])+r.get('disable',[])); continue
            groups[key]=r
        elif set(r)=={'name','hosts','regex'} and (hs==['magnet'] or ('广告' in name or '廣告' in name)):
            key=signature(['ad_regex',sorted(hs)])
            if key in groups: groups[key]['regex']=unique(groups[key]['regex']+r['regex']); continue
            groups[key]=r
        key=signature({k:v for k,v in r.items() if k!='name'})
        if key not in seen: seen.add(key); out.append(r)
    proxy_clean=[]
    for h in unique(proxy):
        if isinstance(h,str) and '=' in h: hosts.append(h)
        else: proxy_clean.append(h)
    if 'proxy' in d or had_rule_proxy: d['proxy']=proxy_clean
    if had_rule_proxy: out.insert(0,{'name':'proxy','hosts':proxy_clean.copy()})
    if 'rules' in d or out: d['rules']=out
    mapping={}
    for h in unique(hosts):
        key=h.split('=',1)[0].strip().lower() if isinstance(h,str) else signature(h)
        if key in mapping and mapping[key]!=h: events.append({'hosts_conflict':h,'kept':mapping[key]})
        else: mapping[key]=h
    if 'hosts' in d or hosts: d['hosts']=list(mapping.values())
    if 'ads' in d:
        protected={'cdn.bootcss.com','ae01.alicdn.com','api.htpan.net'}
        d['ads']=[]
        for a in unique(config['ads']):
            if isinstance(a,str) and (a.lower() in protected or a.startswith(('http://','https://'))): events.append({'removed_risky_ads':a})
            else: d['ads'].append(a)
    return d
