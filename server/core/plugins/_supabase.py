
from supabase import Client, create_client
from supabase.lib.client_options import SyncClientOptions

from core.settings import SETTINGS


def get_supabase_admin() -> Client:
    """
    Privileged client.
    Never use this client for user login or session management.
    """
    return create_client(
        SETTINGS.SB_URL,
        SETTINGS.SB_KEY
    )

def get_supabase_auth() -> Client:
    return create_client(
        SETTINGS.SB_URL,
        SETTINGS.SB_PB,
        options=SyncClientOptions(
            auto_refresh_token=False,
            persist_session=False,
        ),
    )

def get_supabase_for_user(access_token: str) -> Client:
    """
    Fresh client authenticated as the requesting user.
    """
    client = create_client(
        SETTINGS.SB_URL,
        SETTINGS.SB_PB
    )

    client.postgrest.auth(access_token)
    return client


def get_supabase_guest() -> Client:
    """
    Anonymous client.
    """
    return create_client(
        SETTINGS.SB_URL,
        SETTINGS.SB_PB
    )
