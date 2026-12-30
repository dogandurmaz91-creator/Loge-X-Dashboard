"""Darstellung und geschützte Verwaltungsformulare."""
import hmac
import html
import re
import time
from zoneinfo import ZoneInfo
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard import db, market, service

CSS = """
<style>
[data-testid="stAppViewContainer"] {background: #0E1117; color: #E6EDF3}
[data-testid="stSidebar"] {background: #161B22}
.block-container {max-width: 1440px; padding-top: 2rem; padding-bottom: 3rem}
[class*="st-key-card_"] {
  background: #161B22; border: 1px solid #30363D !important;
  border-radius: 18px !important; padding: 1rem !important;
  box-shadow: 0 6px 20px #00000020;
}
.asset-head {display:flex; align-items:center; justify-content:space-between; gap:8px}
.asset-name {font-size:1.13rem; font-weight:650; color:#E6EDF3; overflow-wrap:anywhere}
.asset-symbol {font-size:.77rem; color:#8B949E; letter-spacing:.08em}
.asset-price {font-size:clamp(1.55rem, 3.5vw, 2.25rem); font-weight:700; letter-spacing:-.04em}
.badge {border-radius:20px; padding:4px 10px; font-size:.8rem; font-weight:650; white-space:nowrap}
.up {background:#123d32; color:#56d6a0} .down {background:#482529; color:#ff8585}
.neutral {background:#252d38; color:#aab5c2}
.source {color:#8B949E; font-size:.78rem; line-height:1.5}
.eyebrow {color:#58A6FF; font-size:.72rem; font-weight:700; letter-spacing:.16em}
[data-testid="stRadio"] > div {gap:.4rem; flex-wrap:wrap}
[data-testid="stRadio"] label {border:1px solid #30363D; border-radius:8px; padding:3px 8px}
@media (max-width: 700px) {
  .block-container {padding: 1.1rem .75rem 2rem}
  [data-testid="stHorizontalBlock"] {flex-wrap:wrap}
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
    width:100% !important; flex:1 1 100% !important; min-width:0 !important
  }
  [class*="st-key-card_"] {padding:.75rem !important}
}
</style>
"""


def money(value):
    # Bis zu 4 Nachkommastellen für kleine Coin-/Metallpreise.
    digits = 8 if abs(value) < 0.01 else 4 if abs(value) < 10 else 2
    return f"{value:,.{digits}f}".translate(str.maketrans({",": ".", ".": ","})) + " €"


