from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

shop = "super_dome_shinhorikawa"
base = Path("data/csv")
daily = base / f"{shop}_ptown_machine_daily.csv"
enr = base / f"{shop}_ptown_machine_daily_enriched.csv"

print("daily", daily.exists(), daily.stat().st_mtime if daily.exists() else None)
print("enriched", enr.exists(), enr.stat().st_mtime if enr.exists() else None)

df = pd.read_csv(daily, low_memory=False)
df["date"] = pd.to_datetime(df["date"]).dt.date
dates = sorted(df["date"].unique())
print("range", dates[0], "->", dates[-1], "n_days", len(dates))

end = date(2026, 7, 25)
expected = []
d = dates[0]
while d <= end:
    expected.append(d)
    d += timedelta(days=1)
missing = [x for x in expected if x not in set(dates)]
print("missing_through_7/25", missing)
print("has_7/24", date(2026, 7, 24) in set(dates))
print("has_7/25", date(2026, 7, 25) in set(dates))

if "is_detail_complete" in df.columns:
    df["_c"] = pd.to_numeric(df["is_detail_complete"], errors="coerce").fillna(0)
else:
    df["_c"] = pd.to_numeric(df.get("total_g"), errors="coerce").notna().astype(int)

g = df.groupby("date").agg(n=("cd_dai", "count"), complete=("_c", "sum"))
print("--- last days ---")
for d, r in g.tail(14).iterrows():
    pct = 100.0 * float(r["complete"]) / float(r["n"]) if r["n"] else 0
    print(d, "machines", int(r["n"]), "detail", int(r["complete"]), f"{pct:.0f}%")

if enr.exists():
    e = pd.read_csv(enr, usecols=["date"], low_memory=False)
    e["date"] = pd.to_datetime(e["date"]).dt.date
    ed = sorted(e["date"].unique())
    print("enriched_range", ed[0], "->", ed[-1], "has_7/25", date(2026, 7, 25) in set(ed))
