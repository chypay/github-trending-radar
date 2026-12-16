#!/usr/bin/env bash
# 自动更新并推送数据（供本机定时任务调用）
set -e
cd "$(dirname "$0")"

echo "[$(date '+%F %T')] 开始抓取 ..."
python3 fetch_data.py --no-readme

git add data.js data.json local_history.json
if git diff --staged --quiet; then
  echo "数据无变化，跳过提交"
else
  STAMP=$(date -u +%Y-%m-%d_%H%M)
  git -c user.name="chypay" -c user.email="chypay@users.noreply.github.com" \
    commit -q -m "chore(radar): auto update $STAMP UTC"
  git push origin HEAD:master
  echo "已推送，Pages 将自动刷新"
fi
