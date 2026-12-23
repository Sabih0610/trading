"""Broad pre-2025 daily bars from six providers, normalized to one schema (D-0069).

Research only: these bars test whether a frozen rule holds up on other markets and years. They are
never a live trading input. Every parser returns the same columns; rows known on or after
2025-01-01 never reach Silver, and raw files that would contain such rows are never kept.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import time
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from hashlib import sha256
from html.parser import HTMLParser
from typing import Any
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import httpx
import polars as pl

from tb.ingest.history.histdata_clock import week_offset
from tb.research.models import HOLDOUT, DailyBarsDatasetPlan, ResearchRefused

NEW_YORK = ZoneInfo("America/New_York")
MAX_BYTES = 64 * 1024**2
SILVER_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "instrument": pl.String,
    "day": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
    "known_at": pl.Datetime("us", "UTC"),
}
# Providers whose requested files can only hold pre-2025 rows; their raw bytes are kept as Bronze.
# The others (full-history pages and files) keep only a pre-2025 extract, never the original.
RAW_RETAINED = frozenset({"binance_vision", "tiingo", "histdata"})
BINANCE_FIRST_MONTH = date(2017, 7, 1)
BINANCE_SYMBOL = re.compile(r"^[A-Z0-9]{2,16}(USDT|BUSD|BTC|USDC)$")
TIINGO_TICKER = re.compile(r"^[A-Z][A-Z0-9-]{0,9}$")
KRAKEN_PAIR = re.compile(r"^[A-Z0-9]{3,12}$")
HISTDATA_SYMBOLS = frozenset(
    "EURUSD GBPUSD USDJPY AUDUSD USDCAD USDCHF NZDUSD EURGBP EURJPY GBPJPY EURCHF AUDJPY "
    "CHFJPY CADJPY NZDJPY EURAUD EURCAD GBPCHF AUDNZD USDMXN USDZAR USDSGD USDHKD USDNOK "
    "USDSEK USDTRY XAUUSD XAGUSD XAUEUR XAUGBP XAUAUD XAUCHF SPXUSD NSXUSD UDXUSD JPXJPY "
    "GRXEUR UKXGBP FRXEUR AUXAUD HKXHKD ETXEUR WTIUSD BCOUSD".split()
)
_EIA = "https://www.eia.gov/dnav"
# Direct daily pages (the LeafHandler addresses redirect, and redirects are never followed).
EIA_SERIES: dict[str, str] = {
    "EIA_WTI": f"{_EIA}/pet/hist/RWTCD.htm",
    "EIA_BRENT": f"{_EIA}/pet/hist/RBRTED.htm",
    "EIA_HENRY_HUB": f"{_EIA}/ng/hist/rngwhhdD.htm",
    "EIA_HEATING_OIL_NYH": f"{_EIA}/pet/hist/EER_EPD2F_PF4_Y35NY_DPGD.htm",
    "EIA_GASOLINE_NYH": f"{_EIA}/pet/hist/EER_EPMRU_PF4_Y35NY_DPGD.htm",
    "EIA_PROPANE_MB": f"{_EIA}/pet/hist/EER_EPLLPA_PF4_Y44MB_DPGD.htm",
}
WORLDBANK_URL = (
    "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
    "related/CMO-Historical-Data-Monthly.xlsx"
)
EIA_LAG = timedelta(days=10)  # EIA posts daily spot prices weekly; assume the slowest week
WORLDBANK_LAG = timedelta(days=10)  # Pink Sheet appears in the first days of the next month


@dataclass(frozen=True)
class Unit:
    """One source file: the smallest piece fetched, kept and resumed on its own."""

    key: str
    instruments: tuple[str, ...]
    url: str | None  # None: a local file the owner downloaded (Kraken)
    period: date | None = None


def _months(start: date, stop: date) -> Iterator[date]:
    month = date(start.year, start.month, 1)
    while month <= stop:
        yield month
        month = date(month.year + month.month // 12, month.month % 12 + 1, 1)


def check_instruments(plan: DailyBarsDatasetPlan) -> None:
    """Each provider only accepts names from its own closed vocabulary."""
    names = tuple(plan.instruments)
    patterns: dict[str, Callable[[str], bool]] = {
        "binance_vision": lambda n: bool(BINANCE_SYMBOL.fullmatch(n)),
        "tiingo": lambda n: bool(TIINGO_TICKER.fullmatch(n)),
        "kraken": lambda n: bool(KRAKEN_PAIR.fullmatch(n)),
        "histdata": lambda n: n in HISTDATA_SYMBOLS,
        "eia": lambda n: n in EIA_SERIES,
        "worldbank": lambda n: n.startswith("WB_"),
    }
    ok = patterns[plan.provider]
    if not all(ok(n) for n in names):
        raise ResearchRefused("daily_bars_instrument_not_in_provider_vocabulary")


def units(plan: DailyBarsDatasetPlan) -> list[Unit]:
    """Enumerate every source file the plan admits, in a stable order."""
    check_instruments(plan)
    start, stop = plan.coverage_start.date(), plan.coverage_end.date()
    names = sorted(plan.instruments)
    if plan.provider == "binance_vision":
        root = f"{plan.source}/monthly/klines"
        return [
            Unit(
                f"{s}-{m:%Y-%m}",
                (s,),
                f"{root}/{s}/1d/{s}-1d-{m:%Y-%m}.zip",
                m,
            )
            for s in names
            for m in _months(max(start, BINANCE_FIRST_MONTH), stop)
        ]
    if plan.provider == "tiingo":
        return [
            Unit(t, (t,), f"{plan.source}/{t.lower()}/prices?startDate={start}&endDate={stop}")
            for t in names
        ]
    if plan.provider == "histdata":
        return [
            Unit(f"{s}-{y}", (s,), plan.source, date(y, 1, 1))
            for s in names
            for y in range(start.year, stop.year + 1)
        ]
    if plan.provider == "kraken":
        return [Unit(p, (p,), None) for p in names]
    if plan.provider == "eia":
        return [Unit(s, (s,), EIA_SERIES[s]) for s in names]
    return [Unit("pinksheet-monthly", tuple(names), WORLDBANK_URL)]


def http_get(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    max_bytes: int = MAX_BYTES,
) -> bytes | None:
    """Bounded GET: three tries, 404 means absent, never follows redirects."""
    for attempt in range(3):
        if attempt:
            sleep(float(2**attempt))
        try:
            with client.stream(
                "GET", url, headers=headers or {}, timeout=60, follow_redirects=False
            ) as response:
                if response.status_code == 404:
                    return None
                if response.status_code == 429:
                    wait = response.headers.get("Retry-After", "")
                    sleep(min(float(wait), 120.0) if wait.isdecimal() else 30.0)
                    continue
                if response.status_code != 200:
                    if response.status_code < 500:
                        raise ResearchRefused(f"daily_bars_http_{response.status_code}")
                    continue
                parts, size = [], 0
                for part in response.iter_bytes(65536):
                    size += len(part)
                    if size > max_bytes:
                        raise ResearchRefused("daily_bars_response_size_bound")
                    parts.append(part)
                return b"".join(parts)
        except httpx.TransportError:
            continue
    raise ResearchRefused("daily_bars_download_retries_exhausted")


def _frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=SILVER_SCHEMA, orient="row")


def _ny(day: date, at: day_time) -> datetime:
    return datetime.combine(day, at, NEW_YORK).astimezone(UTC)


def _utc_next_day(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), day_time(), UTC)


def _number(text: str) -> float | None:
    text = text.strip().replace(",", "")
    if text in {"", "NA", "N/A", "..", "…"}:
        return None
    value = float(text)
    if not math.isfinite(value):
        raise ResearchRefused("daily_bars_value_not_finite")
    return value


def parse_binance_month(payload: bytes, symbol: str, month: date) -> pl.DataFrame:
    """Binance Vision monthly 1d klines (millisecond open times before 2025)."""
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        expected = f"{symbol}-1d-{month:%Y-%m}.csv"
        members = [m for m in archive.infolist() if m.filename == expected]
        if len(members) != 1 or members[0].file_size > MAX_BYTES:
            raise ResearchRefused("daily_bars_binance_member_invalid")
        text = archive.read(members[0]).decode("ascii")
    rows = []
    for fields in csv.reader(io.StringIO(text)):
        if not fields or not fields[0].isdigit():
            continue  # optional header line
        opened = datetime.fromtimestamp(int(fields[0]) / 1000, UTC)
        if opened.time() != day_time() or (opened.year, opened.month) != (month.year, month.month):
            raise ResearchRefused("daily_bars_binance_open_time_invalid")
        day = opened.date()
        o, h, low, c, v = (float(x) for x in fields[1:6])
        rows.append(
            dict(
                instrument=symbol,
                day=day,
                open=o,
                high=h,
                low=low,
                close=c,
                volume=v,
                known_at=_utc_next_day(day),
            )
        )
    return _frame(rows)


def parse_tiingo(payload: bytes, ticker: str) -> pl.DataFrame:
    """Tiingo end-of-day JSON; split- and dividend-adjusted OHLCV."""
    data = json.loads(payload)
    if not isinstance(data, list):
        raise ResearchRefused("daily_bars_tiingo_payload_not_list")
    rows = []
    for item in data:
        day = date.fromisoformat(str(item["date"])[:10])
        rows.append(
            dict(
                instrument=ticker,
                day=day,
                open=float(item["adjOpen"]),
                high=float(item["adjHigh"]),
                low=float(item["adjLow"]),
                close=float(item["adjClose"]),
                volume=float(item["adjVolume"]),
                known_at=_ny(day, day_time(20)),
            )
        )
    return _frame(rows)


def parse_histdata_year(payload: bytes, symbol: str, year: int) -> pl.DataFrame:
    """HistData ASCII M1 (reviewed EU-week clock) to daily bars closing 17:00 New York."""
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        expected = f"DAT_ASCII_{symbol}_M1_{year}.csv"
        members = [m for m in archive.infolist() if m.filename.upper() == expected.upper()]
        if len(members) != 1 or members[0].file_size > MAX_BYTES * 2:
            raise ResearchRefused("daily_bars_histdata_member_invalid")
        text = archive.read(members[0]).decode("ascii")
    minutes = pl.read_csv(
        io.StringIO(text),
        separator=";",
        has_header=False,
        new_columns=["stamp", "open", "high", "low", "close", "volume"],
        schema_overrides={"stamp": pl.String},
    ).with_columns(pl.col("stamp").str.strptime(pl.Datetime("us"), "%Y%m%d %H%M%S").alias("local"))
    if minutes.is_empty():
        raise ResearchRefused("daily_bars_histdata_empty")
    offsets = pl.DataFrame(
        {
            "local_day": (days := minutes["local"].dt.date().unique().sort()),
            "offset": [week_offset(d) for d in days],
        },
        schema={"local_day": pl.Date, "offset": pl.Int64},
    )
    minutes = (
        minutes.with_columns(pl.col("local").dt.date().alias("local_day"))
        .join(offsets, on="local_day")
        .with_columns(
            (pl.col("local") + pl.duration(hours=pl.col("offset")))
            .dt.replace_time_zone("UTC")
            .alias("utc")
        )
        .unique(subset="utc", keep="first")
        .sort("utc")
    )
    if minutes["utc"].max() >= HOLDOUT or minutes["utc"].min() < datetime(  # type: ignore[operator]
        year - 1, 12, 31, tzinfo=UTC
    ):
        raise ResearchRefused("daily_bars_histdata_row_outside_year_or_holdout")
    daily = (
        minutes.with_columns(
            (pl.col("utc").dt.convert_time_zone("America/New_York") + pl.duration(hours=7))
            .dt.date()
            .alias("day")
        )
        .group_by("day")
        .agg(
            pl.col("open").first(),
            pl.col("high").max(),
            pl.col("low").min(),
            pl.col("close").last(),
            pl.len().alias("minutes"),
        )
        .filter((pl.col("day").dt.weekday() <= 5) & (pl.col("minutes") >= 60))
        .sort("day")
    )
    rows = [
        dict(
            instrument=symbol,
            day=r["day"],
            open=r["open"],
            high=r["high"],
            low=r["low"],
            close=r["close"],
            volume=None,  # HistData volume is not real traded volume
            known_at=_ny(r["day"], day_time(17)),
        )
        for r in daily.iter_rows(named=True)
    ]
    return _frame(rows)


def parse_kraken_csv(payload: bytes, pair: str) -> pl.DataFrame:
    """Kraken OHLCVT daily file (`<PAIR>_1440.csv`: unix open time, OHLC, volume, trades)."""
    rows = []
    for fields in csv.reader(io.StringIO(payload.decode("ascii"))):
        if not fields or not fields[0].strip().isdigit():
            continue
        opened = datetime.fromtimestamp(int(fields[0]), UTC)
        if opened.time() != day_time():
            raise ResearchRefused("daily_bars_kraken_open_time_invalid")
        day = opened.date()
        o, h, low, c, v = (float(x) for x in fields[1:6])
        rows.append(
            dict(
                instrument=pair,
                day=day,
                open=o,
                high=h,
                low=low,
                close=c,
                volume=v,
                known_at=_utc_next_day(day),
            )
        )
    return _frame(rows)


class _EiaTable(HTMLParser):
    """Rows of the EIA weekly table: a 'Week Of' label then Monday..Friday values."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, list[str]]] = []
        self._cls: str | None = None
        self._label: str | None = None
        self._cells: list[str] = []
        self._text = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "td":
            self._cls, self._text = dict(attrs).get("class"), ""

    def handle_data(self, data: str) -> None:
        if self._cls is not None:
            self._text += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._cls is not None:
            if self._cls == "B6":
                self._label, self._cells = self._text, []
            elif self._cls == "B3" and self._label is not None:
                self._cells.append(self._text)
                if len(self._cells) == 5:
                    self.rows.append((self._label, self._cells))
                    self._label = None
            self._cls = None


