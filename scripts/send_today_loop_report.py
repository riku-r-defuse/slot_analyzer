#!/usr/bin/env python3
"""本日の自動ループ結果を Discord に送る（実行有無 + DB最新状態）。"""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from slot_analyzer.daily_fetch_report import format_shop_line, summarize_shops
from slot_analyzer.discord_notify import send_discord_message

today = date.today()
log_dir = PROJECT_ROOT / "data" / "logs"
stamp = today.strftime("%Y%m%d")
today_logs = sorted(log_dir.glob(f"daily_all_{stamp}*.log"))
research_logs = sorted(log_dir.glob(f"setting_research_{stamp}*.log"))

shops = [
    "super_dome_shinhorikawa",
    "entertainment_omega_teramachi",
    "kyoto_ekimae_lucky",
    "big_dipper_kyoto_ekimae",
]
summaries = summarize_shops({s: 0 for s in shops}, days=3, as_of=today)
ran_today = bool(today_logs)

lines = [
    f"【本日の自動ループ結果】{today.month}/{today.day}",
    "",
]
if ran_today:
    lines.append("結論: 今日の自動ループは実行されました")
    lines.append(f"ログ: {today_logs[-1].name}")
else:
    lines.append("結論: 今日は自動ループは実行されていません")
    lines.append("理由: 予定タスクが8/4以降止まっていた（再登録済み）")
    lines.append("次回自動実行: 明日 1:00")

lines.extend(["", "いまDBにある最新データ（参考）:"])
lines.extend(format_shop_line(s) for s in summaries)

if research_logs:
    lines.extend(["", f"設置研究ログ: {research_logs[-1].name}"])
else:
    rp = PROJECT_ROOT / "data" / "reports" / "setting_research_discord.txt"
    if rp.exists():
        mtime = datetime.fromtimestamp(rp.stat().st_mtime)
        lines.append("")
        lines.append(
            f"設置研究: 本日の自動実行なし（直近メモ {mtime.month}/{mtime.day} {mtime:%H:%M}）"
        )
    else:
        lines.append("")
        lines.append("設置研究: 本日の自動実行なし")

morning = "\n".join(lines)
print(morning)
send_discord_message(morning, channel="morning", username="slot_analyzer")
print("morning sent", flush=True)

setting_lines = [
    f"【本日の自動ループ・設置研究】{today.month}/{today.day}",
    "",
]
if ran_today:
    setting_lines.append("結論: 今日の自動ループは実行済み")
else:
    setting_lines.append("結論: 今日は自動で回っていません")
    setting_lines.append("・朝取得→台別予測→設置研究 は未実行")
    setting_lines.append("・次回: 明日 1:00")

setting_lines.extend(
    [
        "",
        "直近の研究メモ（参考）:",
        "・昇格候補: なし",
        "・二重監査: 保留",
        "",
        "あなたの役: 変わらず。明日朝Discordを見るだけ",
    ]
)
setting = "\n".join(setting_lines)
print("---")
print(setting)
send_discord_message(setting, channel="setting", username="setting_research")
print("setting sent", flush=True)
