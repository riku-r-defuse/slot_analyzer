import sqlite3

c = sqlite3.connect("data/slot_analyzer.db")
s = c.execute(
    """
    SELECT COUNT(*),
           SUM(CASE WHEN toku_ratio IS NOT NULL THEN 1 ELSE 0 END),
           SUM(CASE WHEN toku_max IS NOT NULL THEN 1 ELSE 0 END)
    FROM ptown_machine_daily
    WHERE shop_key = 'entertainment_omega_teramachi'
    """
).fetchone()
print("total", s[0], "toku_ratio", s[1], "toku_max", s[2])
for row in c.execute(
    """
    SELECT machine_name, COUNT(*), SUM(CASE WHEN toku_ratio IS NOT NULL THEN 1 ELSE 0 END)
    FROM ptown_machine_daily
    WHERE shop_key = 'entertainment_omega_teramachi'
    GROUP BY machine_name
    HAVING SUM(CASE WHEN toku_ratio IS NOT NULL THEN 1 ELSE 0 END) = 0
    ORDER BY COUNT(*) DESC
    """
):
    print("missing", row)
