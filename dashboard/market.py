"""Kursquellen und Währungsumrechnung. Alle zurückgegebenen Preise sind EUR."""
from datetime import datetime, timezone
import re

import pandas as pd
import requests
from bs4 import BeautifulSoup
import streamlit as st
import yfinance as yf

ESG_URL = "https://www.scheideanstalt.de/aktuelle-ankaufskurse/kursuebersicht/"
METALS = {
    "XAU": ("Gold", "GC=F"), "XAG": ("Silber", "SI=F"),
    "XPT": ("Platin", "PL=F"), "XPD": ("Palladium", "PA=F"),
}
TROY_OUNCE_GRAMS = 31.1034768
RANGES = {
    "1T": ("5d", "5m"), "1W": ("1mo", "30m"),
    "1M": ("1mo", "1d"), "1J": ("1y", "1d"), "Max": ("max", "1d"),
}
PRICE_RE = re.compile(r"(\d[\d.\s]*,\d+)\s*€\s*/\s*(kg|g)\b", re.I)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def parse_esg(html):
    """Liest die vier Übersichtsabschnitte; kg-Angaben werden in g umgerechnet."""
    soup = BeautifulSoup(html, "html.parser")
    result = {}
    names = {name.casefold(): symbol for symbol, (name, _) in METALS.items()}
    for heading in soup.find_all(re.compile(r"^h[1-6]$")):
        name = heading.get_text(" ", strip=True).casefold()
        if name not in names:
            continue
        parts = []
        for element in heading.next_elements:
            if getattr(element, "name", None) in ("h1", "h2", "h3", "h4", "h5", "h6"):
                break
            if isinstance(element, str):
                parts.append(str(element))
        section = " ".join(parts)
        prices = {}
        for label, pattern in (("bank", r"Bank(?:ankauf)?preis"), ("melt", r"Schmelz(?:ankauf)?preis")):
            match = re.search(pattern + r"[^€]{0,80}?" + PRICE_RE.pattern, section, re.I)
            if match:
                amount = float(re.sub(r"[.\s]", "", match.group(1)).replace(",", "."))
                if match.group(2).lower() == "kg":
                    amount /= 1000
                if amount > 0:
                    prices[label] = amount
        if "bank" in prices and "melt" in prices:
            result[names[name]] = prices
    return result


@st.cache_data(ttl=900, show_spinner=False)
def fetch_esg():
    try:
        response = requests.get(ESG_URL, headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceDashboard/1.0)"}, timeout=15)
        response.raise_for_status()
        parsed = parse_esg(response.text)
        if not parsed:
            return {}, None
        return parsed, utc_now()
    except (requests.RequestException, ValueError):
        return {}, None


@st.cache_data(ttl=300, show_spinner=False)
def yahoo_history(symbol, period, interval):
    if not symbol:
        return pd.Series(dtype=float), ""
    try:
        ticker = yf.Ticker(symbol)
        frame = ticker.history(period=period, interval=interval, auto_adjust=False,
                               actions=False, timeout=12, raise_errors=True)
        if frame.empty or "Close" not in frame:
            return pd.Series(dtype=float), ""
        currency = str(ticker.get_history_metadata().get("currency", "")).upper()
        series = pd.to_numeric(frame["Close"], errors="coerce").dropna()
        series = series[series > 0]
        if series.index.tz is None:
            series.index = series.index.tz_localize("UTC")
        else:
            series.index = series.index.tz_convert("UTC")
        return series.sort_index(), currency
    except Exception:
        return pd.Series(dtype=float), ""


def eur_history(asset, selected):
    period, interval = RANGES[selected]
    series, currency = yahoo_history(asset["yahoo_symbol"], period, interval)
    if series.empty:
        return series
    if asset["kind"] != "metal":
        # Keine stillschweigende Umdeutung anderer Währungen.
        return series if currency == "EUR" else pd.Series(dtype=float)
    if currency != "USD":
        return pd.Series(dtype=float)
    fx, _ = yahoo_history("EURUSD=X", period, interval)
    if fx.empty:
        return pd.Series(dtype=float)
    if interval == "1d":
        # Tageskurse nach UTC-Kalendertag zuordnen.
        fx_daily = pd.Series(fx.values, index=fx.index.normalize()).groupby(level=0).last()
        rates = pd.Series(fx_daily.reindex(series.index.normalize()).values, index=series.index)
    else:
        rates = fx.reindex(fx.index.union(series.index)).sort_index().ffill(
            limit=3
        ).reindex(series.index)
        # Keine weit zurückliegenden Wechselkurse über Wochenenden verwenden.
        fx_times = pd.Series(fx.index, index=fx.index)
        last_fx_time = fx_times.reindex(fx_times.index.union(series.index)).sort_index().ffill().reindex(series.index)
        rates = rates.where((series.index.to_series() - last_fx_time) <= pd.Timedelta(hours=2))
    return (series / rates / TROY_OUNCE_GRAMS).replace([float("inf"), -float("inf")], float("nan")).dropna()


def chart_history(asset, selected):
    series = eur_history(asset, selected)
    if selected == "1T" and not series.empty:
        # Letzte verfügbare Handelssitzung, bei geschlossener Börse der letzte Handelstag.
        day = series.index[-1].tz_convert("Europe/Berlin").date()
        series = series[series.index.tz_convert("Europe/Berlin").date == day]
    if selected == "1W" and not series.empty:
        if asset["kind"] == "crypto":
            series = series[series.index >= series.index[-1] - pd.Timedelta(days=7)]
        else:
            days = series.index.tz_convert("Europe/Berlin").date
            last_days = sorted(set(days))[-5:]
            series = series[[day in last_days for day in days]]
    return series


def yahoo_quote(asset):
    # Die letzten beiden Tages-Schlusswerte, inklusive eines ggf. laufenden Tages.
    series, currency = yahoo_history(asset["yahoo_symbol"], "5d", "1d")
    if asset["kind"] == "metal":
        series = _daily_metal(asset)
    elif currency != "EUR":
        return None
    if series.empty:
        return None
    price = float(series.iloc[-1])
    change = (price / float(series.iloc[-2]) - 1) * 100 if len(series) > 1 else None
    return {"price": price, "change_pct": change, "observed_at": series.index[-1].isoformat()}


def _daily_metal(asset):
    series, currency = yahoo_history(asset["yahoo_symbol"], "5d", "1d")
    fx, _ = yahoo_history("EURUSD=X", "5d", "1d")
    if series.empty or fx.empty or currency != "USD":
        return pd.Series(dtype=float)
    daily_fx = pd.Series(fx.values, index=fx.index.normalize()).groupby(level=0).last()
    rates = pd.Series(daily_fx.reindex(series.index.normalize()).values, index=series.index)
    return (series / rates / TROY_OUNCE_GRAMS).dropna()
