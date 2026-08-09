"""Core data contracts for MANDI.

Everything that crosses a module boundary is defined here. The extraction layer
(which is probabilistic) speaks `ExtractedQuote`; every downstream layer (which
is deterministic) speaks `Offer`, `Demand`, `Allocation`.

That split is the whole architectural bet: the LLM is allowed to *perceive*,
never to *decide*.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, Field

UOM = Literal["piece", "kg"]

# ---------------------------------------------------------------------------
# Layer 1 — what the extraction agent is allowed to emit
# ---------------------------------------------------------------------------


class PriceBreakIn(BaseModel):
    """One row of a vendor's volume-price slab."""

    min_qty: float = Field(description="Minimum order quantity for this price, in the quoted unit.")
    unit_price: float = Field(description="Price per quoted unit at this volume, in INR.")


class ExtractedQuote(BaseModel):
    """A single vendor offer, exactly as it appeared in the source document.

    Deliberately *not* normalized: quoted_uom may be '100g' or 'per 1000 pcs',
    prices may be inclusive of GST, the item description is whatever the vendor
    called it. Normalization is a separate, deterministic step.
    """

    vendor_name: str = Field(description="Vendor name exactly as written in the document.")
    item_description: str = Field(description="Item description exactly as written by the vendor.")
    quoted_uom: str = Field(
        description="Unit the PRICE is quoted against, verbatim. e.g. 'per piece', "
        "'per 1000 pcs', 'per kg', 'per 100 g'."
    )
    qty_uom: str = Field(
        description="Unit the QUANTITIES (slab minimums, MOQ, capacity) are written in, "
        "verbatim. Often different from quoted_uom. e.g. 'pcs', 'kg', 'MT', 'cartons'."
    )
    currency: str = Field(default="INR", description="ISO currency code. Assume INR if unstated.")
    price_breaks: list[PriceBreakIn] = Field(
        description="Volume-price slabs. A flat price is a single break with min_qty = MOQ."
    )
    moq: Optional[float] = Field(default=None, description="Minimum order quantity in the quoted unit.")
    lead_time_days: Optional[int] = Field(default=None, description="Quoted lead time in days.")
    payment_terms: Optional[str] = Field(default=None, description="e.g. '30 days PDC', 'advance'.")
    freight_terms: Optional[str] = Field(
        default=None, description="e.g. 'ex-works', 'FOR destination', 'CIF'."
    )
    gst_inclusive: Optional[bool] = Field(
        default=None, description="True if the quoted price already includes GST."
    )
    validity_days: Optional[int] = Field(default=None, description="How long the quote stays valid.")
    monthly_capacity: Optional[float] = Field(
        default=None, description="Stated production capacity per month."
    )
    capacity_uom: str = Field(
        default="", description="Unit for monthly_capacity, verbatim. May differ from qty_uom."
    )
    spec_notes: Optional[str] = Field(
        default=None, description="Grade, assay, material, GSM, colour — anything spec-bearing."
    )
    confidence: float = Field(
        description="0-1. How certain the extraction is that every field above is correct. "
        "Lower this when the source is ambiguous, contradictory, or superseded later "
        "in a conversation."
    )
    confidence_reason: str = Field(description="One sentence explaining the confidence score.")


class ExtractedSignal(BaseModel):
    """A non-price operational fact worth acting on: lead times, capacity, warnings.

    Emails and chats carry most of the supply risk in a procurement function and
    almost none of it reaches an ERP.
    """

    vendor_name: str = Field(description="Vendor the signal is about.")
    item_description: str = Field(default="", description="Item it applies to, if stated.")
    lead_time_days: Optional[int] = Field(default=None, description="Revised lead time, if stated.")
    monthly_capacity: Optional[float] = Field(
        default=None, description="Stated monthly capacity, in the unit used in the document."
    )
    capacity_uom: str = Field(default="", description="Unit for monthly_capacity, verbatim.")
    price_direction: Optional[Literal["up", "down", "flat"]] = Field(
        default=None, description="Direction of any price movement mentioned."
    )
    note: str = Field(description="One sentence stating the operational fact.")
    confidence: float = Field(description="0-1 confidence in this signal.")


