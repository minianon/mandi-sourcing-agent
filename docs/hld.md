# MANDI (Sourcing Intelligence Agent): High-Level Design

**M**ulti-brand **A**ggregated **N**egotiation & **D**emand **I**ntelligence: a central sourcing layer for a house of consumer brands. It reads vendor quotes, WhatsApp negotiations and supplier emails, normalizes them into comparable prices, finds cross-brand bundling savings, scores supply risk in rupees and routes decisions to the right human. Built for the Think9 AI & Intelligence Challenge (Track 2). For code-level detail see the [Low-Level Design](lld.md).

## 1. Principle

> The model perceives. Code decides. Humans commit.

An LLM is used for exactly one job, turning unstructured documents into a validated, confidence-scored data contract. Every number after that comes from deterministic code, so each rupee in the output traces back to an extracted figure and an arithmetic step.

## 2. Pipeline

```mermaid
flowchart TB
  In[Vendor PDFs, WhatsApp threads,<br/>supplier emails, ERP demand plan] --> I[1. Ingest<br/>ingest.py]
  I --> E[2. Extract<br/>extract.py, LLM or offline baseline]
  E --> N[3. Resolve + normalize<br/>catalog.py, normalize.py]
  N --> O[4. Optimize cross-brand allocation<br/>bundle.py]
  O --> R[5. Assess risk in rupees<br/>risk.py]
  R --> G[6. Policy gate<br/>policy.py, pipeline.py]
  G --> Out[out/sourcing_review.md<br/>out/decisions.json]
  G --> H([Review queue / approvals])
```

Only step 2 is probabilistic; steps 3–6 are pure functions over its output.

## 3. Human-in-the-loop checkpoints (`policy.py`)

| Checkpoint | Default | Effect |
|---|---|---|
| Confidence gate | `min_confidence_for_auto` = 0.75 | Low-confidence extractions go to review, not the optimizer |
| Delegation limit | `approval_threshold_inr` = ₹5,00,000 | Bigger recommendations need sign-off |
| Concentration limit | `max_single_vendor_share` = 0.85 | No vendor gets more of an input; the cost of the rule is reported |
| Vendor contact | always | The system drafts, it never sends |

## 4. Tech

| Item | Choice |
|---|---|
| Language | Python 3.10+ |
| Contracts | Pydantic models for extraction, dataclasses downstream |
| LLM | Anthropic API with structured outputs and a cached system prompt (`ANTHROPIC_API_KEY`) |
| Offline mode | Regex `HeuristicExtractor` so the demo runs with no key or network |
| Checks | `scripts/check_math.py` consistency assertions |
| Deliverables | Markdown review, JSON decisions, slide deck (`deck/`) |
