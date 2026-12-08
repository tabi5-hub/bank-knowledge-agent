import pytest

from northwind_agent.config import Settings
from northwind_agent.ingest import ingest
from northwind_agent.store import open_client


@pytest.fixture(scope="session")
def settings(tmp_path_factory):
    # A throwaway index, so tests never touch or lock data/qdrant.
    return Settings(_env_file=None, qdrant_path=tmp_path_factory.mktemp("qdrant"))


@pytest.fixture(scope="session")
def client(settings):
    client = open_client(settings)
    ingest(client, settings)
    yield client
    client.close()
