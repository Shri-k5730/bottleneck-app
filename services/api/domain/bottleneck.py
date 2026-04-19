import pandas as pd

def bottleneck_now(cycle_df: pd.DataFrame, events_df: pd.DataFrame):
    """
    score = normalized mean(ct_ms over last ~50 rows per station)
            + block_ratio
            + 0.5 * fault_ratio
    Returns: (bottleneck_station_id | None, top3_station_ids list)
    """
    if cycle_df.empty or events_df.empty:
        return None, []

    # -- cycles: compute mean over last 50 rows PER station (not by row index)
    cycle_df = cycle_df.sort_values(["station_id", "ts_utc"])
    recent_ct = (
        cycle_df.groupby("station_id")
                .tail(50)
                .groupby("station_id")["ct_ms"]
                .mean()
    )

    # -- events: ratios per station
    events_df = events_df.sort_values(["station_id", "ts_utc"])
    ev_ratio = events_df.groupby("station_id").apply(
        lambda g: float((g["state"] == "BLOCK").mean()) +
                  0.5 * float((g["state"] == "FAULT").mean())
    )

    # align and score
    stations = recent_ct.index.union(ev_ratio.index)
    ct_norm = recent_ct.reindex(stations, fill_value=0.0)
    if ct_norm.max() > 0:
        ct_norm = ct_norm / ct_norm.max()
    ev_norm = ev_ratio.reindex(stations, fill_value=0.0)

    score = ct_norm + ev_norm
    if score.empty:
        return None, []

    top = score.sort_values(ascending=False)
    return top.index[0], list(top.head(3).index)