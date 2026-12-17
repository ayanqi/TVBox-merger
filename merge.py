#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V10.1 合并主程序：读取 -> 预处理 -> 合并 -> 清洗 -> 隔离 -> 去重 -> 验收 -> 原子写出。"""
import argparse
import io
import json
import re
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from clean_rules import prepare, clean, unique, direct_url, signature, SELECTOR_FIXES
from dedup_sites import dedup, optimize_search, unique_keys
from multi_filter import filter_multi

VERSION = "10.1"
MAX_SIZE = 10 * 1024 * 1024
FIELDS = ("sites", "lives", "parses")
DEP_FIELDS = {"api", "jar", "ext", "json", "url", "userScript", "token"}

# 修改：涉及未成年人的条目一律隔离，不进入正式配置
CHILD_SAFETY = re.compile(r"萝莉|幼女|幼童|未成年|童颜|学生妹|loli|rolizx", re.I)


def load_json(path, default):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.is_file() else default


def strip_comments(text):
    """删除 // 与 /* */ 注释，不破坏字符串中的 URL。"""
    out, i, quoted, esc = [], 0, False, False
    while i < len(text):
        c = text[i]
        if quoted:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                quoted = False
            i += 1
        elif c == '"':
            quoted = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = len(text) if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = len(text) if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def read_source(source, timeout=15):
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "okhttp/3.15"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(MAX_SIZE + 1)
    else:
        data = Path(source).read_bytes()[: MAX_SIZE + 1]
    if len(data) > MAX_SIZE:
        raise ValueError("JSON 超过 10MB")
    text = data.decode("utf-8-sig").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(strip_comments(text))


def merge_configs(configs):
    out = {}
    for config in configs:
        for key, value in config.items():
            if isinstance(value, list):
                out.setdefault(key, [])
                if not isinstance(out[key], list):
                    raise ValueError(f"字段类型冲突：{key}")
                out[key].extend(value)
            elif empty_value(out.get(key)):
                out[key] = value
    for key, value in out.items():
        if isinstance(value, list):
            out[key] = unique(value)
    return out


def empty_value(v):
    return v in (None, "", {}, [])


def missing_local(value, root, key=""):
    if isinstance(value, dict):
        return [m for k, v in value.items() for m in missing_local(v, root, k)]
    if isinstance(value, list):
        return [m for v in value for m in missing_local(v, root, key)]
    if key in DEP_FIELDS and isinstance(value, str) and value.startswith(("./", "../")):
        target = (root / value).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            return [value]
    return []


def suspect_ext(entry):
    """上游拼接错误：EXT 地址以 null 结尾。"""
    ext = entry.get("ext")
    url = ext.get("json") if isinstance(ext, dict) else None
    return isinstance(url, str) and url.startswith("http") and url.endswith("null")


def quarantine(config, root):
    bad = []
    for field in FIELDS:
        kept = []
        for entry in config.get(field, []) or []:
            reason = None
            if not isinstance(entry, dict):
                reason = "invalid entry"
            elif CHILD_SAFETY.search(signature(entry)):
                reason = "child safety"
            elif field == "sites" and empty_value(entry.get("api")):
                reason = "empty API"
            elif field == "parses" and entry.get("url") in (None, "", "自定义解析链接"):
                reason = "placeholder parser"
            elif suspect_ext(entry):
                reason = "EXT URL ends with null"
            else:
                miss = missing_local(entry, root)
                reason = f"missing local dependency: {miss}" if miss else None
            if reason:
                bad.append({"field": field, "reason": reason, "entry": entry})
            else:
                kept.append(entry)
        if field in config:
            config[field] = kept
    return bad