def format_time(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
            ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
    except (ValueError, TypeError):
        return "unbekannt"


def badge(change):
    if change is None:
        return '<span class="badge neutral">n. v.</span>'
    change = float(change)
    css = "up" if change > 0 else "down" if change < 0 else "neutral"
    value = f"{change:+.2f}".replace(".", ",")
    return f'<span class="badge {css}">{value} %</span>'


def plot(series, key, change, unit):
    color = "#3FB950" if change is None or float(change) >= 0 else "#F85149"
    fig = go.Figure(go.Scatter(
        x=series.index, y=series.values, mode="lines" if len(series) > 1 else "markers",
        line={"color": color, "width": 2.3}, fill="tozeroy", fillcolor=(
            "rgba(63,185,80,0.09)" if color == "#3FB950" else "rgba(248,81,73,0.09)"),
        hovertemplate="%{x|%d.%m.%Y %H:%M}<br>%{y:,.4f} €" + unit + "<extra></extra>"
    ))
    low, high = float(series.min()), float(series.max())
    pad = max((high - low) * .12, high * .002, .000001)
    fig.update_layout(
        height=190, margin=dict(l=3, r=3, t=6, b=24),
        paper_bgcolor="#161B22", plot_bgcolor="#161B22",
        font=dict(color="#8B949E", size=10), showlegend=False,
        xaxis=dict(showgrid=False, zeroline=False, fixedrange=False),
        yaxis=dict(showgrid=False, zeroline=False, range=[low-pad, high+pad], fixedrange=False),
        hovermode="x unified", dragmode="zoom",
    )
    fig.update_xaxes(showspikes=True, spikemode="across", spikecolor="#8B949E")
    st.plotly_chart(fig, use_container_width=True, key=key, config={
        "displayModeBar": False, "responsive": True, "scrollZoom": False})


def card(asset):
    aid = asset["id"]
    metal = asset["kind"] == "metal"
    with st.container(border=True, key="card_" + aid):
        try:
            quote, save_failed = service.current_quote(asset)
        except Exception:
            quote, save_failed = None, False
            st.warning("Kursdatenbank derzeit nicht erreichbar.")
        name, symbol = html.escape(asset["name"]), html.escape(asset["symbol"])
        st.markdown(f'<div class="asset-head"><div><div class="asset-name">{name}</div>'
                    f'<div class="asset-symbol">{symbol}</div></div>'
                    f'{badge(quote.get("change_pct") if quote else None)}</div>',
                    unsafe_allow_html=True)
        if quote:
            unit = " / g" if metal else ""
            st.markdown(f'<div class="asset-price">{money(quote["price"])}{unit}</div>',
                        unsafe_allow_html=True)
            source = {"esg": "ESG Bankankauf", "yahoo": "Yahoo Finance",
                      "manual": "Manueller Kurs"}.get(quote["source"], "")
            if metal and quote["source"] == "yahoo":
                source = "Yahoo Futures, umgerechnet"
            status = " · gespeicherter Ersatzwert" if quote.get("stale") else ""
            st.markdown(f'<div class="source">{source} · {format_time(quote["observed_at"])}{status}</div>',
                        unsafe_allow_html=True)
            if metal and quote.get("melt_price"):
                st.caption("ESG Schmelzpreis · " + money(float(quote["melt_price"])) + " / g")
        else:
            st.markdown('<div class="asset-price">—</div>', unsafe_allow_html=True)
            st.caption("Zurzeit kein EUR-Kurs verfügbar.")
        if save_failed:
            st.warning("Live-Kurs konnte nicht dauerhaft gespeichert werden.")
        selected = st.radio("Zeitraum", list(market.RANGES), horizontal=True,
                            label_visibility="collapsed", key="range_" + aid)
        series = market.chart_history(asset, selected)
        stored_chart = False
        if series.empty and quote and quote["source"] in ("manual", "yahoo", "esg"):
            try:
                series = service.stored_history(aid, quote["source"], selected)
                stored_chart = not series.empty
            except Exception:
                series = pd.Series(dtype=float)
        if not series.empty:
            plot(series, "plot_" + aid, quote.get("change_pct") if quote else None,
                 " / g" if metal else "")
            if stored_chart:
                st.caption("Chart: gespeicherte Kurswerte.")
            elif metal:
                st.caption("Chart: Yahoo Futures, umgerechnet in EUR/g.")
        else:
            st.caption("Für diesen Zeitraum liegen keine Kursdaten vor.")


def grid(items):
    for i in range(0, len(items), 2):
        cols = st.columns(2, gap="medium")
        for col, asset in zip(cols, items[i:i+2]):
            with col:
                card(asset)


def render_dashboard(sectors, assets):
    tabs = st.tabs(["Aktien", "Krypto", "Edelmetalle"], on_change="rerun")
    if tabs[0].open:
        with tabs[0]:
            names = {s["id"]: s["name"] for s in sectors}
            selected = st.selectbox("Sektor", [None] + list(names),
                                    format_func=lambda x: "Alle Sektoren" if x is None else names[x])
            stocks = [a for a in assets if a["kind"] == "stock" and
                      (selected is None or a["sector_id"] == selected)]
            if not stocks:
                st.info("Keine Aktien in diesem Sektor.")
            for sector in sectors:
                group = [a for a in stocks if a["sector_id"] == sector["id"]]
                if group:
                    st.subheader(sector["name"])
                    grid(group)
    for tab, kind, title in ((tabs[1], "crypto", "Kryptowährungen"),
                             (tabs[2], "metal", "Edelmetalle & ESG")):
        if tab.open:
            with tab:
                st.subheader(title)
                items = [a for a in assets if a["kind"] == kind]
                if items:
                    grid(items)
                else:
                    st.info("Noch keine Assets vorhanden.")


def admin_login():
    now = time.time()
    if st.session_state.get("admin_until", 0) > now:
        st.sidebar.success("Admin-Modus aktiv")
        if st.sidebar.button("Abmelden"):
            st.session_state.pop("admin_until", None)
            st.rerun()
        return True
    st.session_state.pop("admin_until", None)
    with st.sidebar.form("login", clear_on_submit=True):
        password = st.text_input("Admin-Passwort", type="password")
        submit = st.form_submit_button("Anmelden")
    if submit:
        if now < st.session_state.get("login_locked_until", 0):
            st.sidebar.error("Bitte kurz warten und erneut versuchen.")
        elif hmac.compare_digest(password.encode(), str(st.secrets["ADMIN_PASSWORD"]).encode()):
            st.session_state["admin_until"] = now + 1800
            st.session_state["login_failures"] = 0
            st.rerun()
        else:
            failures = st.session_state.get("login_failures", 0) + 1
            st.session_state["login_failures"] = failures
            if failures >= 5:
                st.session_state["login_locked_until"] = now + 60
                st.session_state["login_failures"] = 0
            st.sidebar.error("Passwort falsch.")
    return False


def write_action(action):
    # Jeder Schreibvorgang wird auch serverseitig auf die gültige Sitzung geprüft.
    if st.session_state.get("admin_until", 0) <= time.time():
        st.error("Admin-Sitzung abgelaufen.")
        return
    try:
        action()
    except Exception:
        st.error("Speichern fehlgeschlagen. Prüfe Eingaben, Verknüpfungen und Datenbankzugriff.")
        return
    st.session_state["flash"] = "Änderung gespeichert."
    st.rerun()


def admin_panel(sectors, assets):
    with st.sidebar.expander("Verwaltung", expanded=True):
        st.caption("Sektoren mit zugeordneten Aktien können erst nach deren Entfernung gelöscht werden.")
        with st.form("new_sector", clear_on_submit=True):
            name = st.text_input("Neuer Sektor", max_chars=80)
            add = st.form_submit_button("Sektor anlegen")
        if add:
            if name.strip():
                write_action(lambda: db.insert_sector(name.strip()))
            else:
                st.warning("Bitte einen Namen eingeben.")
        if sectors:
            sid = st.selectbox("Sektor löschen", [s["id"] for s in sectors],
                               format_func=lambda x: next(s["name"] for s in sectors if s["id"] == x))
            if st.button("Ausgewählten Sektor löschen"):
                if any(a.get("sector_id") == sid for a in assets):
                    st.warning("Sektor enthält noch Aktien.")
                else:
                    write_action(lambda: db.delete_sector(sid))
        st.divider()
        by_id = {a["id"]: a for a in assets}
        target = st.selectbox("Asset bearbeiten oder hinzufügen", ["Neu"] + list(by_id),
                              format_func=lambda x: "Neu" if x == "Neu" else
                              f'{by_id[x]["name"]} ({by_id[x]["symbol"]})')
        old = by_id.get(target, {})
        kinds = ["stock", "crypto", "metal"]
        kind = st.selectbox("Typ", kinds, index=kinds.index(old.get("kind", "stock")),
                            format_func=lambda x: {"stock":"Aktie","crypto":"Krypto","metal":"Edelmetall"}[x],
                            disabled=bool(old))
        # Außerhalb des Formulars, damit die Felder sofort zum Typ passen.
        metal_symbol = None
        if kind == "metal":
            symbols = list(market.METALS)
            default = symbols.index(old["symbol"]) if old else 0
            metal_symbol = st.selectbox("Metall", symbols, index=default, disabled=bool(old),
                                        format_func=lambda x: market.METALS[x][0] + " · " + x)
        sector_id = None
        if kind == "stock":
            if not sectors:
                st.warning("Bitte zuerst einen Sektor anlegen.")
                return
            ids = [s["id"] for s in sectors]
            names = {s["id"]: s["name"] for s in sectors}
            sector_id = st.selectbox("Aktiensektor", ids,
                index=ids.index(old["sector_id"]) if old.get("sector_id") in ids else 0,
                format_func=names.get)
        with st.form("asset_form_" + target + "_" + kind + str(metal_symbol)):
            if kind == "metal":
                asset_name, ticker = market.METALS[metal_symbol]
                symbol = metal_symbol
            else:
                asset_name = st.text_input("Name", value=old.get("name", ""), max_chars=100)
                symbol = st.text_input("Kürzel", value=old.get("symbol", ""), max_chars=30).strip().upper()
                ticker = st.text_input("Yahoo-Ticker (optional)", value=old.get("yahoo_symbol") or "",
                                       max_chars=40, placeholder="SAP.DE oder BTC-EUR").strip().upper()
            manual = 0.0
            change = 0.0
            use_change = False
            if kind != "metal":
                manual = st.number_input("Manueller EUR-Kurs (0 = aus)", min_value=0.0,
                    value=float(old.get("manual_price") or 0), format="%.8f")
                use_change = st.checkbox("Manuelle Veränderung angeben", value=old.get("manual_change") is not None)
                change = st.number_input("Veränderung in %", value=float(old.get("manual_change") or 0))
            save = st.form_submit_button("Asset speichern")
        if save:
            if not asset_name.strip() or not symbol or (ticker and not re.fullmatch(r"[A-Z0-9.^=\-]+", ticker)):
                st.warning("Name, Kürzel und gegebenenfalls Yahoo-Ticker prüfen.")
            elif kind == "crypto" and ticker and not ticker.endswith("-EUR"):
                st.warning("Krypto-Ticker müssen auf -EUR enden.")
            elif kind == "stock" and ticker and not ticker.endswith((".DE", ".F", ".HM", ".AS", ".PA", ".MI", ".MC", ".BR", ".VI", ".SW", ".HE", ".LS", ".IR")):
                st.warning("Bitte einen europäischen Börsenticker verwenden oder das Feld leer lassen.")
            else:
                data = dict(kind=kind, name=asset_name.strip(), symbol=symbol,
                            yahoo_symbol=ticker or None, sector_id=sector_id,
                            manual_price=manual if manual > 0 else None,
                            manual_change=change if manual > 0 and use_change else None)
                write_action(lambda: db.save_asset(data, old.get("id")))
        if old:
            confirm = st.checkbox("Löschen einschließlich Kursverlauf bestätigen", key="confirm_" + target)
            if st.button("Asset löschen", disabled=not confirm):
                write_action(lambda: db.delete_asset(target))
