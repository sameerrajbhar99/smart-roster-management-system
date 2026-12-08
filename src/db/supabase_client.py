"""Server-side Supabase client for the Streamlit application."""
import os

from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv()


def get_supabase_client() -> Client:
    """Return a server-side admin client for this manager-only application.

    The service key is read only from the server environment and is never sent
    to the browser. The existing schema enables RLS without anon policies, so
    the anon key cannot perform the  manager CRUD operations.
    """
    url = os.getenv("SUPABASE_URL")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not service_key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the server environment.")
    return create_client(url, service_key)
