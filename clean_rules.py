# -*- coding: utf-8 -*-
"""V10.1 规则清洗：地址直连、校验后缀清理、DoH/Proxy/Hosts/Rules 功能级去重。"""
import copy
import json
import re
from urllib.parse import urljoin

# 修改：已知不稳定的 GitHub 加速代理，统一还原为原始地址
PROXY_HOSTS = (
    "gh-proxy.com", "gh-proxy.org", "ghproxy.com", "ghproxy.net", "ghproxy.cn",
    "mirror.ghproxy.com", "cf.ghproxy.cc", "gh.llkk.cc", "ghfast.top", "ghp.ci",
    "github.moeyy.xyz", "ghfile.geekertao.top", "gh.halonice.com", "down.nigx.cn",
)
CDN_HOSTS = (
    "cdn.jsdelivr.net", "fastly.jsdelivr.net", "gcore.jsdelivr.net",
    "testingcf.jsdelivr.net", "cdn.jsdmirror.com",
)
RAW_MIRRORS = ("raw.iqiq.io", "raw.gitmirror.com")

# 只处理这些字段中的资源地址，正则、脚本正文不改
PATH_FIELDS = {"api", "jar", "spider", "ext", "json", "url", "userScript",
               "logo", "epg", "wallpaper", "token"}
SKIP_FIELDS = {"regex", "regexp", "rule", "script", "filter", "exclude"}

# 修改：磁力广告中容易误伤正常搜索结果的宽泛关键词
BROAD_MAGNET = {"com", "cn", "top", "最新", "更新", "直播", "更多", "社区", "社區",
                "有趣", "example", "澳门", "捕鱼", "扫码", "请访问"}
# 修改：公共 CDN 不应整域拦截
PROTECTED_ADS = {"cdn.bootcss.com", "ae01.alicdn.com", "api.htpan.net"}


