# TVBox JSON Merger · GitHub Pages + Actions 双模式

**C 方案：网页手动合并 + GitHub Actions 每日自动更新固定订阅地址。** 完整源码无需额外 Python 包。网页不需要服务器后端。

## 1. 部署（GitHub）

1. 在 GitHub 创建**公开仓库**，例如 `tvbox-merger`，默认分支 `main`。
2. 将本压缩包内**所有文件和隐藏的 `.github` 目录**原样上传至仓库根目录。
3. 编辑 `sources.txt`，每行写一个真实的 TVBox JSON 网络地址，提交保存。例如：
   ```text
   https://your-source.example/config1.json
   https://your-source.example/config2.json
   ```
   上述只是格式示例，不是真实可用订阅源。
4. 进入仓库 **Settings → Pages → Build and deployment → Source**，选择 **GitHub Actions**。
5. 进入 **Actions → Merge TVBox and publish Pages → Run workflow** 手动运行一次（或者修改 sources.txt 触发）。
6. 运行成功后，打开 `https://你的用户名.github.io/tvbox-merger/` 使用网页；固定订阅地址为 `https://你的用户名.github.io/tvbox-merger/merged.json`。实际网址以 Pages 设置中显示的为准。

默认每天 **UTC 01:17 / 北京时间 09:17** 尝试更新一次。GitHub 定时任务可能延迟；也可以手动运行。自动任务读取 `sources.txt`，并部署网页和生成的 JSON；网页临时输入的地址不会自动写回仓库。

## 2. 网页使用

- 打开 Pages 网页，在输入框每行粘贴一个 URL，或选择多个本地 JSON 文件。
- 点击「开始合并」，查看各字段的保留与去重统计。
- 点击「下载 merged.json」得到本地结果。
- **CORS 限制**：浏览器跨域请求需要目标服务器提供允许跨域的响应头。网页不能绕过 CORS。如果网页下载失败，请将网络地址添加到 `sources.txt`，让 GitHub Actions 在服务器侧拉取，或先下载文件后在网页上传。

## 3. 本地命令行

Python 3.9+：

```bash
python merge.py --list sources.txt -o merged.json
python merge.py "https://example.com/one.json" "./local.json" -o merged.json
python -m unittest discover -s tests -v
```

## 4. 合并规则

- 所有顶层数组字段自动合并，尤其是 `sites`、`lives`、`parses`。
- `sites` 优先按 `api`，其次 `url` 去重；`lives`、`parses` 按 `url` 或 `api` 去重。
- 无可用地址时，`sites` 可按 `key` 去重，其他按完整记录去重。
- 地址去重时忽略域名大小写、默认端口、末尾斜杠和 fragment；保留 query 参数，保留 http/https 差异。
- **保留首次出现的完整记录**，不深度合并同一站点的不同字段。
- 非数组顶层字段以第一个非空值为主。
- 不会自动下载或改写配置中引用的相对路径、jar、ext 文件、远程直播列表；同一个 `api` 但不同 `ext` 的站点也可能被合并，请检查结果。
- 网络源单个失败时跳过；如果全部失败，自动任务失败而不发布新的空订阅；空 `sources.txt` 则允许首次部署空 `{}`。

## 5. 文件结构

```text
.github/workflows/publish.yml   # 定时合并和 Pages 部署
web/index.html                  # 网页界面
web/app.js                      # 浏览器端合并逻辑
web/style.css                   # 页面样式
merge.py                        # Python 合并脚本
sources.txt                     # 自动任务读取的 URL 清单
tests/test_merge.py             # 自动化测试
README.md                       # 说明文档
```

**注意：** 仅使用你信任的源。公开仓库的 sources.txt 和 Pages 订阅文件是公开的，不要放私密令牌或私人地址。TVBox 配置格式并不完全统一，复杂配置需实际测试。
