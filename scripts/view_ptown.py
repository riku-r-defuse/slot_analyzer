#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import load_config

HTML_PAGE = """<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ぱちタウン台別データ</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #f4f6f8;
      --panel: #ffffff;
      --text: #1f2937;
      --muted: #6b7280;
      --border: #d1d5db;
      --accent: #2563eb;
      --accent-soft: #dbeafe;
      --good: #059669;
      --warn: #d97706;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #0f172a;
        --panel: #111827;
        --text: #e5e7eb;
        --muted: #9ca3af;
        --border: #374151;
        --accent: #60a5fa;
        --accent-soft: #1e3a5f;
        --good: #34d399;
        --warn: #fbbf24;
      }
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", "Hiragino Sans", "Yu Gothic UI", sans-serif;
      background: var(--bg);
      color: var(--text);
    }
    header {
      padding: 20px 24px 12px;
      border-bottom: 1px solid var(--border);
      background: var(--panel);
      position: sticky;
      top: 0;
      z-index: 10;
    }
    h1 {
      margin: 0 0 4px;
      font-size: 1.35rem;
    }
    .sub {
      color: var(--muted);
      font-size: 0.92rem;
    }
    .toolbar {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      padding: 16px 24px;
      background: var(--panel);
      border-bottom: 1px solid var(--border);
    }
    label {
      display: flex;
      flex-direction: column;
      gap: 6px;
      font-size: 0.85rem;
      color: var(--muted);
    }
    select, input {
      padding: 8px 10px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--bg);
      color: var(--text);
      font-size: 0.95rem;
    }
    main { padding: 16px 24px 32px; }
    .stats {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 14px;
      color: var(--muted);
      font-size: 0.9rem;
    }
    .stat {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 12px;
    }
    .table-wrap {
      overflow: auto;
      border: 1px solid var(--border);
      border-radius: 12px;
      background: var(--panel);
      max-height: calc(100vh - 260px);
    }
    .table-wrap table {
      min-width: 1600px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.92rem;
    }
    th, td {
      padding: 10px 12px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      white-space: nowrap;
    }
    th {
      position: sticky;
      top: 0;
      background: var(--accent-soft);
      cursor: pointer;
      user-select: none;
    }
    th:hover { filter: brightness(0.98); }
    tr:hover td { background: rgba(37, 99, 235, 0.06); }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .ratio-good { color: var(--good); font-weight: 600; }
    .ratio-warn { color: var(--warn); font-weight: 600; }
    .empty {
      padding: 40px;
      text-align: center;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <header>
    <h1>ぱちタウン台別データ</h1>
    <div class="sub" id="shopName"></div>
  </header>

  <div class="toolbar">
    <label>
      営業日
      <select id="dateFilter">
        <option value="">すべて</option>
      </select>
    </label>
    <label>
      機種名
      <select id="machineFilter">
        <option value="">すべて</option>
      </select>
    </label>
    <label>
      台番号
      <input id="daiFilter" type="text" placeholder="例: 1083">
    </label>
    <label>
      キーワード
      <input id="keywordFilter" type="text" placeholder="機種名で検索">
    </label>
    <label>
      実戦フィルタ
      <select id="presetFilter">
        <option value="">すべて</option>
        <option value="score_diff_match">実戦候補（高スコア+差枚+）</option>
        <option value="strong_pick">強め候補（+みんレポ）</option>
        <option value="minrepo_highlight">みんレポ機種ハイライト</option>
        <option value="tail_match">みんレポ末尾一致</option>
        <option value="held_4_7">据置4-7日+高スコア</option>
        <option value="ptown_visit">ぱちタウン来店日</option>
        <option value="birthday">キャラ誕生日台</option>
      </select>
    </label>
    <label>
      島
      <select id="islandFilter">
        <option value="">すべて</option>
      </select>
    </label>
  </div>

  <main>
    <div class="stats">
      <div class="stat" id="countStat">表示 0 件</div>
      <div class="stat" id="dateStat">-</div>
      <div class="stat" id="updatedStat">-</div>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th data-key="date">営業日</th>
            <th data-key="cd_dai">台番</th>
            <th data-key="machine_type">タイプ</th>
            <th data-key="weekday">曜</th>
            <th data-key="dai_tail" class="num">末尾</th>
            <th data-key="confidence">信頼度</th>
            <th data-key="confidence_reason">信頼理由</th>
            <th data-key="setting_score" class="num">設定スコア</th>
            <th data-key="setting_rank_pct" class="num">相対%</th>
            <th data-key="strong_pick">候補</th>
            <th data-key="minrepo_machine_rating">みんレポ</th>
            <th data-key="minrepo_tail_match">末尾○</th>
            <th data-key="shop_is_event_day">イベ</th>
            <th data-key="ptown_visitor">来店</th>
            <th data-key="birthday_label">誕生日</th>
            <th data-key="island_id">島</th>
            <th data-key="first_data_date">初日</th>
            <th data-key="days_since_first" class="num">据置日</th>
            <th data-key="machine_name">機種名</th>
            <th data-key="total_g" class="num">総回転</th>
            <th data-key="bb_count" class="num">BB/AT</th>
            <th data-key="reg_count" class="num">REG</th>
            <th data-key="bonus_count" class="num">初当たり</th>
            <th data-key="diff_coins" class="num">差枚</th>
            <th data-key="bb_prob" class="num">BB/AT確率</th>
            <th data-key="reg_prob" class="num">REG確率</th>
            <th data-key="combined_prob" class="num">合成確率</th>
            <th data-key="final_game" class="num">最終G</th>
            <th data-key="max_payout" class="num">最大放出</th>
            <th data-key="toku_ratio" class="num">比率%</th>
            <th data-key="toku_max" class="num">理論値</th>
            <th data-key="bai" class="num">ベット</th>
          </tr>
        </thead>
        <tbody id="tableBody"></tbody>
      </table>
    </div>
  </main>

  <script>
    const payload = __DATA_JSON__;
    const rows = payload.records;
    let sortKey = "date";
    let sortAsc = false;

    const shopName = document.getElementById("shopName");
    const dateFilter = document.getElementById("dateFilter");
    const machineFilter = document.getElementById("machineFilter");
    const daiFilter = document.getElementById("daiFilter");
    const keywordFilter = document.getElementById("keywordFilter");
    const presetFilter = document.getElementById("presetFilter");
    const islandFilter = document.getElementById("islandFilter");
    const tableBody = document.getElementById("tableBody");
    const countStat = document.getElementById("countStat");
    const dateStat = document.getElementById("dateStat");
    const updatedStat = document.getElementById("updatedStat");

    shopName.textContent = payload.shop_name + " / 全 " + rows.length + " 件（実データ " + rows.filter(r => r.total_g !== null).length + " 件）";
    if (payload.latest_scraped_at) {
      updatedStat.textContent = "最終取得: " + payload.latest_scraped_at;
    }

    const dates = [...new Set(rows.map(r => r.date))].sort().reverse();
    const machines = [...new Set(rows.map(r => r.machine_name))].sort();
    for (const date of dates) {
      const option = document.createElement("option");
      option.value = date;
      option.textContent = date;
      dateFilter.appendChild(option);
    }
    for (const machine of machines) {
      const option = document.createElement("option");
      option.value = machine;
      option.textContent = machine;
      machineFilter.appendChild(option);
    }

    const islands = [...new Set(rows.map(r => r.island_id).filter(Boolean))].sort();
    for (const island of islands) {
      const option = document.createElement("option");
      option.value = island;
      option.textContent = island;
      islandFilter.appendChild(option);
    }

    function confidenceReasonLabel(value) {
      const labels = {
        ok: "OK",
        no_detail: "詳細なし",
        low_games: "G数不足",
        low_hits: "回数不足",
        hits_downgraded: "回数注意",
        hits_unknown: "回数不明",
      };
      return labels[value] || value || "-";
    }

    function matchesPreset(row, preset) {
      if (!preset) return true;
      if (preset === "score_diff_match") return row.score_diff_match === 1;
      if (preset === "strong_pick") return row.strong_pick === 1;
      if (preset === "minrepo_highlight") return row.is_minrepo_highlight === 1;
      if (preset === "tail_match") return row.minrepo_tail_match === 1;
      if (preset === "held_4_7") {
        return row.high_setting_score === 1
          && row.days_since_first !== null
          && row.days_since_first >= 4
          && row.days_since_first <= 7;
      }
      if (preset === "ptown_visit") return row.ptown_visit_day === 1;
      if (preset === "birthday") return row.birthday_match === 1;
      return true;
    }

    function pickLabel(row) {
      if (row.strong_pick === 1) return '<span class="ratio-good">強</span>';
      if (row.score_diff_match === 1) return '<span class="ratio-good">候補</span>';
      return "-";
    }

    function ratioClass(value) {
      if (value === null || value === "") return "";
      if (value <= 110) return "ratio-good";
      if (value >= 130) return "ratio-warn";
      return "";
    }

    function diffClass(value) {
      if (value === null || value === "") return "";
      if (value > 0) return "ratio-good";
      if (value < 0) return "ratio-warn";
      return "";
    }

    function formatDiff(value) {
      if (value === null || value === undefined || value === "") return "-";
      if (value > 0) return "+" + value;
      return String(value);
    }

    function compare(a, b, key) {
      const av = a[key];
      const bv = b[key];
      if (av === bv) return Number(a.cd_dai) - Number(b.cd_dai);
      if (av === null || av === "") return 1;
      if (bv === null || bv === "") return -1;
      if (typeof av === "number" && typeof bv === "number") return av - bv;
      return String(av).localeCompare(String(bv), "ja");
    }

    function formatNum(value) {
      if (value === null || value === undefined || value === "") return "-";
      return value;
    }

    function typeLabel(value) {
      if (value === "bb_rb") return "BB/RB";
      if (value === "at") return "AT";
      return "不明";
    }

    function render() {
      const dateValue = dateFilter.value;
      const machineValue = machineFilter.value;
      const daiValue = daiFilter.value.trim();
      const keyword = keywordFilter.value.trim().toLowerCase();
      const preset = presetFilter.value;
      const islandValue = islandFilter.value;

      let filtered = rows.filter(row => {
        if (dateValue && row.date !== dateValue) return false;
        if (machineValue && row.machine_name !== machineValue) return false;
        if (daiValue && !String(row.cd_dai).includes(daiValue)) return false;
        if (keyword && !row.machine_name.toLowerCase().includes(keyword)) return false;
        if (islandValue && row.island_id !== islandValue) return false;
        if (!matchesPreset(row, preset)) return false;
        return true;
      });

      filtered.sort((a, b) => {
        const result = compare(a, b, sortKey);
        return sortAsc ? result : -result;
      });

      if (filtered.length === 0) {
        tableBody.innerHTML = '<tr><td colspan="32" class="empty">該当データがありません</td></tr>';
      } else {
        tableBody.innerHTML = filtered.map(row => `
          <tr>
            <td>${row.date}</td>
            <td class="num">${row.cd_dai}</td>
            <td>${typeLabel(row.machine_type)}</td>
            <td>${formatNum(row.weekday)}</td>
            <td class="num">${formatNum(row.dai_tail)}</td>
            <td>${formatNum(row.confidence)}</td>
            <td>${confidenceReasonLabel(row.confidence_reason)}</td>
            <td class="num ${row.setting_score >= 70 ? 'ratio-good' : row.setting_score <= 30 ? 'ratio-warn' : ''}">${formatNum(row.setting_score)}</td>
            <td class="num">${formatNum(row.setting_rank_pct)}</td>
            <td>${pickLabel(row)}</td>
            <td>${formatNum(row.minrepo_machine_rating)}</td>
            <td>${row.minrepo_tail_match === 1 ? "○" : "-"}</td>
            <td>${row.shop_is_event_day === 1 ? "○" : "-"}</td>
            <td>${formatNum(row.ptown_visitor || row.ptown_event_titles)}</td>
            <td>${formatNum(row.birthday_label)}</td>
            <td>${formatNum(row.island_id)}</td>
            <td>${formatNum(row.first_data_date)}</td>
            <td class="num">${formatNum(row.days_since_first)}</td>
            <td>${row.machine_name}</td>
            <td class="num">${formatNum(row.total_g)}</td>
            <td class="num">${formatNum(row.bb_count)}</td>
            <td class="num">${formatNum(row.reg_count)}</td>
            <td class="num">${formatNum(row.bonus_count ?? row.toku_count)}</td>
            <td class="num ${diffClass(row.diff_coins)}">${formatDiff(row.diff_coins)}</td>
            <td class="num">${formatNum(row.bb_prob)}</td>
            <td class="num">${formatNum(row.reg_prob)}</td>
            <td class="num">${formatNum(row.combined_prob)}</td>
            <td class="num">${formatNum(row.final_game)}</td>
            <td class="num">${formatNum(row.max_payout)}</td>
            <td class="num ${ratioClass(row.toku_ratio)}">${formatNum(row.toku_ratio)}</td>
            <td class="num">${formatNum(row.toku_max)}</td>
            <td class="num">${formatNum(row.bai)}</td>
          </tr>
        `).join("");
      }

      countStat.textContent = "表示 " + filtered.length + " 件";
      dateStat.textContent = dateValue ? "日付: " + dateValue : "日付: 全期間";
    }

    [dateFilter, machineFilter, daiFilter, keywordFilter, presetFilter, islandFilter].forEach(el => {
      el.addEventListener("input", render);
      el.addEventListener("change", render);
    });

    document.querySelectorAll("th[data-key]").forEach(th => {
      th.addEventListener("click", () => {
        const key = th.dataset.key;
        if (sortKey === key) {
          sortAsc = !sortAsc;
        } else {
          sortKey = key;
          sortAsc = key === "machine_name";
        }
        render();
      });
    });

    render();
  </script>
</body>
</html>
"""


