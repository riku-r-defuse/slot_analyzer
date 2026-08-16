import sqlite3

c = sqlite3.connect("data/slot_analyzer.db")
shop = "entertainment_omega_teramachi"
s = c.execute(
    """
    SELECT count(*),
           sum(CASE WHEN diff_coins IS NOT NULL THEN 1 ELSE 0 END),
           sum(CASE WHEN toku_ratio IS NOT NULL THEN 1 ELSE 0 END),
           sum(CASE WHEN estimated_total_g IS NOT NULL THEN 1 ELSE 0 END)
    FROM ptown_machine_daily
    WHERE shop_key = ?
    """,
    (shop,),
).fetchone()
print("total", s[0])
print("diff_coins", s[1])
print("toku_ratio", s[2])
print("estimated_total_g", s[3])
