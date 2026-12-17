"""Write a FICTIONAL sample road-report feed with time stamps of 'now'.

    python make_feed.py                 -> sample/road_reports_FICTIONAL.json
    python -m http.server 8000 -d sample  (plain http only works for 127.0.0.1)

Reports older than 3 hours are not trusted, so make a fresh file before a demo.
Use "Import file" on the dashboard to load it. A real https feed needs a real server.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from dialysis.world import demo_world

world = demo_world()
now = datetime.now(timezone.utc).isoformat(timespec="seconds")
reports = [dict(a=r["a"], b=r["b"], status="blocked" if i == 0 else "open", reported_at=now)
           for i, r in enumerate(world.roads[:6])]
out = Path(__file__).with_name("sample") / "road_reports_FICTIONAL.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(dict(reports=reports), indent=1), encoding="utf-8")
print(f"Wrote {len(reports)} fictional reports to {out}")
