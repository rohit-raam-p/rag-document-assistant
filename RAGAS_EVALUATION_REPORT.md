# RAGAS Evaluation Report — Cendara University

**Date:** 2026-12-19<br>
**Status:** **PARTIAL / BLOCKED — NO RAGAS SCORES**. Five real RAG answers and their retrieved contexts were captured, but metric evaluation did not begin and no RAGAS scores were produced.<br>
**Elapsed time:** approximately 16 minutes 53 seconds (14:07:38–14:24:31 IST).<br>
**Safety:** No application code, production dependency manifests, database records, or secrets were modified or printed.

## What succeeded

- Used the existing `.venv` (Python 3.11.5); system Python 3.14 was not used.
- Installed `ragas==0.4.4` and `langchain-groq==1.2.1` into `.venv` only. No requirements files were changed.
- Loaded the existing backend settings without printing the key. `GROQ_API_KEY` was set; configured model: `openai/gpt-oss-120b`; embedding model: `sentence-transformers/all-MiniLM-L6-v2`.
- The local sentence-transformers model loaded successfully.
- Read-only `SELECT 1` succeeded and the existing API listed 13 completed documents.
- Called the existing chat API for five questions with a candidate scope of eight Cendara document IDs. All five returned `status=ok`, with 10 source contexts each. Actual answers, all 50 retrieved contexts, references, and source metadata are saved in a session-only capture artifact outside the project; that artifact is not included in this repository.

## Dataset and references

The original benchmark data file and an authoritative eight-document manifest were not found. Q5 and Q6 wording is available in existing tests; Q10, Q13, and Q14 wording below was reconstructed from the project conversation. Reference facts were checked against the local Cendara PDFs; Q10/Q13/Q14 are not claimed to be the original benchmark wording.

| ID | Evaluation question | Reference answer / source evidence |
|---|---|---|
| Q5 | Who is the Computer Science department chair and what is their research area? | Dr. Uma Raghavan; Professor and Department Chair, Machine Learning. `faculty_directory.pdf`, p. 4. |
| Q6 | What are the prerequisites and credit hours for CS441? | CS355 and CS205; 3 credit hours. `dept_of_Computer_Science_Catalog.pdf`, p. 6. |
| Q10 | What documented prerequisite relationships lead through CS101, CS115, CS130, CS205, CS355, and CS441? Distinguish the catalog-stated prerequisites from any inferred course progression. | CS205 requires CS101 or instructor consent; CS130 requires CS115; CS355 requires CS130; CS441 requires CS355 and CS205. These edges can be synthesized into possible paths, but the catalog does not prescribe a single end-to-end progression. Catalog pp. 2, 4, 6. |
| Q13 | What Registrar phone number and office location are listed in each of the conflicting Cendara sources? | `academic_calendar.pdf`, p. 3: (406) 555-1200, Wyatt Hall, Room 103. `contact_information.pdf`, p. 1: (781) 555-1020, Hayden Building, 1st Floor. Preserve both conflicting values. |
| Q14 | What library and engineering-building names appear in the campus map and campus overview? | `campus_map.pdf`, p. 1: Sylvan Library & Archives and Calderwood Engineering Center. `campus_overview.pdf`, pp. 1–2: Helena L. Martin Engineering Hall and Samuelson Library. Sources do not establish that the differently named facilities are aliases. |

### Actual answer observations

- **Q5 — correct:** named Dr. Uma Raghavan and Machine Learning; cited the faculty-directory result.
- **Q6 — correct:** returned CS355, CS205, and 3 credits; cited the catalog result.
- **Q10 — incorrect:** claimed CS205 requires CS130. The catalog says CS205 requires CS101 or instructor consent. It also presented an unsupported CS101→CS115 progression.
- **Q13 — correct:** returned both Registrar phone/location pairs with their respective retrieved sources.
- **Q14 — partial/incorrect:** correctly named the map’s Sylvan Library & Archives and Calderwood Engineering Center, and the overview’s Samuelson Library, but said the overview names no engineering building. The source PDF does name Helena L. Martin Engineering Hall on p. 1; that page was not among the retrieved contexts.

## Corpus scope limitation

The API returned 13 completed Cendara documents. In the absence of the original manifest, the run used this **candidate**, not independently verified, eight-document scope: `academic_calendar.pdf`, `faculty_directory.pdf`, `campus_map.pdf`, `alumni_directory.pdf`, `contact_information.pdf`, `campus_overview.pdf`, `dept_of_Computer_Science_Catalog.pdf`, and `cocurricular_acitivities.pdf`. Therefore these captures must not be presented as a verified run against the original benchmark corpus.

## Metrics

| Metric | Score | Result |
|---|---:|---|
| Faithfulness | N/A — no score | Not run |
| Answer Relevancy | N/A — no score | Not run |
| Context Precision | N/A — no score | Not run |
| Context Recall | N/A — no score | Not run |

**Exact evaluator blocker:** With RAGAS 0.4.4, the selected collection metrics reject `LangchainLLMWrapper` from `langchain-groq`: `ValueError: Collections metrics only support modern InstructorLLM. Found: LangchainLLMWrapper.` The metric constructors failed before evaluation began. Per the task constraint to stop on evaluator configuration problems, no compatibility workaround or alternative provider was attempted. Thus no scores exist; installing packages and capturing RAG answers is not a successful RAGAS evaluation.

## Reproducibility and next actions

The session-only captured JSON contains the five API responses, references, candidate document IDs, and all retrieved source content/metadata; it is not included in the repository. Re-run the API capture with the existing backend at `http://127.0.0.1:8000/api/v1/chat/ask` and its `document_ids`; do not print `backend/.env` values. Before reporting official benchmark metrics:

1. Supply the authoritative five-question/reference dataset and exact eight-document manifest.
2. Select a RAGAS version/evaluator integration compatible with `langchain-groq`, then verify it with a minimal evaluator call before scoring.
3. Rerun the four metrics and report per-question outputs and failures; the current Q10 and Q14 captures show factual/recall gaps that should remain visible.
