"""Server-side Supabase client for the Streamlit application."""
import os

import streamlit as st
from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv()


def _setting(name: str) -> str | None:
    """Read a server setting from the environment or Streamlit secrets."""
    value = os.getenv(name)
    if value:
        return value
    try:
        secret = st.secrets.get(name)
        return str(secret) if secret else None
    except Exception:
        return None


def get_supabase_client() -> Client:
    """Return a server-side admin client for this manager-only application.

    The service key is read only from the server environment and is never sent
    to the browser. The existing schema enables RLS without anon policies, so
    the anon key cannot perform the  manager CRUD operations.
    """
    url = _setting("SUPABASE_URL")
    service_key = _setting("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not service_key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the server environment or Streamlit secrets.")
    return create_client(url, service_key)

