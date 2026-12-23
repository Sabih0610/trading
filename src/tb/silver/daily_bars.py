"""Resumable Bronze and one Silver table per daily-bars dataset (D-0069).

Each source file is a unit: fetched once, hashed, kept immutably and never fetched again. A rerun
resumes where an interrupted build stopped. Silver holds only rows known before 2025-01-01.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

import httpx
import polars as pl
from polars.exceptions import PolarsError

from tb.core.holdout import read_unsealed_parquet
from tb.core.leases import writer_lease
from tb.ingest.daily_bars import (
    RAW_RETAINED,
    SILVER_SCHEMA,
    Unit,
    before_holdout,
    binance_checksum_ok,
    http_get,
    parse,
    raw_is_pre_holdout,
    units,
    validate,
)
from tb.ingest.history.core import atomic_write_bytes, atomic_write_json, sha256_file
from tb.research.daily_registry import load_daily_plan, record_completed
from tb.research.models import HOLDOUT, DailyBarsDatasetPlan, ResearchRefused, digest
from tb.research.registry import declare_artifact, immutable_json, read_metadata, safe

OUTPUT_LIMIT = 256 * 1024**2
_PACE = {
    "binance_vision": 0.05,
    "tiingo": 75.0,  # free tier: 50 requests an hour
    "histdata": 3.0,  # personal-use site: download slowly
    "eia": 2.0,
    "worldbank": 0.0,
    "kraken": 0.0,
}
_SUFFIX = {"binance_vision": "zip", "tiingo": "json", "histdata": "zip"}


def _base(dataset_id: str) -> str:
    return f"data/manifests/daily_bars/{dataset_id}"


class Fetcher:
    """Turns a unit into source bytes; one place for network, keys and local files."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        tiingo_token: str | None = None,
        source_dir: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.client, self.sleep, self.clock = client, sleep, clock
        self._token, self._source_dir = tiingo_token, source_dir

    def __call__(self, plan: DailyBarsDatasetPlan, unit: Unit) -> tuple[bytes | None, list[str]]:
        if plan.provider == "kraken":
            if self._source_dir is None:
                raise ResearchRefused("daily_bars_kraken_source_dir_required")
            path = self._source_dir / f"{unit.instruments[0]}_1440.csv"
            return (path.read_bytes() if path.is_file() else None), [path.name]
        assert unit.url is not None
        if plan.provider == "histdata":
            return self._histdata(plan, unit)
        headers = {}
        if plan.provider == "tiingo":
            if not self._token:
                # Tiingo terms (2026-12-03, s1.6-1.7): the free Starter plan may not store data or
                # backtest with it. Only an active Power plan may, and cancelling it requires
                # deleting every Tiingo file. See docs/how-to/daily-bars.md.
                raise ResearchRefused("daily_bars_tiingo_power_plan_key_required")
            headers = {"Authorization": f"Token {self._token}", "Content-Type": "application/json"}
        payload = http_get(self.client, unit.url, headers=headers, sleep=self.sleep)
        if payload is not None and plan.provider == "binance_vision":
            checksum = http_get(self.client, unit.url + ".CHECKSUM", sleep=self.sleep)
            name = unit.url.rsplit("/", 1)[1]
            if checksum is None or not binance_checksum_ok(payload, checksum, name):
                raise ResearchRefused("daily_bars_binance_checksum_mismatch")
            return payload, [unit.url, unit.url + ".CHECKSUM"]
        return payload, [unit.url]

    def _histdata(self, plan: DailyBarsDatasetPlan, unit: Unit) -> tuple[bytes | None, list[str]]:
        from tb.ingest.history.forex import download_form, request_bytes

        assert unit.period is not None
        symbol = unit.instruments[0]
        page = (
            f"{plan.source}/download-free-forex-data/?/ascii/1-minute-bar-quotes/"
            f"{symbol.lower()}/{unit.period.year}"
        )
        fields = download_form(
            self.client,
            page,
            symbol,
            unit.period,
            clock=self.clock,
            sleep=self.sleep,
            cadence="yearly",
        )
        if fields is None:
            return None, [page]
        endpoint = plan.source + "/get.php"
        payload = request_bytes(
            self.client,
            "POST",
            endpoint,
            data=fields,
            referer=page,
            clock=self.clock,
            sleep=self.sleep,
        )
        return payload, [page, endpoint]


