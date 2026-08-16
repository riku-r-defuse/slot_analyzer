#!/usr/bin/env python3
from __future__ import annotations

import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "data" / "slot_analyzer.db"
OUT_PATH = PROJECT_ROOT / "data" / "reports" / "entertainment_omega_teramachi_data_preview.html"
SHOP_KEY = "entertainment_omega_teramachi"


def esc(value: object) -> str:
    return (
        str(value or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def main() -> int:
    db = sqlite3.connect(DB_PATH)
    summary = db.execute(
        """
        SELECT COUNT(*), COUNT(DISTINCT cd_dai), MIN(date), MAX(date),
               SUM(CASE WHEN is_detail_complete = 1 THEN 1 ELSE 0 END)
        FROM ptown_machine_daily
        WHERE shop_key = ?
        """,
        (SHOP_KEY,),
    ).fetchone()

    by_date = db.execute(
        """
        SELECT date, COUNT(*), ROUND(AVG(toku_count), 1), ROUND(AVG(total_g), 0)
        FROM ptown_machine_daily
        WHERE shop_key = ?
        GROUP BY date
        ORDER BY date DESC
        """,
        (SHOP_KEY,),
    ).fetchall()

    top10 = db.execute(
        """
        SELECT cd_dai, machine_name, toku_count, total_g, bb_count, reg_count,
               combined_prob, final_game
        FROM ptown_machine_daily
        WHERE shop_key = ?
          AND date = (SELECT MAX(date) FROM ptown_machine_daily WHERE shop_key = ?)
        ORDER BY COALESCE(bb_count, 0) DESC
        LIMIT 15
        """,
        (SHOP_KEY, SHOP_KEY),
    ).fetchall()

    sample = db.execute(
        """
        SELECT date, cd_dai, machine_name, toku_count, total_g, bb_count, reg_count,
               combined_prob
        FROM ptown_machine_daily
        WHERE shop_key = ? AND cd_dai = '1041'
        ORDER BY date DESC
        """,
        (SHOP_KEY,),
    ).fetchall()

    by_date_rows = "\n".join(
        f"<tr><td>{esc(row[0])}</td><td>{row[1]}</td><td>{row[2]}</td><td>{row[3]}</td></tr>"
        for row in by_date
    )
    top_rows = "\n".join(
        f"<tr><td>{esc(row[0])}</td><td>{esc(row[1])}</td><td>{esc(row[2])}</td>"
        f"<td>{esc(row[3])}</td><td>{esc(row[4])}</td><td>{esc(row[5])}</td>"
        f"<td>{esc(row[6])}</td><td>{esc(row[7])}</td></tr>"
        for row in top10
    )
    sample_rows = "\n".join(
        f"<tr><td>{esc(row[0])}</td><td>{esc(row[1])}</td><td>{esc(row[2])}</td>"
        f"<td>{esc(row[3])}</td><td>{esc(row[4])}</td><td>{esc(row[5])}</td>"
        f"<td>{esc(row[6])}</td><td>{esc(row[7])}</td></tr>"
        for row in sample
    )

    html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <title>Omega Teramachi Data</title>
  <style>
    body {{ font-family: Segoe UI, sans-serif; margin: 24px; background: #111; color: #eee; }}
    h1, h2 {{ margin: 0 0 12px; }}
    table {{ border-collapse: collapse; width: 100%; margin: 12px 0 28px; font-size: 14px; }}
    th, td {{ border: 1px solid #333; padding: 8px 10px; text-align: left; }}
    th {{ background: #222; }}
    tr:nth-child(even) {{ background: #1a1a1a; }}
    .stats {{ display: flex; gap: 16px; flex-wrap: wrap; margin: 16px 0; }}
    .stat {{ background: #1c1c1c; border: 1px solid #333; border-radius: 8px; padding: 12px 16px; min-width: 120px; }}
    .stat .v {{ font-size: 24px; font-weight: 700; }}
    .stat .l {{ color: #aaa; font-size: 12px; margin-top: 4px; }}
    .note {{ color: #aaa; font-size: 13px; margin-bottom: 20px; }}
  </style>
</head>
<body>
  <h1>エンターテイメントオメガ寺町 台データ</h1>
  <p class="note">Source: slot_analyzer.db / PAPIMO</p>
  <div class="stats">
    <div class="stat"><div class="v">{summary[0]}</div><div class="l">総レコード</div></div>
    <div class="stat"><div class="v">{summary[1]}</div><div class="l">台数</div></div>
    <div class="stat"><div class="v">{summary[4]}</div><div class="l">詳細取得済み</div></div>
    <div class="stat"><div class="v">{summary[2]} 〜 {summary[3]}</div><div class="l">期間</div></div>
  </div>
  <h2>日別サマリー</h2>
  <table>
    <tr><th>日付</th><th>台数</th><th>平均初当たり</th><th>平均総G</th></tr>
    {by_date_rows}
  </table>
  <h2>最新日 BB Top 15</h2>
  <table>
    <tr><th>台番</th><th>機種名</th><th>初当たり</th><th>総G</th><th>BB</th><th>REG</th><th>合成</th><th>最終G</th></tr>
    {top_rows}
  </table>
  <h2>台1041（ULTRAMAN）8日分</h2>
  <table>
    <tr><th>日付</th><th>台番</th><th>機種名</th><th>初当たり</th><th>総G</th><th>BB</th><th>REG</th><th>合成</th></tr>
    {sample_rows}
  </table>
</body>
</html>
"""

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(html, encoding="utf-8")
    print(OUT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
