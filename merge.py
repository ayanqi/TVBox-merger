#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox JSON 配置合并工具，支持 URL、本地文件、去重和输出。"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from multi_filter import filter_multi
from dedup_sites import dedup_sites
from clean_rules import prepare, clean, signature, dedup_resources, audit_jars, finalize, prune, canonical_jars, final_rules, missing_paths, validate_final, unique, direct_url, normalize_links
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

LIST_KEYS = ('sites', 'lives', 'parses', 'flags', 'rules', 'ads')

def read_source(source, timeout=15):
    # 修改说明：同时支持网络 URL 和本地 JSON 文件，自动处理 UTF-8 BOM。
    if source.startswith(('http://', 'https://')):
        req = urllib.request.Request(source, headers={'User-Agent': 'Mozilla/5.0 TVBox-Merger/1.0'})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = response.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                raise ValueError('文件超过 10MB 限制')
    else:
        data = Path(source).read_bytes()
    text = data.decode('utf-8-sig').strip()
    # 修改说明：兼容部分配置使用的 JSON 注释及尾随逗号（不会破坏字符串内的 URL）。
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        text = strip_json_comments(text)
        text = re.sub(r',\s*([}\]])', r'\1', text)
        return json.loads(text)

def strip_json_comments(text):
    out = []
    i = 0
    quoted = False
    escaped = False
    while i < len(text):
        c = text[i]
        if quoted:
            out.append(c)
            if escaped:
                escaped = False
            elif c == '\\':
                escaped = True
            elif c == '"':
                quoted = False
            i += 1
        elif c == '"':
            quoted = True
            out.append(c)
            i += 1
        elif text.startswith('//', i):
            i = text.find('\n', i)
            if i < 0:
                break
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            if end < 0:
                raise ValueError('未结束的块注释')
            i = end + 2
        else:
            out.append(c)
            i += 1
    return ''.join(out)

def normalized_address(value):
    if not isinstance(value, str):
        return ''
    value = value.strip()
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() in ('http', 'https') and parts.netloc:
            host = parts.netloc.lower()
            if parts.scheme.lower() == 'http' and host.endswith(':80'):
                host = host[:-3]
            if parts.scheme.lower() == 'https' and host.endswith(':443'):
                host = host[:-4]
            return urlunsplit((parts.scheme.lower(), host, parts.path.rstrip('/') or '/', parts.query, ''))
    except ValueError:
        pass
    return value.rstrip('/')

def item_identity(item, group):
    # 修改说明：以实际接口地址优先去重，不同名称但同一接口仅保留首次出现的记录。
    if isinstance(item, str):
        return ('string', normalized_address(item))
    if not isinstance(item, dict):
        return ('value', json.dumps(item, sort_keys=True, ensure_ascii=False))
    # 修改：CSP 类名不是接口唯一标识，保留不同 ext、JAR 和其他功能参数。
    if group in ('lives','parses'):
        return ('functional',signature({k:v for k,v in item.items() if k!='name'}))
    if group == 'sites':
        return ('site', signature({k:v for k,v in item.items() if k not in ('name','key')}))
    return ('value', signature(item))

def merge_configs(configs):
    result = {}
    seen = {}
    stats = {}
    for config in configs:
        if not isinstance(config, dict):
            raise ValueError('配置根节点必须是 JSON 对象')
        for key, value in config.items():
            if isinstance(value, list):
                if key not in result:
                    result[key] = []
                    seen[key] = set()
                    stats[key] = 0
                if not isinstance(result[key], list):
                    continue
                for item in value:
                    identity = item_identity(item, key)
                    if identity in seen[key]:
                        stats[key] += 1
                    else:
                        seen[key].add(identity)
                        result[key].append(item)
            elif key not in result or result[key] in (None, '', {}, []):
                # 修改说明：非列表设置采用第一份有效配置，避免覆盖用户首选的全局设置。
                result[key] = value
    return result, stats

