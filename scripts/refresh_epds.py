"""Refresh supported EPD sources and build the corpus used by assessments."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from carbonmatch.config import cfg
from carbonmatch.epd.loader import fetch_live_epd_corpus
from carbonmatch.epd.sources import EPD_SOURCES
from carbonmatch.persistence import SQLiteWorkspaceStore

DEFAULT_INDEX = REPO_ROOT / "data" / "epd-index.json"
DEFAULT_SOURCES = ("epd-australasia", "oekobaudat")


def _read_records(path: Path) -> list[dict]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise TypeError(f"Expected a JSON array of EPD records in {path}")
    return records


def refresh(
    sources: list[str],
    out: Path,
    australasia_limit: int,
    australasia_product_urls: list[str],
    oekobaudat_name: str,
    oekobaudat_limit: int | None,
    include_fixtures: bool,
) -> int:
    out = out.resolve()
    store = SQLiteWorkspaceStore(cfg.db_path)
    source_label = " + ".join(
        "EPD Australasia" if s == "epd-australasia" else "ÖKOBAUDAT"
        for s in sources
    )
    if include_fixtures:
        source_label = f"{source_label} + Fixtures" if source_label else "Fixtures"
    corpus_hash = "live"
    saved_count = 0

    def _save_one(rec: object) -> None:
        nonlocal saved_count
        payload = rec.model_dump(mode="json")  # type: ignore[attr-defined]
        store.save_epd_record(
            payload,
            corpus_hash=corpus_hash,
            source_name=f"Live {source_label}",
        )
        saved_count += 1
        if saved_count % 10 == 0 or saved_count == 1:
            print(f"  [db] saved {saved_count} record(s) -> latest: {payload['epd_id']}")

    selected_sources = tuple(s for s in EPD_SOURCES if s.name in sources and s.enabled)
    epds = fetch_live_epd_corpus(
        sources=selected_sources,
        name=oekobaudat_name,
        limit=oekobaudat_limit,
        australasia_limit=australasia_limit,
        progress_callback=lambda pct, text: print(f"[{pct:3d}%] {text}"),
        on_record=_save_one,
    )
    records = [epd.model_dump(mode="json") for epd in epds]
    if include_fixtures:
        for fixture in _read_records(REPO_ROOT / "tests" / "fixtures" / "epd_corpus.json"):
            store.save_epd_record(
                fixture,
                corpus_hash=corpus_hash,
                source_name=f"Live {source_label}",
            )
            records.append(fixture)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        f"Saved {len(records)} unique records incrementally to {cfg.db_path} "
        f"(corpus_hash={corpus_hash}) and {out}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Fetch EPD Australasia and/or ÖKOBAUDAT records and build the "
            "local corpus consumed by `carbonmatch.cli analyze`."
        )
    )
    parser.add_argument(
        "--sources",
        nargs="+",
        choices=DEFAULT_SOURCES,
        default=list(DEFAULT_SOURCES),
        help="Live sources to refresh (default: both supported sources).",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_INDEX)
    parser.add_argument(
        "--australasia-limit",
        type=int,
        default=10,
        help="Maximum number of search-page product URLs to crawl.",
    )
    parser.add_argument(
        "--product-url",
        action="append",
        default=[],
        help="Specific EPD Australasia product URL; repeatable.",
    )
    parser.add_argument(
        "--oekobaudat-name",
        default="",
        help="Optional ÖKOBAUDAT process-name filter (default: empty, fetch all categories from source).",
    )
    parser.add_argument(
        "--oekobaudat-limit",
        type=int,
        default=None,
        help="Optional maximum number of ÖKOBAUDAT process records to fetch (default: no cap).",
    )
    parser.add_argument(
        "--include-fixtures",
        action="store_true",
        help="Also merge the bundled demo corpus into the live index.",
    )
    args = parser.parse_args()

    if args.australasia_limit < 1 or (args.oekobaudat_limit is not None and args.oekobaudat_limit < 1):
        parser.error("source limits must be positive integers")
    try:
        return refresh(
            sources=args.sources,
            out=args.out,
            australasia_limit=args.australasia_limit,
            australasia_product_urls=args.product_url,
            oekobaudat_name=args.oekobaudat_name,
            oekobaudat_limit=args.oekobaudat_limit,
            include_fixtures=args.include_fixtures,
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"EPD refresh failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
