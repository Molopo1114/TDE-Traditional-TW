from __future__ import annotations

"""Refresh the bundled S19 catalog and offline icons before regression tests and packaging."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tft_assistant.data import DATA, DataStore
from tft_assistant.unit_identity import fetch_portraits
from tft_assistant.visual_attributes import fetch_items
from tft_assistant.augment_pillar import fetch_augment_icons


def main() -> int:
    store = DataStore()
    base = store.load()
    catalog = base
    try:
        refreshed = store.refresh_comps(base)
        items_stats = len(((refreshed.pack.get("raw") or {}).get("items_stats") or {}).get("results") or [])
        if items_stats:
            catalog = refreshed
            print(
                f"Live catalog refreshed: S{catalog.season} patch={catalog.patch} "
                f"comps={len(catalog.pack.get('comps') or [])} items_stats={items_stats}",
                flush=True,
            )
        else:
            print("Live rankings returned no item statistics; preserving the complete bundled snapshot.", flush=True)
            catalog = store._publish(base.pack)
    except Exception as exc:
        print(f"Live ranking refresh unavailable; keeping bundled catalog ({exc}).", flush=True)
        catalog = base

    jobs = (
        ("champion portraits", fetch_portraits, DATA / "assets" / "champions"),
        ("item icons", fetch_items, DATA / "assets" / "items"),
        ("augment icons", fetch_augment_icons, DATA / "assets" / "augments"),
    )
    for label, fetcher, directory in jobs:
        try:
            count = fetcher(catalog, directory)
            print(f"Offline {label}: {count}", flush=True)
        except Exception as exc:
            print(f"Offline {label} refresh skipped ({exc}); existing files will be kept.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
