import os, json, requests, pandas as pd, streamlit as st
from pathlib import Path
import altair as alt
from datetime import datetime, timezone

# --- Global refresh nonce (for cache invalidation) ---
if "refresh_nonce" not in st.session_state:
    st.session_state.refresh_nonce = 0

# === Enterprise styling (Cust dark + fluoro accents) ===
APP_BG = "#0B0F14"
CARD_BG = "#141A22"
ACCENT  = "#9BEF00"   # primary accent (fluoro green)
OK      = "#00D084"   # run/healthy
WARN    = "#FF9F1A"   # starved/at-risk
ERR     = "#FF3B30"   # fault/estop
MUTED   = "#9CA3AF"


def inject_css():
    st.markdown(
        f"""
    <style>
      :root {{
        --app-bg: {APP_BG};
        --card-bg: {CARD_BG};
        --accent: {ACCENT};
        --muted: {MUTED};
      }}
      .stApp {{
        background: linear-gradient(180deg, var(--app-bg) 0%, #0D1218 100%);
      }}
      section.main > div {{ padding-top: 0.5rem; }}

      /* Sidebar: fixed width + internal layout */
      [data-testid="stSidebar"] {{
        background-color: var(--card-bg);
        border-right: 1px solid #11161D;
        min-width: 320px !important;
        max-width: 320px !important;
      }}
      [data-testid="stSidebar"] > div:first-child {{
        padding-top: 12px !important;
        padding-bottom: 72px;
      }}

      /* Metric cards */
      div[data-testid="stMetricValue"] {{
        color: var(--accent) !important;
        font-weight: 700;
      }}
      div[data-testid="stMetricDelta"] {{ color: var(--muted) !important; }}

      /* Headings */
      h1,h2,h3,h4 {{ letter-spacing: .2px; }}

      /* Buffer bars */
      .buf-wrap {{ margin-bottom: .5rem; }}
      .buf-label {{ color: var(--muted); font-size: 0.85rem; }}
      .buf-bar {{
        background: var(--app-bg); border:1px solid #1F2937; border-radius:8px;
        height:10px; overflow:hidden;
      }}
      .buf-fill {{ background: var(--accent); height:100%; }}
      .buf-fill.warn {{ background:{WARN}; }}
      .buf-fill.danger {{ background:{ERR}; }}

      .sidebar-footer {{
        position: fixed; left: 0; bottom: 0; width: 320px;
        padding: 10px 16px; background: var(--card-bg); border-top: 1px solid #11161D;
      }}
      .muted {{ color: var(--muted); font-size: 0.85rem; }}

      .avatar {{
        width: 36px; height: 36px; border-radius: 9999px; background:#24303F;
        display:inline-flex; align-items:center; justify-content:center; color:#D1D5DB; font-weight:600;
      }}

      /* Generic cards + badges */
      .card {{
        background: linear-gradient(180deg, rgba(17,45,78,.75), rgba(10,25,47,.85));
        border: 1px solid #123150; border-radius: 14px; padding: 14px 16px;
      }}
      .metric-badge {{
        display: inline-flex; align-items: center; gap: 8px; padding: 8px 12px;
        border-radius: 12px; background: #112D4E; border: 1px solid #1A3C5A;
        color: #E6EEF5; font-weight: 600;
      }}
      .metric-up {{ color: #7DF9FF; }}
      .metric-down {{ color: #FFC857; }}

      /* Progress bars */
      div[role="progressbar"] > div {{ background: linear-gradient(90deg, #21A7BA, #7DF9FF); }}

      /* Altair container */
      .js-plotly-plot, .vega-embed {{ background: transparent !important; }}

      /* Buttons */
      .stButton > button {{
        border-radius: 10px; border: 1px solid #1A3C5A;
        background: #113055; color: #E6EEF5;
      }}
      .stButton > button:hover {{ border-color: #21A7BA; }}
    </style>
    """,
        unsafe_allow_html=True,
    )


def metric_badge(label: str, value: str, trend: str | None = None):
    tclass = "metric-up" if trend == "up" else ("metric-down" if trend == "down" else "")
    st.markdown(
        f'<div class="metric-badge"><span>{label}</span><span class="{tclass}">{value}</span></div>',
        unsafe_allow_html=True,
    )


