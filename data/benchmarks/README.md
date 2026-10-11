# ResearchX Evaluation Data

`evaluation_cases.json` defines the versioned location for manually verified evaluation cases. It currently contains an empty case list: no manually annotated answers or evidence are included, and no application-quality metric can yet be reported.

## Case format

Each case should be independently checked against the original PDF by a human annotator:

```json
{
  "id": "stable-case-id",
  "paper_id": "content-hash-from-library",
  "query": "Question answered by the source",
  "relevant_chunk_ids": ["chunk-id"],
  "fields": {
    "Dataset": {
      "value": "Value as reported",
      "page": 4,
      "quote": "Verbatim supporting passage."
    }
  },
  "claim_support": [
    {"id": "claim-id", "supported": true}
  ]
}
```

Do not use example values as annotations. Each value, quote, page number, relevant chunk ID, and support label must be verified against its source paper. Preserve missing-field labels (for example, `Not Reported`) as explicit gold values when that is the correct annotation.

## Planned measurements

- **Retrieval:** Precision@5, Recall@5, and MRR for dense-only, BM25-only, and hybrid RRF, using identical query cases and relevant chunk IDs.
- **Matrix extraction:** normalized exact field-value accuracy, exact quotation match, and page-reference accuracy.
- **Claim checks:** accuracy, precision, and recall for supported versus unsupported manually labeled claims.
- **Ablations:** dense-only versus hybrid RRF; keep corpus, query cases, and top-k constant.

Choose cases and annotation rules before running experiments; publish counts, failures, and limitations with results. The evaluator functions are in `backend/utils/evaluation_suite.py`. After adding manually verified cases that point to chunks in the current local index, run:

```powershell
python -m backend.utils.evaluation_suite --cases data/benchmarks/evaluation_cases.json --output data/benchmarks/retrieval-results.json
```

The evaluator returns `null` for a metric whose denominator is zero. With the supplied empty template it prints `No evaluation data available.` and writes no results file. Do not report a score for this empty template.
