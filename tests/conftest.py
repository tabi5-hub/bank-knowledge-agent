import pytest

from northwind_agent.config import Settings
from northwind_agent.ingest import ingest
from northwind_agent.store import open_client


@pytest.fixture(scope="session")
def settings(tmp_path_factory):
    # A throwaway index, so tests never touch or lock data/qdrant.
    # Empty Langfuse keys, so no test can send a trace even if the shell has keys set.
    return Settings(
        _env_file=None,
        qdrant_path=tmp_path_factory.mktemp("qdrant"),
        langfuse_public_key="",
        langfuse_secret_key="",
    )


@pytest.fixture(scope="session")
def client(settings):
    client = open_client(settings)
    ingest(client, settings)
    yield client
    client.close()
