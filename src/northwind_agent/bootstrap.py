"""Build the search index when the app starts without one, as on a fresh public host."""

from northwind_agent.config import Settings
from northwind_agent.ingest import ingest
from northwind_agent.store import COLLECTION, open_client


def ensure_index(settings: Settings) -> bool:
    """True if the index was built now, False if one already existed."""
    client = open_client(settings)
    try:
        if client.collection_exists(COLLECTION) and client.count(COLLECTION).count > 0:
            return False
        ingest(client, settings)
        return True
    finally:
        client.close()
