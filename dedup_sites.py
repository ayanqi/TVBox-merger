# -*- coding: utf-8 -*-
"""V10.1 资源级去重：CMS 按资源站、CSP 按功能依赖、直播按真实地址、解析按接口。"""
import copy
import re
from urllib.parse import urlsplit, parse_qs

from clean_rules import signature, unique

# 修改：恢复 V8 内置资源站识别表（V9 默认为空导致退步）；policy.json 可追加
DEFAULT_ALIASES = {
    "森林": "slapibf.com beiyong.slapibf.com",
    "无尽": "api.wujinapi.com api.wujinapi.me api.wujinapi.net api.wujinapi.cc",
    "光速": "api.guangsuapi.com",
    "量子": "cj.lziapi.com lzizy1.com",
    "非凡": "ffzy.tv ffzy5.tv cj.ffzyapi.com",
    "暴风": "bfzyapi.com",
    "红牛": "www.hongniuzy2.com hongniuzy2.com api.hnzy2.com",
    "豪华": "haohuazy.com hhzyapi.com",
    "百度": "api.apibdzy.com",
    "虎牙": "huyazy.net www.huyaapi.com",
    "极速": "jszyapi.com",
    "新浪": "api.xlzy.com api.xinlangapi.com",
    "闪电": "api.sdzy.com xsd.sdzyapi.com sdzyapi.com",
    "如意": "api.ryzy.com cj.rycjapi.com",
    "索尼": "suonizy.net suoniapi.com",
    "优质": "api.yzzy.com api.1080zyku.com",
    "卧龙": "collect.wolongzyw.com",
    "快看": "www.kuaikan-api.com",
    "360": "360zy.com",
    "金鹰": "jinyingzy.com jyzyapi.com api.jyzy.com",
    "U酷": "api.ukuapi88.com api.ukuapi.com api.ukuzy.com",
    "速播": "subocaiji.com subocj.com www.suboziyuan.net",
    "最大": "api.zuidapi.com zuidazy.me",
    "酷点": "api.kuapi.cc kudian10.com",
    "CK": "ckzy.me api.ckzy.com",
    "飞速": "feisuzy.com www.feisuzyapi.com",
    "茅台": "caiji.maotaizy.cc mtzy5.com",
    "快车": "caiji.kczyapi.com api.kczy.com",
    "天涯": "tyyszy.com tyyszyapi.com",
    "飘花": "www.zzrhgg.com www.ahjiuman.com",
    "越南": "vnzyz.com api.vnzyz.com",
}

TOOL_NAMES = {"配置中心", "token设置", "网盘配置", "接口配置", "应用商店", "使用说明"}


def alias_table(policy):
    table = {h: name for name, hosts in DEFAULT_ALIASES.items() for h in hosts.split()}
    table.update(policy.get("provider_aliases", {}))
    return table


def norm_url(url):
    """统一协议、大小写、尾部斜杠及 ac=list，用于判断同一接口。"""
    if not isinstance(url, str):
        return url
    p = urlsplit(url.strip())
    if p.scheme not in ("http", "https"):
        return url.strip()
    query = "&".join(sorted(q for q in p.query.split("&") if q and q != "ac=list"))
    # V10.1：保留端口，不同端口视为不同服务
    host = (p.hostname or "").lower() + (f":{p.port}" if p.port else "")
    return f"{host}{p.path.rstrip('/')}" + (f"?{query}" if query else "")


def real_live_url(url):
    """本地代理 127.0.0.1:9978/proxy?...url=X 识别为 X 本身。"""
    if isinstance(url, str) and url.startswith(("http://127.0.0.1", "http://localhost")):
        inner = parse_qs(urlsplit(url).query).get("url")
        if inner and inner[0]:
            return inner[0]
        m = re.search(r"/(https?://.+)$", url)
        if m:
            return m.group(1)
    return url


def empty(value):
    return value in (None, "", {}, [])


def site_key(site, aliases):
    api = site.get("api", "")
    if str(site.get("type")) in ("0", "1") and isinstance(api, str) and api.startswith(("http://", "https://")):
        host = (urlsplit(api).hostname or "").lower()
        if host in aliases:
            return ("provider", aliases[host])
        path = urlsplit(api).path
        # 同站点的标准 CMS 接口（provide/vod、xml/json 变体）归为一组
        if "/provide/vod" in path or "/inc/api" in path:
            return ("cms", host)
        return ("cms", norm_url(api))
    # CSP / Python / JS：相同 api + 同一插件 视为同一功能，ext 另行处理
    return ("csp", norm_url(api), norm_url(site.get("jar", "")),
            signature(site.get("ext")) if not empty(site.get("ext")) else "")


