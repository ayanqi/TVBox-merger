"""规则分类、保守去重及依赖继承。"""
import copy, json, re
from urllib.parse import urljoin
from pathlib import Path

# V6.1：还原 GitHub 原始地址，保留分支、路径、查询参数和 MD5。
PROXY_HOSTS = r'(?:gh-proxy\.com|gh-proxy\.org|ghproxy\.com|ghproxy\.net|gh\.llkk\.cc|ghfast\.top|mirror\.ghproxy\.com|ghp\.ci|ghproxy\.cn|github\.moeyy\.xyz|raw\.gitmirror\.com|cf\.ghproxy\.cc|ghfile\.geekertao\.top|gh\.halonice\.com|down\.nigx\.cn)'
CDN_HOSTS = r'(?:(?:cdn|fastly|gcore|testingcf)\.jsdelivr\.net|cdn\.jsdmirror\.com)'

def direct_url(v):
    if not isinstance(v,str): return v
    v=re.sub(r'https?://'+PROXY_HOSTS+r'/(?:https?:/{0,2})?(?=raw\.githubusercontent\.com/|github\.com/)', 'https://',v,flags=re.I)
    wrapper=r'https?://'+PROXY_HOSTS+r'/(?=https?://(?:'+PROXY_HOSTS+r'|raw\.githubusercontent\.com|github\.com|'+CDN_HOSTS+r')/)'
    while re.search(wrapper,v,re.I): v=re.sub(wrapper,'',v,flags=re.I)
    v=re.sub(r'https?://'+CDN_HOSTS+r'/gh/([^/\s@]+/[^/\s@]+)@([^/\s]+?)/',r'https://raw.githubusercontent.com/\1/\2/',v,flags=re.I)
    return re.sub(r'https?://github\.com/([^/\s]+/[^/\s]+)/(?:blob|raw)/',r'https://raw.githubusercontent.com/\1/',v,flags=re.I)

def raw_jar(v): return direct_url(v)

