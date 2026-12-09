from northwind_agent import bootstrap
from northwind_agent.config import Settings
from northwind_agent.store import COLLECTION, open_client


def test_the_index_is_built_once_from_the_documents(tmp_path):
    settings = Settings(_env_file=None, qdrant_path=tmp_path / "qdrant")

    assert bootstrap.ensure_index(settings) is True
    assert bootstrap.ensure_index(settings) is False

    client = open_client(settings)
    try:
        assert client.count(COLLECTION).count == 121
    finally:
        client.close()
