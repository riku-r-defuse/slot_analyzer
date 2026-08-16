import sqlite3
c = sqlite3.connect("data/slot_analyzer.db")
s = c.execute(
    "select count(*), sum(case when diff_coins is not null then 1 else 0 end) "
    "from ptown_machine_daily where shop_key='entertainment_omega_teramachi'"
).fetchone()
print(s)