class ExtractionEnvelope(BaseModel):
    """What the extraction agent returns for one source document."""

    # Both required with no default: the model must say "[]" explicitly rather
    # than omit the key, so a document with nothing in it is an assertion and
    # not an accident.
    quotes: list[ExtractedQuote] = Field(
        description="Every distinct priced offer in this document. Empty list if none."
    )
    signals: list[ExtractedSignal] = Field(
        description="Non-price operational facts in this document. Empty list if none."
    )


# ---------------------------------------------------------------------------
# Layer 2 — the canonical world the optimizer reasons over
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CanonicalSKU:
    sku_id: str
    name: str
    category: str
    uom: UOM
    spec: dict
    aliases: tuple[str, ...] = ()


@dataclass
class PriceBreak:
    min_qty: float
    unit_price: float  # INR per canonical UOM, ex-GST, ex-works


@dataclass
class Offer:
    """A vendor quote after resolution + normalization. Comparable by construction."""

    offer_id: str
    vendor: str
    sku_id: str
    price_breaks: list[PriceBreak]
    freight_per_uom: float
    moq: float
    lead_time_days: int
    annual_capacity: float
    valid_until_days: int
    confidence: float
    source_doc: str
    notes: str = ""

    def ex_works_price(self, qty: float) -> float:
        """Slab price at `qty`. Falls back to the cheapest slab we qualify for."""
        eligible = [b for b in sorted(self.price_breaks, key=lambda b: b.min_qty) if qty >= b.min_qty]
        if eligible:
            return eligible[-1].unit_price
        # Below every slab: the vendor's entry price still applies, but we will be
        # forced to buy up to MOQ. The overbuy is costed separately in bundle.py.
        return sorted(self.price_breaks, key=lambda b: b.min_qty)[0].unit_price

    def landed_price(self, qty: float) -> float:
        """What a rupee of this offer actually costs us, per canonical unit."""
        return round(self.ex_works_price(qty) + self.freight_per_uom, 4)


@dataclass
class Demand:
    brand: str
    sku_id: str
    annual_qty: float
    incumbent_vendor: str
    incumbent_unit_price: float  # ex-works, per canonical UOM, as currently contracted


@dataclass
class Allocation:
    vendor: str
    qty: float
    landed_price: float
    spend: float
    reason: str


@dataclass
class TierGap:
    """A volume slab we are close enough to reach that it is worth reaching for."""

    vendor: str
    current_qty: float
    next_min_qty: float
    gap_qty: float
    annual_value: float
    blocked_by: str = ""


@dataclass
class BundleOpportunity:
    sku_id: str
    sku_name: str
    uom: UOM
    brands: list[str]
    total_qty: float
    baseline_spend: float
    optimized_spend: float
    savings: float
    savings_pct: float
    # savings decomposed into its three causes; these sum to `savings`
    harmonization_savings: float  # brands paying different prices for the same thing
    volume_savings: float  # slabs unlocked only by combining demand
    moq_waste_savings: float  # stock nobody needed, bought only to clear an MOQ
    reference_price: float
    allocations: list[Allocation]
    unconstrained_spend: float
    unconstrained_savings: float
    policy_cost: float  # what our own risk policy costs us vs the naive optimum
    binding_constraint: str = ""
    # Set when the vendor with the best price sheet physically cannot make the
    # portfolio volume — the gap between what the sheet says and what is buildable.
    capacity_limited_vendor: str = ""
    capacity_limited_gap_inr: float = 0.0
    capacity_available: float = 0.0
    tier_gaps: list[TierGap] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class RiskFlag:
    sku_id: str
    kind: str
    severity: Literal["high", "medium", "low"]
    headline: str
    detail: str
    exposure_inr: float = 0.0
    recommended_action: str = ""


@dataclass
class ReviewItem:
    """Anything the system refuses to act on without a human."""

    ref: str
    kind: str
    reason: str
    detail: str
    value_at_stake: float = 0.0
