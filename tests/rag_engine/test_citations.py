from uuid import uuid4

from rag_engine.config import RAGSettings
from rag_engine.interfaces import (
    SYSTEM_PROMPT,
    GraphDependencies,
    check_context_node,
    format_response_node,
    generate_node,
)


class FakeDocumentLookup:
    def get_filenames(self, document_ids):
        return {document_id: f"{document_id}.pdf" for document_id in document_ids}


class CapturingLLM:
    def __init__(self, answer="The first fact [1] and second fact [2]."):
        self.prompt = None
        self.system_prompt = None
        self.answer = answer

    def generate(self, prompt, *, system_prompt=None):
        self.prompt = prompt
        self.system_prompt = system_prompt
        return self.answer


def _chunk(document_id, page_number, chunk_index, content):
    return {
        "document_id": document_id,
        "page_number": page_number,
        "chunk_index": chunk_index,
        "content": content,
        "similarity": 0.9,
    }


def test_citations_follow_prompt_order_after_reordering_and_deduplication():
    first_document = uuid4()
    second_document = uuid4()
    first_chunk = _chunk(first_document, 8, 2, "Evidence from the first source.")
    second_chunk = _chunk(second_document, 2, 5, "Evidence from the second source.")
    retrieved = [second_chunk, first_chunk, dict(second_chunk)]
    llm = CapturingLLM("Second fact [1], then first fact [2].")
    dependencies = GraphDependencies(
        llm=llm,
        document_lookup=FakeDocumentLookup(),
        settings=RAGSettings(),
    )
    initial_state = {
        "question": "What do the sources say?",
        "retrieved_chunks": retrieved,
        "status": "ok",
    }

    context_update = check_context_node(initial_state, dependencies)
    generated = generate_node(
        {**initial_state, "context": context_update["context"]},
        dependencies,
    )
    response = format_response_node(
        {**initial_state, **context_update, **generated},
        dependencies,
    )

    assert "[1] document=" + str(second_document) + " page=2 chunk=5" in llm.prompt
    assert "[2] document=" + str(first_document) + " page=8 chunk=2" in llm.prompt
    assert "[3]" not in llm.prompt
    assert [source["document_id"] for source in response["sources"]] == [
        second_document,
        first_document,
    ]
    assert [source["page_number"] for source in response["sources"]] == [2, 8]
    assert response["answer"] == "Second fact [1], then first fact [2]."
    assert llm.system_prompt == SYSTEM_PROMPT


def test_generation_instructions_preserve_entity_identity():
    first_document = uuid4()
    second_document = uuid4()
    chunks = [
        _chunk(first_document, 1, 0, "Alumna: Rachel. Networking interest: mentoring."),
        _chunk(second_document, 2, 1, "Society advisor: Dr. Lee."),
    ]
    llm = CapturingLLM("The evidence does not establish a connection.")
    dependencies = GraphDependencies(
        llm=llm,
        document_lookup=FakeDocumentLookup(),
        settings=RAGSettings(),
    )
    initial_state = {
        "question": "What is the alumna's interest and who is the advisor?",
        "retrieved_chunks": chunks,
        "status": "ok",
    }

    context_update = check_context_node(initial_state, dependencies)
    generate_node(
        {**initial_state, "context": context_update["context"]},
        dependencies,
    )

    assert "do not combine details across entities" in llm.system_prompt
    assert "link is not established" in llm.system_prompt
    assert (
        "unless the context establishes they refer to the same entity"
        in llm.system_prompt
    )


def test_citations_only_include_passages_that_fit_the_context_budget():
    document_id = uuid4()
    chunks = [
        _chunk(document_id, 1, 0, "A" * 200),
        _chunk(document_id, 2, 1, "B" * 350),
    ]
    llm = CapturingLLM("The cited evidence [1].")
    dependencies = GraphDependencies(
        llm=llm,
        document_lookup=FakeDocumentLookup(),
        settings=RAGSettings(max_context_chars=500),
    )
    initial_state = {
        "question": "What evidence is available?",
        "retrieved_chunks": chunks,
        "status": "ok",
    }

    context_update = check_context_node(initial_state, dependencies)
    generated = generate_node(
        {**initial_state, "context": context_update["context"]},
        dependencies,
    )
    response = format_response_node(
        {**initial_state, **context_update, **generated},
        dependencies,
    )

    assert "[1] document=" in llm.prompt
    assert "[2] document=" not in llm.prompt
    assert [source["page_number"] for source in response["sources"]] == [1]