def normalize_links(value, report, path=''):
    # 递归处理配置内的 URL，包括嵌套 EXT 与直播；不改正则及脚本正文。
    if isinstance(value,dict):
        return {k:(v if k in ('regex','regexp','script','rule') else normalize_links(v,report,path+'/'+k)) for k,v in value.items()}
    if isinstance(value,list): return [normalize_links(v,report,path+'/'+str(i)) for i,v in enumerate(value)]
    if isinstance(value,str):
        new=direct_url(value)
        if new!=value:
            stats=report.setdefault('direct_url_rewrites',{}); stats[path.split('/')[1] if '/' in path else path]=stats.get(path.split('/')[1] if '/' in path else path,0)+1
        return new
    return value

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
    # V3：可选来源映射，手工文件未提供真实地址时不猜测。
    source=direct_url(report.get('source_bases',{}).get(source,source))
    c=normalize_links(copy.deepcopy(config),report)
    def resolve(v):
        if isinstance(v,str) and v.startswith(('./','../','/')) and source.startswith(('http://','https://')):
            return urljoin(source,v)
        return v
    # 修改：仅递归已知资源字段，不修改普通正则或分类文本。
    def walk(v, key=''):
        if isinstance(v,dict): return {k:walk(x,k) for k,x in v.items()}
        if isinstance(v,list): return [walk(x,key) for x in v]
        if key in ('jar','spider','api','ext','url','userScript','json','token','logo','wallpaper','epg') and isinstance(v,str):
            if v.startswith(('./','../')) and not source.startswith(('http://','https://')):
                report.setdefault('warnings',[]).append({'source':source,'field':key,'reason':'本地相对资源未确认部署'})
            v=resolve(v)
            if key in ('jar','spider'): v=raw_jar(v)
            if v.startswith('https://https://'): v=v[8:]
        return v
    c=walk(c)
    for s in c.get('sites',[])+c.get('lives',[]):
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
            key=r['url']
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
        # 修改：只清理明确的切片风险，不删除 AI/AI2 或正常嗅探。
        name=str(r.get('name','')); hs=r.get('hosts',[])
        if isinstance(r.get('script'),list):
            r['script']=unique([x.replace('#playleftiframe','#playleft iframe').replace('swal-buttonswal-button--confirm','swal-button--confirm').replace('swal-button swal-button--confirm','swal-button--confirm') if isinstance(x,str) else x for x in r['script']])
        if isinstance(r.get('regex'),list):
            keep=[]
            for x in r['regex']:
                bad=isinstance(x,str) and (bool(re.fullmatch(r'\d+(?:\.\d+)?',x)) or '#EXT-X-DISCONTINUITY' in x or '#EXT-X-KEY' in x or bool(re.search(r'\{18,?\}|\{11\}',x)) or ('1o' in x and '.ts' in x) or ('*' in hs and ('广告' in name or '廣告' in name)) or ('magnet' in hs and x.replace(' ','') in {'com','cn','top','最新','更新','直播','更多','社区','社區','有趣'}))
                if bad: events.append({'removed_risky_regex':x,'name':name})
                else: keep.append(x)
            if not keep and r['regex']: continue
            r['regex']=keep
        # 相同算法及相同作用域才合并排除项；AI 与 AI2 不视为重复。
        ai=r.get('rules'); is_ai=isinstance(ai,list) and len(ai)==1 and isinstance(ai[0],dict) and ai[0].get('regexp') in ('AI','AI2')
        if is_ai:
            key=signature({k:v for k,v in r.items() if k not in ('name','disable')})
            if key in groups: groups[key]['disable']=unique(groups[key].get('disable',[])+r.get('disable',[])); continue
            groups[key]=r
        elif set(r)=={'name','hosts','regex'} and isinstance(hs,list) and (hs==['magnet'] or all(isinstance(x,str) and '#EXTINF' in x for x in r['regex'])):
            # 修改：相同作用域合并；不同作用域不做笛卡尔积。
            key=signature(['ad_regex',sorted(hs)])
            if key in groups: groups[key]['regex']=unique(groups[key]['regex']+r['regex']); continue
            groups[key]=r
        key=signature({k:v for k,v in r.items() if k!='name'})
        if key not in seen: seen.add(key); out.append(r)
    # 修改：逐项去重已知广告匹配，只去掉同一域名和表达式的重复组合。
    pairs=set(); compact=[]
    for r in out:
        if isinstance(r,dict) and set(r)=={'name','hosts','regex'} and (r['hosts']==['magnet'] or all(isinstance(x,str) and '#EXTINF' in x for x in r['regex'])):
            grouped={}
            for h in r['hosts']:
                patterns=[]
                for x in r['regex']:
                    k=(h,x)
                    if k not in pairs: pairs.add(k); patterns.append(x)
                if patterns: grouped.setdefault(tuple(patterns),[]).append(h)
            for patterns,scope in grouped.items(): compact.append(dict(r,hosts=scope,regex=list(patterns)))
        else: compact.append(r)
    out=compact
    # V3：已知暴风规则统一为单行切片匹配，去除过宽作用域。
    storm=[]; rest=[]; position=None
    for r in out:
        if isinstance(r,dict) and set(r)=={'name','hosts','regex'} and r['regex'] and all('adjump' in x and '#EXTINF' in x for x in r['regex']):
            if position is None: position=len(rest)
            storm.extend(h for h in r['hosts'] if h not in ('bf','c1'))
            continue
        if isinstance(r,dict) and set(r)=={'name','hosts','regex'}:
            r['regex']=[x for x in r['regex'] if not (isinstance(x,str) and (x.startswith('#EXTINF:2\\.933333,') or ('1171' in x and '1171(057)' not in x and 'ffzy' in str(r['hosts']))))]
            if not r['regex']: continue
        rest.append(r)
    if storm: rest.insert(position,{'name':'暴风广告','hosts':unique(storm),'regex':[r'#EXTINF[^\r\n]*\r?\n[^\r\n]*adjump[^\r\n]*?\.ts[^\r\n]*(?:\r?\n|$)']})
    out=rest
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

# V3：仅合并请求目标及关键执行参数相同的 CMS/直播配置。
def dedup_resources(d, report):
    from urllib.parse import urlsplit, urlunsplit
    events=report.setdefault('resource_cleanup',[])
    def endpoint(u):
        if not isinstance(u,str): return u
        p=urlsplit(u)
        if p.scheme not in ('http','https'): return u
        return urlunsplit((p.scheme,p.netloc.lower(),p.path,p.query,p.fragment))
    for field in ('sites','lives','parses'):
        seen={}; out=[]
        for r in d.get(field,[]):
            if not isinstance(r,dict): out.append(r); continue
            if field=='parses' and isinstance(r.get('ext'),dict) and isinstance(r['ext'].get('flag'),list):
                r['ext']['flag']=unique(r['ext']['flag'])
            cms=field=='sites' and str(r.get('type')) in ('0','1') and str(r.get('api','')).startswith(('http://','https://'))
            if field=='sites' and not cms: out.append(r); continue
            k={a:b for a,b in r.items() if a not in ('name','key')}
            if cms:
                k={a:b for a,b in k.items() if a not in ('searchable','quickSearch','filterable','timeout')}
                k['api']=endpoint(k['api']); k['type']=str(k['type'])
            elif 'url' in k: k['url']=endpoint(k['url'])
            sig=signature(k)
            if sig not in seen: seen[sig]=r; out.append(r); continue
            prev=seen[sig]
            if cms:
                for f in ('searchable','quickSearch','filterable'):
                    if f in prev and f in r and prev[f] in (0,1) and r[f] in (0,1): prev[f]=max(prev[f],r[f])
                    elif f not in prev and f in r: prev[f]=r[f]
                if 'timeout' not in prev and 'timeout' in r: prev['timeout']=r['timeout']
            events.append({'field':field,'removed_duplicate':r.get('key',r.get('name'))})
        if field in d: d[field]=out
    return d

