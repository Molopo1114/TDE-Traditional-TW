from __future__ import annotations

"""Refresh the bundled S19 catalog and offline icons before regression tests and packaging."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tft_assistant.data import DATA, DataStore
from tft_assistant.unit_identity import fetch_portraits
from tft_assistant.visual_attributes import fetch_items
from tft_assistant.augment_pillar import fetch_augment_icons


def main() -> int:
    # A previous ranking refresh may have written current.json to a newly
    # generated pack directory that is excluded by .gitignore. Recover to the
    # newest catalog snapshot actually present in the checkout before loading.
    current_file = DATA / "current.json"
    if current_file.is_file():
        current = json.loads(current_file.read_text(encoding="utf-8"))
        rel = Path(current.get("path") or current.get("catalog") or "")
        configured_catalog = (DATA / rel).resolve()
        data_root = DATA.resolve()
        if data_root not in configured_catalog.parents or not configured_catalog.is_file():
            packs_dir = DATA / "packs"
            candidates = sorted(
                (p / "catalog.json" for p in packs_dir.iterdir() if p.is_dir() and (p / "catalog.json").is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            ) if packs_dir.is_dir() else []
            if not candidates:
                raise FileNotFoundError(
                    "data/current.json references a missing pack and no tracked S19 catalog snapshot is available."
                )
            fallback_rel = candidates[0].relative_to(DATA).as_posix()
            current_file.write_text(json.dumps({"path": fallback_rel}, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
            print(f"Recovered missing catalog pointer to tracked snapshot: {fallback_rel}", flush=True)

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