def buffer_bar(label: str, qty: int, cap: int):
    pct = 0 if cap <= 0 else max(0, min(100, int(round(qty * 100 / cap))))
    klass = "danger" if pct >= 95 else "warn" if pct >= 80 else ""
    st.markdown(
        f"""
        <div class="buf-wrap">
          <div class="buf-label">{label} &nbsp; ({qty}/{cap})</div>
          <div class="buf-bar">
            <div class="buf-fill {klass}" style="width:{pct}%"></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _alt_theme():
    return {
        "config": {
            "background": "transparent",
            "view": {"stroke": "transparent"},
            "axis": {
                "labelColor": "#CCD6F6",
                "titleColor": "#E6EEF5",
                "gridColor": "#1A3C5A",
                "domainColor": "#1A3C5A",
            },
            "legend": {"labelColor": "#CCD6F6", "titleColor": "#E6EEF5"},
            "line": {"color": "#21A7BA", "strokeWidth": 2},
            "bar": {"color": "#21A7BA"},
            "area": {"color": "#21A7BA"},
            "range": {"category": ["#21A7BA", "#7DF9FF", "#FFC857", "#A78BFA", "#34D399"]},
        }
    }


alt.themes.register("Cust_dark", _alt_theme)
alt.themes.enable("Cust_dark")
alt.data_transformers.disable_max_rows()  # avoid silent row-limits

API = os.getenv("API_URL", "http://localhost:8000")


def read_token_from_file():
    p = (Path(__file__).parent / "../../.dev_token").resolve()
    try:
        return p.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


# Prefer file token; fall back to env
TOKEN = read_token_from_file() or os.getenv("DEV_TOKEN", "")

st.set_page_config(page_title="Manufacturing Bottleneck App", layout="wide")

# --- Flash queue for toasts ---
if "flash" not in st.session_state:
    st.session_state.flash = []

ICON = {"ok": "✅", "warn": "⚠️", "err": "❌"}


def flash(kind: str, msg: str):
    st.session_state.flash.append((kind, msg))


# Render and clear any queued toasts
for kind, msg in st.session_state.flash:
    st.toast(msg, icon=ICON.get(kind, "ℹ️"))
st.session_state.flash.clear()

# Optional external theme.css if present
theme_css_path = Path(__file__).parent / "assets" / "theme.css"
if theme_css_path.exists():
    css = theme_css_path.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

inject_css()

# --- Title + explainer ---
st.title("FA3 – TAKT & Constraint Cockpit")
st.caption("Single view of TAKT compliance, current constraint station, DCP drift, and buffer health for FA3 Final Assembly.")

with st.expander("How to read this screen", expanded=False):
    st.markdown(
        """
- **Top row** shows current TAKT compliance and which station is acting as the **constraint**.
- **AI bottleneck probabilities** show how confident the model is that this station is the true DCP constraint.
- **AI Insight – Why is TAKT slipping?** summarises what the last few minutes of DCP behaviour mean for flow.
- **Flow Analytics & Station Behaviour** trends TAKT and bottlenecks minute-by-minute, and shows DCP drift and buffer health.
- **What-if analysis** lets you apply a hypothetical CT penalty or buffer change and see the impact on TAKT.
        """
    )

# --- Session state for What-if history ---
if "what_if_history" not in st.session_state:
    st.session_state.what_if_history = []  # list of dict rows

# Token handling
if not TOKEN:
    st.info("Paste the DEV_TOKEN printed by the API console.")
    TOKEN = st.text_input("DEV_TOKEN", value="", type="password")

headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}

# --- Fetch enterprise naming map (line/station/buffer) BEFORE line selector ---
NAMES: dict = {}
try:
    rnm = requests.get(f"{API}/meta/names", headers=headers, timeout=10)
    if rnm.status_code != 401:
        rnm.raise_for_status()
        NAMES = rnm.json()
except Exception:
    NAMES = {}

STATION_MAP = NAMES.get("station_map", {})  # {'S8': 'ST80 – Dyno & Roll Test', ...}
BUFFER_MAP = NAMES.get("buffer_map", {})
LINE_FRIENDLY = NAMES.get("line_name") or "FA3 – Final Assembly (Solihull)"


def sid_to_name(sid: str) -> str:
    return STATION_MAP.get(sid, sid)


def bid_to_name(bid: str) -> str:
    return BUFFER_MAP.get(bid, bid)


# --- Line selector (friendly label, fixed id) ---
selected_label = st.selectbox("Line", [LINE_FRIENDLY], index=0)
line_id = "LINE_A"  # single demo line; id is stable even if label changes


@st.cache_data(ttl=5, show_spinner=False)
def fetch_snapshot(api_url: str, headers: dict, line_id: str, nonce: int):
    r = requests.get(f"{api_url}/lines/{line_id}/snapshot", headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=5, show_spinner=False)
def fetch_analytics(api_url: str, headers: dict, line_id: str, nonce: int):
    r = requests.get(f"{api_url}/analytics/{line_id}/analytics", headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()


# --- Sidebar branding ---
with st.sidebar:
    st.image(str(Path(__file__).parent / "assets" / "Cust_logo.png"), use_column_width=True)
    st.markdown('<div class="sidebar-title">Manufacturing Bottleneck Intelligence</div>', unsafe_allow_html=True)
    st.markdown("---")
    st.caption("View: Snapshot · Explain · Analytics · What-if")
    st.markdown("---")
    user_name = os.getenv("DEMO_USER", "msmith@Cust.com")
    avatar_path = Path(__file__).parent / "assets" / "user_avatar.png"
    cols = st.columns([1, 2])
    with cols[0]:
        if avatar_path.exists():
            st.image(str(avatar_path), width=48)
        else:
            st.markdown(
                f"""
                <div style="width:48px;height:48px;border-radius:50%;background:#113055;
                    display:flex;align-items:center;justify-content:center;border:1px solid #1A3C5A;">
                    <span style="color:#7DF9FF;font-weight:700;">
                        {user_name[:2].upper()}
                    </span>
                </div>
                """,
                unsafe_allow_html=True,
            )
    with cols[1]:
        st.caption(f"User\n**{user_name}**")
    st.markdown("---")
    st.image(str(Path(__file__).parent / "assets" / "Vendor_logo.png"), use_column_width=True)

# --- Snapshot panel ---
col1, col2, col3 = st.columns([1, 1, 2])
snap: dict = {}
try:
    requests.get(f"{API}/healthz", timeout=5).raise_for_status()
    snap = fetch_snapshot(API, headers, line_id, st.session_state.refresh_nonce)
except Exception as e:
    st.error(f"API error: {e}")

line_display = (
    NAMES.get("line_name")
    or (snap.get("line_name") if isinstance(snap, dict) else None)
    or LINE_FRIENDLY
)
bn_display = sid_to_name(snap.get("bottleneck")) if isinstance(snap, dict) else None
top3_display = [sid_to_name(s) for s in (snap.get("top3") or [])]

if snap:
    with col1:
        st.subheader("TAKT & Constraint Snapshot")
        st.metric("TAKT Compliance (last 5 min)", f"{snap['opr'] * 100:.1f}%")
        st.caption("How close the line runs to the target TAKT based on DCP execution and buffer behaviour.")

        st.metric("Current Constraint Station (DCP)", bn_display or "N/A")
        st.caption("Station whose DCP behaviour is currently limiting flow.")

    with col2:
        st.subheader("Next-at-Risk Stations")
        st.caption("Stations likely to become constraints in the next cycle window.")
        st.write(", ".join(top3_display))

    with col3:
        st.subheader("Details")
        st.caption(f"Line: {line_display}")
        st.caption(f"Updated: {snap.get('ts_utc', '')}")
        st.markdown(
            "**This view shows where FA3 is losing time *right now* — based on real DCP behaviour, not averages.**"
        )

st.divider()

# Compact metric cards row
c1, c2, c3 = st.columns([1, 1, 2])
with c1:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    metric_badge("OPR (5m)", f"{snap['opr'] * 100:.1f}%")
    st.markdown("</div>", unsafe_allow_html=True)

with c2:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    metric_badge("Bottleneck", bn_display or "N/A")
    st.markdown("</div>", unsafe_allow_html=True)

with c3:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.caption(f"Line: {line_display}")
    st.caption(f"Updated: {snap.get('ts_utc', '')}")
    bn = snap.get("bottleneck") or ""
    svg = f"""
    <svg width="100%" height="40" viewBox="0 0 600 40">
      <circle cx="60" cy="20" r="8" fill="#1A3C5A"/>
      <circle cx="140" cy="20" r="8" fill="#1A3C5A"/>
      <circle cx="220" cy="20" r="8" fill="#1A3C5A"/>
      <circle cx="300" cy="20" r="8" fill="#1A3C5A"/>
      <circle cx="380" cy="20" r="8" fill="#1A3C5A"/>
      <circle cx="460" cy="20" r="8" fill="#1A3C5A"/>
      <circle cx="540" cy="20" r="8" fill="#1A3C5A"/>
      <line x1="60" x2="540" y1="20" y2="20" stroke="#123150"/>
      <circle cx="{60 + (int(bn[1:]) - 1) * 80 if bn.startswith('S') else 60}" cy="20" r="10" fill="#21A7BA"/>
    </svg>
    """
    st.markdown(svg, unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

# --- AI bottleneck classifier (top-k probabilities) ---
st.subheader("AI Prediction – Likely Constraint Stations")
st.caption("Modelled probabilities of which station becomes the constraint next.")

ai_res = None
try:
    pr = requests.post(
        f"{API}/ml/bottleneck/predict",
        headers={**headers, "Content-Type": "application/json"},
        json={"line_id": line_id, "top_k": 5},
        timeout=10,
    )
    if pr.status_code == 503:
        st.warning("ML model not available. Train it under services/api/train/train_bottleneck.py.")
    else:
        pr.raise_for_status()
        ai_res = pr.json()
except Exception as e:
    st.error(f"ML predict error: {e}")

if ai_res:
    c1_ai, c2_ai = st.columns([1, 2])
    with c1_ai:
        pred_id = ai_res.get("predicted")
        st.metric("Predicted bottleneck (AI)", sid_to_name(pred_id) if pred_id else "N/A")

        det_bn = snap.get("bottleneck") if isinstance(snap, dict) else None
        if det_bn:
            agree = "✅" if pred_id == det_bn else "⚠️"
            st.caption(f"Agreement vs deterministic: {agree}  (det: {sid_to_name(det_bn)})")

        st.caption(f"Minute: {ai_res.get('minute_iso', '')}")
    with c2_ai:
        topk = ai_res.get("topk", [])
        if topk:
            pk_df = pd.DataFrame(topk)
            pk_df["prob_pct"] = (pk_df["prob"] * 100).round(1)
            chart_pk = (
                alt.Chart(pk_df)
                .mark_bar()
                .encode(
                    x=alt.X("label:N", title="Station"),
                    y=alt.Y("prob_pct:Q", title="Probability (%)", scale=alt.Scale(domain=[0, 100])),
                    tooltip=["label", "prob_pct"],
                )
                .properties(height=220, background=CARD_BG)
            )
            st.altair_chart(chart_pk, use_container_width=True)
        else:
            st.info("Model returned no probabilities.")

st.divider()

# --- Natural-language explanation (LLM optional) ---
st.subheader("AI Insight – Why is TAKT slipping?")
st.caption(f"Line: {line_display} — interpreted through DCP events, cycle behaviour, and buffer signals.")

explain_payload = {"line_id": line_id, "k_minutes": 6, "require_llm": False}
exp = None
try:
    er = requests.post(
        f"{API}/nl/explain",
        headers={**headers, "Content-Type": "application/json"},
        json=explain_payload,
        timeout=60,
    )
    if er.status_code == 401:
        st.error("Unauthorized: invalid or missing DEV_TOKEN.")
    else:
        er.raise_for_status()
        exp = er.json()
except Exception as e:
    st.error(f"Explain error: {e}")

if exp:
    summary = exp.get("summary", "")
    if summary:
        st.markdown(summary)
    st.caption(f"Source: {'TinyLlama' if exp.get('mode') == 'llm' else 'Fallback'}")

    # Human-friendly labels for actions
    ACTION_LABELS = {
        "run_what_if": "Simulate slowdown at bottleneck",
        "adjust_buffer": "Tune buffer setpoints",
        "notify": "Notify maintenance lead",
    }

    actions = exp.get("actions", [])
    if actions:
        st.markdown("### Suggested actions")
        for i, a in enumerate(actions, 1):
            atype = a.get("type")
            params = a.get("params", {})
            rationale = a.get("rationale", "")
            label = ACTION_LABELS.get(atype, atype)

            cols = st.columns([5, 1])
            with cols[0]:
                st.markdown(f"**{i}. {label}** — {rationale}")
            with cols[1]:
                if st.button("Execute", key=f"act_{i}"):
                    try:
                        rr = requests.post(
                            f"{API}/actions/execute",
                            headers={**headers, "Content-Type": "application/json"},
                            json={"type": atype, "params": {**params, "line_id": line_id}},
                            timeout=20,
                        )
                        rr.raise_for_status()
                        resj = rr.json()
                        flash("ok", "Action executed.")
                        # If it was a what-if run, reflect projected OPR and push into history
                        if atype == "run_what_if":
                            result = resj.get("result", {})
                            pov = result.get("projected_opr")
                            if pov is not None:
                                st.info(f"Projected OPR: {pov * 100:.1f}%")
                                st.session_state.what_if_history.append(
                                    {
                                        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                        "line_id": line_id,
                                        "impairments": json.dumps(params.get("impairments", {})),
                                        "buffer_changes": json.dumps(params.get("buffer_changes", {})),
                                        "projected_opr": round(float(pov), 4),
                                    }
                                )
                        # Bump nonce so later analytics fetch sees new state
                        st.session_state.refresh_nonce += 1
                    except Exception as ex:
                        st.error(f"Action failed: {ex}")
else:
    st.info("No explanation returned. Generate a few minutes of data and refresh.")

st.divider()

# --- Analytics section: trend + history + station CT + buffers ---
st.subheader("Flow Analytics & Station Behaviour")
st.caption("TAKT trend, constraint history, cycle-time behaviour, DCP drift, and buffer loading.")

refresh_col, _ = st.columns([1, 5])
with refresh_col:
    if st.button("Refresh data"):
        st.session_state.refresh_nonce += 1
        st.rerun()

analytic: dict = {}
try:
    analytic = fetch_analytics(API, headers, line_id, st.session_state.refresh_nonce)
except Exception as e:
    st.error(f"Analytics error: {e}")

if analytic:
    opr_df = pd.DataFrame(
        {
            "minute": pd.to_datetime(analytic.get("opr_minutes", [])),
            "opr": analytic.get("opr_values", []),
        }
    )
    bn_df = pd.DataFrame(
        {
            "minute": pd.to_datetime(analytic.get("bn_minutes", [])),
            "bottleneck": analytic.get("bn_values", []),
        }
    )
    ct_ser = pd.Series(analytic.get("ct_by_station", {})).sort_values(ascending=False)
    bu_df = pd.DataFrame(analytic.get("buffer_snapshot", []))

    c1_an, c2_an = st.columns([2, 1])

    with c1_an:
        st.caption("OPR trend (last snapshot, minute-level)")
        if not opr_df.empty:
            chart = (
                alt.Chart(opr_df)
                .mark_line(stroke=ACCENT, strokeWidth=2)
                .encode(
                    x=alt.X(
                        "minute:T",
                        title="Time",
                        axis=alt.Axis(labelColor="#C7D2FE", titleColor="#C7D2FE"),
                    ),
                    y=alt.Y(
                        "opr:Q",
                        title="OPR",
                        scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(labelColor="#C7D2FE", titleColor="#C7D2FE"),
                    ),
                    tooltip=[alt.Tooltip("minute:T"), alt.Tooltip("opr:Q", format=".2f")],
                )
                .properties(height=220, background=CARD_BG)
            )
            st.altair_chart(chart, use_container_width=True)
        else:
            st.info("No OPR minutes available.")

        st.caption("Bottleneck by minute")
        if not bn_df.empty:
            bn_df = bn_df.copy()
            bn_df["bottleneck_name"] = bn_df["bottleneck"].apply(sid_to_name)
            chart_bn = (
                alt.Chart(bn_df)
                .mark_tick(size=40, thickness=3, color=ACCENT)
                .encode(
                    x=alt.X(
                        "minute:T",
                        title="Time",
                        axis=alt.Axis(labelColor="#C7D2FE", titleColor="#C7D2FE"),
                    ),
                    y=alt.Y(
                        "bottleneck_name:N",
                        title="Station",
                        axis=alt.Axis(labelColor="#C7D2FE", titleColor="#C7D2FE"),
                    ),
                    tooltip=["minute:T", "bottleneck_name:N"],
                )
                .properties(height=220, background=CARD_BG)
            )
            st.altair_chart(chart_bn, use_container_width=True)
        else:
            st.info("No bottleneck history available.")

    with c2_an:
        st.caption("Mean CT by station (latest window)")
        if not ct_ser.empty:
            ct_named = ct_ser.rename(index=lambda s: sid_to_name(s)).reset_index()
            ct_named.columns = ["station", "ct_ms"]
            ct_chart = (
                alt.Chart(ct_named)
                .mark_bar(color="#58C4F6")
                .encode(
                    x=alt.X(
                        "ct_ms:Q",
                        title="Mean CT (ms)",
                        axis=alt.Axis(labelColor="#C7D2FE", titleColor="#C7D2FE"),
                    ),
                    y=alt.Y(
                        "station:N",
                        sort="-x",
                        title=None,
                        axis=alt.Axis(labelColor="#C7D2FE"),
                    ),
                    tooltip=[alt.Tooltip("station:N"), alt.Tooltip("ct_ms:Q", format=".0f")],
                )
                .properties(height=220, background=CARD_BG)
            )
            st.altair_chart(ct_chart, use_container_width=True)
        else:
            st.info("No cycle-time data.")

        st.caption("Buffers (latest)")
        if not bu_df.empty:
            for _, row in bu_df.iterrows():
                lbl = bid_to_name(row["buffer_id"])
                cap = int(row["capacity_qty"]) if pd.notna(row["capacity_qty"]) else 0
                qty = int(row["current_qty"]) if pd.notna(row["current_qty"]) else 0
                buffer_bar(lbl, qty, cap)
        else:
            st.info("No buffer snapshot.")

        # --- DCP Drift panel ---
        st.caption("DCP Drift & Instability (last 30 min)")
        drift = analytic.get("dcp_drift", {})
        if drift:
            drift_df = (
                pd.Series(drift)
                .rename(index=lambda s: sid_to_name(s))
                .sort_values(ascending=False)
                .reset_index()
            )
            drift_df.columns = ["station", "drift_score"]

            drift_chart = (
                alt.Chart(drift_df)
                .mark_bar(color="#FF9F1A")
                .encode(
                    x=alt.X(
                        "drift_score:Q",
                        title="Instability Score",
                        axis=alt.Axis(labelColor="#C7D2FE", titleColor="#C7D2FE"),
                    ),
                    y=alt.Y(
                        "station:N",
                        sort="-x",
                        title=None,
                        axis=alt.Axis(labelColor="#C7D2FE"),
                    ),
                    tooltip=["station", "drift_score"],
                )
                .properties(height=220, background=CARD_BG)
            )
            st.altair_chart(drift_chart, use_container_width=True)
        else:
            st.info("No DCP drift data available.")

with st.expander("Debug (analytics payload)"):
    st.write(
        {
            "opr_minutes_len": len(analytic.get("opr_minutes", [])),
            "bn_minutes_len": len(analytic.get("bn_minutes", [])),
            "ct_by_station_len": len(analytic.get("ct_by_station", {})),
            "buffers_len": len(analytic.get("buffer_snapshot", [])),
        }
    )
    if "opr_df" in locals():
        st.dataframe(opr_df.head(10), use_container_width=True)
    if "bn_df" in locals():
        st.dataframe(bn_df.head(10), use_container_width=True)

st.divider()

# --- What-if analysis ---
st.subheader("What-if – Impact on TAKT if this station slows down?")
st.caption("Apply a CT penalty or buffer change and see the projected TAKT / OPR for FA3.")

with st.form("what_if_form"):
    station_choices = [sid_to_name(f"S{i}") for i in range(1, 9)]

    c1_w, c2_w, c3_w = st.columns([2, 1, 1])
    with c1_w:
        impaired_names = st.multiselect("Impair stations (increase CT)", station_choices)
        inv_station_map = {v: k for k, v in STATION_MAP.items()}
        impaired_ids = [inv_station_map.get(n, n) for n in impaired_names]
    with c2_w:
        multiplier = st.slider("CT multiplier", min_value=1.0, max_value=1.5, value=1.2, step=0.05)
    with c3_w:
        st.caption("Optional buffer overrides:")
        b23 = st.number_input(
            f"{bid_to_name('B23')} capacity", min_value=0, value=0, step=1, help="0 = no change"
        )
        b56 = st.number_input(
            f"{bid_to_name('B56')} capacity", min_value=0, value=0, step=1, help="0 = no change"
        )
    submitted = st.form_submit_button("Run what-if")

if submitted:
    if not TOKEN:
        st.error("Provide DEV_TOKEN first.")
    else:
        payload = {
            "line_id": line_id,
            "impairments": {sid: float(multiplier) for sid in impaired_ids} if impaired_ids else {},
            "buffer_changes": {k: v for k, v in {"B23": int(b23), "B56": int(b56)}.items() if v > 0},
        }
        try:
            r = requests.post(
                f"{API}/what-if/run",
                headers={**headers, "Content-Type": "application/json"},
                json=payload,
                timeout=15,
            )
            r.raise_for_status()
            res = r.json()

            flash("ok", f"What-if applied. Projected OPR {res['projected_opr'] * 100:.1f}%")

            # Friendly notes
            if res.get("notes"):
                friendly = []
                for n in res["notes"]:
                    for sid, name in STATION_MAP.items():
                        n = n.replace(sid, name)
                    for bid, bname in BUFFER_MAP.items():
                        n = n.replace(bid, bname)
                    friendly.append(n)
                st.caption("Notes: " + ", ".join(friendly))

            st.session_state.what_if_history.append(
                {
                    "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "line_id": line_id,
                    "impairments": json.dumps(payload["impairments"]),
                    "buffer_changes": json.dumps(payload["buffer_changes"]),
                    "projected_opr": round(float(res["projected_opr"]), 4),
                }
            )

            # bump nonce so analytics/snapshot re-fetch reflect changed behaviour next refresh
            st.session_state.refresh_nonce += 1
        except Exception as e:
            st.error(f"What-if failed: {e}")

# --- History panel (sortable + CSV download) ---
st.divider()
st.subheader("Prescriptive Actions & What-if Scenarios")
st.caption("Simulate DCP or buffer changes to understand impact on TAKT compliance.")

if len(st.session_state.what_if_history) == 0:
    st.caption("No runs yet.")
else:
    raw_df = pd.DataFrame(st.session_state.what_if_history)

    def _pretty_imp(row):
        try:
            imp = json.loads(row["impairments"])
        except Exception:
            return ""
        parts = []
        for sid, mult in imp.items():
            parts.append(f"{sid_to_name(sid)} ×{mult:.2f}")
        return "; ".join(parts)

    def _pretty_buf(row):
        try:
            bc = json.loads(row["buffer_changes"])
        except Exception:
            return ""
        parts = []
        for bid, cap in bc.items():
            parts.append(f"{bid_to_name(bid)} → {cap}")
        return "; ".join(parts)

    hist_df = raw_df.copy()
    hist_df["Impaired stations"] = hist_df.apply(_pretty_imp, axis=1)
    hist_df["Buffers"] = hist_df.apply(_pretty_buf, axis=1)
    hist_df["Projected OPR"] = (hist_df["projected_opr"] * 100).round(1).astype(str) + "%"

    hist_df = hist_df[["ts", "line_id", "Impaired stations", "Buffers", "Projected OPR"]]

    c1_h, c2_h = st.columns([4, 1])
    with c1_h:
        st.dataframe(hist_df, use_container_width=True, hide_index=True)
    with c2_h:
        csv = hist_df.to_csv(index=False).encode("utf-8")
        st.download_button("Download CSV", data=csv, file_name="what_if_history.csv", mime="text/csv")
