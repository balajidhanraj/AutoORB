"""Import historical NIFTY/BANKNIFTY/SENSEX option CSV/ZIP/Parquet files into AutoORB's option_candles DB."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.option_candle_store import OptionCandleStore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import downloaded Kaggle/GitHub/Upstox option CSV/ZIP/Parquet files into option_candles DB."
    )
    parser.add_argument("target", help="Path to a CSV/ZIP/Parquet file or a folder containing multiple files")
    parser.add_argument("--source", default="KAGGLE_CSV", help="Source label saved in DB (default: KAGGLE_CSV)")
    parser.add_argument("--index", default=None, help="Optional fallback index name (NIFTY | BANKNIFTY | SENSEX)")
    parser.add_argument("--no-resample", action="store_true", help="Keep original bar timestamps instead of flooring to 5m")
    parser.add_argument("--data-dir", default="data", help="Fallback SQLite data directory when DATABASE_URL is unset")
    parser.add_argument("--db-url", default=None, help="Explicit Postgres/SQLite async DB URL override")
    args = parser.parse_args()

    target = Path(args.target)
    if not target.exists():
        print(f"ERROR: Path does not exist: {target}", file=sys.stderr)
        return 1

    store = OptionCandleStore(data_dir=args.data_dir, db_url=args.db_url)
    try:
        files = (
            [target]
            if target.is_file()
            else sorted(
                p
                for p in target.rglob("*")
                if p.is_file() and p.name.lower().endswith((".csv", ".csv.gz", ".zip", ".parquet"))
            )
        )
        if not files:
            print(f"No .csv / .csv.gz / .zip / .parquet files found under {target}")
            return 1

        totals = {"files": 0, "rows_read": 0, "bars_upserted": 0, "skipped_rows": 0}
        for fp in files:
            res = store.import_option_file(
                fp,
                source=args.source,
                default_index=args.index,
                resample_to_5m=not args.no_resample,
            )
            totals["files"] += int(res.get("files_processed") or 0)
            totals["rows_read"] += int(res.get("rows_read") or 0)
            totals["bars_upserted"] += int(res.get("bars_upserted") or 0)
            totals["skipped_rows"] += int(res.get("skipped_rows") or 0)
            print(f"Imported {fp.name}: upserted={res['bars_upserted']} read={res['rows_read']} skipped={res['skipped_rows']}")

        stats = store.get_archive_stats()
        print("IMPORT_TOTALS:", json.dumps(totals))
        print("ARCHIVE_STATS:", json.dumps(stats, indent=2))
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
