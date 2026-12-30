"""Verknüpft Live-Kurse mit dauerhaft gespeicherten Ersatzwerten."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from dashboard import db, market


def _persist(asset, source, quote):
    try:
        db.persist_quote(asset["id"], source, quote["observed_at"], quote["price"],
                         quote.get("change_pct"), quote.get("melt_price"))
        return True
    except Exception:
        return False


def _stored(row, source):
    if not row:
        return None
    return {**row, "price": float(row["price"]), "source": source, "stale": True}


def current_quote(asset):
    """Ergebnis und Hinweis, falls das Speichern eines Live-Kurses scheitert."""
    if asset["kind"] == "metal":
        esg, fetched_at = market.fetch_esg()
        values = esg.get(asset["symbol"])
        if values and fetched_at:
            quote = {"price": values["bank"], "melt_price": values["melt"],
                     "observed_at": fetched_at, "change_pct": None}
            # Vergleich mit dem letzten gespeicherten ESG-Abruf vor heute.
            midnight = datetime.now(ZoneInfo("Europe/Berlin")).replace(
                hour=0, minute=0, second=0, microsecond=0).isoformat()
            try:
                previous = db.last_quote(asset["id"], "esg", before=midnight)
                if previous:
                    quote["change_pct"] = (quote["price"] / float(previous["price"]) - 1) * 100
            except Exception:
                pass
            saved = _persist(asset, "esg", quote)
            return {**quote, "source": "esg", "stale": False}, not saved
        stored = _stored(db.last_quote(asset["id"], "esg"), "esg")
        if stored:
            return stored, False
        # Ohne jemals gespeicherten ESG-Kurs nur den klar markierten Futures-Kurs zeigen.
        yahoo = market.yahoo_quote(asset)
        if yahoo:
            saved = _persist(asset, "yahoo", yahoo)
            return {**yahoo, "source": "yahoo", "stale": False}, not saved
        return _stored(db.last_quote(asset["id"], "yahoo"), "yahoo"), False

    yahoo = market.yahoo_quote(asset)
    if yahoo:
        saved = _persist(asset, "yahoo", yahoo)
        return {**yahoo, "source": "yahoo", "stale": False}, not saved
    if asset.get("manual_price") and asset.get("manual_updated_at"):
        return {"price": float(asset["manual_price"]), "change_pct": asset.get("manual_change"),
                "observed_at": asset["manual_updated_at"], "source": "manual", "stale": True}, False
    return _stored(db.last_quote(asset["id"], "yahoo"), "yahoo"), False


def stored_history(asset_id, source, selected):
    rows = db.quote_history(asset_id, source)
    if not rows:
        return pd.Series(dtype=float)
    frame = pd.DataFrame(rows)
    times = pd.to_datetime(frame["observed_at"], utc=True, format="mixed")
    series = pd.Series(pd.to_numeric(frame["price"]).values, index=times).sort_index()
    now = pd.Timestamp.now(tz="UTC")
    offsets = {"1T": pd.Timedelta(days=1), "1W": pd.Timedelta(days=7),
               "1M": pd.DateOffset(months=1), "1J": pd.DateOffset(years=1)}
    if selected in offsets:
        series = series[series.index >= now - offsets[selected]]
    return series