def audit_jars(config, timeout=10):
    """不计算哈希；同一 URL 只下载一次；内容完全相同的插件统一引用。"""
    refs = unique([config.get("spider")] + [e.get("jar") for f in ("sites", "lives")
                                            for e in config.get(f, []) or [] if isinstance(e, dict)])
    results, contents, mapping = [], [], {}
    for url in refs:
        if not isinstance(url, str) or not url:
            continue
        item = {"url": url}
        try:
            if not url.startswith(("http://", "https://")):
                raise ValueError("unresolved local path")
            req = urllib.request.Request(url, headers={"User-Agent": "okhttp/3.15"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read(32 * 1024 * 1024 + 1)
            if len(data) > 32 * 1024 * 1024:
                raise ValueError("size limit")
            if not zipfile.is_zipfile(io.BytesIO(data)):
                raise ValueError("not ZIP/JAR")
            item.update(status="ok", size=len(data))
            for blob, primary in contents:
                if blob == data:
                    mapping[url] = primary
                    break
            else:
                contents.append((data, url))
        except Exception as exc:
            item.update(status="warning", error=str(exc))
        results.append(item)
    for f in ("sites", "lives"):
        for e in config.get(f, []) or []:
            if isinstance(e, dict) and e.get("jar") in mapping:
                e["jar"] = mapping[e["jar"]]
    return results, mapping


def validate_final(config):
    if not config.get("sites") and not config.get("lives"):
        raise ValueError("没有有效点播或直播资源")
    keys = [s.get("key") for s in config.get("sites", []) if s.get("key")]
    if len(keys) != len(set(keys)):
        raise ValueError("存在重复 Key")
    urls = [d.get("url") for d in config.get("doh", [])]
    if len(urls) != len(set(urls)):
        raise ValueError("存在重复 DoH")
    if any("hosts" in d or "host" in d for d in config.get("doh", [])):
        raise ValueError("DoH 中混入规则")
    refs = [config.get("spider", "")] + [e.get("jar", "") for f in ("sites", "lives") for e in config.get(f, [])]
    if any(isinstance(r, str) and re.search(r";(?:md5|sha256);", r, re.I) for r in refs):
        raise ValueError("残留校验后缀")
    if sum(1 for r in config.get("rules", []) if isinstance(r, dict) and r.get("name") == "proxy") > 1:
        raise ValueError("Proxy 规则重复")
    # V10.1：防止已修复问题再次出现
    text = json.dumps(config, ensure_ascii=False)
    if re.search(r"https?:/+https?:/", text, re.I):
        raise ValueError("存在重复协议 URL")
    for rule in config.get("rules", []):
        if not isinstance(rule, dict):
            continue
        for p in rule.get("regex", []) or []:
            if isinstance(p, str) and "#EXTINF" in p and (
                    "#EXT-X-DISCONTINUITY" in p or "[\\s\\S]" in p or re.match(r"#EXTINF\.\*\?\\s\+", p)):
                raise ValueError(f"存在跨切片广告正则：{p}")
        for sc in rule.get("script", []) or []:
            if isinstance(sc, str) and any(bad in sc for bad, _ in SELECTOR_FIXES):
                raise ValueError(f"存在错误选择器：{sc}")
    return True


def write_outputs(outputs):
    """全部写入临时文件并校验成功后再统一替换。"""
    staged = []
    try:
        for name, data in outputs.items():
            target = Path(name)
            temp = target.with_name(target.name + ".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            json.loads(temp.read_text(encoding="utf-8"))
            staged.append((temp, target))
        for temp, target in staged:
            temp.replace(target)
    finally:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)


def build(configs, policy, root):
    merged = merge_configs(configs)
    merged = clean(merged, policy)
    bad = quarantine(merged, root)
    backups = dedup(merged, policy)
    optimize_search(merged, policy)
    unique_keys(merged)
    merged.pop("warningText", None)
    merged["name"] = policy.get("name", "TVBox AutoMerge")
    return merged, backups, bad


def main():
    ap = argparse.ArgumentParser(description="TVBox AutoMerge V10.1")
    ap.add_argument("sources", nargs="*")
    ap.add_argument("--list", default="sources.txt")
    ap.add_argument("--upload-dir", default="manual_sources")
    ap.add_argument("-o", "--output", default="merged.json")
    ap.add_argument("--report", default="merge_report.json")
    ap.add_argument("--quarantine", default="quarantine.json")
    ap.add_argument("--backup-sites", default="backup_sites.json")
    ap.add_argument("--policy", default="policy.json")
    ap.add_argument("--source-bases", default="source_bases.json")
    ap.add_argument("--audit-jars", action="store_true")
    ap.add_argument("--allow-partial", action="store_true", help="部分来源失败仍发布")
    args = ap.parse_args()

    policy = load_json(args.policy, {})
    bases = load_json(args.source_bases, {})
    sources = list(args.sources)
    if Path(args.list).is_file():
        sources += [l.strip() for l in Path(args.list).read_text(encoding="utf-8-sig").splitlines()
                    if l.strip() and not l.lstrip().startswith("#")]
    if Path(args.upload_dir).is_dir():
        sources += [str(p) for p in sorted(Path(args.upload_dir).rglob("*.json"))]
    sources = list(dict.fromkeys(sources))
    if not sources:
        print("未配置来源，停止发布", file=sys.stderr)
        return 1

    report = {"version": VERSION, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
              "successful_sources": [], "failed_sources": [], "skipped_documents": []}
    configs = []
    for source in sources:
        try:
            address = direct_url(source)
            config = filter_multi(read_source(address))
            if config is None:
                report["skipped_documents"].append(source)
                continue
            configs.append(prepare(config, bases.get(source, address)))
            report["successful_sources"].append(source)
            print(f"[成功] {source}")
        except Exception as exc:
            report["failed_sources"].append({"source": source, "error": str(exc)})
            print(f"[失败] {source}: {exc}", file=sys.stderr)

    if not configs or (report["failed_sources"] and not args.allow_partial):
        print("来源读取失败，保留旧配置", file=sys.stderr)
        return 1

    root = Path(args.output).resolve().parent
    merged, backups, bad = build(configs, policy, root)
    if args.audit_jars:
        report["jar_audit"], same = audit_jars(merged)
        report["jar_unified"] = same
        # V10.1：JAR 统一引用后，原本不同的 CSP 可能变成重复，需再去重一次
        if same:
            backups += dedup(merged, policy)
            unique_keys(merged)
        spider = merged.get("spider")
        if spider and not any(a["url"] == spider and a.get("status") == "ok" for a in report["jar_audit"]):
            print("全局 JAR 不可用，保留旧配置", file=sys.stderr)
            return 1
    validate_final(merged)
    report["backup_count"] = len(backups)
    report["quarantined_count"] = len(bad)
    report["retained_by_field"] = {k: len(v) for k, v in merged.items() if isinstance(v, list)}
    write_outputs({args.backup_sites: backups, args.quarantine: bad,
                   args.report: report, args.output: merged})
    print("V10.1 合并完成：", report["retained_by_field"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
