import os, time, random
import pandas as pd
from infra.storage import BRONZE

LINE = os.getenv("SIM_LINE_ID","LINE_A")
N = int(os.getenv("SIM_STATIONS","8"))
CAP_B23 = int(os.getenv("SIM_BUFFER_S2_S3","10"))
CAP_B56 = int(os.getenv("SIM_BUFFER_S5_S6","20"))

def generate(mins=5, step_s=1):
    ts0 = pd.Timestamp.utcnow().floor("s")
    rows_ev, rows_ct, rows_buf = [], [], []
    buf = {"B23": {"up":"S2","down":"S3","cap":CAP_B23,"qty":5},
           "B56": {"up":"S5","down":"S6","cap":CAP_B56,"qty":10}}
    for i in range(mins*60//step_s):
        t = ts0 + pd.Timedelta(seconds=i*step_s)
        fault_s3 = (i % 120 < 20)
        starve_s6 = (i % 90 > 70)
        for s in range(1, N+1):
            sid = f"S{s}"
            state = "RUN"
            if sid == "S3" and fault_s3: state = "FAULT"
            elif sid == "S6" and starve_s6: state = "STARVE"
            elif random.random() < 0.05: state = random.choice(["BLOCK","RUN"])
            rows_ev.append({"ts_utc": t, "line_id": LINE, "station_id": sid, "state": state,
                            "fault_code": "F_S3" if state=="FAULT" else None})
            base_ct = 800 + 50*s
            ct = base_ct + (120 if (sid=="S3" and fault_s3) else 0)
            rows_ct.append({"ts_utc": t, "line_id": LINE, "station_id": sid, "ct_ms": int(ct)})
        # buffers
        for bid, m in buf.items():
            # determine states of upstream/downstream from just-added rows
            up_idx = -N + (int(m["up"][1:]) - 1)
            dn_idx = -N + (int(m["down"][1:]) - 1)
            up_state = rows_ev[up_idx]["state"]
            dn_state = rows_ev[dn_idx]["state"]
            if up_state == "RUN" and dn_state != "BLOCK": m["qty"] = min(m["cap"], m["qty"] + 1)
            if dn_state == "RUN" and up_state != "STARVE": m["qty"] = max(0, m["qty"] - 1)
            rows_buf.append({"ts_utc": t, "line_id": LINE, "buffer_id": bid,
                             "current_qty": m["qty"], "capacity_qty": m["cap"],
                             "blocked_ratio": 1.0 if m["qty"] >= m["cap"] else 0.0,
                             "starved_ratio": 1.0 if m["qty"] == 0 else 0.0})
        time.sleep(0.002)  # fast-forward

    base = f"{BRONZE}/{LINE}"
    os.makedirs(f"{base}/station_events", exist_ok=True)
    os.makedirs(f"{base}/cycle_time", exist_ok=True)
    os.makedirs(f"{base}/buffers", exist_ok=True)

    ts_tag = ts0.strftime("%Y%m%d_%H%M%S")
    pd.DataFrame(rows_ev).to_parquet(f"{base}/station_events/{ts_tag}.parquet", index=False)
    pd.DataFrame(rows_ct).to_parquet(f"{base}/cycle_time/{ts_tag}.parquet", index=False)
    pd.DataFrame(rows_buf).to_parquet(f"{base}/buffers/{ts_tag}.parquet", index=False)

if __name__ == "__main__":
    generate(mins=5)
