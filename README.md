# slot_analyzer

スーパードーム新堀川店などのパチスロデータをWebから取得し、分析するためのツールです。

## 現状（Phase 1）

- プロジェクト骨組み
- **みんレポ** から店舗タグページの日次データを取得
- **ぱちタウン（P's Cube）** から台別データを取得
- SQLite + CSV へ保存

## セットアップ

```powershell
cd slot_analyzer
python -m pip install -r requirements.txt
```

## みんレポ日次データ取得

```powershell
python scripts/fetch_minrepo.py
```

オプション:

- `--shop super_dome_shinhorikawa` 店舗キー（デフォルト）
- `--max-pages 1` 取得ページ数を制限（動作確認用）
- `--no-save` 保存せず表示のみ
- `--limit 20` 表示件数

## ぱちタウン台別データ取得

```powershell
python scripts/fetch_ptown.py
```

オプション:

- `--shop super_dome_shinhorikawa` 店舗キー（デフォルト）
- `--max-machines 3` 取得機種数を制限（動作確認用）
- `--days 1` 取得日数（D0=当日のみ、最大8日）
- `--no-save` 保存せず表示のみ
- `--limit 20` 表示件数

## 日次パイプライン（おすすめ）

```powershell
python scripts/fetch_daily.py
```

みんレポ → ぱちタウン一覧 → 詳細未取得台のみ取得 → 派生項目反映 → CSV出力を一括実行します。

## 派生項目・みんレポ結合

```powershell
python scripts/enrich_data.py --enriched
```

- `weekday` / `dai_tail` / `confidence` / `is_detail_complete` を反映
- `*_enriched.csv` に店舗差枚・みんレポハイライトを結合

## 詳細未取得台の穴埋め

```powershell
python scripts/backfill_gaps.py
python scripts/backfill_gaps.py --dry-run
```

## ぱちタウン台詳細データ取得（総回転/BB/REG/初当たり）

```powershell
python scripts/fetch_ptown_detail.py
```

Chrome が起動し、**スロット台のみ** P's Cube 台詳細API（m06）から実データを取得します。

- `--max-tables 5` 取得台数を制限（動作確認用）
- `--headless` ヘッドレス実行（プロファイル作成後）
- `--no-save` 保存せず表示のみ

初回は `data/playwright_profile` にブラウザプロファイルが作られます。

## ぱちタウン一覧画面

```powershell
python scripts/view_ptown.py
```

ブラウザで `http://127.0.0.1:8765/` が開きます。

- 営業日・機種名・台番号で絞り込み
- 列ヘッダークリックで並び替え
- 初当たり比率 110% 以下は緑、130% 以上はオレンジ

## 取得データ

日次サマリー（`minrepo_daily`）:

| 項目 | 内容 |
| --- | --- |
| date | 営業日 |
| total_diff | 総差枚 |
| avg_diff | 平均差枚 |
| avg_g | 平均G |
| highlights_raw | 機種・末尾（生テキスト） |
| is_event_day | 7のつく日フラグ |

機種ハイライト（`minrepo_machine_highlight`）:

- 記号（☆◎◯▲）付きの機種名を分解して保存

末尾ハイライト（`minrepo_tail_highlight`）:

- `末尾N` を数値として保存

台別データ（`ptown_machine_daily`）:

| 項目 | 内容 |
| --- | --- |
| date | 営業日 |
| cd_dai | 台番号 |
| cd_kisyu | 機種コード |
| machine_name | 機種名 |
| bai | ベット単価 |
| toku_count | 初当たり回数（toku0） |
| toku_ratio | 初当たり比率（%） |
| toku_max | 初当たり理論値 |
| estimated_total_g | 推定総回転数（m05のみ取得時） |
| total_g | 総回転数（累計ゲーム） |
| bb_count | BB回数 |
| reg_count | REG/RB回数 |
| bonus_count | 初当たり（BONUS）回数 |
| machine_type | 機種タイプ（`bb_rb` / `at` / `unknown`） |
| weekday / dai_tail / confidence | 派生項目（曜日・末尾・信頼度） |
| max_payout / cd_dai_prev / cd_dai_next / fg_new | 台詳細の追加項目 |
| island_id / install_date | m03 自動生成 / `install_dates.yaml` |
| diff_coins / bb_prob / reg_prob / combined_prob / final_game | 台詳細（m06） |

みんレポ結合CSV（`*_enriched.csv`）には `shop_total_diff`, `shop_avg_g`, `minrepo_machine_rating`, `minrepo_tail_match`, `event_tags` も含みます。

## 手動メタデータ

- `config/events.yaml` … 旧イベ・来店タグ
- `config/islands.yaml` … 島割り当ての手動上書き（通常は m03 自動）
- `config/install_dates.yaml` … 据え置き開始日
- `config/machines/*.yaml` … 機種マスタ（理論値）

## プロジェクト構成

```
slot_analyzer/
├── config/           # 店舗・共通設定
├── data/             # SQLite / CSV 出力
├── scripts/          # CLI スクリプト
├── src/slot_analyzer/
│   ├── parsers/      # HTMLパース
│   ├── scrapers/     # スクレイパー
│   └── storage/      # 保存処理
└── tests/
```

## 次のステップ

1. 推測設定スコア（相対ランク）
2. 要素検証（曜日・末尾・旧イベ）
3. X連携（任意）

## 注意

- リクエスト間隔はデフォルト 1.5 秒（`config/settings.yaml`）
- `zundamon_system` とは別プロジェクトです
