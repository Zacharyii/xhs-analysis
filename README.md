# 小红书网页版评论导出工具

这是一个浏览器辅助的小红书帖子评论导出脚本，用于把指定帖子页面中已经加载出来的一级评论和展开后的回复保存到文件，后续可接情感分析或报告生成。

参考项目：[WJS-WEB/xiaohongshu-sentiment-analysis](https://github.com/WJS-WEB/xiaohongshu-sentiment-analysis)。该项目使用 Selenium 抓取评论并做 PDF 舆情报告；本仓库先实现更小的第一步：稳定导出评论数据。

## 边界

- 使用可见浏览器，不使用无头模式。
- 需要你手动登录、关闭弹窗、处理平台提示。
- 不绕过验证码、安全验证、登录限制或访问控制。
- 检测到验证码、操作频繁、环境异常等提示时会停止。
- 默认低频滚动和点击展开，避免短时间大量请求。

请遵守小红书平台规则，仅导出你有权查看和分析的内容。

## 安装

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
```

如果本机已安装 Chrome，脚本默认会优先使用 Chrome 通道；`playwright install chromium` 主要用于没有可用 Chrome 或需要 `--channel chromium` 的情况。

## 使用

```powershell
python .\xhs_comment_exporter.py "https://www.xiaohongshu.com/explore/67a336d5000000001701de3b?xsec_token=ABuoq3ZQEoAo0szo3HcHtozobRaEE0zkkcW0y3bXjjpcc=&xsec_source=pc_search&source=web_explore_feed" --csv
```

首次运行会打开浏览器，并等待你手动登录或确认页面状态。登录状态会保存在 `browser-profile/`，后续运行可复用。

常用参数：

```powershell
python .\xhs_comment_exporter.py "<帖子URL>" --csv --max-scrolls 120 --idle-rounds 10 --min-delay 2 --max-delay 5
```

输出文件默认在 `outputs/`：

- `xhs_comments_YYYYMMDD_HHMMSS.jsonl`
- 加 `--csv` 时同时生成 `xhs_comments_YYYYMMDD_HHMMSS.csv`

## 数据字段

- `id`：由作者、内容、时间和原始文本生成的稳定去重 ID
- `level`：评论层级，`1` 为一级评论，`2` 为回复；网页结构变化时可能只能作为近似值
- `author`：用户名
- `content`：评论内容
- `time_text`：页面上的发布时间文本
- `like_text`：页面上的点赞文本
- `raw_text`：该评论节点的完整文本
- `source_url`：来源帖子链接
- `scraped_at`：导出时间

## 后续分析

建议先确认 `outputs/*.jsonl` 或 `outputs/*.csv` 的评论字段质量，再接情感分析模块。若页面结构变化导致字段为空，先保留 `raw_text` 作为兜底，再按实际 DOM 调整选择器。