# V3：校验远程插件字节，不执行插件；失败记入报告而不是替换成其他 JAR。
def audit_jars(d, report, timeout=8):
    # V5：同一 URL 只下载一次，分别核对各引用的 MD5。
    import hashlib, io, zipfile, urllib.request
    refs=unique([d.get('spider')]+[s.get('jar') for f in ('sites','lives') for s in d.get(f,[]) if isinstance(s,dict)])
    cache={}; results=[]
    for ref in refs:
        if not isinstance(ref,str) or not ref: continue
        url,sep,md5=ref.partition(';md5;')
        if url not in cache:
            try:
                if url.startswith(('http://','https://')):
                    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'TVBox-Merger/6.0'}),timeout=timeout) as f: data=f.read(32*1024*1024+1)
                elif url.startswith(('./','../')) and Path(url).is_file():
                    with Path(url).open('rb') as f: data=f.read(32*1024*1024+1)
                else: raise ValueError('unresolved local path')
                if len(data)>32*1024*1024: raise ValueError('size limit')
                if not zipfile.is_zipfile(io.BytesIO(data)): raise ValueError('not ZIP/JAR')
                cache[url]={'status':'ok','md5':hashlib.md5(data).hexdigest(),'sha256':hashlib.sha256(data).hexdigest()}
            except Exception as e: cache[url]={'status':'warning','error':str(e)}
        item=dict(cache[url],url=url,ref=ref)
        if item['status']=='ok' and sep and item['md5'].lower()!=md5.lower(): item.update(status='warning',error='MD5 mismatch')
        results.append(item)
    report['jar_audit']=results
    report['jar_download_urls']=len(cache)

# V4：仅使用报告中已通过校验且哈希相同的插件作为替代；未知路径不猜测。
def finalize(d, report, history=None):
    history=history or {}; events=report.setdefault('final_cleanup',[])
    good={}; bad=set()
    for a in history.get('jar_audit',[]):
        if a.get('status')=='ok' and re.fullmatch('[0-9a-fA-F]{32}',a.get('md5','')):
            good.setdefault(a['md5'].lower(),[]).append(a['url'])
        elif a.get('status')=='warning': bad.add(a['url'])
    def fix(ref):
        if not isinstance(ref,str): return ref
        url,sep,md5=ref.partition(';md5;')
        if sep and md5.lower() in good and (url in bad or url.startswith(('https://gh-proxy.com/','./','../'))):
            candidates=[u for u in good[md5.lower()] if u.startswith('https://') and not u.startswith('https://gh-proxy.com/')]
            if candidates:
                new=candidates[0]+sep+md5; events.append({'jar_replaced':url,'replacement':candidates[0]}); return new
        return ref
    if 'spider' in d:d['spider']=fix(d['spider'])
    for field in ('sites','lives'):
        for s in d.get(field,[]):
            if isinstance(s,dict) and 'jar' in s:s['jar']=fix(s['jar'])
    # V4：索尼仅保留明确路径特征，避免宽泛 original 匹配；匹配单个切片。
    for r in d.get('rules',[]):
        if set(r)=={'name','hosts','regex'} and r['hosts']==['suonizy'] and r['regex'] and all('p1ayer' in x or 'original' in x for x in r['regex']):
            r['regex']=[r'#EXTINF[^\r\n]*\r?\n[^\r\n]*(?:p1ayer|/video/original)[^\r\n]*?\.ts[^\r\n]*(?:\r?\n|$)']
    # V4：标记不可用依赖，不删除资源或换用不同哈希的插件。
    for field in ('sites','lives'):
        for s in d.get(field,[]):
            if not isinstance(s,dict):continue
            ref=s.get('jar',''); url=ref.partition(';md5;')[0] if isinstance(ref,str) else ''
            if url in bad or url.startswith(('./','../')): events.append({'unresolved_jar':url,'field':field,'key':s.get('key',s.get('name'))})
    return d

