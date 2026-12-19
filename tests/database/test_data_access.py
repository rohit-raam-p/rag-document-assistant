"""Database retrieval adapter tests."""

import pytest

from uuid import uuid4

from database import data_access


def test_fetch_all_sets_ivfflat_probes_before_retrieval(monkeypatch):
    executed = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, params):
            executed.append((sql, params))

        def fetchall(self):
            return []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return Cursor()

    monkeypatch.setattr(data_access, "_get_conn", lambda: Connection())

    assert (
        data_access._fetch_all(
            "SELECT similarity FROM public.match_document_chunks(%s)",
            ("query-vector",),
            ivfflat_probes=100,
        )
        == []
    )
    assert executed == [
        ("SELECT set_config('ivfflat.probes', %s, true)", ("100",)),
        ("SELECT similarity FROM public.match_document_chunks(%s)", ("query-vector",)),
    ]


def _embedded_chunk(document_id, chunk_index):
    return {
        "document_id": document_id,
        "content": f"chunk {chunk_index}",
        "page_number": 1,
        "chunk_index": chunk_index,
        "embedding": [0.1] * data_access.EMBEDDING_DIMENSION,
        "embedding_model": data_access.EMBEDDING_MODEL_ID,
    }


def test_store_chunks_writes_the_batch_on_one_connection(monkeypatch):
    class Cursor:
        def __init__(self):
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, params):
            self.calls.append((sql, params))

    class Connection:
        def __init__(self):
            self.cursor_instance = Cursor()
            self.committed = False
            self.rolled_back = False

        def __enter__(self):
            return self

        def __exit__(self, exc_type, *_args):
            self.committed = exc_type is None
            self.rolled_back = exc_type is not None
            return False

        def cursor(self):
            return self.cursor_instance

    connection = Connection()
    monkeypatch.setattr(data_access, "HASpsycopg", True)
    monkeypatch.setattr(data_access, "_get_conn", lambda: connection)

    data_access.store_chunks([_embedded_chunk(uuid4(), 0), _embedded_chunk(uuid4(), 1)])

    assert len(connection.cursor_instance.calls) == 2
    assert connection.committed
    assert not connection.rolled_back


def test_store_chunks_rolls_back_when_a_later_insert_fails(monkeypatch):
    class Cursor:
        def __init__(self):
            self.calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _sql, _params):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("insert failed")

    class Connection:
        def __init__(self):
            self.cursor_instance = Cursor()
            self.committed = False
            self.rolled_back = False

        def __enter__(self):
            return self

        def __exit__(self, exc_type, *_args):
            self.committed = exc_type is None
            self.rolled_back = exc_type is not None
            return False

        def cursor(self):
            return self.cursor_instance

    connection = Connection()
    monkeypatch.setattr(data_access, "HASpsycopg", True)
    monkeypatch.setattr(data_access, "_get_conn", lambda: connection)

    with pytest.raises(RuntimeError, match="insert failed"):
        data_access.store_chunks(
            [_embedded_chunk(uuid4(), 0), _embedded_chunk(uuid4(), 1)]
        )

    assert connection.cursor_instance.calls == 2
    assert connection.rolled_back
    assert not connection.committed
