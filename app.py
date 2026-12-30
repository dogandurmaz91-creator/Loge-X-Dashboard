"""Startpunkt für das Finanz- und Reselling-Dashboard."""
import streamlit as st
from dashboard import db, ui

st.set_page_config(page_title="Finanz Dashboard", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(ui.CSS, unsafe_allow_html=True)

try:
    missing = [key for key in ("SUPABASE_URL", "SUPABASE_KEY", "ADMIN_PASSWORD")
               if not str(st.secrets.get(key, "")).strip()]
except Exception:
    missing = ["SUPABASE_URL", "SUPABASE_KEY", "ADMIN_PASSWORD"]
if missing:
    st.error("Bitte die Supabase-Zugangsdaten und das Admin-Passwort in Streamlit Secrets eintragen.")
    st.stop()

with st.sidebar:
    st.markdown("### Einstellungen")
admin = ui.admin_login()
if st.sidebar.button("Ansicht aktualisieren"):
    st.rerun()

if admin and st.sidebar.button("Kurs-Caches leeren"):
    # Nur die Kurs-Caches dieser Anwendung invalidieren.
    from dashboard import market
    market.fetch_esg.clear()
    market.yahoo_history.clear()
    db.persist_quote.clear()
    st.rerun()

if admin:
    try:
        ui.admin_panel(db.sectors(), db.assets())
    except Exception:
        st.sidebar.error("Datenbank für die Verwaltung nicht erreichbar.")

st.markdown('<div class="eyebrow">MARKTÜBERSICHT · EUR</div>', unsafe_allow_html=True)
st.title("Finanz Dashboard")
st.caption("Aktien, Krypto und Edelmetalle · Kurse und Quellen auf einen Blick")
if message := st.session_state.pop("flash", None):
    st.success(message)


@st.fragment(run_every="5m")
def market_view():
    try:
        sectors = db.sectors()
        assets = db.assets()
    except Exception:
        st.error("Datenbank nicht erreichbar. Bitte Supabase-Konfiguration und SQL-Skript prüfen.")
        return
    ui.render_dashboard(sectors, assets)


market_view()
st.caption("Kurse können verzögert sein. Keine Anlageberatung. ESG ist hier die Scheideanstalt.")