def _unit_frame(
    root: Path,
    plan: DailyBarsDatasetPlan,
    unit: Unit,
    fetch: Callable[[DailyBarsDatasetPlan, Unit], tuple[bytes | None, list[str]]],
    clock: Callable[[], datetime],
    code_version: str,
) -> tuple[pl.DataFrame | None, dict[str, Any]]:
    """Return the unit's rows (None if the source has no such file) and its Bronze manifest."""
    base = _base(plan.dataset_id)
    pointer_relative = f"{base}/bronze/{unit.key}.json"
    pointer = safe(root, pointer_relative)
    if pointer.exists():
        manifest = read_metadata(root, pointer_relative, base=base)
        if (
            manifest.get("dataset_id") != plan.dataset_id
            or manifest.get("key") != unit.key
            or manifest.get("policy_digest") != plan.digest
        ):
            raise ResearchRefused("daily_bars_bronze_identity_refused")
        if manifest["status"] == "missing":
            return None, manifest
        raw = safe(root, manifest["path"], base=f"data/bronze/daily_bars/{plan.dataset_id}")
        load_daily_plan(root, plan.dataset_id, clock())
        if sha256_file(raw) != manifest["sha256"]:
            raise ResearchRefused("daily_bars_bronze_checksum_refused")
        if manifest["raw_retained"]:
            return parse(plan, unit, raw.read_bytes()), manifest
        frame = read_unsealed_parquet(raw)
        validate(frame)
        return frame, manifest
    load_daily_plan(root, plan.dataset_id, clock())
    payload, urls = fetch(plan, unit)
    common = {
        "dataset_id": plan.dataset_id,
        "key": unit.key,
        "instruments": list(unit.instruments),
        "source_urls": urls,
        "policy_digest": plan.digest,
        "retention": plan.retention.model_dump(mode="json"),
        "downloaded_at": clock().isoformat(),
        "code_version": code_version,
    }
    if payload is None:
        manifest = {**common, "status": "missing"}
        declare_artifact(root, plan, pointer, ["reports"], [plan.digest])
        immutable_json(pointer, manifest)
        record_completed(root, plan, pointer, ["reports"], [plan.digest], clock())
        return None, manifest
    original = digest_bytes(payload)
    frame = parse(plan, unit, payload)
    if plan.provider in RAW_RETAINED:
        if not raw_is_pre_holdout(frame):
            raise ResearchRefused("daily_bars_raw_file_contains_holdout_rows")
        content, suffix, dropped = payload, _SUFFIX[plan.provider], 0
    else:  # never keep a full-history original: store only its pre-2025 extract
        frame, dropped = before_holdout(frame)
        buffer = BytesIO()
        frame.write_parquet(buffer, compression="zstd", statistics=False)
        content, suffix = buffer.getvalue(), "parquet"
    checksum = digest_bytes(content)
    raw = safe(root, f"data/bronze/daily_bars/{plan.dataset_id}/{unit.key}-{checksum}.{suffix}")
    declare_artifact(root, plan, raw, ["raw"], [plan.digest])
    if raw.exists():
        if sha256_file(raw) != checksum:
            raise ResearchRefused("daily_bars_immutable_bronze_changed")
    else:
        atomic_write_bytes(raw, content)
    record_completed(root, plan, raw, ["raw"], [plan.digest], clock())
    manifest = {
        **common,
        "status": "complete",
        "path": raw.relative_to(root).as_posix(),
        "sha256": checksum,
        "bytes": len(content),
        "raw_retained": plan.provider in RAW_RETAINED,
        "original_sha256": original,
        "holdout_rows_not_kept": dropped,
        "rows": frame.height,
    }
    declare_artifact(root, plan, pointer, ["raw", "reports"], [checksum])
    immutable_json(pointer, manifest)
    record_completed(root, plan, pointer, ["raw", "reports"], [checksum], clock())
    return frame, manifest


def digest_bytes(value: bytes) -> str:
    from hashlib import sha256

    return sha256(value).hexdigest()


