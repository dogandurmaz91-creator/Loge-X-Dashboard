"""Serverseitiger Supabase-Zugriff. Schlüssel verlassen den Server nicht."""
import streamlit as st
from supabase import create_client


@st.cache_resource
def client():
    return create_client(str(st.secrets["SUPABASE_URL"]), str(st.secrets["SUPABASE_KEY"]))


def sectors():
    return client().table("sectors").select("*").order("name").execute().data


def assets():
    return client().table("assets").select("*").order("name").execute().data


def save_quote(asset_id, source, observed_at, price, change=None, melt=None):
    row = {
        "asset_id": asset_id, "source": source, "observed_at": observed_at,
        "price": float(price), "change_pct": None if change is None else float(change),
        "melt_price": None if melt is None else float(melt),
    }
    client().table("quotes").upsert(
        row, on_conflict="asset_id,source,observed_at", ignore_duplicates=False
    ).execute()


def last_quote(asset_id, source, before=None):
    q = (client().table("quotes").select("*").eq("asset_id", asset_id)
         .eq("source", source))
    if before:
        q = q.lt("observed_at", before)
    rows = q.order("observed_at", desc=True).limit(1).execute().data
    return rows[0] if rows else None


def manual_history(asset_id):
    return (client().table("quotes").select("observed_at,price")
            .eq("asset_id", asset_id).eq("source", "manual")
            .order("observed_at").limit(10000).execute().data)


def insert_sector(name):
    client().table("sectors").insert({"name": name}).execute()


def delete_sector(sector_id):
    client().table("sectors").delete().eq("id", sector_id).execute()


def save_asset(data, asset_id=None):
    if asset_id:
        client().table("assets").update(data).eq("id", asset_id).execute()
    else:
        client().table("assets").insert(data).execute()


def delete_asset(asset_id):
    client().table("assets").delete().eq("id", asset_id).execute()

@st.cache_data(ttl=300, show_spinner=False)
def persist_quote(asset_id, source, observed_at, price, change=None, melt=None):
    save_quote(asset_id, source, observed_at, price, change, melt)
    return True


def quote_history(asset_id, source):
    return (client().table("quotes").select("observed_at,price")
            .eq("asset_id", asset_id).eq("source", source)
            .order("observed_at", desc=True).limit(10000).execute().data)
