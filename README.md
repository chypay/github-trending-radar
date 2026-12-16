# GitHub 趋势雷达 · Trending Radar

一个 0 元托管的 GitHub 飙升项目雷达：每天自动抓取 GitHub Trending 榜单，计算 1 日 / 7 日真实增速，筛选早期黑马，生成带搜索、分类筛选、排序的静态看板。

## 特性

- 自动抓 GitHub Trending Daily / Weekly 双榜，合并去重
- 核心指标：🔥1 日增速、📈7 日增速、⭐总星标（GitHub 官方真实统计），切换排序时金色高亮主指标
- 关键词搜索 + 分类筛选（AI Agent / 大模型 / 开发工具 / 安全 / Web3 等）+「只看黑马」开关
- 自动读英文 README，提炼核心看点
- 一键跳转仓库 / 复制项目信息（Markdown 格式）
- 每天北京时间 09:00 由 GitHub Actions 自动更新，GitHub Pages 静态托管，完全 0 元

## 本地运行

```bash
python fetch_data.py          # 抓取并生成 data.js / data.json
python fetch_data.py --no-readme   # 跳过 README 提炼（更快，网络差时用）
```

然后用浏览器打开 `index.html` 即可。脚本仅用 Python 标准库，无需安装依赖。

## 数据文件

- `data.js`：`window.RADAR_DATA={...}`，供前端直接引用
- `data.json`：同内容的纯 JSON
- `local_history.json`：历史星标快照，用于计算真实观测增量（自动累积）

## 自动更新

`.github/workflows/update.yml` 配置了每天 UTC 01:00（= 北京时间 09:00）定时运行，也可在 Actions 页面手动触发。抓取后自动提交数据变更，Pages 随之刷新。

## 上线

仓库 Settings → Pages → Source 选 `main` 分支根目录即可。
