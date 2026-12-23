"""D-0069 daily bars: independent tests with owned, fictional payloads only."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tb.ingest.daily_bars import (
    EIA_SERIES,
    SILVER_SCHEMA,
    Unit,
    before_holdout,
    binance_checksum_ok,
    http_get,
    parse_binance_month,
    parse_eia_html,
    parse_histdata_year,
    parse_kraken_csv,
    parse_tiingo,
    parse_worldbank_xlsx,
    raw_is_pre_holdout,
    units,
    validate,
    worldbank_code,
)
from tb.ingest.retention import lifetime
from tb.ingest.rights import Permission
from tb.research.daily_registry import load_daily_plan, register_daily_plan
from tb.research.models import (
    HOLDOUT,
    DailyBarsDatasetPlan,
    DatasetRights,
    ResearchRefused,
)
from tb.research.registry import inventory
from tb.silver.daily_bars import build, load_silver

NOW = datetime(2026, 12, 6, tzinfo=UTC)
MS = 1000


# ------------------------------------------------------------------ owned payload builders


def binance_zip(symbol: str, month: date, days: int, *, header: bool = False) -> bytes:
    lines = ["open_time,open,high,low,close,volume,close_time,q,n,tb,tq,i"] if header else []
    for i in range(days):
        opened = datetime(month.year, month.month, 1 + i, tzinfo=UTC)
        ms = int(opened.timestamp()) * MS
        lines.append(f"{ms},100,110,90,105,7,{ms + 86_399_999},0,0,0,0,0")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{symbol}-1d-{month:%Y-%m}.csv", "\n".join(lines) + "\n")
    return buf.getvalue()


def histdata_zip(symbol: str, year: int, minutes: list[tuple[str, float]]) -> bytes:
    text = "".join(f"{stamp};{p};{p + 1};{p - 1};{p + 0.5};0\n" for stamp, p in minutes)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"DAT_ASCII_{symbol}_M1_{year}.csv", text)
    return buf.getvalue()


def eia_page(rows: list[tuple[str, list[str]]]) -> bytes:
    body = "".join(
        "<tr><td class='B6'>&nbsp;&nbsp;"
        + label
        + "</td>"
        + "".join(f"<td class='B3'>{v}</td>" for v in values)
        + "</tr>"
        for label, values in rows
    )
    return f"<html><table SUMMARY='x'><tr><th>Week Of</th></tr>{body}</table></html>".encode()


def xlsx(rows: list[list[str | None]], sheet: str = "Monthly Prices") -> bytes:
    """A minimal real .xlsx: shared strings for text, numbers inline."""
    strings: list[str] = []
    cells = []
    for r, row in enumerate(rows, 1):
        parts = []
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if value is None:
                continue
            try:
                float(value)
                parts.append(f'<c r="{ref}"><v>{value}</v></c>')
            except ValueError:
                strings.append(value)
                parts.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
        cells.append(f'<row r="{r}">{"".join(parts)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            f'<workbook {ns} {rel}><sheets><sheet name="Description" sheetId="1" r:id="rId1"/>'
            f'<sheet name="{sheet}" sheetId="2" r:id="rId2"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>',
        )
        z.writestr(
            "xl/sharedStrings.xml",
            f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>",
        )
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData/></worksheet>")
        z.writestr(
            "xl/worksheets/sheet2.xml",
            f"<worksheet {ns}><sheetData>{''.join(cells)}</sheetData></worksheet>",
        )
    return buf.getvalue()


# ------------------------------------------------------------------ parsers


def test_binance_month_rows_known_next_utc_midnight_and_header_skipped() -> None:
    frame = parse_binance_month(
        binance_zip("BTCUSDT", date(2019, 3, 1), 3, header=True), "BTCUSDT", date(2019, 3, 1)
    )
    assert frame.schema == pl.Schema(SILVER_SCHEMA)
    assert frame["day"].to_list() == [date(2019, 3, d) for d in (1, 2, 3)]
    assert frame["known_at"][0] == datetime(2019, 3, 2, tzinfo=UTC)
    validate(frame)


def test_binance_row_from_another_month_or_wrong_member_is_refused() -> None:
    payload = binance_zip("BTCUSDT", date(2019, 3, 1), 2)
    with pytest.raises(ResearchRefused):
        parse_binance_month(payload, "BTCUSDT", date(2019, 4, 1))  # member name mismatch
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:  # right name, but a row dated in April
        ms = int(datetime(2019, 4, 1, tzinfo=UTC).timestamp()) * MS
        z.writestr("BTCUSDT-1d-2019-03.csv", f"{ms},1,1,1,1,1,0,0,0,0,0,0\n")
    with pytest.raises(ResearchRefused):
        parse_binance_month(buf.getvalue(), "BTCUSDT", date(2019, 3, 1))


def test_binance_checksum_must_match_bytes_and_name() -> None:
    payload = b"abc"
    good = f"{hashlib.sha256(payload).hexdigest()}  X-1d-2019-03.zip".encode()
    assert binance_checksum_ok(payload, good, "X-1d-2019-03.zip")
    assert not binance_checksum_ok(payload + b"!", good, "X-1d-2019-03.zip")
    assert not binance_checksum_ok(payload, good, "Y-1d-2019-03.zip")


def test_tiingo_uses_adjusted_prices_and_after_close_known_at() -> None:
    payload = json.dumps(
        [
            {
                "date": "2020-06-01T00:00:00.000Z",
                "open": 400,
                "high": 410,
                "low": 390,
                "close": 405,
                "volume": 9,
                "adjOpen": 100,
                "adjHigh": 102.5,
                "adjLow": 97.5,
                "adjClose": 101.25,
                "adjVolume": 36,
            }
        ]
    ).encode()
    row = parse_tiingo(payload, "AAPL").row(0, named=True)
    assert (row["open"], row["close"], row["volume"]) == (100.0, 101.25, 36.0)
    assert row["known_at"] == datetime(2020, 6, 2, 0, 0, tzinfo=UTC)  # 20:00 New York (EDT)


def _minutes(day: date, start: str, count: int, price: float) -> list[tuple[str, float]]:
    first = datetime.strptime(f"{day:%Y%m%d} {start}", "%Y%m%d %H%M%S")
    return [
        ((first + timedelta(minutes=i)).strftime("%Y%m%d %H%M%S"), price + i) for i in range(count)
    ]


def test_histdata_daily_bar_closes_at_17_new_york_and_drops_thin_days() -> None:
    # January: source clock is UTC-5 = New York winter time, so 17:00 source = 17:00 New York.
    monday = date(2024, 1, 8)
    rows = (
        _minutes(monday - timedelta(days=1), "170000", 120, 10.0)  # Sunday evening -> Monday
        + _minutes(monday, "090000", 120, 20.0)  # Monday morning -> Monday
        + _minutes(monday, "170000", 90, 30.0)  # Monday evening -> Tuesday
        + _minutes(monday + timedelta(days=1), "100000", 30, 40.0)  # Tuesday: +30 minutes
        + _minutes(monday + timedelta(days=4), "180000", 10, 50.0)  # thin Saturday-labelled
    )
    frame = parse_histdata_year(histdata_zip("EURUSD", 2024, rows), "EURUSD", 2024)
    assert frame["day"].to_list() == [monday, monday + timedelta(days=1)]
    mon = frame.row(0, named=True)
    assert mon["open"] == 10.0 and mon["close"] == 20.0 + 119 + 0.5
    assert mon["high"] == 20.0 + 119 + 1 and mon["low"] == 10.0 - 1
    assert mon["volume"] is None
    assert mon["known_at"] == datetime(2024, 1, 8, 22, 0, tzinfo=UTC)


def test_histdata_refuses_rows_from_another_year() -> None:
    rows = _minutes(date(2023, 6, 1), "100000", 120, 1.0)
    with pytest.raises(ResearchRefused):
        parse_histdata_year(histdata_zip("EURUSD", 2024, rows), "EURUSD", 2024)


def test_kraken_daily_rows() -> None:
    t = int(datetime(2016, 5, 1, tzinfo=UTC).timestamp())
    frame = parse_kraken_csv(
        f"{t},1,2,0.5,1.5,10,3\n{t + 86400},1.5,2,1,1.2,4,2\n".encode(), "XBTUSD"
    )
    assert frame["day"].to_list() == [date(2016, 5, 1), date(2016, 5, 2)]
    with pytest.raises(ResearchRefused):
        parse_kraken_csv(f"{t + 3600},1,2,0.5,1.5,10,3\n".encode(), "XBTUSD")


def test_eia_week_table_close_only_with_ten_day_lag() -> None:
    page = eia_page(
        [
            ("1985 Dec-30 to Jan- 3", ["", "", "", "25.56", "26.00"]),
            ("2024 Dec-30 to Jan- 3", ["70.10", "71.20", "", "72.00", "73.00"]),
        ]
    )
    frame = parse_eia_html(page, "EIA_WTI")
    assert frame.height == 6 and frame["open"].null_count() == 6
    assert frame["day"][0] == date(1986, 1, 2)
    kept, dropped = before_holdout(frame)
    # 2024-12-30 is known 2025-01-09: the whole last week falls in the locked period
    assert dropped == 4 and kept["day"].max() == date(1986, 1, 3)


def test_close_only_series_may_go_negative_but_ohlc_bars_may_not() -> None:
    page = eia_page([("2020 Apr-20 to Apr-24", ["-36.98", "8.91", "13.64", "16.50", "16.94"])])
    frame = parse_eia_html(page, "EIA_WTI")
    validate(frame)  # the real 2020-04-20 WTI settlement
    assert frame["close"].min() == -36.98
    with pytest.raises(ResearchRefused):
        validate(_bar(open=1.0, high=1.0, low=-2.0, close=-1.0))


def test_eia_series_are_direct_pages_so_no_redirect_is_needed() -> None:
    assert all("LeafHandler" not in u and u.endswith(".htm") for u in EIA_SERIES.values())


def test_eia_label_that_is_not_a_monday_is_refused() -> None:
    with pytest.raises(ResearchRefused):
        parse_eia_html(eia_page([("1986 Jan- 1 to Jan- 3", ["1", "1", "1", "1", "1"])]), "X")


def test_worldbank_sheet_columns_by_name_and_missing_values() -> None:
    book = xlsx(
        [
            ["World Bank Commodity Price Data"],
            [None, "Crude oil, Brent", "Gold"],
            [None, "($/bbl)", "($/troy oz)"],
            ["1960M01", "1.6", "…"],
            ["2024M12", "73.8", "2650.1"],
        ]
    )
    frame = parse_worldbank_xlsx(book, ("WB_CRUDE_OIL_BRENT", "WB_GOLD"))
    assert frame.height == 3  # the 1960 gold cell is missing
    dec = frame.filter(pl.col("day") == date(2024, 12, 1))
    assert dec["known_at"].max() == datetime(2025, 1, 11, tzinfo=UTC)
    assert before_holdout(frame)[1] == 2  # December 2024 is published in 2025
    with pytest.raises(ResearchRefused):
        parse_worldbank_xlsx(book, ("WB_SILVER",))
    with pytest.raises(ResearchRefused):
        parse_worldbank_xlsx(xlsx([["x"]], sheet="Other"), ("WB_GOLD",))


def test_worldbank_codes_are_stable_and_bounded() -> None:
    assert worldbank_code("Crude oil, Brent") == "WB_CRUDE_OIL_BRENT"
    assert worldbank_code("Rice, Thai 5% ") == "WB_RICE_THAI_5"
    assert len(worldbank_code("Tobacco, US import u.v. and more words")) <= 24


# ------------------------------------------------------------------ validation and holdout


def _bar(**overrides: object) -> pl.DataFrame:
    row = dict(
        instrument="X",
        day=date(2020, 1, 2),
        open=10.0,
        high=11.0,
        low=9.0,
        close=10.5,
        volume=1.0,
        known_at=datetime(2020, 1, 3, tzinfo=UTC),
    )
    row.update(overrides)
    return pl.DataFrame([row], schema=SILVER_SCHEMA)


@pytest.mark.parametrize(
    "overrides",
    [
        dict(high=10.0),
        dict(low=10.6),
        dict(close=0.0),
        dict(low=-1.0),
        dict(volume=-1.0),
        dict(close=float("nan")),
        dict(high=float("inf")),
    ],
)
def test_inconsistent_or_non_finite_bars_are_refused(overrides: dict[str, object]) -> None:
    with pytest.raises(ResearchRefused):
        validate(_bar(**overrides))


def test_duplicate_instrument_day_is_refused_and_close_only_rows_are_allowed() -> None:
    with pytest.raises(ResearchRefused):
        validate(pl.concat([_bar(), _bar(close=10.2)]))
    validate(_bar(open=None, high=None, low=None, volume=None))


@settings(max_examples=60, deadline=None)
@given(st.lists(st.integers(-400, 400), min_size=1, max_size=40))
def test_before_holdout_never_keeps_a_row_known_in_2025(offsets: list[int]) -> None:
    frame = pl.concat(
        [
            _bar(instrument=f"I{i}", known_at=HOLDOUT + timedelta(hours=h))
            for i, h in enumerate(offsets)
        ]
    )
    kept, dropped = before_holdout(frame)
    assert kept.height + dropped == frame.height
    assert all(k < HOLDOUT for k in kept["known_at"].to_list())
    assert dropped == sum(h >= 0 for h in offsets)


def test_raw_file_with_a_2025_bar_cannot_be_kept() -> None:
    assert raw_is_pre_holdout(_bar(day=date(2024, 12, 31)))
    assert not raw_is_pre_holdout(_bar(day=date(2025, 1, 1)))
    assert raw_is_pre_holdout(pl.DataFrame(schema=SILVER_SCHEMA))


# ------------------------------------------------------------------ plan admission


def _permission(artifact: str, root: Path) -> Permission:
    path = root / artifact
    return Permission(
        status="confirmed",
        approved=True,
        approved_by="fictional-reviewer",
        evidence="https://example.invalid/fictional",
        expires_at=NOW + timedelta(days=30),
        evidence_kind="provider_terms",
        evidence_artifact=artifact,
        evidence_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        permitted_retention_seconds=7 * 86400,
    )


def make_plan(
    root: Path,
    provider: str = "binance_vision",
    instruments: dict[str, str] | None = None,
    *,
    dataset_id: str = "daily-test",
    start: datetime = datetime(2019, 1, 1, tzinfo=UTC),
    end: datetime = datetime(2019, 2, 28, 23, 59, 59, tzinfo=UTC),
    artifacts: tuple[str, ...] | None = None,
    **overrides: object,
) -> DailyBarsDatasetPlan:
    from tb.research.models import DAILY_PROVIDERS

    source, prefix, _ = DAILY_PROVIDERS[provider]
    instruments = instruments or {"BTCUSDT": "crypto", "LUNAUSDT": "crypto"}
    artifacts = artifacts or (f"{prefix}fictional-a.txt", f"{prefix}fictional-b.txt")
    for artifact in artifacts:
        path = root / artifact
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"FICTIONAL OWNED TEST DOCUMENT {artifact}")
    perms = [_permission(a, root) for a in artifacts]
    rights = DatasetRights(
        provider=provider,
        dataset_id=dataset_id,
        instruments=tuple(instruments),
        reviewed_at=NOW,
        reviewer="fictional-reviewer",
        owner_approved=True,
        owner_approved_by="fictional-owner",
        personal_research=perms[0],
        research_reports=perms[-1],
        permissions={
            k: perms[i % len(perms)]
            for i, k in enumerate(
                (
                    "retrieval",
                    "raw_cache",
                    "historical_storage",
                    "derived_storage",
                    "private_display",
                )
            )
        },
    )
    values: dict[str, object] = dict(
        dataset_id=dataset_id,
        provider=provider,
        source=source,
        terms_version="FICTIONAL OWNED TEST ONLY",
        instruments=instruments,
        coverage_start=start,
        coverage_end=end,
        acquired_at=NOW,
        rights=rights,
        retention=lifetime(rights, NOW),
    )
    values.update(overrides)
    return DailyBarsDatasetPlan.model_validate(values)


def test_plan_accepts_a_coherent_pre_2025_scope(tmp_path: Path) -> None:
    plan = make_plan(tmp_path)
    assert plan.frequency == "1d"
    assert make_plan(tmp_path, "worldbank", {"WB_GOLD": "metal"}).frequency == "1mo"


@pytest.mark.parametrize(
    "overrides",
    [
        dict(end=datetime(2025, 1, 1, tzinfo=UTC)),  # reaches into the locked final test
        dict(start=datetime(1959, 12, 31, tzinfo=UTC)),
        dict(source="https://example.invalid"),
        dict(instruments={"BTCUSDT": "crypto"}),  # rights still list two instruments
    ],
)
def test_plan_scope_violations_are_refused(tmp_path: Path, overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        if "instruments" in overrides:
            plan = make_plan(tmp_path)
            DailyBarsDatasetPlan.model_validate(
                {**plan.model_dump(), "instruments": overrides["instruments"]}
            )
        else:
            make_plan(tmp_path, **overrides)  # type: ignore[arg-type]


def test_plan_evidence_must_come_from_that_provider(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        make_plan(
            tmp_path,
            "eia",
            {"EIA_WTI": "energy"},
            artifacts=("work/rights/worldbank-fictional.txt",),
        )


def test_histdata_plan_needs_homepage_and_faq_evidence(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        make_plan(
            tmp_path,
            "histdata",
            {"EURUSD": "fx"},
            artifacts=("work/rights/histdata-fictional-only.txt",),
        )
    make_plan(tmp_path, "histdata", {"EURUSD": "fx"})


def test_units_cover_months_from_binance_launch_and_refuse_unknown_names(tmp_path: Path) -> None:
    plan = make_plan(
        tmp_path, start=datetime(2016, 1, 1, tzinfo=UTC), end=datetime(2017, 9, 30, tzinfo=UTC)
    )
    keys = [u.key for u in units(plan)]
    assert keys == [
        "BTCUSDT-2017-07",
        "BTCUSDT-2017-08",
        "BTCUSDT-2017-09",
        "LUNAUSDT-2017-07",
        "LUNAUSDT-2017-08",
        "LUNAUSDT-2017-09",
    ]
    assert all("2025" not in (u.url or "") for u in units(plan))
    with pytest.raises(ResearchRefused):
        units(make_plan(tmp_path, "eia", {"EIA_MADE_UP": "energy"}))
    with pytest.raises(ResearchRefused):
        units(make_plan(tmp_path, "histdata", {"BTCUSD": "crypto"}))
    assert {u.url for u in units(make_plan(tmp_path, "eia", {"EIA_WTI": "energy"}))} == {
        EIA_SERIES["EIA_WTI"]
    }


# ------------------------------------------------------------------ network edge cases


def test_http_get_404_is_absent_retries_5xx_and_refuses_4xx() -> None:
    codes = iter([503, 200])

    def flaky(request: httpx.Request) -> httpx.Response:
        return httpx.Response(next(codes), content=b"ok")

    with httpx.Client(transport=httpx.MockTransport(flaky)) as c:
        assert http_get(c, "https://x.invalid/a", sleep=lambda _: None) == b"ok"
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as c:
        assert http_get(c, "https://x.invalid/a", sleep=lambda _: None) is None
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403))) as c:
        with pytest.raises(ResearchRefused):
            http_get(c, "https://x.invalid/a", sleep=lambda _: None)
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(302))) as c:
        with pytest.raises(ResearchRefused):  # redirects are never followed
            http_get(c, "https://x.invalid/a", sleep=lambda _: None)


def test_http_get_enforces_the_size_bound() -> None:
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 100))
    ) as c:
        with pytest.raises(ResearchRefused):
            http_get(c, "https://x.invalid/a", sleep=lambda _: None, max_bytes=10)


# ------------------------------------------------------------------ medallion build


@pytest.fixture
def registered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TB_OFFLINE_VALIDATION", "1")

    def register(plan: DailyBarsDatasetPlan) -> DailyBarsDatasetPlan:
        proposal = tmp_path / f"work/research/proposals/{plan.dataset_id}.json"
        proposal.parent.mkdir(parents=True, exist_ok=True)
        proposal.write_text(plan.model_dump_json())
        register_daily_plan(tmp_path, proposal.relative_to(tmp_path).as_posix(), NOW)
        return plan

    return tmp_path, register


def fake_binance(calls: list[str], *, absent: set[str] = frozenset()):  # type: ignore[assignment]
    def fetch(plan: DailyBarsDatasetPlan, unit: Unit) -> tuple[bytes | None, list[str]]:
        calls.append(unit.key)
        if unit.instruments[0] in absent:
            return None, [str(unit.url)]
        assert unit.period is not None
        return binance_zip(unit.instruments[0], unit.period, 3), [str(unit.url)]

    return fetch


def test_build_resumes_without_refetching_and_loads(registered) -> None:
    root, register = registered
    plan = register(make_plan(root))
    calls: list[str] = []
    first = build(
        root,
        plan.dataset_id,
        fake_binance(calls, absent={"LUNAUSDT"}),
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    again = build(
        root,
        plan.dataset_id,
        fake_binance(calls),
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    assert first["generation"] == again["generation"]
    assert len(calls) == 4  # 2 symbols x 2 months, fetched once; absent months are remembered
    frame = load_silver(root, plan.dataset_id, NOW)
    assert frame.height == 6 and set(frame["instrument"]) == {"BTCUSDT"}
    quality = json.loads((root / first["quality_path"]).read_text())
    assert quality["units_missing_at_source"] == 2
    assert quality["instruments_without_rows"] == ["LUNAUSDT"]
    objects = inventory(root, NOW)["objects"]
    assert objects and all(o["current_access"] for o in objects)


def test_tampered_bronze_is_refused_on_resume(registered) -> None:
    root, register = registered
    plan = register(make_plan(root, instruments={"BTCUSDT": "crypto"}))
    build(
        root,
        plan.dataset_id,
        fake_binance([]),
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    raw = next((root / "data/bronze/daily_bars" / plan.dataset_id).glob("*.zip"))
    raw.write_bytes(raw.read_bytes() + b"tamper")
    with pytest.raises(ResearchRefused):
        build(
            root,
            plan.dataset_id,
            fake_binance([]),
            code_version="owned-v1",
            clock=lambda: NOW,
            sleep=lambda _: None,
        )


def test_a_failing_unit_is_reported_and_retried_next_run(registered) -> None:
    root, register = registered
    plan = register(make_plan(root, instruments={"BTCUSDT": "crypto"}))
    calls: list[str] = []

    def broken(plan_: DailyBarsDatasetPlan, unit: Unit) -> tuple[bytes | None, list[str]]:
        calls.append(unit.key)
        if unit.key.endswith("02"):
            raise ResearchRefused("daily_bars_download_retries_exhausted")
        return fake_binance([])(plan_, unit)

    first = build(
        root,
        plan.dataset_id,
        broken,
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    assert first["status"] == "partial"
    second = build(
        root,
        plan.dataset_id,
        fake_binance(calls),
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    assert second["status"] == "complete" and calls == [
        "BTCUSDT-2019-01",
        "BTCUSDT-2019-02",
        "BTCUSDT-2019-02",
    ]


def test_raw_file_holding_a_2025_bar_is_never_written(registered) -> None:
    """A provider that ignores endDate must not get a 2025 bar into Bronze or Silver."""
    root, register = registered
    plan = register(
        make_plan(
            root,
            "tiingo",
            {"SPY": "us_etf"},
            start=datetime(2024, 12, 1, tzinfo=UTC),
            end=datetime(2024, 12, 31, tzinfo=UTC),
        )
    )
    bar = {"adjOpen": 1, "adjHigh": 2, "adjLow": 0.5, "adjClose": 1.5, "adjVolume": 3}
    payload = json.dumps(
        [{"date": "2024-12-30T00:00:00.000Z", **bar}, {"date": "2025-01-02T00:00:00.000Z", **bar}]
    ).encode()
    result = build(
        root,
        plan.dataset_id,
        lambda p, u: (payload, ["u"]),
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    assert result["status"] == "partial" and result["output"]["rows"] == 0
    assert not (root / "data/bronze/daily_bars" / plan.dataset_id).exists()
    quality = json.loads((root / result["quality_path"]).read_text())
    assert quality["units_failed"][0]["reason"] == "daily_bars_raw_file_contains_holdout_rows"


def test_full_history_sources_keep_only_a_pre_2025_extract(registered) -> None:
    root, register = registered
    plan = register(
        make_plan(
            root,
            "eia",
            {"EIA_WTI": "energy"},
            start=datetime(1986, 1, 1, tzinfo=UTC),
            end=datetime(2024, 12, 31, tzinfo=UTC),
        )
    )
    page = eia_page(
        [
            ("1985 Dec-30 to Jan- 3", ["", "", "", "25.56", "26.00"]),
            ("2026 Nov-30 to Dec- 4", ["60", "61", "62", "63", "64"]),
        ]
    )
    result = build(
        root,
        plan.dataset_id,
        lambda p, u: (page, ["u"]),
        code_version="owned-v1",
        clock=lambda: NOW,
        sleep=lambda _: None,
    )
    bronze = list((root / "data/bronze/daily_bars" / plan.dataset_id).iterdir())
    assert [p.suffix for p in bronze] == [".parquet"]  # the original page is never kept
    assert pl.read_parquet(bronze[0])["day"].max() < date(2025, 1, 1)
    manifest = json.loads(
        (root / f"data/manifests/daily_bars/{plan.dataset_id}/bronze/EIA_WTI.json").read_text()
    )
    assert manifest["raw_retained"] is False and manifest["holdout_rows_not_kept"] == 5
    assert result["output"]["rows"] == 2


def test_changed_proposal_revokes_access(registered) -> None:
    root, register = registered
    plan = register(make_plan(root, instruments={"BTCUSDT": "crypto"}))
    proposal = root / f"work/research/proposals/{plan.dataset_id}.json"
    data = json.loads(proposal.read_text())
    data["terms_version"] = "FICTIONAL OWNED TEST CHANGED"
    proposal.write_text(json.dumps(data))
    with pytest.raises(ResearchRefused):
        load_daily_plan(root, plan.dataset_id, NOW)


def test_access_ends_when_permission_expires(registered) -> None:
    root, register = registered
    plan = register(make_plan(root, instruments={"BTCUSDT": "crypto"}))
    with pytest.raises(ValueError):
        load_daily_plan(root, plan.dataset_id, NOW + timedelta(days=31))
