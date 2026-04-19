import pandas as pd

def buffer_aware_opr(events: pd.DataFrame, buffers: pd.DataFrame, window_s: int = 300) -> float:
    """
    Naïve OPR = fraction of RUN states in the recent window.
    Apply a penalty for blocked/starved buffers to approximate real flow losses.
    """
    if events.empty:
        return 0.0

    # restrict to recent window
    max_ts = events["ts_utc"].max()
    tail = events[events["ts_utc"] > max_ts - pd.Timedelta(seconds=window_s)]
    run_ratio = float((tail["state"] == "RUN").mean()) if not tail.empty else 0.0

    penalty = 0.0
    if not buffers.empty:
        max_buf_ts = buffers["ts_utc"].max()
        buf_tail = buffers[buffers["ts_utc"] > max_buf_ts - pd.Timedelta(seconds=window_s)]
        if not buf_tail.empty:
            blocked = float(buf_tail["blocked_ratio"].mean())
            starved = float(buf_tail["starved_ratio"].mean())
            penalty = 0.5 * blocked + 0.3 * starved  # weights are tunable for demo

    opr = max(0.0, run_ratio * (1.0 - penalty))
    return float(round(opr, 3))
