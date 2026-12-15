# V6 Final
覆盖 merge.py、clean_rules.py、multi_filter.py、test_autofix.py 和 .github/workflows/publish.yml。保留 sources.txt、manual_sources 及已有 policy.json、source_bases.json。示例文件仅供参考。
Actions 每天北京时间 09:17 运行，先执行回归测试，再生成 merged.json、merge_report.json、quarantine.json。报告中的 jar_equivalents 记录同哈希备用地址。远程审计仅在 --audit-jars 启用时执行；本地测试不代表电视盒子网络或播放通过。CMS 不同 URL 未验证等效时保留，Proxy 和 Hosts 默认不变。

V6.1：将已知 GitHub 镜像和 jsDelivr GH 路径还原为 Raw，保留 MD5，不修改本地代理与 TVBox 网络规则。源订阅也优先直连。直连可用性需电视盒子实测。
