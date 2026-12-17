# TVBox AutoMerge V10

## 部署
1. 覆盖：merge.py、clean_rules.py、dedup_sites.py、multi_filter.py、test_autofix.py、.github/workflows/publish.yml
2. 保留：sources.txt、manual_sources/、已有的 policy.json、source_bases.json
3. 首次使用可把 policy.example.json 复制为 policy.json
4. Actions → TVBox AutoMerge V10 → Run workflow

## 输出
- merged.json：正式订阅
- backup_sites.json：被去重的备用点播/直播/解析
- quarantine.json：隔离项及原因（每次重新检查，恢复后自动回归）
- merge_report.json：运行报告

## policy.json
- direct_hosts：从代理名单移除、走直连的域名（默认 raw.githubusercontent.com）
- disable_proxy：额外停用的代理规则
- disable_hosts：true 时清空 Hosts 强制映射
- disable_search_keys / disable_quicksearch_keys：按 Key 关闭搜索 / 快速搜索
- provider_aliases：追加资源站识别，如 {"api.example.com": "示例资源"}

## 说明
- 不计算、不输出任何 MD5/SHA256，JAR 校验后缀全部移除；同内容 JAR 按字节比对统一引用。
- 第三方服务器上本身带哈希的文件名属于真实路径，不会被改名，否则会 404。
- 涉及未成年人的条目会被无条件隔离。
- 主源按配置特征选择（HTTPS、完整功能优先），不是实际测速结果。
