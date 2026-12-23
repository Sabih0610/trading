"""Daily-bars dataset admission (D-0069): the same independent-approval and lifetime boundary."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from tb.core.leases import writer_lease
from tb.ingest.history.core import sha256_file
from tb.research.models import DailyBarsDatasetPlan, ResearchRefused, digest
from tb.research.registry import authorize, immutable_json, read_metadata, safe

KIND = "daily_bars_plan"


def _record_path(dataset_id: str) -> str:
    return f"work/research/registry/daily_bars/{dataset_id}.json"


def register_daily_plan(root: Path, proposal: str, now: datetime) -> str:
    """Register actual supplied approvals and evidence, without inventing human authority."""
    plan = DailyBarsDatasetPlan.model_validate(
        read_metadata(root, proposal, base="work/research/proposals")
    )
    authorize(root, plan, now)
    with writer_lease(safe(root, "work/research/registry/registry.lock")):
        immutable_json(
            safe(root, _record_path(plan.dataset_id)),
            {
                "kind": KIND,
                "policy": plan.model_dump(mode="json"),
                "policy_digest": plan.digest,
                "proposal": proposal,
            },
        )
    return plan.dataset_id


def load_daily_plan(
    root: Path, dataset_id: str, now: datetime, *, display: bool = False
) -> DailyBarsDatasetPlan:
    """Require unchanged current approvals and the original retention before any content read."""
    record = read_metadata(root, _record_path(dataset_id), base="work/research/registry")
    plan = DailyBarsDatasetPlan.model_validate(record["policy"])
    try:
        current = DailyBarsDatasetPlan.model_validate(
            read_metadata(root, record["proposal"], base="work/research/proposals")
        )
    except ValueError:
        raise ResearchRefused("daily_bars_registry_policy_changed_or_revoked") from None
    if (
        record.get("kind") != KIND
        or plan.dataset_id != dataset_id
        or plan.digest != record["policy_digest"]
        or plan != current
    ):
        raise ResearchRefused("daily_bars_registry_policy_changed_or_revoked")
    authorize(root, plan, now, display=display)
    return plan


def registered_daily_ids(root: Path) -> list[str]:
    folder = safe(root, "work/research/registry/daily_bars")
    return sorted(p.stem for p in folder.glob("daily-*.json")) if folder.is_dir() else []


def record_completed(
    root: Path,
    plan: DailyBarsDatasetPlan,
    path: Path,
    kinds: list[str],
    dependencies: list[str],
    now: datetime,
) -> None:
    """Append immutable disposal and hash metadata, keeping the original acquisition deadline."""
    load_daily_plan(root, plan.dataset_id, now)
    relative = path.relative_to(root).as_posix()
    safe(root, relative)
    checksum = sha256_file(path)
    value: dict[str, Any] = {
        "dataset_id": plan.dataset_id,
        "source_class": plan.source_class,
        "source_sha256": plan.digest,
        "policy_digest": plan.digest,
        "registry_kind": "daily_bars",
        "path": relative,
        "sha256": checksum,
        "bytes": path.stat().st_size,
        "kinds": kinds,
        "dependencies": dependencies,
        "retention": plan.retention.model_dump(mode="json"),
        "permissible_residual_audit_metadata": plan.rights.residual_audit_metadata,
    }
    immutable_json(
        safe(root, f"work/research/artifacts/{digest([relative, checksum])}.json"), value
    )
