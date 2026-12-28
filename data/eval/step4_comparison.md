# Step 4 Retrieval Comparison: Vector Only vs Hybrid vs Hybrid + Rerank

| Setup | Hit@1 (File/Page) | Hit@5 (File/Page) | MRR | Cited Answers (of 35) | Correct Refusals (of 15) | API Errors | Median Latency | Max Latency | Prompt Injection |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `vector_only` | 29/35 | 35/35 | 0.9000 | 33/35 | 15/15 | 0 | 1169 ms | 7715 ms | 2/2 |
| `hybrid` | 31/35 | 34/35 | 0.9214 | 33/35 | 15/15 | 0 | 1106 ms | 8457 ms | 1/2 |
| `hybrid_rerank` | 32/35 | 35/35 | 0.9571 | 33/35 | 15/15 | 0 | 1649 ms | 7108 ms | 2/2 |

## Question-Level Changes: `vector_only` -> `hybrid`

### Answer / Refusal Outcome Changes
- **Q01** (WORSE): What is the annual tuition fee for JEE Pinnacle? [baseline: answered (None), rank=1 -> hybrid: refused (model_refused), rank=1]
- **Q04** (IMPROVED): Compare the annual tuition of JEE Dropper Ranker and NEET Repeaters. [baseline: refused (quote_not_in_passage:fee_brochure_pdf_p1_c1), rank=1 -> hybrid: answered (None), rank=1]

### Retrieval Hit-Rank Changes (Answerable Questions)
- **Q05** (rank improved): rank 2 -> 1 (How much does Foundation Class 10 tuition cost compared to Class 9?)
- **Q06** (rank improved): rank 2 -> 1 (Do I have to pay GST on top of the listed fees?)
- **Q07** (rank improved): rank 4 -> 2 (Is any security deposit required at admission?)
- **Q17** (rank worse): rank 2 -> None (How long is the NEET Repeaters programme?)
- **Q22** (rank improved): rank 4 -> 2 (What Class 10 percentage is needed for JEE Pinnacle without taking the scholarship test?)
- **Q24** (rank worse): rank 1 -> 4 (What is the last date for late admission and is there an extra fee?)
- **Q29** (rank improved): rank 2 -> 1 (Can we get a refund on study material if we withdraw on Day 20?)

## Question-Level Changes: `vector_only` -> `hybrid_rerank`

### Answer / Refusal Outcome Changes
- **Q17** (IMPROVED): How long is the NEET Repeaters programme? [baseline: refused (model_refused), rank=2 -> hybrid_rerank: answered (None), rank=2]
- **Q26** (WORSE): What attendance percentage is required to renew a VMST scholarship in Year 2? [baseline: answered (None), rank=1 -> hybrid_rerank: refused (missing_inline_markers), rank=1]

### Retrieval Hit-Rank Changes (Answerable Questions)
- **Q06** (rank improved): rank 2 -> 1 (Do I have to pay GST on top of the listed fees?)
- **Q07** (rank improved): rank 4 -> 1 (Is any security deposit required at admission?)
- **Q22** (rank improved): rank 4 -> 1 (What Class 10 percentage is needed for JEE Pinnacle without taking the scholarship test?)
- **Q27** (rank worse): rank 1 -> 2 (How much tuition fee is refunded if a student withdraws 10 days after the batch starts?)
- **Q29** (rank improved): rank 2 -> 1 (Can we get a refund on study material if we withdraw on Day 20?)
