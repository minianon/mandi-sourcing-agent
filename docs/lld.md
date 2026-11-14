# MANDI (Sourcing Intelligence Agent): Low-Level Design

For the big picture see the [High-Level Design](hld.md).

## 1. Modules

| Module | Role |
|---|---|
| `ingest.py` | Connectors for quotes, chats and emails → plain text documents |
| `extract.py` | One interface, two implementations: LLM extractor (production) and `HeuristicExtractor` (offline baseline) |
| `schema.py` | Pydantic extraction contract and the downstream dataclasses |
| `catalog.py` | Vendor aliases → canonical vendor; free text → canonical SKU with spec guards |
| `normalize.py` | Unit and tax normalization: per-1000 → per-piece, MT → kg, GST-inclusive → ex-GST, add freight |
| `bundle.py` | Cross-brand allocation with slab pricing, MOQs, capacity and share caps |
| `risk.py` | Risk flags valued in rupees |
| `policy.py` | Thresholds a category head can change in one place |
| `pipeline.py` | `run(...)` orchestrates all steps and returns a `RunResult` |
| `report.py` | Writes `out/sourcing_review.md` and `out/decisions.json` |
| `cli.py`, `__main__.py` | `python -m mandi` with business-lever flags |

## 2. Data contracts

```mermaid
classDiagram
  class ExtractionEnvelope {
    quotes: ExtractedQuote[]
    signals: ExtractedSignal[]
  }
  class ExtractedQuote {
    vendor_name, item_description
    quoted_uom, qty_uom, currency
    price_breaks: PriceBreakIn[]
    moq, lead_time_days, validity_days
    payment_terms, freight_terms, gst_inclusive
    monthly_capacity, capacity_uom, spec_notes
    confidence, confidence_reason
  }
  class ExtractedSignal {
    vendor_name, item_description
    lead_time_days, monthly_capacity
    price_direction: up | down | flat
    note, confidence
  }
  class Offer {
    offer_id, vendor, sku_id
    price_breaks: PriceBreak[]
    freight_per_uom, moq, lead_time_days
    annual_capacity, valid_until_days
    confidence, source_doc
  }
  class Demand {
    brand, sku_id, annual_qty
    incumbent_vendor, incumbent_unit_price
  }
  class Allocation {
    vendor, qty, landed_price, spend, reason
  }
  class BundleOpportunity {
    allocations: Allocation[]
    tier_gaps: TierGap[]
    savings in ₹
  }
  class RiskFlag
  class ReviewItem
  ExtractionEnvelope --> ExtractedQuote
  ExtractionEnvelope --> ExtractedSignal
  BundleOpportunity --> Allocation
  ExtractedQuote ..> Offer : normalize
  Offer --> BundleOpportunity
  Demand --> BundleOpportunity
  BundleOpportunity ..> RiskFlag : assess
  RiskFlag ..> ReviewItem : policy gate
```

## 3. Risk checks (`risk.assess`)

| Check | Flags |
|---|---|
| `_single_source` | Inputs with only one viable vendor |
| `_price_shock` | Prices far from history |
| `_lead_time_drift` | Lead times slipping versus vendor history or signals |
| `_capacity_ceiling` | Allocations near a vendor's capacity |
| `_moq_trap` | MOQs that force over-buying |
| `_expiring_quotes` | Quotes that lapse before they can be acted on |

## 4. Run sequence

```mermaid
sequenceDiagram
  participant CLI as python -m mandi
  participant P as pipeline.run
  participant X as Extractor
  participant D as Deterministic steps
  participant Pol as policy
  CLI->>P: run(extractor = llm or offline, levers)
  P->>X: extract each document (failures isolated per document)
  X-->>P: confidence-scored envelopes
  P->>Pol: confidence gate → low-confidence items to review
  P->>D: resolve, normalize, optimize, assess risk
  D-->>P: opportunities + risk flags
  P->>Pol: approval threshold, vendor share cap
  P-->>CLI: RunResult → report.py writes out/
```

## 5. Commands

```bash
python scripts/generate_dataset.py     # synthetic corpus in data/raw
python -m mandi --extractor offline    # pipeline without an API key
python scripts/check_math.py           # consistency assertions
```
