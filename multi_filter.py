"""多仓配置识别与过滤。保守识别，避免仅凭名称误删。"""
import re

MULTI_MARKERS = re.compile(r'多仓|多线路仓库|multi.?repo|multi.?warehouse|多仓库', re.I)

def warehouse_document(config):
    # 修改说明：仅将以 urls 为主要内容、包含多个仓库 URL 的文档视为整份多仓。
    if not isinstance(config, dict) or isinstance(config.get('sites'), list) and config['sites']:
        return False
    entries = config.get('urls')
    return (isinstance(entries, list) and len(entries) >= 2 and
            all(isinstance(x, dict) and isinstance(x.get('url'), str) and
                x['url'].startswith(('http://', 'https://')) for x in entries))

def warehouse_entry(entry):
    # 修改说明：名称标记 + 接口/键标记同时命中才删除；单独含“多仓”不误删。
    if not isinstance(entry, dict):
        return False
    name = str(entry.get('name', ''))
    marker = ' '.join(str(entry.get(k, '')) for k in ('key', 'api', 'type'))
    return bool(MULTI_MARKERS.search(name) and MULTI_MARKERS.search(marker))

def filter_multi(config, source, report):
    if warehouse_document(config):
        report['skipped_documents'].append({'source': source, 'reason': '顶层 urls 包含多个仓库订阅入口，且无正常 sites'})
        return None
    output = dict(config)
    if isinstance(output.get('sites'), list):
        kept = []
        for entry in output['sites']:
            if warehouse_entry(entry):
                report['removed_entries'].append({'source': source, 'name': entry.get('name', ''), 'key': entry.get('key', ''), 'api': entry.get('api', ''), 'reason': '名称与接口/键同时具有多仓特征'})
            else:
                kept.append(entry)
        output['sites'] = kept
    return output
