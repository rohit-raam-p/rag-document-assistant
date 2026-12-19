"""Tests for the public retrieval interface adapter."""

from uuid import uuid4

from database import data_access
from rag_engine import interfaces, retrieve
from rag_engine.config import RAGSettings
from rag_engine.interfaces import GraphDependencies, retrieve_node


def test_interface_retrieval_uses_pgvector_implementation(monkeypatch):
    document_id = uuid4()
    expected = [
        {
            "document_id": document_id,
            "content": "Relevant passage",
            "page_number": 1,
            "chunk_index": 0,
            "similarity": 0.9,
        }
    ]
    calls = {}

    def embed(texts):
        calls["texts"] = texts
        return [[0.25] * 384]

    def search(**kwargs):
        calls["search"] = kwargs
        return expected

    monkeypatch.setattr(retrieve, "embed_texts", embed)
    monkeypatch.setattr(data_access, "search_similar_chunks", search)

    result = interfaces.retrieve_chunks(
        "  find this passage  ",
        document_ids=[document_id],
        top_k=3,
        threshold=0.7,
    )

    assert result == expected
    assert calls["texts"] == ["find this passage"]
    assert len(calls["search"]["query_embedding"]) == 384
    assert calls["search"]["document_ids"] == [document_id]
    assert calls["search"]["top_k"] == 100
    assert calls["search"]["threshold"] == 0.6


def test_default_threshold_retains_measured_relevant_match():
    document_id = uuid4()
    candidate = {
        "document_id": document_id,
        "content": "The experiment aim is to evaluate the method.",
        "page_number": 6,
        "chunk_index": 14,
        "similarity": 0.317819,
    }

    def search(_query, *, document_ids, top_k, threshold):
        assert document_ids == [document_id]
        assert top_k == 10
        return [candidate] if candidate["similarity"] > threshold else []

    result = retrieve_node(
        {
            "question": "What is the aim of the experiment described in the uploaded document?",
            "document_ids": [document_id],
        },
        GraphDependencies(
            retrieve_fn=search,
            settings=RAGSettings(),
        ),
    )

    assert result["retrieved_chunks"] == [candidate]


def test_lexical_relevance_recovers_a_high_overlap_entity_below_vector_threshold(
    monkeypatch,
):
    document_id = uuid4()
    entity_chunk = {
        "document_id": document_id,
        "content": (
            "Department of Computer Science. Dr. Uma Raghavan, Professor and "
            "Department Chair, Machine Learning."
        ),
        "page_number": 4,
        "chunk_index": 7,
        "similarity": 0.248,
    }
    unrelated_chunk = {
        "document_id": uuid4(),
        "content": "Campus residence halls and student dining options.",
        "page_number": 2,
        "chunk_index": 1,
        "similarity": 0.24,
    }
    calls = {}

    monkeypatch.setattr(retrieve, "embed_texts", lambda _texts: [[0.1] * 384])

    def search(**kwargs):
        calls.update(kwargs)
        return [unrelated_chunk, entity_chunk]

    monkeypatch.setattr(data_access, "search_similar_chunks", search)

    results = retrieve.retrieve_chunks(
        "Who is the Computer Science department chair and what is their research area?",
        top_k=5,
        threshold=0.25,
    )

    assert calls["top_k"] == 100
    assert calls["threshold"] == 0.15
    assert calls["document_ids"] is None
    assert results == [entity_chunk]


def test_exact_course_code_coverage_reranks_structured_course_details(monkeypatch):
    document_id = uuid4()
    catalog_index_chunk = {
        "document_id": document_id,
        "content": "Elective listings include CS441: Machine Learning.",
        "page_number": 5,
        "chunk_index": 10,
        "similarity": 0.446,
    }
    course_details_chunk = {
        "document_id": document_id,
        "content": (
            "CS441: Machine Learning\nPrerequisites: CS355, CS205\n" "Credit Hours: 3"
        ),
        "page_number": 6,
        "chunk_index": 11,
        "similarity": 0.332,
    }
    monkeypatch.setattr(retrieve, "embed_texts", lambda _texts: [[0.1] * 384])
    monkeypatch.setattr(
        data_access,
        "search_similar_chunks",
        lambda **_kwargs: [catalog_index_chunk, course_details_chunk],
    )

    results = retrieve.retrieve_chunks(
        "What are the prerequisites and credit hours for CS441?",
        top_k=1,
        threshold=0.25,
    )

    assert results == [course_details_chunk]