def main():
    parser = argparse.ArgumentParser(description='合并 TVBox JSON 配置，按接口地址去重')
    parser.add_argument('sources', nargs='*', help='网络 JSON URL 或本地文件路径')
    parser.add_argument('-o', '--output', default='merged_tvbox.json', help='输出 JSON 路径')
    parser.add_argument('--list', dest='list_file', help='文本文件，每行一个 URL 或文件路径')
    parser.add_argument('--timeout', type=int, default=15, help='每个网络源超时秒数')
    parser.add_argument('--report', default='merge_report.json', help='多仓过滤及合并报告输出路径')
    parser.add_argument('--upload-dir', default=None, help='手动上传 JSON 文件的目录，递归导入')
    parser.add_argument('--source-bases', default='source_bases.json')
    parser.add_argument('--audit-jars', action='store_true')
    parser.add_argument("--policy", default="policy.json")
    parser.add_argument("--quarantine", default="quarantine.json")
    parser.add_argument("--backup-sites", default="backup_sites.json")
    args = parser.parse_args()
    sources = list(args.sources)
    if args.list_file:
        sources += [line.strip() for line in Path(args.list_file).read_text(encoding='utf-8-sig').splitlines() if line.strip() and not line.lstrip().startswith('#')]
    # 修改说明：自动扫描仓库 manual_sources 中上传的 JSON 文件。
    if args.upload_dir:
        directory = Path(args.upload_dir)
        if directory.exists():
            sources += [str(f) for f in sorted(directory.rglob('*.json')) if f.is_file()]
    if not sources:
        # 修改：空来源不能覆盖已有订阅。
        print('未配置来源，停止发布', file=sys.stderr)
        return 1
    sources = list(dict.fromkeys(sources))
    configs = []
    report = {'generated_at_utc': datetime.now(timezone.utc).isoformat(), 'sources_total': len(sources), 'successful_sources': [], 'failed_sources': [], 'skipped_documents': [], 'removed_entries': []}
    if Path(args.source_bases).is_file():
        report['source_bases']=json.loads(Path(args.source_bases).read_text(encoding='utf-8'))
    for source in sources:
        try:
            config = read_source(direct_url(source), max(1, args.timeout))
            if not isinstance(config, dict):
                raise ValueError('根节点不是 JSON 对象')
            config = filter_multi(config, source, report)
            if config is None:
                print(f'[多仓整份跳过] {source}', file=sys.stderr)
                continue
            configs.append(prepare(config, source, report))
            report['successful_sources'].append(source)
            print(f'[成功] {source}', file=sys.stderr)
        except Exception as exc:
            report['failed_sources'].append({'source': source, 'error': str(exc)})
            print(f'[跳过] {source}: {exc}', file=sys.stderr)
    if not configs or report["failed_sources"]:
        print('错误：没有可合并的有效配置', file=sys.stderr)
        return 1
    merged, stats = merge_configs(configs)
    merged = clean(merged, report)
    # V4：利用上一轮报告修复同哈希依赖，再重新校验。
    previous={}
    if Path(args.report).is_file():
        try: previous=json.loads(Path(args.report).read_text(encoding='utf-8'))
        except (ValueError,OSError): pass
    merged=normalize_links(finalize(merged,report,previous),report)
    if args.audit_jars:
        audit_jars(merged, report)
        merged=canonical_jars(merged,report)
        global_url=str(merged.get('spider','')).partition(';md5;')[0]
        if global_url and not any(a.get('ref')==merged.get('spider') and a.get('status')=='ok' for a in report['jar_audit']):
            print('全局 JAR 校验失败，停止发布',file=sys.stderr)
            Path(args.report+'.failed').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            return 1
    policy=json.loads(Path(args.policy).read_text(encoding="utf-8")) if Path(args.policy).is_file() else {}
    merged=final_rules(merged,report)
    merged=dedup_resources(merged,report)
    quarantine=prune(merged,report,policy)
    # V6：根据仓库实际文件判断相对依赖；隔离后下轮可恢复。
    for field in ('sites','lives','parses'):
        kept=[]
        for entry in merged.get(field,[]):
            missing=missing_paths(entry,Path(args.output).resolve().parent)
            if missing: quarantine.append({'field':field,'reason':'missing relative dependency','paths':missing,'entry':entry})
            else: kept.append(entry)
        if field in merged: merged[field]=kept
    report['quarantined_count']=len(quarantine)
    # V8: 先隔离无效依赖，再选择主源，备用接口不参与搜索。
    backups=dedup_sites(merged,report,policy)
    merged.pop('warningText',None)
    merged['name']=policy.get('name','TVBox AutoMerge')
    merged['rules']=unique(merged.get('rules',[]))
    # 修改：发布前检查已知不兼容 JAR 和 DNS 重复。
    refs=[merged.get('spider','')]+[s.get('jar','') for s in merged.get('sites',[]) if isinstance(s,dict)]
    if any('mirror.ghproxy.com/' in x for x in refs if isinstance(x,str)):
        raise ValueError('仍存在不兼容 JAR 镜像')
    if len({x['url'] for x in merged.get('doh',[])}) != len(merged.get('doh',[])):
        raise ValueError('DoH URL 重复')
    # 修改：不同源可能使用相同 key，保留资源并分配唯一键。
    used = set()
    for site in merged.get("sites", []):
        if not isinstance(site, dict) or not site.get("key"): continue
        key = str(site["key"]); base = key; n = 2
        while key in used:
            key = f"{base}_{n}"; n += 1
        site["key"] = key; used.add(key)
    if not merged.get("sites") and not merged.get("lives"):
        print("错误：无有效点播或直播，保留旧配置", file=sys.stderr)
        return 1
    validate_final(merged)
    report['deduplicated_by_field'] = stats
    report['retained_by_field'] = {k: len(v) for k, v in merged.items() if isinstance(v, list)}
    # V5：统一输出，报告绑定正式 JSON 的 SHA256。
    import hashlib
    payload=json.dumps(merged,ensure_ascii=False,indent=2)+'\n'
    report['version']='8.0-provider'
    report['output_sha256']=hashlib.sha256(payload.encode('utf-8')).hexdigest()
    outputs=[(args.backup_sites,json.dumps(backups,ensure_ascii=False,indent=2)+"\n"),(args.output,payload),(args.quarantine,json.dumps(quarantine,ensure_ascii=False,indent=2)+'\n'),(args.report,json.dumps(report,ensure_ascii=False,indent=2)+'\n')]
    staged=[]
    try:
        for name,text in outputs:
            target=Path(name); temp=target.with_name(target.name+'.tmp'); temp.write_bytes(text.encode('utf-8')); json.loads(temp.read_bytes()); staged.append((temp,target))
        for temp,target in staged: temp.replace(target)
    finally:
        for temp,target in staged: temp.unlink(missing_ok=True)
    print(f'已输出 {args.output}，成功来源 {len(configs)}/{len(sources)}')
    for key, removed in stats.items():
        print(f'  {key}: {len(merged[key])} 条，去重 {removed} 条')
    return 0

if __name__ == '__main__':
    sys.exit(main())
