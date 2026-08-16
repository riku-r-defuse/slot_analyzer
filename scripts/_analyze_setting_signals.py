"""Deep analysis of setting-inference signals for Shinhorikawa."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

SHOP = "super_dome_shinhorikawa"
OUT = Path("data/probes/setting_signal_analysis.json")


def main() -> None:
    path = Path(f"data/csv/{SHOP}_ptown_machine_daily_enriched.csv")
    df = pd.read_csv(path, low_memory=False)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df["cd_dai"] = df["cd_dai"].astype(str).str.zfill(4)
    for c in [
        "setting_score",
        "diff_coins",
        "estimated_setting",
        "high_setting_score",
        "shop_is_event_day",
    ]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df["dai_tail"] = pd.to_numeric(df.get("dai_tail"), errors="coerce")
    df["is_high"] = (df["high_setting_score"].fillna(0) == 1) | (df["setting_score"] >= 70)
    df = df.sort_values(["cd_dai", "date"]).copy()
    df["prev_score"] = df.groupby("cd_dai")["setting_score"].shift(1)
    df["prev_high"] = df.groupby("cd_dai")["high_setting_score"].shift(1).fillna(0)
    df["prev_diff"] = df.groupby("cd_dai")["diff_coins"].shift(1)
    df["prev_is_high"] = (df["prev_high"] == 1) | (df["prev_score"] >= 70)

    m = df.dropna(subset=["prev_score"]).copy()
    base = float(m["is_high"].mean())

    def rate(mask: pd.Series) -> tuple[float | None, int]:
        sub = m.loc[mask]
        if len(sub) == 0:
            return None, 0
        return float(sub["is_high"].mean()), int(len(sub))

    signals: dict[str, dict] = {}
    for label, mask in [
        ("prev_high", m["prev_is_high"]),
        ("prev_score>=80", m["prev_score"] >= 80),
        ("prev_score>=70", m["prev_score"] >= 70),
        ("prev_score_55_70", (m["prev_score"] >= 55) & (m["prev_score"] < 70)),
        ("prev_score<40", m["prev_score"] < 40),
        ("prev_diff>=2000", m["prev_diff"] >= 2000),
        ("prev_diff>=1000", m["prev_diff"] >= 1000),
        ("prev_diff<0", m["prev_diff"] < 0),
    ]:
        r, n = rate(mask)
        signals[label] = {
            "rate": r,
            "n": n,
            "lift": (r / base) if r is not None and base else None,
        }

    rows: list[dict] = []
    dates = sorted(m["date"].unique())
    for d in dates:
        hist = m[m["date"] < d]
        day = m[m["date"] == d].copy()
        if hist["date"].nunique() < 5 or day.empty:
            continue
        base_h = float(hist["is_high"].mean())
        wd = day["weekday"].iloc[0] if "weekday" in day.columns else None
        if wd is not None:
            th = hist[hist["weekday"] == wd].groupby("dai_tail")["is_high"].agg(
                ["mean", "count"]
            )
            th = th[th["count"] >= 8]
        else:
            th = pd.DataFrame()
        isl = hist.groupby("island_id")["is_high"].agg(["mean", "count"])
        isl = isl[isl["count"] >= 10]
        mk = hist.groupby("cd_kisyu")["is_high"].agg(["mean", "count"])
        mk = mk[mk["count"] >= 10]
        dai = hist.groupby("cd_dai")["is_high"].agg(["mean", "count"])
        dai = dai[dai["count"] >= 3]

        day["tail_prior"] = day["dai_tail"].map(
            lambda x: float(th.loc[x, "mean"]) if x in th.index else np.nan
        )
        day["isl_prior"] = day["island_id"].map(
            lambda x: float(isl.loc[x, "mean"]) if x in isl.index else np.nan
        )
        day["mach_prior"] = day["cd_kisyu"].map(
            lambda x: float(mk.loc[x, "mean"]) if x in mk.index else np.nan
        )
        day["dai_prior"] = day["cd_dai"].map(
            lambda x: float(dai.loc[x, "mean"]) if x in dai.index else np.nan
        )

        def add(name: str, cand: pd.DataFrame) -> None:
            if cand.empty:
                return
            rows.append(
                {
                    "date": str(d),
                    "signal": name,
                    "precision": float(cand["is_high"].mean()),
                    "n": int(len(cand)),
                    "base": float(day["is_high"].mean()),
                }
            )

        add("top5_prev_score", day.dropna(subset=["prev_score"]).nlargest(5, "prev_score"))
        add("top10_prev_score", day.dropna(subset=["prev_score"]).nlargest(10, "prev_score"))
        add("prev_high_all", day[day["prev_is_high"]])
        add("top5_tail_prior", day.dropna(subset=["tail_prior"]).nlargest(5, "tail_prior"))
        add("top5_island_prior", day.dropna(subset=["isl_prior"]).nlargest(5, "isl_prior"))
        add("top5_machine_prior", day.dropna(subset=["mach_prior"]).nlargest(5, "mach_prior"))
        add("top5_dai_prior", day.dropna(subset=["dai_prior"]).nlargest(5, "dai_prior"))

        # AND conditions: sueoki filtered by structure
        strong_tail = day["tail_prior"] >= (base_h + 0.05)
        strong_isl = day["isl_prior"] >= (base_h + 0.05)
        add(
            "prev_high_AND_tail",
            day[day["prev_is_high"] & strong_tail.fillna(False)],
        )
        add(
            "prev_high_AND_island",
            day[day["prev_is_high"] & strong_isl.fillna(False)],
        )
        add(
            "prev_high_AND_tail_OR_island",
            day[day["prev_is_high"] & (strong_tail.fillna(False) | strong_isl.fillna(False))],
        )
        add(
            "top5_prev_THEN_filter_struct",
            day.dropna(subset=["prev_score"])
            .nlargest(15, "prev_score")
            .assign(_s=lambda x: x["tail_prior"].fillna(base_h) + x["isl_prior"].fillna(base_h))
            .nlargest(5, "_s"),
        )

        day["comp_sueoki"] = day["prev_score"].fillna(0) * 0.45 + day["prev_is_high"].astype(
            float
        ) * 12
        day["comp_struct"] = (
            (day["tail_prior"].fillna(base_h) - base_h) * 120
            + (day["isl_prior"].fillna(base_h) - base_h) * 100
            + (day["mach_prior"].fillna(base_h) - base_h) * 100
            + (day["dai_prior"].fillna(base_h) - base_h) * 110
        )
        day["comp_sueoki_heavy"] = day["comp_sueoki"] * 0.8 + day["comp_struct"] * 0.2
        day["comp_balanced"] = day["comp_sueoki"] * 0.35 + day["comp_struct"] * 0.65
        day["comp_struct_heavy"] = day["comp_sueoki"] * 0.2 + day["comp_struct"] * 0.8

        for cname in [
            "comp_sueoki_heavy",
            "comp_balanced",
            "comp_struct_heavy",
            "comp_struct",
        ]:
            add(f"top5_{cname}", day.nlargest(5, cname))
            add(f"top10_{cname}", day.nlargest(10, cname))

        # midday inference proxy: same-day score is leakage for "morning pred"
        # but measures whether score itself separates winners when available
        scored = day.dropna(subset=["setting_score"])
        if len(scored) >= 10:
            add("oracle_top5_same_day_score", scored.nlargest(5, "setting_score"))

    cv = pd.DataFrame(rows)
    summary = (
        cv.dropna(subset=["precision"])
        .groupby("signal")
        .agg(
            mean_prec=("precision", "mean"),
            days=("precision", "count"),
            mean_n=("n", "mean"),
            mean_base=("base", "mean"),
        )
        .reset_index()
    )
    summary["lift"] = summary["mean_prec"] / summary["mean_base"]
    summary = summary.sort_values("lift", ascending=False)

    m2 = m.copy()
    m2["prev2_high"] = m2.groupby("cd_dai")["is_high"].shift(2)
    persist2 = m2.dropna(subset=["prev2_high"])
    r2 = float(persist2.loc[persist2["prev2_high"] == True, "is_high"].mean())

    wd = m.groupby("weekday")["is_high"].agg(["mean", "count"]).sort_values(
        "mean", ascending=False
    )
    event = None
    if "shop_is_event_day" in m.columns:
        ev = m.groupby(m["shop_is_event_day"].fillna(0).astype(int))["is_high"].agg(
            ["mean", "count"]
        )
        event = {
            str(int(i)): {"rate": float(r["mean"]), "n": int(r["count"])}
            for i, r in ev.iterrows()
        }

    # day-by-day precision series for best methods
    focus = [
        "top5_prev_score",
        "top5_comp_sueoki_heavy",
        "top5_comp_balanced",
        "top5_comp_struct_heavy",
        "prev_high_AND_tail_OR_island",
        "top5_prev_THEN_filter_struct",
        "oracle_top5_same_day_score",
    ]
    daily = (
        cv[cv["signal"].isin(focus)]
        .pivot_table(index="date", columns="signal", values="precision", aggfunc="mean")
        .reset_index()
    )

    out = {
        "shop": SHOP,
        "date_min": str(df["date"].min()),
        "date_max": str(df["date"].max()),
        "n_rows": int(len(df)),
        "n_scored_with_prev": int(len(m)),
        "base_high_rate": base,
        "signals": signals,
        "persist_day2_given_high": r2,
        "cv_summary": summary.to_dict(orient="records"),
        "daily_focus": daily.to_dict(orient="records"),
        "weekday": [
            {"weekday": str(i), "rate": float(r["mean"]), "n": int(r["count"])}
            for i, r in wd.iterrows()
        ],
        "event": event,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"base={base:.3f} n={len(m)} persist2={r2:.3f}")
    print("\n=== unconditional lifts ===")
    for k, v in signals.items():
        if v["rate"] is None:
            continue
        print(f"{k}: {v['rate']:.3f} (n={v['n']}) lift={v['lift']:.2f}x")
    print("\n=== walk-forward top ===")
    print(summary.head(25).to_string(index=False))


if __name__ == "__main__":
    main()
