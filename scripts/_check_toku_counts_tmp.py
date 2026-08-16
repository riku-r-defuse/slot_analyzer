import sqlite3

c = sqlite3.connect("data/slot_analyzer.db")
for label, q in [
    ("neo", "machine_name LIKE '%ネオアイムジャグラー%'"),
    ("ultra", "machine_name LIKE '%ULTRAMAN%'"),
    ("hokuto", "machine_name LIKE '%北斗%'"),
]:
    rows = c.execute(
        f"""
        SELECT cd_dai, toku_count, bb_count, reg_count, bonus_count, total_g, toku_ratio
        FROM ptown_machine_daily
        WHERE shop_key = 'entertainment_omega_teramachi'
          AND {q} AND date = '2026-07-13'
        LIMIT 2
        """
    ).fetchall()
    print(label, rows)
