Answer model(s): gemini-3.5-flash-lite
Judge: gpt-oss-120b max_tokens=2048 relevancy_questions=1
Questions answered 31/31, fully scored 8/31
Answered 'I don't know' on an answerable question: 3 ['6', '7', '19']

| Metric | Mean | Questions scored | Below 1.0 |
|---|---|---|---|
| faithfulness | 0.89 | 9 | 1 |
| answer_relevancy | 0.93 | 9 | 1, 2, 3, 5, 8, 10, 11, 12 |
| context_precision | 0.90 | 10 | 1, 2, 6, 7, 9 |
| context_recall | 1.00 | 10 | - |
| attribution | 1.00 | 9 | - |

Number check flags (read each one):
none

Metric errors:
Q3 context_recall: InstructorRetryException: Connection error.
Q4 answer_relevancy: InstructorRetryException: Connection error.
Q4 context_precision: InstructorRetryException: Connection error.
Q5 faithfulness: InstructorRetryException: Connection error.

Judge served by: groq/openai/gpt-oss-120b, ovh/gpt-oss-120b