_EIA_WEEK = re.compile(r"(\d{4})\s+([A-Z][a-z]{2})-\s*(\d{1,2})\s+to")
_MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def parse_eia_html(payload: bytes, series: str) -> pl.DataFrame:
    """EIA daily spot price page; close only, known about ten days later."""
    table = _EiaTable()
    table.feed(payload.decode("utf-8", errors="replace"))
    if not table.rows:
        raise ResearchRefused("daily_bars_eia_table_missing")
    rows = []
    for label, cells in table.rows:
        match = _EIA_WEEK.search(label.replace("\xa0", " "))
        if match is None:
            raise ResearchRefused("daily_bars_eia_week_label_invalid")
        monday = date(int(match[1]), _MONTHS[match[2]], int(match[3]))
        if monday.weekday() != 0:
            raise ResearchRefused("daily_bars_eia_week_not_monday")
        for offset, cell in enumerate(cells):
            value = _number(cell)
            if value is None:
                continue
            day = monday + timedelta(days=offset)
            rows.append(
                dict(
                    instrument=series,
                    day=day,
                    open=None,
                    high=None,
                    low=None,
                    close=value,
                    volume=None,
                    known_at=_ny(day + EIA_LAG, day_time(23, 59, 59)),
                )
            )
    return _frame(rows)