def load_records(db_path: Path, shop_key: str) -> dict:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT date, cd_dai, cd_kisyu, machine_name, bai,
                   toku_count, toku_ratio, toku_max, estimated_total_g,
                   total_g, bb_count, reg_count, bonus_count,
                   diff_coins, bb_prob, reg_prob, combined_prob, final_game,
                   max_payout, machine_type, weekday, dai_tail, confidence, confidence_reason,
                   setting_score, setting_rank_pct, estimated_setting,
                   island_id, first_data_date, days_since_first, is_detail_complete,
                   high_setting_score, score_diff_match, strong_pick,
                   minrepo_machine_rating, minrepo_tail_match, shop_is_event_day,
                   event_tags, is_minrepo_highlight, ptown_visit_day,
                   ptown_visitor, ptown_event_titles, ptown_event_type,
                   birthday_match, birthday_label, scraped_at
            FROM ptown_machine_daily
            WHERE shop_key = ?
              AND total_g IS NOT NULL
            ORDER BY date DESC, CAST(cd_dai AS INTEGER) ASC
            """,
            (shop_key,),
        ).fetchall()

    records = [
        {
            "date": row["date"],
            "cd_dai": row["cd_dai"],
            "cd_kisyu": row["cd_kisyu"],
            "machine_name": row["machine_name"],
            "bai": row["bai"],
            "toku_count": row["toku_count"],
            "toku_ratio": row["toku_ratio"],
            "toku_max": row["toku_max"],
            "estimated_total_g": row["estimated_total_g"],
            "total_g": row["total_g"],
            "bb_count": row["bb_count"],
            "reg_count": row["reg_count"],
            "bonus_count": row["bonus_count"],
            "diff_coins": row["diff_coins"],
            "bb_prob": row["bb_prob"],
            "reg_prob": row["reg_prob"],
            "combined_prob": row["combined_prob"],
            "final_game": row["final_game"],
            "max_payout": row["max_payout"],
            "machine_type": row["machine_type"],
            "weekday": row["weekday"],
            "dai_tail": row["dai_tail"],
            "confidence": row["confidence"],
            "confidence_reason": row["confidence_reason"],
            "setting_score": row["setting_score"],
            "setting_rank_pct": row["setting_rank_pct"],
            "estimated_setting": row["estimated_setting"],
            "high_setting_score": row["high_setting_score"],
            "score_diff_match": row["score_diff_match"],
            "strong_pick": row["strong_pick"],
            "minrepo_machine_rating": row["minrepo_machine_rating"],
            "minrepo_tail_match": row["minrepo_tail_match"],
            "shop_is_event_day": row["shop_is_event_day"],
            "event_tags": row["event_tags"],
            "is_minrepo_highlight": row["is_minrepo_highlight"],
            "ptown_visit_day": row["ptown_visit_day"],
            "ptown_visitor": row["ptown_visitor"],
            "ptown_event_titles": row["ptown_event_titles"],
            "ptown_event_type": row["ptown_event_type"],
            "birthday_match": row["birthday_match"],
            "birthday_label": row["birthday_label"],
            "island_id": row["island_id"],
            "first_data_date": row["first_data_date"],
            "days_since_first": row["days_since_first"],
        }
        for row in rows
    ]
    latest_scraped_at = rows[0]["scraped_at"] if rows else None
    return {
        "records": records,
        "latest_scraped_at": latest_scraped_at,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ぱちタウン台別データの簡易一覧を表示する")
    parser.add_argument("--shop", default="super_dome_shinhorikawa", help="店舗キー")
    parser.add_argument("--host", default="127.0.0.1", help="バインド先ホスト")
    parser.add_argument("--port", type=int, default=8765, help="ポート番号")
    parser.add_argument("--no-browser", action="store_true", help="ブラウザを自動で開かない")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1

    data = load_records(config.storage.sqlite_path, shop.key)
    if not data["records"]:
        print("データがありません。先に fetch_ptown.py を実行してください。", file=sys.stderr)
        return 1

    db_path = config.storage.sqlite_path
    shop_key = shop.key
    shop_name = shop.name

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if urlparse(self.path).path != "/":
                self.send_error(404)
                return
            fresh = load_records(db_path, shop_key)
            payload = {
                "shop_name": shop_name,
                "latest_scraped_at": fresh["latest_scraped_at"],
                "records": fresh["records"],
            }
            page_html = HTML_PAGE.replace(
                "__DATA_JSON__",
                json.dumps(payload, ensure_ascii=False),
            )
            encoded = page_html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args) -> None:
            print(f"[view] {self.address_string()} {format % args}")

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"一覧画面: {url}")
    print("終了するには Ctrl+C")

    if not args.no_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n停止しました。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
