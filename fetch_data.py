#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub 趋势雷达 - 数据抓取脚本
仅使用 Python 标准库，零依赖，可在 GitHub Actions / 本地直接运行。

数据源：GitHub Trending 官方榜单（daily / weekly）
核心指标：星标今日增量(1d)、本周增量(7d)、总星标 —— 均为 GitHub 官方真实统计。
附加：历史快照(local_history.json)累积真实观测增量、分类打标、README 核心看点提炼。
"""

import json
import os
import re
import sys
import time
import html
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE, ".cache")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

TRENDING = {
    "daily": "https://github.com/trending?since=daily",
    "weekly": "https://github.com/trending?since=weekly",
}


def log(*a):
    print("[radar]", *a, flush=True)


def fetch(url, tries=6, timeout=30, cache_key=None):
    """带重试的联网抓取；成功写入缓存，全部失败时回退读取缓存。"""
    last = None
    cache_file = os.path.join(CACHE_DIR, (cache_key or "page") + ".html") if cache_key else None
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode("utf-8", "ignore")
                if cache_file:
                    os.makedirs(CACHE_DIR, exist_ok=True)
                    with open(cache_file, "w", encoding="utf-8") as fh:
                        fh.write(text)
                return text
        except Exception as e:  # noqa
            last = e
            log(f"fetch retry {i+1}/{tries}: {str(e)[:80]}")
            time.sleep(2 + i * 2)
    # 全部失败 → 回退缓存
    if cache_file and os.path.exists(cache_file):
        log(f"联网失败，回退本地缓存：{cache_file}")
        with open(cache_file, "r", encoding="utf-8") as fh:
            return fh.read()
    raise last


def clean(s):
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def to_int(s):
    s = s.replace(",", "").strip()
    m = re.search(r"\d+", s)
    return int(m.group()) if m else 0


def parse_trending(page, period):
    """解析 GitHub Trending HTML，返回 repo 列表。"""
    arts = re.split(r'<article class="Box-row">', page)[1:]
    repos = []
    for a in arts:
        a = a.split("</article>")[0]
        m = re.search(r'<h2 class="h3 lh-condensed">\s*<a[^>]*href="/([^"]+)"', a)
        if not m:
            continue
        full = m.group(1).strip().strip("/")
        if "/" not in full:
            continue
        owner, name = full.split("/", 1)

        d = re.search(r'<p class="col-9 color-fg-muted my-1[^"]*">\s*(.*?)\s*</p>', a, re.S)
        desc = clean(d.group(1)) if d else ""

        lm = re.search(r'<span itemprop="programmingLanguage">([^<]+)</span>', a)
        lang = lm.group(1).strip() if lm else "—"
        cm = re.search(r'repo-language-color" style="background-color:\s*([^"]+)"', a)
        color = cm.group(1).strip() if cm else "#8b949e"

        sm = re.search(r'href="/[^"]+/stargazers"[^>]*>(.*?)</a>', a, re.S)
        stars = to_int(clean(sm.group(1))) if sm else 0
        fm = re.search(r'href="/[^"]+/forks"[^>]*>(.*?)</a>', a, re.S)
        forks = to_int(clean(fm.group(1))) if fm else 0

        tm = re.search(r"([\d,]+)\s+stars?\s+(today|this week|this month)", a)
        period_stars = to_int(tm.group(1)) if tm else 0

        avatars = re.findall(r'<img class="avatar[^"]*"\s+src="([^"]+)"', a)
        avatars = [html.unescape(x) for x in avatars][:4]

        repos.append({
            "full_name": full,
            "owner": owner,
            "name": name,
            "url": f"https://github.com/{full}",
            "description": desc,
            "language": lang,
            "language_color": color,
            "total_stars": stars,
            "forks": forks,
            "period_stars": period_stars,
            "avatars": avatars,
            "source": period,
        })
    return repos


# ---- 分类规则（按优先级） ----
RULES = [
    ("AI Agent", r"\bagent\b|agentic|autonomous|crewai|autogen|langgraph|mcp\b|copilot|browser.?use|computer.?use|multi.?agent"),
    ("大模型/LLM", r"\bllm\b|language model|\bgpt\b|\bclaude\b|transformer|diffusion|\brag\b|ollama|embedding|fine.?tun|\bai\b|machine learning|deep learning|inference"),
    ("开发工具", r"\bcli\b|framework|developer|toolkit|\bsdk\b|editor|\bide\b|debug|compiler|library|api\b"),
    ("安全攻防", r"security|pentest|exploit|vulnerab|malware|hacker|red.?team|\bctf\b|\bcve\b"),
    ("Web3", r"web3|blockchain|crypto|solana|ethereum|bitcoin|\bdefi\b|\bnft\b"),
    ("数据/数据库", r"database|\bsql\b|analytics|vector|elasticsearch|postgres|duckdb|dataframe|etl\b"),
    ("效率/生产力", r"productivity|note.?taking|automation|workflow|\bocr\b|\bpdf\b|office|self.?host"),
]


def classify(text):
    text = text.lower()
    tags = []
    for cat, pat in RULES:
        if re.search(pat, text):
            tags.append(cat)
    return tags


def extract_highlights(readme, desc):
    """从 README 提炼核心看点：首段描述 + 要点列表。"""
    if not readme:
        return [desc] if desc else []
    lines = readme.splitlines()
    bullets, first = [], []
    in_code = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        low = s.lower()
        if "shields.io" in low or "img.shields" in low or s.startswith("<img") or s.startswith("[!["):
            continue
        if s.startswith("#"):
            continue
        if re.match(r"^([-*+]|\d+\.)\s+", s):
            t = re.sub(r"^([-*+]|\d+\.)\s+", "", s)
            t = clean(t)
            t = re.sub(r"\*\*|__|`", "", t)
            if 8 <= len(t) <= 180:
                bullets.append(t)
        elif not first and len(s) > 30 and not s.startswith("<") and not s.startswith("["):
            t = clean(s)
            t = re.sub(r"\*\*|__|`", "", t)
            if 20 <= len(t) <= 240:
                first.append(t)
        if len(bullets) >= 4 and first:
            break
    out = []
    if first:
        out.append(first[0])
    out += bullets[:4]
    if not out and desc:
        out = [desc]
    return out[:5]


def build_category_counts(repos):
    counts = {}
    for r in repos:
        for t in r["tags"]:
            counts[t] = counts.get(t, 0) + 1
    return dict(sorted(counts.items(), key=lambda x: -x[1]))


def main():
    no_readme = "--no-readme" in sys.argv
    log("开始抓取 GitHub Trending ...")

    merged = {}
    for period, url in TRENDING.items():
        try:
            page = fetch(url, tries=8, timeout=30, cache_key=period)
        except Exception as e:
            log(f"抓取 {period} 失败: {e}")
            continue
        items = parse_trending(page, period)
        log(f"{period}: 解析到 {len(items)} 个项目")
        for it in items:
            full = it["full_name"]
            if full not in merged:
                merged[full] = {
                    "full_name": full,
                    "owner": it["owner"],
                    "name": it["name"],
                    "url": it["url"],
                    "description": it["description"],
                    "language": it["language"],
                    "language_color": it["language_color"],
                    "total_stars": it["total_stars"],
                    "forks": it["forks"],
                    "stars_1d": 0,
                    "stars_7d": 0,
                    "avatars": it["avatars"],
                    "in_daily": False,
                    "in_weekly": False,
                }
            r = merged[full]
            # 同一 repo 取更大的总星标（更准确）
            r["total_stars"] = max(r["total_stars"], it["total_stars"])
            r["forks"] = max(r["forks"], it["forks"])
            if it["description"] and not r["description"]:
                r["description"] = it["description"]
            if it["language"] != "—" and r["language"] == "—":
                r["language"] = it["language"]
                r["language_color"] = it["language_color"]
            if period == "daily":
                r["stars_1d"] = it["period_stars"]
                r["in_daily"] = True
            else:
                r["stars_7d"] = it["period_stars"]
                r["in_weekly"] = True

    repos = list(merged.values())
    if not repos:
        log("错误：没有抓到任何数据")
        sys.exit(1)

    # 分类 + 黑马判定 + 热度分
    for r in repos:
        blob = " ".join([r["full_name"], r["description"]])
        r["tags"] = classify(blob)
        r["category"] = r["tags"][0] if r["tags"] else "其他"
        total = max(r["total_stars"], 1)
        inc = max(r["stars_1d"], r["stars_7d"] // 7 if r["stars_7d"] else 0)
        r["velocity"] = round(inc / total * 100, 2)  # 增速百分比
        r["is_dark_horse"] = bool(inc >= 50 and r["velocity"] >= 1.2 and total < 60000)
        # 热度分：兼顾绝对增量与增速
        r["hot_score"] = round(min(100, (inc ** 0.62) * 1.6 + r["velocity"] * 2.2), 1)

    # README 核心看点（并发抓取，失败自动降级为描述）
    if not no_readme:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        def enrich(r):
            urls = [
                f"https://raw.githubusercontent.com/{r['full_name']}/HEAD/README.md",
                f"https://raw.githubusercontent.com/{r['full_name']}/HEAD/readme.md",
            ]
            txt = ""
            for u in urls:
                try:
                    txt = fetch(u, tries=2, timeout=15)
                    if len(txt) > 60:
                        break
                except Exception:
                    pass
            return r["full_name"], extract_highlights(txt, r["description"])

        log(f"并发提炼 {len(repos)} 个 README 核心看点 ...")
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(enrich, r): r for r in repos}
            for fut in as_completed(futs):
                try:
                    full, hl = fut.result()
                    merged[full]["highlights"] = hl
                except Exception:
                    pass
    for r in repos:
        if "highlights" not in r:
            r["highlights"] = [r["description"]] if r["description"] else []

    # 默认排序：1 日增速降序
    repos.sort(key=lambda x: (-x["stars_1d"], -x["total_stars"]))
    for i, r in enumerate(repos, 1):
        r["rank"] = i

    # 历史快照：累积真实观测增量
    hist_path = os.path.join(BASE, "local_history.json")
    history = []
    if os.path.exists(hist_path):
        try:
            history = json.load(open(hist_path, encoding="utf-8"))
        except Exception:
            history = []
    now = datetime.now(timezone.utc)
    prev = history[-1] if history else None
    for r in repos:
        r["observed_delta"] = None
        if prev and r["full_name"] in prev.get("stars", {}):
            r["observed_delta"] = r["total_stars"] - prev["stars"][r["full_name"]]
    history.append({
        "ts": now.isoformat(),
        "total_repos": len(repos),
        "stars": {r["full_name"]: r["total_stars"] for r in repos},
    })
    history = history[-90:]
    json.dump(history, open(hist_path, "w", encoding="utf-8"), ensure_ascii=False)

    # 统计先按原始数值计算（0 视为无增量）
    stats = {
        "total_repos": len(repos),
        "total_stars_1d": sum(r["stars_1d"] for r in repos),
        "total_stars_7d": sum(r["stars_7d"] for r in repos),
        "dark_horses": sum(1 for r in repos if r["is_dark_horse"]),
        "ai_agents": sum(1 for r in repos if "AI Agent" in r["tags"]),
        "categories": build_category_counts(repos),
    }
    # 真实增速：未进入对应榜单的项目该维度无数据(None)，前端显示「—」而非误导性的 +0
    for r in repos:
        if r["stars_1d"] == 0:
            r["stars_1d"] = None
        if r["stars_7d"] == 0:
            r["stars_7d"] = None

    cn_tz = timezone(timedelta(hours=8))
    data = {
        "generated_at": now.isoformat(),
        "generated_at_cn": now.astimezone(cn_tz).strftime("%Y-%m-%d %H:%M"),
        "sources": ["GitHub Trending · Daily", "GitHub Trending · Weekly"],
        "stats": stats,
        "repos": repos,
    }

    out_json = os.path.join(BASE, "data.json")
    out_js = os.path.join(BASE, "data.js")
    json.dump(data, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    with open(out_js, "w", encoding="utf-8") as f:
        f.write("window.RADAR_DATA=")
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";")
    log(f"完成：{len(repos)} 个项目，1日新增 {data['stats']['total_stars_1d']:,} 星，"
        f"黑马 {data['stats']['dark_horses']} 个")
    log(f"已写出 data.json / data.js / local_history.json")


if __name__ == "__main__":
    main()