def site_score(site):
    api = str(site.get("api", ""))
    return (site.get("status") is not False,
            str(site.get("type")) == "1",
            api.startswith("https://"),
            not any(x in api for x in ("/from/", "/at/", "?")),
            not site.get("playUrl"),
            site.get("searchable") == 1,
            site.get("filterable") == 1,
            site.get("quickSearch") == 1)


def dedup(config, policy=None):
    policy = policy or {}
    aliases = alias_table(policy)
    backups = []

    # 点播
    groups = {}
    for site in config.get("sites", []) or []:
        if isinstance(site, dict):
            groups.setdefault(site_key(site, aliases), []).append(site)
    # CSP：ext 为空的入口并入同 api+jar 的有参数入口
    for key in [k for k in groups if k[0] == "csp" and k[3] == ""]:
        sibling = next((k for k in groups if k[0] == "csp" and k[1:3] == key[1:3] and k[3]), None)
        if sibling:
            groups[sibling].extend(groups.pop(key))
    order = {id(s): i for i, s in enumerate(config.get("sites", []) or [])}
    kept = []
    for key, items in groups.items():
        primary = max(items, key=lambda s: (site_score(s), not empty(s.get("ext")), -order[id(s)]))
        # 合并搜索/筛选能力，不因参数差异保留重复入口
        for flag in ("searchable", "quickSearch", "filterable"):
            if flag not in primary and any(flag in s for s in items):
                primary[flag] = max(s.get(flag, 0) for s in items)
        kept.append(primary)
        backups += [{"field": "sites", "group": str(key[1]), "primary": primary.get("key"), "entry": s}
                    for s in items if s is not primary]
    kept.sort(key=lambda s: order[id(s)])
    config["sites"] = kept

    # 直播：按真实列表地址去重，EPG/Logo/UA 差异不再保留重复
    seen, lives = {}, []
    for live in config.get("lives", []) or []:
        url = live.get("url") if isinstance(live, dict) else None
        key = (("url", norm_url(real_live_url(url)), str(live.get("api", "")), signature(live.get("header")))
               if url else ("raw", signature(live)))
        if key in seen:
            primary = seen[key]
            for k in ("epg", "logo", "ua"):
                if empty(primary.get(k)) and not empty(live.get(k)):
                    primary[k] = live[k]
            backups.append({"field": "lives", "primary": primary.get("name"), "entry": live})
            continue
        seen[key] = live
        lives.append(live)
    if "lives" in config:
        config["lives"] = lives

    # 解析：按接口地址去重，合并 flag
    seen, parses = {}, []
    for parse in config.get("parses", []) or []:
        url = parse.get("url") if isinstance(parse, dict) else None
        # V10.1：请求头不同可能对应不同鉴权，不合并
        key = (norm_url(url), str(parse.get("type", "")), signature(parse.get("header"))) if url else ("raw", signature(parse))
        if key in seen:
            primary = seen[key]
            flags = (parse.get("ext") or {}).get("flag") if isinstance(parse.get("ext"), dict) else None
            if flags and isinstance(primary.get("ext"), dict) and isinstance(primary["ext"].get("flag"), list):
                primary["ext"]["flag"] = unique(primary["ext"]["flag"] + flags)
            backups.append({"field": "parses", "primary": primary.get("name"), "entry": parse})
            continue
        if isinstance(parse.get("ext"), dict) and isinstance(parse["ext"].get("flag"), list):
            parse["ext"]["flag"] = unique(parse["ext"]["flag"])
        seen[key] = parse
        parses.append(parse)
    if "parses" in config:
        config["parses"] = parses
    return backups


def optimize_search(config, policy=None):
    """工具类资源不参与搜索；关闭普通搜索时同步关闭快速搜索。"""
    policy = policy or {}
    off = set(policy.get("disable_search_keys", []))
    quick_off = set(policy.get("disable_quicksearch_keys", []))
    for site in config.get("sites", []) or []:
        name = re.sub(r"[\W_]+", "", str(site.get("name", ""))).lower()
        if name in TOOL_NAMES or site.get("api") == "csp_Config":
            site.update(searchable=0, quickSearch=0, filterable=0)
        elif site.get("key") in off:
            site.update(searchable=0, quickSearch=0)
        elif site.get("key") in quick_off:
            site["quickSearch"] = 0
        if site.get("searchable") == 0:
            site["quickSearch"] = 0


def unique_keys(config):
    """不使用哈希，重复 Key 追加序号。"""
    used = set()
    for i, site in enumerate(config.get("sites", []) or [], 1):
        base = str(site.get("key") or f"site_{i}")
        key, n = base, 2
        while key in used:
            key, n = f"{base}_{n}", n + 1
        site["key"] = key
        used.add(key)
