"""Explicit daily-bars acquisition (D-0069); importing this module never fetches anything.

    python -m tb.ingest.daily_bars_cli --root F:\\trading-data register --proposal <file>
    python -m tb.ingest.daily_bars_cli --root F:\\trading-data build daily-crypto-binance-2017-2024
    python -m tb.ingest.daily_bars_cli --root F:\\trading-data status

Tiingo reads its key from the TIINGO_API_KEY environment variable (never from a file here, and
never written anywhere). Kraken reads the owner's downloaded `<PAIR>_1440.csv` files from
--source-dir.
"""

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx

from tb.core.config import repo_root
from tb.research.daily_registry import load_daily_plan, register_daily_plan, registered_daily_ids
from tb.research.models import ResearchRefused
from tb.research.registry import read_metadata, safe
from tb.silver.daily_bars import Fetcher, build


def _clean_source() -> str:
    version = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo_root(), text=True
    ).strip()
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", "src", "pyproject.toml"],
        cwd=repo_root(),
    )
    if dirty:
        raise ResearchRefused("daily_bars_commit_source_before_genuine_build")
    return version


def _status(root: Path) -> list[dict[str, object]]:
    now = datetime.now(UTC)
    out: list[dict[str, object]] = []
    for dataset_id in registered_daily_ids(root):
        item: dict[str, object] = {"dataset_id": dataset_id}
        try:
            plan = load_daily_plan(root, dataset_id, now)
            item |= {"provider": plan.provider, "instruments": len(plan.instruments)}
        except ValueError as exc:
            item["access"] = f"refused: {exc}"
        pointer = f"data/manifests/daily_bars/{dataset_id}/current.json"
        if safe(root, pointer).is_file():
            current = read_metadata(root, pointer)
            item |= {
                "status": current["status"],
                "rows": current["output"]["rows"],
                "quality": current["quality_path"],
            }
        else:
            item["status"] = "not built"
        out.append(item)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    register = sub.add_parser("register")
    register.add_argument("--proposal", required=True)
    run = sub.add_parser("build")
    run.add_argument("dataset_id")
    run.add_argument("--source-dir", type=Path, default=None)
    sub.add_parser("status")
    args = parser.parse_args()
    root = args.root.resolve()
    if (repo_root() / ".env").exists() or (root / ".env").exists():
        raise ResearchRefused("daily_bars_credential_free_checkout_required")
    if args.command == "register":
        dataset = register_daily_plan(root, args.proposal, datetime.now(UTC))
        print(json.dumps({"registered": dataset}))
        return
    if args.command == "status":
        print(json.dumps(_status(root), indent=2))
        return
    version = _clean_source()
    with httpx.Client(
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "TradingBotPrivateResearch/1.0"},
    ) as client:
        fetch = Fetcher(
            client,
            tiingo_token=os.environ.get("TIINGO_API_KEY") or None,
            source_dir=args.source_dir,
        )
        result = build(
            root,
            args.dataset_id,
            fetch,
            code_version=version,
            progress=lambda line: print(line, flush=True),
        )
    print(
        json.dumps(
            {
                "status": result["status"],
                "dataset_id": result["dataset_id"],
                "rows": result["output"]["rows"],
                "private_quality": result["quality_path"],
            }
        )
    )


if __name__ == "__main__":
    main()
