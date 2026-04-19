import os, json, glob
from pathlib import Path
import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report
from joblib import dump

from domain.bottleneck import bottleneck_now

BRONZE = Path(os.environ.get("OBJECT_STORE_PATH", str((Path(__file__).parents[2] / "data" / "bronze").resolve())))
DATA_LINE = os.getenv("TRAIN_LINE_ID", "LINE_A")
N_FILES = int(os.getenv("TRAIN_LAST_FILES", "50"))  # how many recent parquet files per topic
MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
OUT_PATH = MODELS_DIR / "bottleneck_rf.pkl"
META_PATH = MODELS_DIR / "bottleneck_meta.json"

def _read_many(subpath: str) -> pd.DataFrame:
    base = BRONZE / DATA_LINE / subpath
    files = sorted(glob.glob(str(base / "*.parquet")))
    if not files:
        return pd.DataFrame()
    take = files[-N_FILES:]
    dfs = []
    for f in take:
        try:
            dfs.append(pd.read_parquet(f))
        except Exception:
            pass
    return pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

def _minute(df: pd.DataFrame, ts_col="ts_utc"):
    if df.empty: return df
    out = df.copy()
    out[ts_col] = pd.to_datetime(out[ts_col], utc=True, errors="coerce")
    out = out.dropna(subset=[ts_col])
    out["minute"] = out[ts_col].dt.floor("min")
    return out

def build_dataset():
    ev = _read_many("station_events")
    cy = _read_many("cycle_time")
    bu = _read_many("buffers")

    ev = _minute(ev); cy = _minute(cy); bu = _minute(bu)

    minutes = sorted(set(ev["minute"]) & set(cy["minute"]))
    rows = []
    for m in minutes:
        cy_m = cy[cy["minute"] == m]
        ev_m = ev[ev["minute"] == m]
        bu_m = bu[bu["minute"] == m] if not bu.empty else pd.DataFrame()

        label, _ = bottleneck_now(cy_m, ev_m)  # self-supervised label (station id)

        f = {"minute": m}
        # Cycle-time means per station
        for sid, g in cy_m.groupby("station_id"):
            f[f"ct_{sid}"] = float(g["ct_ms"].mean())

        # Events run ratio
        f["run_ratio"] = float((ev_m["state"] == "RUN").mean()) if not ev_m.empty else 0.0

        # Buffers summary
        if not bu_m.empty:
            f["buf_blocked"] = float(bu_m["blocked_ratio"].mean())
            f["buf_starved"] = float(bu_m["starved_ratio"].mean())
            fill = (bu_m["current_qty"] / bu_m["capacity_qty"]).replace([np.inf, -np.inf], np.nan).fillna(0).clip(0,1).mean()
            f["buf_fill"] = float(fill)
        else:
            f["buf_blocked"] = 0.0
            f["buf_starved"] = 0.0
            f["buf_fill"] = 0.0

        f["label"] = label
        rows.append(f)

    df = pd.DataFrame(rows).dropna(axis=1, how="all")
    # drop constant columns (no variance)
    for c in list(df.columns):
        if c not in ("label", "minute") and df[c].nunique(dropna=True) <= 1:
            df.drop(columns=[c], inplace=True)
    return df

def main():
    df = build_dataset()
    if df.empty or df["label"].isna().all():
        raise SystemExit("Dataset empty. Re-run simulator to create more parquet files.")

    # Drop ultra-rare classes (<2 samples)  not learnable and break stratify
    vc = df["label"].value_counts()
    keep_labels = set(vc[vc >= 2].index.tolist())
    df = df[df["label"].isin(keep_labels)].copy()
    if df["label"].nunique() < 2 or len(df) < 20:
        print("WARNING: Very small dataset after filtering. Model will still train but metrics may be unstable.")

    y = df["label"].astype("category")
    X = df.drop(columns=["label", "minute"])

    # Decide on stratify
    do_stratify = y.value_counts().min() >= 2
    strat = y if do_stratify else None

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.3 if len(df) >= 30 else 0.2, random_state=42, stratify=strat
    )

    rf = RandomForestClassifier(
        n_estimators=200,
        max_depth=8,
        min_samples_leaf=3,
        n_jobs=-1,
        random_state=42,
    )
    rf.fit(X_train, y_train)

    y_pred = rf.predict(X_test)
    print("=== Bottleneck RF report ===")
    try:
        print(classification_report(y_test, y_pred, zero_division=0))
    except Exception:
        pass

    dump({"model": rf, "features": X.columns.tolist(), "classes": sorted(y.cat.categories.tolist())}, OUT_PATH)
    META_PATH.write_text(json.dumps({
        "features": X.columns.tolist(),
        "classes": sorted(y.cat.categories.tolist()),
        "rows": int(len(df)),
        "labels_kept": sorted(list(keep_labels)),
        "least_class_count": int(y.value_counts().min()),
    }, indent=2))

    print(f"Saved: {OUT_PATH}")
    print(f"Meta:  {META_PATH}")

if __name__ == "__main__":
    main()
