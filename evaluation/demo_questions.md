# Cendara University demo questions

The repository does not contain the authoritative benchmark question file or
the complete source-PDF corpus. Q5 and Q6 wording is present in project tests;
other wording below is reconstructed from the recorded benchmark topics and is
not claimed to be verbatim. Expected facts marked verified were checked against
the named local source PDFs. The benchmark PDFs themselves are not included.

## Representative benchmark set

1. **Q5 — Direct factual retrieval (wording in test).**  
   **Question:** Who is the Computer Science department chair and what is their
   research area?  
   **Expected:** Dr. Uma Raghavan is Professor and Department Chair, with a
   Machine Learning research area.  
   **Source:** `faculty_directory.pdf`, p. 4. **Verified.**  
   **Prior live result:** Correct; the captured answer cited source marker `【4】`,
   mapped to that page.

2. **Q6 — Structured/table lookup (wording in test).**  
   **Question:** What are the prerequisites and credit hours for CS441?  
   **Expected:** CS355 and CS205; 3 credit hours.  
   **Source:** `dept_of_Computer_Science_Catalog.pdf`, p. 6. **Verified.**  
   **Prior live result:** Correct; the captured answer cited marker `【2】`, mapped
   to the course details on p. 6.

3. **Q9 — Direct factual retrieval (question reconstructed).**  
   **Question:** What are the Library Reference Desk's hours and location?  
   **Expected:** Monday–Sunday, 8:00 a.m.–10:00 p.m.; Whitaker Library, Ground
   Floor.  
   **Source:** `contact_information.pdf`, p. 2. **Verified.** No result for this
   question appears in the available five-question live capture.

4. **Q10 — Multi-page prerequisite synthesis (question reconstructed).**  
   **Question:** What documented prerequisites connect CS101, CS115, CS130,
   CS205, CS355, and CS441? Separate catalog facts from inferred pathways.  
   **Expected:** CS101 and CS115 list no prerequisites; CS130 requires CS115;
   CS205 requires CS101 or instructor consent; CS355 requires CS130; CS441
   requires both CS355 and CS205. The catalog does not say CS205 requires CS130
   or that CS101 is a prerequisite for CS115.  
   **Sources:** `dept_of_Computer_Science_Catalog.pdf`, pp. 1–2, 4, 6.
   **Verified.**  
   **Prior live result:** Incorrect. It asserted that CS205 requires CS130; the
   cited retrieved passage did not support that claim. The catalog states the
   CS205 prerequisite on p. 2.

5. **Q11 — Multi-source factual retrieval (question reconstructed).**  
   **Question:** Who is the Cendara Debate Society president, and what
   competition achievements are documented?  
   **Expected:** Maya Farouk is president. The activities source lists the
   2023 Central Collegiate Invitational championship; the awards source also
   lists the 2024 Northeast Intercollegiate Ethics Bowl championship, defeating
   nine regional universities.  
   **Sources:** `cocurricular_acitivities.pdf`, p. 1;
   `awards_and_recognition.pdf`, p. 2. **Verified.** No result for this question
   appears in the available live capture.

6. **Q13 — Cross-document conflict disclosure (question reconstructed).**  
   **Question:** What Registrar phone number and office location are listed in
   each conflicting source?  
   **Expected:** `academic_calendar.pdf`, p. 3 lists (406) 555-1200, Wyatt Hall,
   Room 103; `contact_information.pdf`, p. 1 lists (781) 555-1020, Hayden
   Building, 1st Floor. Report both with their respective sources; do not choose
   one as authoritative. **Verified.**  
   **Prior live result:** Returned both pairs with markers `【1】` and `【2】`,
   mapped respectively to those source pages.

7. **Q14 — Cross-document naming difference (question reconstructed).**  
   **Question:** What library and engineering-building names appear in the
   campus map and campus overview?  
   **Expected:** The map names Sylvan Library & Archives and Calderwood
   Engineering Center (`campus_map.pdf`, p. 1). The overview names Samuelson
   Library (`campus_overview.pdf`, p. 2) and Helena L. Martin Engineering Hall
   (`campus_overview.pdf`, p. 1). The documents do not establish that the
   differently named facilities are aliases. **Verified.**  
   **Prior live result:** Partial/incorrect. It named Samuelson Library but said
   the overview provided no engineering-building name, missing Helena L. Martin
   Engineering Hall.

8. **Q15 — Unanswerable / abstention (question reconstructed).**  
   **Question:** What tuition rate applies specifically to out-of-state
   students?  
   **Expected:** The source does not state an out-of-state-specific rate; the
   answer should abstain rather than infer one from generic tuition ranges.
   `fee_structure.pdf`, p. 1 gives general annual program ranges, not a
   residency-specific rate. **Verified against the available fee document;**
   the complete original corpus was not available.

## Synthetic PDF demo

[`synthetic_energy_pilot_brief.pdf`](./sample_documents/synthetic_energy_pilot_brief.pdf)
is a one-page, fictional example created for safe upload and question-answering
demos. It contains no real people, institutions, or study data. Its stated
answers (including the 12% figure) are synthetic document content, not measured
results from a real project.

Suggested questions: “What was the pilot's aim?” and “What change did the
synthetic brief report?” The document itself states the references: estimate
weekday grid-electricity change after a roof-coating and solar-awning pilot;
12% lower weekday grid use during the pilot period. These are document-grounded
reference answers, not generated application responses.

## Application evidence and evaluation status

The prior live capture contains actual answers and citations for Q5, Q6, Q10,
Q13, and Q14; the findings above are summarized from that capture and the cited
source PDFs. The raw capture is session-only and is not included in this
repository. No live response was captured for the new synthetic PDF in this
deliverable. **Synthetic-PDF demonstration evidence still needs to be captured**
from the running application before publishing a demo transcript or claiming a
successful end-to-end demonstration for that sample.

### Verified excerpts from the prior live capture

These are excerpts from actual API responses, not RAGAS scores. Citation marker
numbers map to the returned `sources` array for that response.

- **Q5:** “The Computer Science department chair is Dr. Uma Raghavan ... research
  focus is Machine Learning” `【4】` — `faculty_directory.pdf`, p. 4.
- **Q6:** “Prerequisites: CS355 and CS205; Credit Hours: 3” `【2】` —
  `dept_of_Computer_Science_Catalog.pdf`, p. 6.
- **Q10:** The generated table stated “CS205 | CS130” `【2】`; marker 2 mapped to
  `dept_of_Computer_Science_Catalog.pdf`, p. 3, chunk 6. That passage does not
  support the claim. The actual CS205 prerequisite is on p. 2.
- **Q13:** The response returned “(406) 555-1200, Wyatt Hall, Room 103” `【1】`
  and “(781) 555-1020, Hayden Building, 1st Floor” `【2】`; the markers mapped
  to `academic_calendar.pdf`, p. 3 and `contact_information.pdf`, p. 1.
- **Q14:** The response said no engineering-building name appeared in the
  overview `【8】`; the marker mapped to `campus_overview.pdf`, p. 1, chunk 0.
  That retrieved chunk contains the overview introduction and Morgan Academic
  Complex, not the engineering hall. The same PDF's p. 1 also names Helena L.
  Martin Engineering Hall in a separate passage, so the response was incomplete
  because relevant evidence was not retrieved.

RAGAS Faithfulness, Answer Relevancy, Context Precision, and Context Recall
scores remain unavailable: metric evaluation was blocked by the documented
RAGAS/LangChain-Groq integration incompatibility. See
[`RAGAS_EVALUATION_REPORT.md`](../RAGAS_EVALUATION_REPORT.md).
