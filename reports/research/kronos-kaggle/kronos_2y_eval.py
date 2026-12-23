# %% [markdown]
# # Kronos 2-year honest test (2023–2024, daily, 4 coins)
#
# **Pre-registered protocol (fixed before any forecast in this run is made; not edited afterwards).**
#
# - **Primary model:** Kronos-small (`NeoQuasar/Kronos-small` rev `901c26c1332695a2a8f243eb2f37243a37bea320`,
#   tokenizer `NeoQuasar/Kronos-Tokenizer-base` rev `0e0117387f39004a9016484a186a908917e22426`,
#   code `shiyu-coder/Kronos` commit `67b630e67f6a18c9e9be918d9b4337c960db1e9a`).
#   Secondary (reported only, cannot change the verdict): Kronos-base, revision recorded at run time.
# - **Data:** Binance Vision public spot daily klines (UTC days), monthly ZIPs 2021-01 … 2024-12, each
#   verified against Binance's published `.CHECKSUM`. Nothing dated 2025 or later is downloaded (hard check).
# - **Assets:** BTCUSDT, ETHUSDT, SOLUSDT, PAXGUSDT.
# - **Test window:** every scored target day lies in 2023-01-01 … 2024-12-30. Origins: every day from
#   2022-12-31 to 2024-12-29 (context ends with that day's completed bar). The 2024-12-31 bar is dropped:
#   it is only final at 2025-01-01 00:00 UTC, which is inside the locked 2025 holdout.
# - **Context:** last 400 daily bars. **Horizons:** h=1 and h=5 (h=1 = step 1 of the 5-step path);
#   h=5 scored only when the 5th target day is on or before 2024-12-30.
# - **Sampling:** T=1.0, top_p=0.9, top_k=0, 20 independent paths per origin, seed = 20261206 + batch index.
#   Point forecast = log(mean sampled close at step h / last close). P(up) = share of paths above last close.
#   Batches hold up to 16 origins (halved automatically on a GPU out-of-memory error); seed per batch =
#   20261206 + index of its first origin. Batch size affects only random draws, not the protocol.
# - **Baselines:** random walk (hit 50%, forecast 0), drift (h × trailing 60-day mean log return),
#   momentum (sign of 20-day log return). "Always up" shown for information only.
# - **Metrics:** hit rate (Wilson 95% CI; zero returns excluded), MAE ratio vs random walk, Brier vs 0.25,
#   veto test (drop longs with P(up) < 0.45; moving-block bootstrap, block 10 days, 5000 resamples).
# - **Decision rule:** Kronos "clearly helps" only if, on daily h=1 or h=5, on at least 3 of 4 assets its
#   hit rate beats ALL three baselines AND its MAE ratio is < 1, AND the pooled 4-asset hit-rate Wilson
#   95% lower bound is above 50%. Otherwise: "not shown to help; do not integrate".
# - **Known caveats:** (1) Kronos was probably trained on data that includes 2023–2024, which favours it,
#   so a pass would still need a test on data after its training cutoff. (2) BTC daily for 2024-H2 was
#   already scored in the stopped first run (no skill); it is included here unchanged. (3) BTC/ETH/SOL move
#   together, so pooled CIs are too narrow; h=5 targets overlap.
#
# **How to run:** Kaggle → Settings → Accelerator **GPU T4 x2** (or P100), Internet **On** → Run All.
# Keep the notebook **private**. Download `kronos_2y_results.json` and `kronos_2y_tables.md` from Output.

# %%
import os, sys, subprocess, time, json, hashlib, io, zipfile, urllib.request, urllib.error, math
from pathlib import Path

ON_KAGGLE = Path("/kaggle/working").exists()
ON_COLAB = "google.colab" in sys.modules or Path("/content").exists() and not ON_KAGGLE
SMOKE = os.environ.get("KRONOS_SMOKE") == "1"          # local pipeline check only
RUN_BASE = os.environ.get("KRONOS_RUN_BASE", "1") == "1"  # secondary model after the primary
if ON_KAGGLE:
    WORK = Path("/kaggle/working")
elif ON_COLAB:
    WORK = Path("/content")
else:
    WORK = Path(os.environ.get("KRONOS_WORK", "kronos_work")).resolve()
WORK.mkdir(parents=True, exist_ok=True)
KRONOS_COMMIT = "67b630e67f6a18c9e9be918d9b4337c960db1e9a"
KRONOS_DIR = Path(os.environ.get("KRONOS_DIR", WORK / "Kronos"))

