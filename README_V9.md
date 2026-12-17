# V9 NoHash

通用授权资源合并器。将包内 Python 文件及 .github/workflows/publish.yml 放在仓库根目录对应位置。仅配置合法授权来源。示例策略可复制为 policy.json，provider_aliases 使用域名到资源站标识的映射。已有策略请自行核对。北京时间09:17定时运行，支持手动运行。

取消 MD5/SHA256 计算及输出，保留远程真实文件名与签名。JAR 仅在本轮下载字节一致时归并；移除校验后缀会降低完整性保障。保留 AI/AI2、DoH 及原有规则处理。直播与解析按配置去重，不包含远程列表内容比较或实际测速。远程脚本内容比较及第三方托管文件重命名未实现。

运行 python -m unittest -v test_autofix 检查回归测试。Actions 使用 --audit-jars，来源失败或全局 JAR 审计失败时不发布。