def worldbank_code(name: str) -> str:
    """Stable instrument name for a Pink Sheet column, e.g. 'Crude oil, Brent' -> WB_CRUDE_OIL_BRENT."""
    return ("WB_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_"))[:24].rstrip("_")


_XLSX = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RELS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _xlsx_sheet(payload: bytes, wanted: str) -> list[dict[str, str | None]]:
    """Read one worksheet of an .xlsx with the standard library: column letter -> text."""
    with zipfile.ZipFile(io.BytesIO(payload)) as book:
        strings = [
            "".join(t.text or "" for t in si.iter(f"{_XLSX}t"))
            for si in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
        rels = ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        sheet_id = next(
            (
                s.get(f"{_RELS}id")
                for s in workbook.iter(f"{_XLSX}sheet")
                if s.get("name") == wanted
            ),
            None,
        )
        if sheet_id is None or not str(targets.get(sheet_id, "")).startswith("worksheets/"):
            raise ResearchRefused("daily_bars_worldbank_sheet_missing")
        sheet = ElementTree.fromstring(book.read(f"xl/{targets[sheet_id]}"))
    out: list[dict[str, str | None]] = []
    for row in sheet.iter(f"{_XLSX}row"):
        cells: dict[str, str | None] = {}
        for cell in row.iter(f"{_XLSX}c"):
            column = re.sub(r"\d", "", cell.get("r", ""))
            value = cell.find(f"{_XLSX}v")
            text = None if value is None else value.text
            if text is not None and cell.get("t") == "s":
                text = strings[int(text)]
            cells[column] = text
        out.append(cells)
    return out


def parse_worldbank_xlsx(payload: bytes, instruments: tuple[str, ...]) -> pl.DataFrame:
    """World Bank Pink Sheet monthly prices; one close per month, dated the 1st."""
    table = _xlsx_sheet(payload, "Monthly Prices")
    first = next(
        (i for i, r in enumerate(table) if re.fullmatch(r"\d{4}M\d{2}", str(r.get("A") or ""))),
        None,
    )
    if first is None or first < 2:
        raise ResearchRefused("daily_bars_worldbank_layout_invalid")
    header = {
        worldbank_code(str(name)): column
        for column, name in table[first - 2].items()
        if column != "A" and name
    }
    if len(header) != len({c for c in header.values()}) or set(instruments) - set(header):
        raise ResearchRefused("daily_bars_worldbank_instrument_missing_or_ambiguous")
    rows = []
    for record in table[first:]:
        label = str(record.get("A") or "")
        if not re.fullmatch(r"\d{4}M\d{2}", label):
            continue
        month = date(int(label[:4]), int(label[5:]), 1)
        nxt = date(month.year + month.month // 12, month.month % 12 + 1, 1)
        for name in instruments:
            raw = record.get(header[name])
            value = None if raw is None else _number(raw)
            if value is None:
                continue
            rows.append(
                dict(
                    instrument=name,
                    day=month,
                    open=None,
                    high=None,
                    low=None,
                    close=value,
                    volume=None,
                    known_at=datetime.combine(nxt + WORLDBANK_LAG, day_time(), UTC),
                )
            )
    return _frame(rows)


def parse(plan: DailyBarsDatasetPlan, unit: Unit, payload: bytes) -> pl.DataFrame:
    """Dispatch to the provider parser, then check the result's shape and sanity."""
    name = unit.instruments[0]
    if plan.provider == "binance_vision":
        assert unit.period is not None
        frame = parse_binance_month(payload, name, unit.period)
    elif plan.provider == "tiingo":
        frame = parse_tiingo(payload, name)
    elif plan.provider == "histdata":
        assert unit.period is not None
        frame = parse_histdata_year(payload, name, unit.period.year)
    elif plan.provider == "kraken":
        frame = parse_kraken_csv(payload, name)
    elif plan.provider == "eia":
        frame = parse_eia_html(payload, name)
    else:
        frame = parse_worldbank_xlsx(payload, unit.instruments)
    validate(frame)
    return frame


def validate(frame: pl.DataFrame) -> None:
    """Finite, internally consistent prices; one row per instrument and day.

    Full OHLC bars must be positive. A close-only spot series may go negative: WTI at Cushing
    settled at -36.98 USD on 2020-04-20, and that is a real price, not an error.
    """
    if frame.schema != pl.Schema(SILVER_SCHEMA):
        raise ResearchRefused("daily_bars_schema_invalid")
    if frame.select(pl.struct("instrument", "day").is_duplicated().any()).item():
        raise ResearchRefused("daily_bars_duplicate_instrument_day")
    prices = frame.select("open", "high", "low", "close")
    if prices.select(pl.any_horizontal(pl.all().is_nan() | pl.all().is_infinite()).any()).item():
        raise ResearchRefused("daily_bars_price_not_finite")
    bad = frame.filter(
        ((pl.col("close") <= 0) & pl.col("high").is_not_null())
        | (pl.col("volume") < 0)
        | (
            pl.col("high").is_not_null()
            & (
                (pl.col("low") <= 0)
                | (pl.col("high") < pl.max_horizontal("open", "close"))
                | (pl.col("low") > pl.min_horizontal("open", "close"))
            )
        )
    )
    if bad.height:
        raise ResearchRefused("daily_bars_ohlc_inconsistent")


def before_holdout(frame: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """Keep only rows that were public before the locked 2025 final test; count the rest."""
    kept = frame.filter(pl.col("known_at") < HOLDOUT)
    return kept, frame.height - kept.height


def raw_is_pre_holdout(frame: pl.DataFrame) -> bool:
    """A raw file may be kept only if every bar in it is dated before 2025."""
    latest = frame["day"].max()
    return latest is None or bool(latest < HOLDOUT.date())  # type: ignore[operator]


def binance_checksum_ok(payload: bytes, checksum_file: bytes, filename: str) -> bool:
    parts = checksum_file.decode("ascii").split()
    return len(parts) == 2 and parts[1] == filename and parts[0] == sha256(payload).hexdigest()