def build(
    root: Path,
    dataset_id: str,
    fetch: Callable[[DailyBarsDatasetPlan, Unit], tuple[bytes | None, list[str]]],
    *,
    code_version: str,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    progress: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    """Fetch every missing unit (resumable), then publish one Silver generation."""
    clock = clock or (lambda: datetime.now(UTC))
    if not code_version or len(code_version) > 120:
        raise ResearchRefused("daily_bars_code_version_required")
    plan = load_daily_plan(root, dataset_id, clock())
    base = _base(dataset_id)
    with writer_lease(safe(root, f"{base}/build.lock")):
        frames: list[pl.DataFrame] = []
        inputs: list[str] = []
        failed: list[dict[str, str]] = []
        missing = 0
        todo = units(plan)
        for index, unit in enumerate(todo, 1):
            fresh = not safe(root, f"{base}/bronze/{unit.key}.json").exists()
            try:
                frame, manifest = _unit_frame(root, plan, unit, fetch, clock, code_version)
            except (ValueError, RuntimeError, OSError, KeyError, BadZipFile, PolarsError) as exc:
                if not fresh:
                    raise  # a kept file failing its check is never skipped
                failed.append({"key": unit.key, "reason": str(exc)[:120]})
                progress(f"[{index}/{len(todo)}] {unit.key}: FAILED {str(exc)[:80]}")
                continue
            if frame is None:
                missing += 1
            else:
                frames.append(frame)
                inputs.append(manifest["sha256"])
            if fresh:
                progress(f"[{index}/{len(todo)}] {unit.key}: {manifest['status']}")
                if pace := _PACE[plan.provider]:
                    sleep(pace)
        combined = (pl.concat(frames) if frames else pl.DataFrame(schema=SILVER_SCHEMA)).sort(
            "instrument", "day"
        )
        silver, dropped = before_holdout(combined)
        validate(silver)
        if silver.height and silver["known_at"].max() >= HOLDOUT:  # type: ignore[operator]
            raise ResearchRefused("daily_bars_silver_holdout_refused")
        generation = digest([plan.digest, sorted(inputs), code_version])
        relative = f"data/silver/daily_bars/{dataset_id}/{generation}/bars.parquet"
        path = safe(root, relative)
        declare_artifact(root, plan, path, ["normalized"], inputs)
        buffer = BytesIO()
        silver.write_parquet(buffer, compression="zstd", statistics=False)
        payload = buffer.getvalue()
        if len(payload) > OUTPUT_LIMIT:
            raise ResearchRefused("daily_bars_output_size_bound")
        if path.exists():
            if path.read_bytes() != payload:
                raise ResearchRefused("daily_bars_immutable_output_changed")
        else:
            atomic_write_bytes(path, payload)
        record_completed(root, plan, path, ["normalized"], inputs, clock())
        gap_days = 40 if plan.frequency == "1mo" else 7
        per_instrument = [
            {
                "instrument": r["instrument"],
                "rows": r["rows"],
                "first_day": str(r["first"]),
                "last_day": str(r["last"]),
                "gaps_over_limit": r["gaps"],
            }
            for r in silver.group_by("instrument")
            .agg(
                pl.len().alias("rows"),
                pl.col("day").min().alias("first"),
                pl.col("day").max().alias("last"),
                (pl.col("day").diff().dt.total_days() > gap_days).sum().alias("gaps"),
            )
            .sort("instrument")
            .iter_rows(named=True)
        ]
        status = "complete" if not failed else "partial"
        quality = {
            "dataset_id": dataset_id,
            "generation": generation,
            "provider": plan.provider,
            "frequency": plan.frequency,
            "status": status,
            "units": len(todo),
            "units_missing_at_source": missing,
            "units_failed": failed,
            "rows": silver.height,
            "dropped_known_at_or_after_2025": dropped,
            "instruments_without_rows": sorted(
                set(plan.instruments) - {p["instrument"] for p in per_instrument}
            ),
            "per_instrument": per_instrument,
            "gap_rule_days": gap_days,
            "survivorship_note": "instrument lists chosen in 2026; delisted names under-represented",
        }
        quality_relative = f"reports/data_quality/daily_bars/{dataset_id}/{generation}.json"
        quality_path = safe(root, quality_relative)
        declare_artifact(root, plan, quality_path, ["reports"], inputs)
        immutable_json(quality_path, quality)
        record_completed(root, plan, quality_path, ["reports"], inputs, clock())
        result = {
            "schema_version": 1,
            "dataset_id": dataset_id,
            "provider": plan.provider,
            "generation": generation,
            "status": status,
            "policy_digest": plan.digest,
            "retention": plan.retention.model_dump(mode="json"),
            "output": {"path": relative, "rows": silver.height, "sha256": sha256_file(path)},
            "quality_path": quality_relative,
            "code_version": code_version,
            "last_refresh": clock().isoformat(),
        }
        load_daily_plan(root, dataset_id, clock())
        pointer = safe(root, f"{base}/current.json")
        # The pointer is rewritten by every generation: declare it once, independent of inputs.
        declare_artifact(root, plan, pointer, ["reports"], [plan.digest])
        atomic_write_json(pointer, result)
        record_completed(root, plan, pointer, ["reports"], [plan.digest], clock())
        return result


def load_silver(root: Path, dataset_id: str, now: datetime) -> pl.DataFrame:
    """Recheck current rights and the checksum before opening a private daily-bars table."""
    plan = load_daily_plan(root, dataset_id, now)
    base = _base(dataset_id)
    manifest = read_metadata(root, f"{base}/current.json", base=base)
    generation = str(manifest.get("generation", ""))
    if (
        not re.fullmatch(r"[a-f0-9]{64}", generation)
        or manifest.get("dataset_id") != dataset_id
        or manifest.get("policy_digest") != plan.digest
        or manifest.get("retention") != plan.retention.model_dump(mode="json")
    ):
        raise ResearchRefused("daily_bars_manifest_refused")
    expected = f"data/silver/daily_bars/{dataset_id}/{generation}/bars.parquet"
    if manifest["output"]["path"] != expected:
        raise ResearchRefused("daily_bars_namespace_refused")
    path = safe(root, expected)
    if path.stat().st_size > OUTPUT_LIMIT or sha256_file(path) != manifest["output"]["sha256"]:
        raise ResearchRefused("daily_bars_checksum_refused")
    load_daily_plan(root, dataset_id, now)
    frame = read_unsealed_parquet(path)
    if frame.height != manifest["output"]["rows"] or frame.schema != pl.Schema(SILVER_SCHEMA):
        raise ResearchRefused("daily_bars_rows_or_schema_refused")
    if frame.height and frame["known_at"].max() >= HOLDOUT:  # type: ignore[operator]
        raise ResearchRefused("daily_bars_silver_holdout_refused")
    return frame