# V5：隔离无效资源，原始来源不修改，下次更新可自动恢复。
def prune(d, report, policy=None):
    policy=policy or {}; quarantine=[]
    audits={a.get('ref',a.get('url')):a for a in report.get('jar_audit',[])}
    for field in ('sites','lives','parses'):
        kept=[]
        for r in d.get(field,[]):
            reason=None
            if isinstance(r,dict):
                if field=='sites' and 'api' in r and not r['api']: reason='empty API'
                elif field=='parses' and r.get('url') in ('','自定义解析链接'): reason='placeholder parser'
                ref=r.get('jar'); audit=audits.get(ref,{})
                if ref and audit.get('status')=='warning' and audit.get('error') in ('not ZIP/JAR','HTTP Error 404: Not Found','MD5 mismatch','unresolved local path'): reason=audit['error']
                if isinstance(ref,str) and ref.startswith(('./','../')) and not (Path.cwd()/ref.partition(';md5;')[0]).is_file(): reason='unresolved local JAR'
            if reason: quarantine.append({'field':field,'reason':reason,'entry':r})
            else: kept.append(r)
        if field in d: d[field]=kept
    # 网络规则默认不变，用户可显式停用指定项；两种代理表示同步。
    blocked=set(policy.get('disable_proxy',[]))
    if 'proxy' in d: d['proxy']=[x for x in d['proxy'] if x not in blocked]
    for r in d.get('rules',[]):
        if isinstance(r,dict) and r.get('name')=='proxy': r['hosts']=[x for x in r.get('hosts',[]) if x not in blocked]
    if policy.get('disable_hosts'): d['hosts']=[]
    report['quarantined_count']=len(quarantine)
    return quarantine

# V6：只使用本轮实际验证的相同 SHA256 插件，保留备用地址记录。
def canonical_jars(d, report):
    groups={}; mapping={}; backups=[]
    for a in report.get('jar_audit',[]):
        if a.get('status')=='ok' and a.get('sha256') and a.get('ref'):
            groups.setdefault(a['sha256'],[]).append(a['ref'])
    for digest,refs in groups.items():
        refs=unique(refs)
        if len(refs)<2: continue
        primary=min(refs,key=lambda x:(x!=d.get('spider'),not x.startswith('https://raw.githubusercontent.com/'),not x.startswith('https://'),len(x),x))
        # 保留每个引用原有的校验约束，避免去重时丢失 MD5。
        for r in refs:
            if ';md5;' not in r or ';md5;' in primary:
                mapping[r]=primary
        backups.append({'sha256':digest,'primary':primary,'alternatives':[r for r in refs if r!=primary]})
    for field in ('sites','lives'):
        for r in d.get(field,[]):
            if isinstance(r,dict) and r.get('jar') in mapping: r['jar']=mapping[r['jar']]
    report['jar_equivalents']=backups
    return d

# V6：只识别明确资源字段的相对路径，不将分类值、正则当作文件。
def missing_paths(value, root, key=''):
    if isinstance(value,dict):
        return [p for k,v in value.items() for p in missing_paths(v,root,k)]
    if isinstance(value,list): return [p for v in value for p in missing_paths(v,root,key)]
    if key in ('api','ext','jar','json','url','userScript','token') and isinstance(value,str) and value.startswith(('./','../')):
        path=value.partition(';md5;')[0]
        if not (root/path).is_file(): return [path]
    return []

def final_rules(d, report):
    # V6：仅转换已知的广告文件名表达式，保持大小写及捕获语义。
    for r in d.get('rules',[]):
        if not isinstance(r,dict): continue
        if isinstance(r.get('regex'),list):
            patterns=[]
            for p in r['regex']:
                m=re.fullmatch(r'#EXTINF\.\*\?\\s\+\.\*\?([A-Za-z0-9()]+)\.\*\?\\\.ts(?:\\s\+)?',p) if isinstance(p,str) else None
                if m: p=r'#EXTINF[^\r\n]*\r?\n[^\r\n]*'+m.group(1)+r'[^\r\n]*?\.ts[^\r\n]*(?:\r?\n|$)'
                patterns.append(p)
            r['regex']=unique(patterns)
        if isinstance(r.get('script'),list):
            r['script']=unique([('try{'+p+'}catch(e){}') if isinstance(p,str) and '.click()' in p and not p.startswith('try{') else p for p in r['script']])
    return d

def validate_final(d):
    # V6：发布前强制验收，网络规则保持原有兼容格式。
    urls=[x['url'] for x in d.get('doh',[])]
    assert len(urls)==len(set(urls)) and all(u.startswith('https://') for u in urls)
    assert all('hosts' not in x and 'host' not in x for x in d.get('doh',[]))
    keys=[s['key'] for s in d.get('sites',[]) if s.get('key')]
    assert len(keys)==len(set(keys))
    refs=[d.get('spider','')]+[s.get('jar','') for f in ('sites','lives') for s in d.get(f,[])]
    assert not any('mirror.ghproxy.com/' in x for x in refs if isinstance(x,str))
    assert len(d.get('rules',[]))==len(unique(d.get('rules',[])))
