# TVBox JSON 合并器：结果保存到 GitHub 仓库

支持 **网络订阅 URL + 手动上传本地 JSON 文件** 混合合并。每次运行后自动把 `merged.json` 提交到仓库 `main` 分支，在 **Code 首页** 就能看到，不再依赖 GitHub Pages。

## 如何部署到现有仓库

1. 下载 ZIP 并解压，把里面的文件放在仓库**根目录**，替换原来的 `.github/workflows/publish.yml` 和 `merge.py`，保留你现有的 `sources.txt` 内容（如果已经填了真实地址）。
2. 将网络 JSON 地址逐行填写到 `sources.txt`。普通 GitHub blob 链接请换成 Raw 链接。
3. 在 GitHub 仓库的 **Code → manual_sources → Add file → Upload files** 上传本地 `.json` 文件。也可以用 GitHub Desktop 把 JSON 放入本地 `manual_sources` 文件夹，然后 Commit 和 Push。
4. 在 **Settings → Actions → General → Workflow permissions** 选择 **Read and write permissions**，保存。否则机器人可能无法把结果推回仓库。
5. 进入 **Actions → Merge TVBox JSON into repository → Run workflow**。成功后返回仓库 **Code** 首页查看 `merged.json`。

默认每天北京时间 **09:17** 尝试更新。更改 `sources.txt` 或 `manual_sources` 内的文件也会自动触发。生成的 `merged.json` 更新不会重复触发工作流。

## 目录结构

- `sources.txt`：网络 URL 清单，每行一个
- `manual_sources/`：你手动上传的 JSON 文件（支持子目录）
- `merged.json`：自动生成的合并结果（Actions 首次成功后出现）
- `merge.py`：合并脚本
- `.github/workflows/publish.yml`：GitHub Actions 定时执行并提交结果
- `web/`：保留原来的前端源码，但此版本不再部署 Pages；浏览器网页合并结果不会自动提交到仓库

## 去重规则

列表字段按接口 URL 去重，同地址保留首次出现的完整记录。先处理 `sources.txt` 中的 URL，再处理 `manual_sources` 中按路径排序的文件。顶层非列表字段以第一份有效配置为主。**相同 API 但不同 ext 的站点也可能被合并**，请核对结果。一个来源失败会跳过，全部失败则报错且不覆盖已有 `merged.json`。

## 本地运行

```bash
python merge.py --list sources.txt --upload-dir manual_sources -o merged.json
python -m unittest discover -s tests -v
```

注意：公开仓库中手动上传的 JSON、网络源清单及最终结果都会公开。不要上传账号、令牌或隐私配置。GitHub 可能对大文件和频繁提交有限制。

## V3 多仓过滤和报告

- **整份跳过**：顶层 `urls` 是至少两个含 HTTP(S) 地址的仓库入口，且没有非空 `sites`。
- **条目过滤**：普通配置 `sites` 中，名称与 `key/api/type` **同时**包含明确的多仓特征时才过滤。单独叫“多仓”的站点不会被删除。
- 每次生成 `merge_report.json`，包括整份跳过的来源、删除的站点、失败来源、各字段去重数量。
- **保守策略**：无法确认的多仓入口不会被删除；复杂非标准多仓格式仍需人工核查。
- 如果所有来源都是多仓或解析失败，本次任务失败，保留仓库之前的结果。
- 自动提交 `merged.json` 和 `merge_report.json`，在仓库 Code 页面可直接查看。
