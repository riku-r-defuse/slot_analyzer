import sqlite3
from datetime import date

from slot_analyzer.config import load_config
from slot_analyzer.scrapers.papimo_slump import PapimoSlumpScraper

config = load_config()
shop = config.shops["entertainment_omega_teramachi"]
scraper = PapimoSlumpScraper(config, shop)
conn = sqlite3.connect("data/slot_analyzer.db")

for dai in ["1001", "1013", "1041"]:
    row = conn.execute(
        """
        SELECT cd_dai, cd_kisyu
        FROM ptown_machine_daily
        WHERE shop_key = 'entertainment_omega_teramachi'
          AND cd_dai = ? AND date = '2026-07-13'
        """,
        (dai,),
    ).fetchone()
    print("row", row)
    url = scraper._slump_url(cd_dai=row[0], cd_kisyu=row[1], business_date=date(2026, 7, 13))
    print("url", url)
    try:
        diff = scraper.fetch_diff_coins(
            cd_dai=row[0],
            cd_kisyu=row[1],
            business_date=date(2026, 7, 13),
        )
        print("diff", diff)
    except Exception as exc:
        print("err", exc)
    print("---")
