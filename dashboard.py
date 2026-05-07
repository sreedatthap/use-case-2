"""
Agent Dispatch Terminal — Dashboard
Production-grade, enterprise-ready, real-time UI.
Auto-refreshes every 5 seconds using JavaScript (non-blocking — no blank page).
"""

import asyncio
import json
import os
import re
import selectors
import importlib.util
from datetime import datetime, timedelta, timezone

import nats
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

# ─── Constants ───────────────────────────────────────────────────────────────
IST            = timezone(timedelta(hours=5, minutes=30))
STATE_FILE     = "data/system_state.json"
CONFIG_FILE    = "data/trigger_config.json"
NATS_URL       = os.getenv("NATS_URL", "nats://localhost:4222")

HAS_LOCKING = importlib.util.find_spec("portalocker") is not None
if HAS_LOCKING:
    import portalocker


# ─── I/O ─────────────────────────────────────────────────────────────────────
def load_json_safely(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            if HAS_LOCKING:
                portalocker.lock(f, portalocker.LOCK_SH)
            data = json.load(f)
            if HAS_LOCKING:
                portalocker.unlock(f)
            return data
    except Exception:
        return {}


def save_json_safely(path: str, data: dict) -> bool:
    try:
        with open(path, "w", encoding="utf-8") as f:
            if HAS_LOCKING:
                portalocker.lock(f, portalocker.LOCK_EX)
            json.dump(data, f, indent=2)
            if HAS_LOCKING:
                portalocker.unlock(f)
        return True
    except Exception:
        return False


# ─── Formatting ──────────────────────────────────────────────────────────────
def fmt_datetime(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return "—"
    try:
        d = pd.to_datetime(v, format="ISO8601", utc=True)
        return d.tz_convert(IST).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return "—"


def fmt_date(v) -> str:
    """Format any date value to DD/MM/YYYY display string."""
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return "—"
    s = str(v).strip()
    # Already DD/MM/YYYY — return as-is
    if re.match(r"^\d{2}/\d{2}/\d{4}$", s):
        return s
    # ISO 8601: YYYY-MM-DD[T...]
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
        except Exception:
            return s[:10]
    # Fallback: try pandas without dayfirst hint
    try:
        return pd.to_datetime(s).strftime("%d/%m/%Y")
    except Exception:
        return s[:10] if len(s) >= 10 else s


def parse_txn_date(v) -> str:
    """Parse transaction_date stored as DD/MM/YYYY or YYYY-MM-DD → always display DD/MM/YYYY."""
    if not v or (isinstance(v, float) and pd.isna(v)):
        return "—"
    s = str(v).strip()
    # Already in DD/MM/YYYY
    if re.match(r"^\d{2}/\d{2}/\d{4}$", s):
        return s
    # YYYY-MM-DD → convert
    try:
        return datetime.strptime(s, "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return s


# ─── NATS Dispatch ───────────────────────────────────────────────────────────
def run_bulk_dispatch(dispatch_list: list, did: str) -> int:
    """Publish all reminder messages simultaneously via NATS."""
    if not dispatch_list:
        return 0

    async def _publish_all():
        # NATS callbacks — signatures must match exactly what NATS passes:
        # error_cb(exc), disconnected_cb(), reconnected_cb(), closed_cb()
        async def _on_error(_):
            pass

        async def _on_event():
            pass

        nc = await nats.connect(
            NATS_URL,
            connect_timeout=5,
            error_cb=_on_error,
            disconnected_cb=_on_event,
            reconnected_cb=_on_event,
            closed_cb=_on_event,
        )
        try:
            now_ts = datetime.now(IST).strftime("%Y%m%d%H%M%S")
            for row in dispatch_list:
                tids = row["txn_ids"]
                payload = {
                    "secondary_transaction_id": str(tids[0]),
                    "retailer_id":              row["Retailer ID"],
                    "distributor_id":           did,
                    "additional_transactions":  [str(t) for t in tids[1:]],
                    "dispatch_batch_id":        f"{tids[0]}_{now_ts}",
                }
                # AWAIT sequentially to guarantee strict 1 -> N processing order
                await nc.publish("reminder.due", json.dumps(payload).encode())
            await nc.flush()
            return len(dispatch_list)
        finally:
            await nc.close()

    loop = asyncio.SelectorEventLoop(selectors.SelectSelector())
    try:
        return loop.run_until_complete(_publish_all())
    except Exception as e:
        st.error(f"Dispatch error: {e}")
        return 0
    finally:
        loop.close()


# ─── Config Callbacks ─────────────────────────────────────────────────────────
def _valid_time(val: str) -> bool:
    return bool(re.match(r"^(0[1-9]|1[0-2]):[0-5][0-9]\s(AM|PM)$", val.strip().upper()))


def cb_update_time():
    val = st.session_state.get("time_box", "").upper().strip()
    if not _valid_time(val):
        return
    st.session_state.is_manual = True
    cfg = load_json_safely(CONFIG_FILE)
    cfg["trigger_time"] = val
    save_json_safely(CONFIG_FILE, cfg)
    st.toast("Timer Updated successfully", icon="✅")


def cb_sync_clock():
    st.session_state.is_manual = False
    now_str = datetime.now(IST).strftime("%I:%M %p")
    st.session_state.time_box = now_str
    cfg = load_json_safely(CONFIG_FILE)
    cfg["trigger_time"] = now_str
    save_json_safely(CONFIG_FILE, cfg)
    st.toast("Clock Synced successfully", icon="✅")


def cb_toggle():
    cfg = load_json_safely(CONFIG_FILE)
    cfg["auto_enabled"] = st.session_state.at
    save_json_safely(CONFIG_FILE, cfg)


def cb_update_distributors():
    cfg = load_json_safely(CONFIG_FILE)
    selected = [
        key.replace("bulk_sel_", "")
        for key in st.session_state
        if key.startswith("bulk_sel_") and st.session_state[key]
    ]
    cfg["selected_distributors"] = selected
    save_json_safely(CONFIG_FILE, cfg)


# ─── Styles ──────────────────────────────────────────────────────────────────
def inject_styles():
    css_path = os.path.join(os.path.dirname(__file__), "assets", "style.css")
    if os.path.exists(css_path):
        with open(css_path, "r", encoding="utf-8") as f:
            css_content = f.read()
        st.markdown(f"<style>\n{css_content}\n</style>", unsafe_allow_html=True)

# ─── Sidebar ─────────────────────────────────────────────────────────────────
def render_sidebar(cfg: dict):
    now = datetime.now(IST)

    with st.sidebar:
        clock_html = """
        <!DOCTYPE html>
        <html>
        <head>
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Inter:wght@500;600;700&display=swap');
            body { margin: 0; padding: 0; font-family: 'Inter', system-ui, sans-serif; overflow: hidden; background: transparent; }
            .clock-card { border-radius: 8px; padding: 14px 16px; border-left: 3px solid #3fb950; background: rgba(128,128,128,0.05); }
            .clock-label { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; margin: 0 0 4px; font-weight: 600; opacity: 0.6; }
            .clock-time { font-size: 26px; font-weight: 700; margin: 0 0 2px; letter-spacing: -0.02em; }
            .clock-date { color: #3fb950; font-size: 13px; font-weight: 600; margin: 0; opacity: 0.9; }
        </style>
        </head>
        <body>
            <div class="clock-card">
                <p class="clock-label">System Time (IST)</p>
                <p class="clock-time" id="ct">--:--:--</p>
                <p class="clock-date" id="cd">--</p>
            </div>
            <script>
                function tick(){
                    var n=new Date();
                    var ist=new Date(n.getTime()+(n.getTimezoneOffset()*60000)+(5.5*3600000));
                    var h=ist.getHours().toString().padStart(2,'0');
                    var m=ist.getMinutes().toString().padStart(2,'0');
                    var s=ist.getSeconds().toString().padStart(2,'0');
                    var date=ist.toLocaleDateString('en-IN',{weekday:'long',day:'2-digit',month:'short',year:'numeric'});
                    var ct = document.getElementById('ct');
                    if(ct) ct.textContent = h+':'+m+':'+s;
                    var cd = document.getElementById('cd');
                    if(cd) cd.textContent = date;
                }
                setInterval(tick,1000); tick();
            </script>
        </body>
        </html>
        """
        components.html(clock_html, height=105)

        st.divider()

        st.toggle(
            "Automated Trigger",
            value=cfg.get("auto_enabled", False),
            key="at",
            on_change=cb_toggle,
        )

        if "is_manual" not in st.session_state:
            st.session_state.is_manual = False
        if not st.session_state.is_manual:
            st.session_state.time_box = now.strftime("%I:%M %p")

        st.text_input(
            "Dispatch Time",
            key="time_box",
            placeholder="HH:MM AM/PM",
            on_change=cb_update_time,
        )
        
        c1, c2 = st.columns(2)
        with c1:
            st.button("Sync Clock", on_click=cb_sync_clock, use_container_width=True)
        with c2:
            st.button("Set Timer", type="primary", on_click=cb_update_time, use_container_width=True)

        st.divider()

        st.markdown(
            '<div class="live-badge"><div class="live-dot"></div>Live · Streamlit</div>',
            unsafe_allow_html=True,
        )


# ─── Data Loading ─────────────────────────────────────────────────────────────
REQUIRED_COLS = [
    "mail_sent_at", "replied_at", "promised_date", "sku_name",
    "transaction_date", "net_value", "distributor_id", "retailer_id",
    "reply_status", "mail_status", "escalation_sent_at", "reply_content",
]


def load_dataframe() -> tuple[pd.DataFrame, pd.DataFrame]:
    state = load_json_safely(STATE_FILE)
    if not state:
        return pd.DataFrame(), pd.DataFrame()

    df = (
        pd.DataFrame.from_dict(state, orient="index")
        .reset_index()
        .rename(columns={"index": "txn_id"})
    )
    for col in REQUIRED_COLS:
        if col not in df.columns:
            df[col] = None

    today        = datetime.now(IST)
    target_date  = (today - timedelta(days=30)).date()

    # ---- ROBUST LOGICAL DATE FIX ----
    # Parse dates properly to support any format, then extract the .date() for safe tz-naive comparison
    df["_parsed_date"] = pd.to_datetime(df["transaction_date"], dayfirst=True, errors="coerce").dt.date
    
    # Strict EXACT T-30 logic based purely on the physical system clock
    tdf = df[df["_parsed_date"] == target_date].copy()

    return tdf, df


# ─── Dispatch ─────────────────────────────────────────────────────────────────
def _retailer_summary(dist_df: pd.DataFrame) -> pd.DataFrame:
    return (
        dist_df.groupby("retailer_id")
        .agg({
            "txn_id":           list,
            "sku_name":         lambda x: ", ".join(
                                    {str(v) for v in x
                                     if v and str(v).lower() not in ("none", "nan")}
                                ),
            "net_value":        "sum",
            "mail_sent_at":     "max",
            "replied_at":       "max",
            "reply_content":    "first",
            "promised_date":    "max",
            "transaction_date": "first",
            "mail_status":      "max",
            "escalation_sent_at": "max",
        })
        .reset_index()
    )


def handle_dispatch(selected_dists: list, tdf: pd.DataFrame):
    if not selected_dists:
        st.warning("No distributors selected.")
        return

    total_sent = 0
    bar = st.progress(0, text="Preparing dispatch…")

    for idx, d in enumerate(selected_dists):
        bar.progress((idx + 1) / len(selected_dists), text=f"Dispatching {d}…")
        dist_df = tdf[tdf["distributor_id"] == d]
        summ = _retailer_summary(dist_df).rename(
            columns={"retailer_id": "Retailer ID", "txn_id": "txn_ids", "mail_status": "Email Sent"}
        )
        pending = summ[~summ["Email Sent"].fillna(False)].to_dict("records")
        if pending:
            n = run_bulk_dispatch(pending, d)
            total_sent += n
            if n:
                st.toast(f"Queued {n} reminder(s) for {d}", icon="✅")

    bar.empty()
    if total_sent > 0:
        st.success(f"Queued {total_sent} reminder(s) for delivery.")
    else:
        st.info("All selected distributors already dispatched.")


# ─── Metrics ─────────────────────────────────────────────────────────────────
def render_metrics(tdf: pd.DataFrame):
    txns      = len(tdf)
    retailers = tdf["retailer_id"].nunique()
    sent      = int(tdf["mail_status"].fillna(False).sum())
    replied   = int(tdf["reply_status"].fillna(False).sum())
    escalated = int(tdf["escalation_sent_at"].notna().sum())
    pending   = retailers - sent

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Transactions",     txns)
    c2.metric("Retailers",        retailers)
    c3.metric("Emails Sent",      sent)
    c4.metric("Pending",          pending)
    c5.metric("Replies / Escl.",  f"{replied} / {escalated}")


# ─── Distributor Table ────────────────────────────────────────────────────────
def render_distributor_table(dist_df: pd.DataFrame):
    summ = _retailer_summary(dist_df)
    summ.insert(0, "S.No", range(1, len(summ) + 1))

    summ = summ.rename(columns={
        "retailer_id":        "Retailer ID",
        "sku_name":           "Products",
        "net_value":          "Total Amount (INR)",
        "mail_sent_at":       "_sent_at",
        "replied_at":         "_replied_at",
        "promised_date":      "_promised",
        "reply_content":      "Reply",
        "mail_status":        "Sent",
        "transaction_date":   "_txn_date",
        "txn_id":             "_tids",
        "escalation_sent_at": "_esc_at",
    })

    summ["Txn ID(s)"]     = summ["_tids"].apply(lambda x: ", ".join(map(str, x)))
    summ["Txn Date"]      = summ["_txn_date"].apply(parse_txn_date)
    summ["Last Contacted"]= summ["_sent_at"].apply(fmt_datetime)
    summ["Reply At"]      = summ["_replied_at"].apply(fmt_datetime)
    summ["Promised Date"] = summ["_promised"].apply(fmt_date)
    summ["Escalated"]     = summ["_esc_at"].apply(
                                lambda x: "Yes" if pd.notna(x) and x else "No"
                            )
    summ["Reply Status"]  = summ["_promised"].apply(
                                lambda x: "Received" if pd.notna(x) and x else "Pending"
                            )

    display_cols = [
        "S.No", "Retailer ID", "Txn ID(s)", "Products", "Txn Date",
        "Total Amount (INR)", "Sent", "Last Contacted",
        "Reply At", "Promised Date", "Reply", "Reply Status", "Escalated",
    ]

    st.dataframe(
        summ[display_cols],
        column_config={
            "Total Amount (INR)": st.column_config.NumberColumn(format="₹%.2f"),
            "Sent": st.column_config.CheckboxColumn(),
        },
        hide_index=True,
        width="stretch",
        height=min(56 + len(summ) * 42, 600),
    )


# ─── Incoming Feed ────────────────────────────────────────────────────────────
def render_incoming_feed(full_df: pd.DataFrame):
    st.divider()
    st.subheader("Incoming Feed")

    if full_df.empty:
        st.caption("No replies received yet.")
        return

    feed = full_df[
        full_df["reply_status"].fillna(False).astype(bool) &
        full_df["promised_date"].notna()
    ].copy()

    if feed.empty:
        st.caption("No replies received yet.")
        return

    feed["_reply_dt"] = pd.to_datetime(
        feed["replied_at"], format="ISO8601", errors="coerce", utc=True
    )
    feed = (
        feed.sort_values("_reply_dt", ascending=False)
        .drop_duplicates("txn_id")
    )
    feed["Received At"]   = feed["replied_at"].apply(fmt_datetime)
    feed["Promised Date"] = feed["promised_date"].apply(fmt_date)
    feed = feed.rename(columns={
        "txn_id":        "Ref ID",
        "distributor_id":"Distributor",
        "retailer_id":   "Retailer",
        "sku_name":      "Products",
        "reply_content": "Retailer Message",
    })

    st.dataframe(
        feed[["Ref ID", "Distributor", "Retailer", "Products",
              "Promised Date", "Retailer Message", "Received At"]],
        width="stretch",
        hide_index=True,
        height=min(56 + len(feed) * 42, 400),
    )


@st.fragment(run_every=5)
def render_live_data(cfg):
    # ── Dates ──────────────────────────────────────────────────────────────
    today          = datetime.now(IST)
    target_display = (today - timedelta(days=30)).strftime("%d/%m/%Y")
    
    st.caption(
        f"Target Date: **{target_display}** (T−30)  ·  "
        f"System Time: **{today.strftime('%d %b %Y, %H:%M:%S')} IST**"
    )

    # ── Load Data ──────────────────────────────────────────────────────────
    tdf, full_df = load_dataframe()

    if tdf.empty:
        st.info(
            f"No transactions found for target date **{target_display}**."
        )
        render_incoming_feed(full_df)
        return

    # ── Metrics ─────────────────────────────────────────────────────────────
    render_metrics(tdf)
    st.divider()

    # ── Distributor Selector ────────────────────────────────────────────────
    dids        = sorted(tdf["distributor_id"].unique())
    cfg_selected = cfg.get("selected_distributors", [])

    st.markdown("**Select Distributors for Dispatch**")
    ncols   = min(len(dids), 6)
    cols    = st.columns(ncols)
    selected_dists: list[str] = []

    for i, d in enumerate(dids):
        dist_tdf   = tdf[tdf["distributor_id"] == d]
        total      = dist_tdf.shape[0]
        sent_count = int(dist_tdf["mail_status"].fillna(False).sum())
        fully_sent = sent_count == total
        key        = f"bulk_sel_{d}"

        if key not in st.session_state:
            st.session_state[key] = d in cfg_selected

        col = cols[i % ncols]
        if fully_sent:
            col.checkbox(
                f"{d} ✓ ({sent_count}/{total})",
                value=True, disabled=True,
                key=f"_disp_{d}",
            )
        else:
            if col.checkbox(
                f"{d} ({sent_count}/{total})",
                value=st.session_state[key],
                key=key,
                on_change=cb_update_distributors,
            ):
                selected_dists.append(d)

    st.markdown("")
    if st.button(
        "Dispatch Reminders to Selected Distributors",
        type="primary",
        use_container_width=True,
    ):
        handle_dispatch(selected_dists, tdf)

    st.divider()

    # ── Per-Distributor Tabs ────────────────────────────────────────────────
    tabs = st.tabs([f"Distributor {d}" for d in dids])
    for i, d in enumerate(dids):
        with tabs[i]:
            render_distributor_table(tdf[tdf["distributor_id"] == d])

    # ── Incoming Feed ───────────────────────────────────────────────────────
    render_incoming_feed(full_df)


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    st.set_page_config(
        page_title="Agent Dispatch Terminal",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_styles()

    cfg = load_json_safely(CONFIG_FILE)
    render_sidebar(cfg)

    # ── Header ─────────────────────────────────────────────────────────────
    hcol, bcol = st.columns([7, 1])
    with hcol:
        st.markdown("## Agent Dispatch Terminal")
    with bcol:
        st.markdown(
            '<div style="margin-top:12px;text-align:right;">'
            '<div class="live-badge"><div class="live-dot"></div>Live</div>'
            '</div>',
            unsafe_allow_html=True,
        )

    # Render all changing data inside fragment
    render_live_data(cfg)

    # ── Footer ──────────────────────────────────────────────────────────────
    footer_html = """
    <div style="text-align: right; margin-top: 1.5rem; padding-right: 2.5rem;">
        <span style="font-family: 'Inter', system-ui, sans-serif; font-size: 0.7rem; opacity: 0.6;" id="footer-clock">
            Auto-refreshing smoothly &middot; --:--:-- IST
        </span>
    </div>
    <script>
        function tick(){
            var n=new Date();
            var ist=new Date(n.getTime()+(n.getTimezoneOffset()*60000)+(5.5*3600000));
            var h=ist.getHours().toString().padStart(2,'0');
            var m=ist.getMinutes().toString().padStart(2,'0');
            var s=ist.getSeconds().toString().padStart(2,'0');
            var el = document.getElementById('footer-clock');
            if(el) el.innerHTML = 'Auto-refreshing smoothly &middot; '+h+':'+m+':'+s+' IST';
        }
        setInterval(tick,1000); tick();
    </script>
    """
    components.html(footer_html, height=50)


if __name__ == "__main__":
    main()