def signature(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def unique(items):
    seen, out = set(), []
    for item in items:
        key = signature(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _alt(hosts):
    return "|".join(re.escape(h) for h in hosts)


def fix_scheme(value):
    """V10.1：修复 https://https:// 等重复协议，可重复执行。"""
    if not isinstance(value, str):
        return value
    return re.sub(r"^(?:https?:/+)+(https?)://", r"\1://", value, flags=re.I) if re.match(r"^https?:/+https?:/", value, re.I) else value


def direct_url(value):
    """仅还原可明确识别原始目标的 GitHub 镜像地址。"""
    value = fix_scheme(value)
    if not isinstance(value, str) or "://" not in value:
        return value
    proxy = _alt(PROXY_HOSTS)
    # 剥离（可多层）代理前缀，兼容 https:/ 与缺省协议写法
    pattern = rf"https?://(?:{proxy})/+(?:https?:/+)?(?=(?:raw\.githubusercontent\.com|github\.com|gist\.githubusercontent\.com|(?:{proxy})|(?:{_alt(CDN_HOSTS)}))/)"
    while True:
        new = re.sub(pattern, "https://", value, count=1, flags=re.I)
        if new == value:
            break
        value = new
    value = re.sub(rf"https?://(?:{_alt(RAW_MIRRORS)})/(?=[^/\s]+/[^/\s]+/[^/\s]+/)",
                   "https://raw.githubusercontent.com/", value, flags=re.I)
    value = re.sub(rf"https?://(?:{_alt(CDN_HOSTS)})/gh/([^/\s@]+/[^/\s@]+)@([^/\s]+?)/",
                   r"https://raw.githubusercontent.com/\1/\2/", value, flags=re.I)
    value = re.sub(r"https?://github\.com/([^/\s]+/[^/\s]+)/(?:blob|raw)/",
                   r"https://raw.githubusercontent.com/\1/", value, flags=re.I)
    return value.replace("/refs/heads/", "/") if "raw.githubusercontent.com" in value else value


def remove_checksum(value):
    """取消 ;md5; / ;sha256; 校验后缀；不改远程真实文件名。"""
    if not isinstance(value, str):
        return value
    return re.split(r";(?:md5|sha256);", value, maxsplit=1, flags=re.I)[0]


def normalize_links(value, key=""):
    if isinstance(value, dict):
        return {k: (v if k in SKIP_FIELDS else normalize_links(v, k)) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_links(v, key) for v in value]
    if isinstance(value, str):
        value = direct_url(value)
        if key in ("jar", "spider"):
            value = remove_checksum(value)
    return value


def prepare(config, source):
    """合并前处理：直连地址、相对路径、继承原仓库 JAR。"""
    config = normalize_links(copy.deepcopy(config))
    base = direct_url(source)

    def resolve(value, key=""):
        if isinstance(value, dict):
            return {k: (v if k in SKIP_FIELDS else resolve(v, k)) for k, v in value.items()}
        if isinstance(value, list):
            return [resolve(v, key) for v in value]
        if (key in PATH_FIELDS and isinstance(value, str)
                and value.startswith(("./", "../")) and base.startswith(("http://", "https://"))):
            return urljoin(base, value)
        return value

    config = resolve(config)
    spider = config.get("spider")
    # 修改：CSP 未指定 JAR 时继承所属仓库的全局 JAR，避免被其他仓库 JAR 覆盖
    for field in ("sites", "lives"):
        for entry in config.get(field, []) or []:
            if (isinstance(entry, dict) and str(entry.get("api", "")).startswith("csp_")
                    and not entry.get("jar") and spider):
                entry["jar"] = spider
    return config


# V10.1：已知被合并程序或上游写错的选择器
SELECTOR_FIXES = (
    ("#playleftiframe", "#playleft iframe"),
    ("swal-buttonswal-button--confirm", "swal-button--confirm"),
    ("'swal-button swal-button--confirm'", "'swal-button--confirm'"),
)


def _guard_script(script):
    if isinstance(script, str):
        for bad, good in SELECTOR_FIXES:
            script = script.replace(bad, good)
    if (isinstance(script, str) and not script.startswith("try{")
            and (".click()" in script or ".dispatchEvent(" in script)):
        return "try{" + script + "}catch(e){}"
    return script


# V10.1：宽泛特征（会命中正常切片）与过宽作用域
BROAD_TOKENS = {"1o", "original", "1171"}
BROAD_HOSTS = {"bf", "c1", ".ffzy*", "*"}
SLICE = r"#EXTINF[^\r\n]*\r?\n[^\r\n]*{}[^\r\n]*?\.ts[^\r\n]*(?:\r?\n|$)"


def slice_regex(pattern):
    """把 #EXTINF.*?\\s+.*?特征.*?\\.ts 改为只匹配单个切片；返回 None 表示应删除。"""
    if not isinstance(pattern, str):
        return pattern
    m = re.fullmatch(r"#EXTINF\.\*\?\\s\+\.\*\?(.+?)\.\*\?\\\.ts(?:\\s\+)?", pattern)
    if m:
        token = m.group(1)
        if token.replace("\\/", "/").strip("/") in BROAD_TOKENS:
            return None
        if token == "\\/video\\/original":
            token = "/video/original"
        return SLICE.format(token)
    # 只按切片时长判断、并可跨行匹配的规则删除
    if re.match(r"#EXTINF:\d", pattern) and "[\\s\\S]" in pattern:
        return None
    return pattern


def _risky_regex(pattern, rule):
    """明确的高风险切片正则：跨片段、加密标记、纯时长、随机长文件名。"""
    if not isinstance(pattern, str):
        return False
    hosts = rule.get("hosts", [])
    if "magnet" in hosts:
        return pattern.replace(" ", "") in {k.replace(" ", "") for k in BROAD_MAGNET}
    return bool(
        "#EXT-X-DISCONTINUITY" in pattern or "#EXT-X-KEY" in pattern
        or re.fullmatch(r"\d+(?:\.\d+)?", pattern)
        or re.search(r"\{1[18],?\}", pattern)
        or ("*" in hosts and ("广告" in str(rule.get("name", "")) or "廣告" in str(rule.get("name", ""))))
    )


def regroup_slice_rules(rules):
    """V10.1：同一域名+同一表达式只保留一次，再按相同表达式集合合并域名。"""
    pairs, order, out, pos = {}, [], [], None
    for rule in rules:
        if (isinstance(rule, dict) and set(rule) == {"name", "hosts", "regex"} and rule["regex"]
                and all(isinstance(p, str) and p.startswith("#EXTINF[^") for p in rule["regex"])):
            pos = len(out) if pos is None else pos
            for h in rule["hosts"]:
                if h not in pairs:
                    pairs[h] = {"name": rule["name"], "regex": []}
                    order.append(h)
                pairs[h]["regex"] = unique(pairs[h]["regex"] + rule["regex"])
        else:
            out.append(rule)
    grouped = {}
    for h in order:
        key = signature(pairs[h]["regex"])
        grouped.setdefault(key, {"name": pairs[h]["name"], "hosts": [], "regex": pairs[h]["regex"]})["hosts"].append(h)
    if pos is not None:
        out[pos:pos] = list(grouped.values())
    return out


def clean(config, policy=None):
    policy = policy or {}
    rules = list(config.get("rules", []) or [])

    # 1. DoH：只保留 HTTPS DNS；混入的规则移回 rules；按 URL 去重并合并 IP
    dns = {}
    for item in config.get("doh", []) or []:
        if not isinstance(item, dict):
            continue
        if "hosts" in item or "host" in item:
            rules.append(item)
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        if url.endswith("/dns-quer"):
            url = item["url"] = url + "y"
        if url in dns:
            dns[url]["ips"] = unique(dns[url].get("ips", []) + item.get("ips", []))
        else:
            dns[url] = copy.deepcopy(item)
    if "doh" in config:
        config["doh"] = list(dns.values())

    # 2. Proxy：两处定义合并为同一名单；直连域名从代理中移除
    direct = set(policy.get("direct_hosts", ["raw.githubusercontent.com"]))
    blocked = set(policy.get("disable_proxy", [])) | direct
    proxy = list(config.get("proxy", []) or [])
    mappings = list(config.get("hosts", []) or [])
    had_rule_proxy = False
    rest = []
    for rule in rules:
        if isinstance(rule, dict) and rule.get("name") == "proxy" and isinstance(rule.get("hosts"), list):
            had_rule_proxy = True
            for h in rule["hosts"]:
                (mappings if isinstance(h, str) and "=" in h else proxy).append(h)
        else:
            rest.append(rule)
    proxy = [h for h in unique(proxy) if h not in blocked]

    # 3. Rules：清理高风险正则、脚本异常保护、同功能合并、AI/AI2 分别保留
    out, groups = [], {}
    for rule in rest:
        if not isinstance(rule, dict):
            out.append(rule)
            continue
        rule = copy.deepcopy(rule)
        for k in ("hosts", "disable", "filter", "exclude"):
            if isinstance(rule.get(k), list):
                rule[k] = unique(rule[k])
        if isinstance(rule.get("script"), list):
            rule["script"] = unique([_guard_script(s) for s in rule["script"]])
        if isinstance(rule.get("regex"), list):
            if any(isinstance(p, str) and "#EXTINF" in p for p in rule["regex"]):
                rule["regex"] = [x for x in (slice_regex(p) for p in rule["regex"]) if x is not None]
                rule["hosts"] = [h for h in rule.get("hosts", []) if h not in BROAD_HOSTS]
                if not rule["hosts"] or not rule["regex"]:
                    continue
            kept = [p for p in unique(rule["regex"]) if not _risky_regex(p, rule)]
            if rule["regex"] and not kept:
                continue
            rule["regex"] = kept
        # 同一作用域的磁力/切片广告规则合并为一组
        if set(rule) == {"name", "hosts", "regex"} and (
                rule["hosts"] == ["magnet"] or all(isinstance(p, str) and "#EXTINF" in p for p in rule["regex"])):
            key = ("ad", tuple(sorted(rule["hosts"])))
            if key in groups:
                groups[key]["regex"] = unique(groups[key]["regex"] + rule["regex"])
                continue
            groups[key] = rule
        # AI 规则：同算法、同作用域合并排除名单
        ai = rule.get("rules")
        if isinstance(ai, list) and len(ai) == 1 and isinstance(ai[0], dict) and ai[0].get("regexp"):
            key = ("ai", ai[0]["regexp"], tuple(sorted(rule.get("hosts", []))))
            if key in groups:
                groups[key]["disable"] = unique(groups[key].get("disable", []) + rule.get("disable", []))
                continue
            groups[key] = rule
        out.append(rule)
    # 名称不同但功能相同的规则只保留一份
    seen, final = set(), []
    for rule in out:
        key = signature({k: v for k, v in rule.items() if k != "name"}) if isinstance(rule, dict) else signature(rule)
        if key not in seen:
            seen.add(key)
            final.append(rule)
    final = regroup_slice_rules(final)
    if had_rule_proxy:
        final.insert(0, {"name": "proxy", "hosts": list(proxy)})
    config["rules"] = final
    if "proxy" in config or had_rule_proxy:
        config["proxy"] = list(proxy)

    # 4. Hosts：同一域名只保留首个映射；可整体停用
    host_map = {}
    for h in unique(mappings):
        key = h.split("=", 1)[0].strip().lower() if isinstance(h, str) else signature(h)
        host_map.setdefault(key, h)
    if "hosts" in config or mappings:
        config["hosts"] = [] if policy.get("disable_hosts") else list(host_map.values())

    # 5. Ads：去重，保护公共 CDN，删除完整 URL 项
    if isinstance(config.get("ads"), list):
        config["ads"] = [a for a in unique(config["ads"]) if isinstance(a, str)
                         and a.lower() not in PROTECTED_ADS and not a.startswith(("http://", "https://"))]
    for field in ("flags",):
        if isinstance(config.get(field), list):
            config[field] = unique(config[field])
    return config