if ON_KAGGLE or ON_COLAB:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "einops==0.8.1", "safetensors>=0.6.2",
                    "huggingface_hub>=0.33.1"], check=True)
    if not KRONOS_DIR.exists():
        subprocess.run(["git", "clone", "-q", "https://github.com/shiyu-coder/Kronos", str(KRONOS_DIR)], check=True)
    subprocess.run(["git", "-C", str(KRONOS_DIR), "checkout", "-q", KRONOS_COMMIT], check=True)
sys.path.insert(0, str(KRONOS_DIR))
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import numpy as np
import pandas as pd
import torch

DEVICE = "cuda:0" if torch.cuda.is_available() else "cpu"
print("device:", DEVICE, torch.cuda.get_device_name(0) if DEVICE != "cpu" else "", "| work:", WORK, "| smoke:", SMOKE)

# %%
# ---- Data: Binance Vision daily klines, checksum-verified, nothing from 2025 on ----
ASSETS = ["BTCUSDT"] if SMOKE else ["BTCUSDT", "ETHUSDT", "SOLUSDT", "PAXGUSDT"]
HOLDOUT = pd.Timestamp("2025-01-01", tz="UTC")
MONTHS = [(y, m) for y in range(2021, 2025) for m in range(1, 13)]
BASE_URL = "https://data.binance.vision/data/spot/monthly/klines/{s}/1d/{s}-1d-{y}-{m:02d}.zip"
DATA = WORK / "data"
DATA.mkdir(exist_ok=True)


def get(url: str) -> bytes | None:
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PrivateResearch/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(2 * (attempt + 1))
    return None


def load_daily(sym: str) -> pd.DataFrame:
    frames = []
    for y, m in MONTHS:
        assert y < 2025
        url = BASE_URL.format(s=sym, y=y, m=m)
        path = DATA / url.rsplit("/", 1)[1]
        if not path.exists():
            blob = get(url)
            if blob is None:
                continue  # month before listing
            chk = get(url + ".CHECKSUM")
            assert chk is not None, url
            want = chk.decode().split()[0].lower()
            assert hashlib.sha256(blob).hexdigest() == want, f"checksum mismatch {url}"
            path.write_bytes(blob)
        with zipfile.ZipFile(path) as z:
            raw = z.read(z.namelist()[0])
        df = pd.read_csv(io.BytesIO(raw), header=None, usecols=range(6),
                         names=["open_time", "open", "high", "low", "close", "volume"])
        df = df[pd.to_numeric(df["open_time"], errors="coerce").notna()].astype(float)
        frames.append(df)
    d = pd.concat(frames)
    d["timestamp_utc"] = pd.to_datetime(d["open_time"].astype("int64"), unit="ms", utc=True)
    d = d.drop(columns="open_time").drop_duplicates("timestamp_utc").sort_values("timestamp_utc").reset_index(drop=True)
    d = d[d["timestamp_utc"] + pd.Timedelta(days=1) < HOLDOUT]  # bar must be final before the holdout
    assert d["timestamp_utc"].max() < HOLDOUT, "2025+ data must never be loaded"
    assert (d["timestamp_utc"].dt.floor("D") == d["timestamp_utc"]).all()
    gaps = d["timestamp_utc"].diff().dropna() != pd.Timedelta(days=1)
    print(f"{sym}: {len(d)} days {d.timestamp_utc.min().date()} .. {d.timestamp_utc.max().date()}, gaps={int(gaps.sum())}")
    return d[["timestamp_utc", "open", "high", "low", "close", "volume"]]


BARS = {s: load_daily(s) for s in ASSETS}

# %%
# ---- Forecasts ----
from model import Kronos, KronosPredictor, KronosTokenizer
from huggingface_hub import HfApi

SEED, N_SAMPLES, CONTEXT, H = 20261206, (2 if SMOKE else 20), 400, 5
FIRST_ORIGIN, LAST_ORIGIN = pd.Timestamp("2022-12-31", tz="UTC"), pd.Timestamp("2024-12-29", tz="UTC")
BATCH_ORIGINS = int(os.environ.get("KRONOS_BATCH", "1" if DEVICE == "cpu" else "16"))  # lower if out of memory
MODELS = {
    "small": ("NeoQuasar/Kronos-small", "901c26c1332695a2a8f243eb2f37243a37bea320"),
    "base": ("NeoQuasar/Kronos-base", None),
}
TOKENIZER = ("NeoQuasar/Kronos-Tokenizer-base", "0e0117387f39004a9016484a186a908917e22426")
OUT = WORK / "out"
OUT.mkdir(exist_ok=True)
COLS = ["open", "high", "low", "close", "volume"]
STEP = pd.Timedelta(days=1)


