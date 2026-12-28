"""Audit a local Astro build and its fare references without opening a network connection.

    uv run python scripts/audit_site.py --site web/dist --data web/src/data --db <snapshot.db>

Checks pages, route coverage, Atom feeds, links and collection time. New arrival airports
without a transfer note appear in transfer_gaps for editorial research. With --db, use
the matching snapshot and compare the individual observations.
"""
from __future__ import annotations

import argparse
import json
from contextlib import closing, nullcontext
from pathlib import Path

from escapadinha import backtest
from escapadinha.website.verify import audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    if not args.site.is_dir() or not (args.data / "meta.json").is_file():
        parser.error("Indica o site gerado e a pasta da exportação usada nesse site.")
    with closing(backtest.open_copy(args.db)) if args.db else nullcontext() as conn:
        result = audit(args.site, args.data, conn)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
