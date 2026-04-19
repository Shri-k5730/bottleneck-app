import pandas as pd
from domain.bottleneck import bottleneck_now
from domain.opr import buffer_aware_opr

def _prep_minute_index(df: pd.DataFrame, ts_col="ts_utc"):
    if df.empty:
        return df
    out = df.copy()
    out[ts_col] = pd.to_datetime(out[ts_col], utc=True, errors="coerce")
    out = out.dropna(subset=[ts_col])
    out["minute"] = out[ts_col].dt.floor("min")
    return out

def opr_series(events: pd.DataFrame, buffers: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return pd.DataFrame(columns=["minute","opr"])
    ev = _prep_minute_index(events)
    if ev.empty:
        return pd.DataFrame(columns=["minute","opr"])
    ev_min = ev.groupby("minute").apply(lambda g: float((g["state"]=="RUN").mean())).rename("run_ratio")
    if buffers.empty:
        bu_min = pd.Series(0.0, index=ev_min.index, name="penalty")
    else:
        bu = _prep_minute_index(buffers)
        if bu.empty:
            bu_min = pd.Series(0.0, index=ev_min.index, name="penalty")
        else:
            bu_stats = bu.groupby("minute").apply(
                lambda g: 0.5*float(g["blocked_ratio"].mean()) + 0.3*float(g["starved_ratio"].mean())
            ).rename("penalty")
            bu_min = bu_stats.reindex(ev_min.index, fill_value=0.0)
    opr = (ev_min * (1.0 - bu_min)).clip(lower=0.0, upper=1.0).rename("opr")
    return opr.reset_index()

def bottleneck_series(cycles: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    if cycles.empty or events.empty:
        return pd.DataFrame(columns=["minute","bottleneck"])
    cy = _prep_minute_index(cycles)
    ev = _prep_minute_index(events)
    if cy.empty or ev.empty:
        return pd.DataFrame(columns=["minute","bottleneck"])
    minutes = sorted(set(cy["minute"]) & set(ev["minute"]))
    rows = []
    for m in minutes:
        cy_m = cy[cy["minute"]==m]
        ev_m = ev[ev["minute"]==m]
        bn, _ = bottleneck_now(cy_m, ev_m)
        rows.append({"minute": m, "bottleneck": bn})
    return pd.DataFrame(rows)

def ct_by_station_now(cycles: pd.DataFrame) -> pd.Series:
    if cycles.empty:
        return pd.Series(dtype=float)
    # Correct: tail per station, then mean per station (no grouping by index)
    cy = cycles.sort_values(["station_id", "ts_utc"])
    tail = cy.groupby("station_id").tail(200)
    return tail.groupby("station_id")["ct_ms"].mean().sort_values(ascending=False)

def buffer_snapshot(buffers: pd.DataFrame) -> pd.DataFrame:
    if buffers.empty:
        return pd.DataFrame(columns=["buffer_id","current_qty","capacity_qty","blocked_ratio","starved_ratio"])
    bu = buffers.copy()
    bu["ts_utc"] = pd.to_datetime(bu["ts_utc"], utc=True, errors="coerce")
    bu = bu.dropna(subset=["ts_utc"]).sort_values("ts_utc")
    idx = bu.groupby("buffer_id")["ts_utc"].idxmax()
    snap = bu.loc[idx, ["buffer_id","current_qty","capacity_qty","blocked_ratio","starved_ratio"]]
    return snap.reset_index(drop=True)