def run_model(tag: str) -> dict:
    repo, rev = MODELS[tag]
    rev = rev or HfApi().model_info(repo).sha
    tok = KronosTokenizer.from_pretrained(TOKENIZER[0], revision=TOKENIZER[1]).eval()
    mdl = Kronos.from_pretrained(repo, revision=rev).eval()
    pred = KronosPredictor(mdl, tok, device=DEVICE, max_context=512)
    for sym, df in BARS.items():
        dest = OUT / f"{tag}_{sym}.npz"
        if dest.exists():
            print("kept", dest.name)
            continue
        ts = df["timestamp_utc"]
        origins = df.index[(ts >= FIRST_ORIGIN) & (ts <= LAST_ORIGIN)].tolist()
        if SMOKE:
            origins = origins[:3]
        ckpt = OUT / f"{tag}_{sym}.partial.npz"
        recs = {"origin_ts": [], "last_close": [], "samples": [], "actual": []}
        if ckpt.exists():
            z = np.load(ckpt)
            recs = {k: list(z[k]) for k in recs}
        done_ts = set(int(v) for v in recs["origin_ts"])
        todo = [i for i in origins if ts.iloc[i].value not in done_ts]
        bsize, t0, n0 = BATCH_ORIGINS, time.time(), len(recs["origin_ts"])
        while todo:
            b = [todo[0]]  # equal context length inside a batch
            for i in todo[1:bsize]:
                if min(CONTEXT, i + 1) != min(CONTEXT, b[0] + 1):
                    break
                b.append(i)
            torch.manual_seed(SEED + b[0])
            dfl, xl, yl = [], [], []
            for i in b:
                ctx = df.iloc[max(0, i - CONTEXT + 1):i + 1]
                x_ts = ctx["timestamp_utc"].dt.tz_convert(None).reset_index(drop=True)
                last = ctx["timestamp_utc"].iloc[-1]
                y_ts = pd.Series([(last + STEP * (k + 1)).tz_convert(None) for k in range(H)])
                for _ in range(N_SAMPLES):
                    dfl.append(ctx[COLS].reset_index(drop=True))
                    xl.append(x_ts)
                    yl.append(y_ts)
            try:
                with torch.no_grad():
                    outs = pred.predict_batch(dfl, xl, yl, pred_len=H, T=1.0, top_k=0, top_p=0.9,
                                              sample_count=1, verbose=False)
            except torch.cuda.OutOfMemoryError:
                if bsize == 1:
                    raise
                torch.cuda.empty_cache()
                bsize = max(1, bsize // 2)
                print(f"  out of GPU memory: batch size now {bsize} origins", flush=True)
                continue
            for j, i in enumerate(b):
                samples = np.stack([outs[j * N_SAMPLES + s]["close"].to_numpy() for s in range(N_SAMPLES)])
                actual = np.full(H, np.nan)
                for k in range(H):
                    t = ts.iloc[i] + STEP * (k + 1)
                    if i + 1 + k < len(df) and ts.iloc[i + 1 + k] == t and t < HOLDOUT:
                        actual[k] = df["close"].iloc[i + 1 + k]
                recs["origin_ts"].append(ts.iloc[i].value)
                recs["last_close"].append(float(df["close"].iloc[i]))
                recs["samples"].append(samples)
                recs["actual"].append(actual)
            todo = todo[len(b):]
            np.savez(ckpt, **{k: np.array(v) for k, v in recs.items()})
            n_done, el = len(recs["origin_ts"]), time.time() - t0
            left = el / max(1, n_done - n0) * len(todo)
            print(f"  {tag} {sym}: {n_done}/{len(origins)} origins, {el:.0f}s, ~{left/60:.0f} min left", flush=True)
        order = np.argsort(recs["origin_ts"])
        recs = {k: [v[o] for o in order] for k, v in recs.items()}
        np.savez_compressed(dest, **{k: np.array(v) for k, v in recs.items()})
        ckpt.unlink(missing_ok=True)
    return {"repo": repo, "revision": rev}


MODEL_INFO = {"small": run_model("small")}

# %%
# ---- Scoring, exactly as pre-registered ----
VETO, BLOCK, NBOOT = 0.45, 10, (200 if SMOKE else 5000)
rng = np.random.default_rng(SEED)


def wilson(k, n, z=1.959964):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (c - hw, c + hw)


def hits(pred, y):
    s = np.sign(pred)
    return np.where(s == 0, 0.5, (s == np.sign(y)).astype(float))


def frame(tag: str, sym: str, h: int) -> pd.DataFrame:
    z = np.load(OUT / f"{tag}_{sym}.npz")
    close = BARS[sym].set_index("timestamp_utc")["close"]
    rows = []
    for j, tv in enumerate(z["origin_ts"]):
        t = pd.Timestamp(int(tv), tz="UTC")
        c0, ch = z["last_close"][j], z["actual"][j, h - 1]
        if not np.isfinite(ch):
            continue
        hist = close.loc[:t].iloc[-61:]
        ok = len(hist) == 61 and (hist.index.to_series().diff().dropna() == STEP).all()
        lr = np.diff(np.log(hist.to_numpy()))
        sam = z["samples"][j, :, h - 1]
        rows.append({"asset": sym, "origin": t, "y": math.log(ch / c0), "kronos": math.log(sam.mean() / c0),
                     "p_up": float((sam > c0).mean()),
                     "drift": h * lr.mean() if ok else np.nan,
                     "mom": math.log(hist.iloc[-1] / hist.iloc[-21]) if ok else np.nan})
    return pd.DataFrame(rows)


def boot_ci(d: pd.DataFrame, sig: str):
    """Moving-block bootstrap over origin dates of (mean kept) - (mean signalled)."""
    s = d[d[sig]]
    g = pd.DataFrame({"sy": s.groupby("origin")["y"].sum(), "sn": s.groupby("origin").size()})
    k = s[s["p_up"] >= VETO]
    g["ky"] = k.groupby("origin")["y"].sum()
    g["kn"] = k.groupby("origin").size()
    g = g.reindex(sorted(d["origin"].unique())).fillna(0.0)
    n = len(g)
    if n < 2 * BLOCK:
        return (float("nan"), float("nan"))
    a = g.to_numpy()
    nb = math.ceil(n / BLOCK)
    starts = rng.integers(0, n - BLOCK + 1, (NBOOT, nb))
    idx = (starts[:, :, None] + np.arange(BLOCK)).reshape(NBOOT, -1)[:, :n]
    tot = a[idx].sum(axis=1)  # NBOOT x 4
    ok = (tot[:, 1] > 0) & (tot[:, 3] > 0)
    diff = tot[ok, 2] / tot[ok, 3] - tot[ok, 0] / tot[ok, 1]
    return (float(np.quantile(diff, 0.025)), float(np.quantile(diff, 0.975)))


def score(df: pd.DataFrame) -> dict:
    d = df[df["y"] != 0].dropna(subset=["drift", "mom"])
    n = len(d)
    y = d["y"].to_numpy()
    hk, hd, hm = hits(d["kronos"].to_numpy(), y), hits(d["drift"].to_numpy(), y), hits(d["mom"].to_numpy(), y)
    mae_rw = np.abs(y).mean()
    out = {"n": n, "n_zero_excluded": int((df["y"] == 0).sum()),
           "hit_kronos": hk.mean(), "hit_kronos_ci": wilson(hk.sum(), n), "hit_rw": 0.5,
           "hit_drift": hd.mean(), "hit_mom": hm.mean(), "hit_always_up": (y > 0).mean(),
           "mae_ratio_kronos": np.abs(d["kronos"].to_numpy() - y).mean() / mae_rw,
           "mae_ratio_drift": np.abs(d["drift"].to_numpy() - y).mean() / mae_rw,
           "brier_kronos": ((d["p_up"].to_numpy() - (y > 0)) ** 2).mean(), "brier_const": 0.25}
    d = d.assign(sig_mom=d["mom"] > 0, sig_all=True)
    for sig in ("sig_mom", "sig_all"):
        s = d[d[sig]]
        k, v = s[s["p_up"] >= VETO], s[s["p_up"] < VETO]
        out[f"veto_{sig}"] = {"n_signal": len(s), "mean_signal": s["y"].mean(), "n_vetoed": len(v),
                              "mean_vetoed": v["y"].mean() if len(v) else float("nan"), "n_kept": len(k),
                              "mean_kept": k["y"].mean() if len(k) else float("nan"),
                              "diff_kept_minus_signal": (k["y"].mean() - s["y"].mean()) if len(k) else float("nan"),
                              "diff_ci95": boot_ci(d, sig) if len(k) and len(v) else (float("nan"), float("nan"))}
    return out


def evaluate(tag: str) -> dict:
    res = {}
    for h in (1, 5):
        frames = []
        for sym in ASSETS:
            f = frame(tag, sym, h)
            frames.append(f)
            res[f"h{h}_{sym}"] = score(f)
        res[f"h{h}_POOLED"] = score(pd.concat(frames))
    verdict = {}
    for h in (1, 5):
        passing = []
        for sym in ASSETS:
            r = res[f"h{h}_{sym}"]
            passing.append((sym, bool(r["hit_kronos"] > max(r["hit_rw"], r["hit_drift"], r["hit_mom"])
                                      and r["mae_ratio_kronos"] < 1)))
        lb = res[f"h{h}_POOLED"]["hit_kronos_ci"][0]
        n_pass = sum(ok for _, ok in passing)
        verdict[f"h{h}"] = {"assets_passing": passing, "n_pass": n_pass, "pooled_lb": lb,
                            "clearly_helps": bool(n_pass >= 3 and lb > 0.5)}
    res["verdict"] = verdict
    res["overall"] = "clearly helps" if any(v["clearly_helps"] for v in verdict.values()) else \
        "not shown to help; do not integrate"
    return res


def table(tag: str, res: dict) -> str:
    lines = [f"### Kronos-{tag}: daily, 2023-01-01 to 2024-12-30",
             "| Horizon | Asset | n | Kronos hit (95% CI) | Drift | Momentum | Always up | MAE ratio Kronos | MAE ratio drift | Brier (0.25 = coin) | Veto on momentum longs: kept vs all (CI) |",
             "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|"]
    for h in (1, 5):
        for sym in ASSETS + ["POOLED"]:
            r = res[f"h{h}_{sym}"]
            v = r["veto_sig_mom"]
            lo, hi = r["hit_kronos_ci"]
            dlo, dhi = v["diff_ci95"]
            lines.append(f"| {h}d | {sym} | {r['n']} | {r['hit_kronos']:.1%} ({lo:.1%}–{hi:.1%}) | {r['hit_drift']:.1%} | "
                         f"{r['hit_mom']:.1%} | {r['hit_always_up']:.1%} | {r['mae_ratio_kronos']:.3f} | "
                         f"{r['mae_ratio_drift']:.3f} | {r['brier_kronos']:.3f} | "
                         f"{v['mean_kept']*100:+.2f}% vs {v['mean_signal']*100:+.2f}% ({dlo*100:+.2f}…{dhi*100:+.2f} pp) |")
    lines.append(f"\n**Verdict (Kronos-{tag}):** {res['overall']}. "
                 + "; ".join(f"{k}: {v['n_pass']}/{len(ASSETS)} assets pass, pooled lower bound {v['pooled_lb']:.1%}"
                             for k, v in res["verdict"].items()))
    return "\n".join(lines)


RESULTS = {"protocol": "kronos-2y-2023-2024 v1", "device": DEVICE, "smoke": SMOKE,
           "models": MODEL_INFO, "small": evaluate("small")}
md = table("small", RESULTS["small"])
print(md)

# %%
# ---- Secondary: Kronos-base (reported only; cannot change the verdict) ----
if RUN_BASE and not SMOKE:
    MODEL_INFO["base"] = run_model("base")
    RESULTS["base"] = evaluate("base")
    md += "\n\n_Secondary model, reported only:_\n\n" + table("base", RESULTS["base"])
    print(table("base", RESULTS["base"]))

(WORK / "kronos_2y_results.json").write_text(json.dumps(RESULTS, indent=1, default=float), encoding="utf-8")
(WORK / "kronos_2y_tables.md").write_text(md + "\n", encoding="utf-8")
print("\nSaved:", WORK / "kronos_2y_results.json", "and", WORK / "kronos_2y_tables.md")
print("PRIMARY VERDICT:", RESULTS["small"]["overall"])
