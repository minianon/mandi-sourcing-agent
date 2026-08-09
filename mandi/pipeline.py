"""End-to-end run: documents in, decisions out.

The shape of this file is the shape of the pitch. Read top to bottom and you
have the architecture:

    ingest -> extract (model) -> resolve + normalise (code) -> optimise (code)
           -> assess risk (code) -> gate on policy -> queue for humans
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import risk as risk_mod
from .bundle import build_opportunity
from .extract import Extractor, HeuristicExtractor, get_extractor
from .ingest import (
    load_demand,
    load_documents,
    load_price_history,
    load_vendor_history,
)
from .catalog import VENDORS
from .normalize import normalize_quote
from .policy import Policy
from .schema import (
    BundleOpportunity,
    Demand,
    ExtractedSignal,
    Offer,
    ReviewItem,
    RiskFlag,
)


@dataclass
class RunResult:
    extractor: str
    documents: int
    quotes_found: int
    offers_usable: int
    signals: list[ExtractedSignal]
    demands: list[Demand]
    offers: list[Offer]
    opportunities: list[BundleOpportunity]
    flags: list[RiskFlag]
    review: list[ReviewItem]
    elapsed_s: float
    spend_reviewed: float = 0.0
    policy: Policy = field(default_factory=Policy)

    # --- headline numbers -------------------------------------------------
    @property
    def baseline_spend(self) -> float:
        return sum(o.baseline_spend for o in self.opportunities)

    @property
    def optimized_spend(self) -> float:
        return sum(o.optimized_spend for o in self.opportunities)

    @property
    def total_savings(self) -> float:
        return sum(o.savings for o in self.opportunities)

    @property
    def savings_pct(self) -> float:
        base = self.baseline_spend
        return round(100 * self.total_savings / base, 2) if base else 0.0

    @property
    def policy_cost(self) -> float:
        """What our own risk rules cost against the naive price-sheet optimum."""
        return sum(o.policy_cost for o in self.opportunities)

    @property
    def needs_approval(self) -> list[BundleOpportunity]:
        return [
            o for o in self.opportunities if o.savings >= self.policy.approval_threshold_inr
        ]

    @property
    def extraction_coverage(self) -> float:
        if not self.quotes_found:
            return 0.0
        return round(100 * self.offers_usable / self.quotes_found, 1)


def run(
    raw_dir: Path,
    policy: Policy | None = None,
    extractor: Extractor | str = "auto",
) -> RunResult:
    started = time.perf_counter()
    policy = policy or Policy()
    agent = get_extractor(extractor) if isinstance(extractor, str) else extractor

    # 1. Ingest ------------------------------------------------------------
    documents = load_documents(raw_dir)
    demands = load_demand(raw_dir)

    # 2. Extract — the only probabilistic step -----------------------------
    quotes_found = 0
    offers: list[Offer] = []
    signals: list[ExtractedSignal] = []
    review: list[ReviewItem] = []

    fallback = HeuristicExtractor()
    for doc in documents:
        try:
            envelope = agent.extract(doc)
        except Exception as exc:  # a bad document must not take down the batch
            envelope = fallback.extract(doc)
            review.append(
                ReviewItem(
                    ref=doc.doc_id,
                    kind="degraded_extraction",
                    reason=f"primary extraction failed ({type(exc).__name__}: {exc})",
                    detail=(
                        "fell back to the offline baseline for this document; "
                        "re-run it once the cause is cleared"
                    ),
                )
            )
        signals.extend(envelope.signals)
        for quote in envelope.quotes:
            quotes_found += 1
            offer, item = normalize_quote(quote, doc.doc_id, policy)
            if offer is not None:
                offers.append(offer)
            if item is not None:
                item.detail = f"{item.detail}  [source: {doc.path.name}]"
                review.append(item)

    # 3. Optimise ----------------------------------------------------------
    demand_by_sku: dict[str, list[Demand]] = defaultdict(list)
    for demand in demands:
        demand_by_sku[demand.sku_id].append(demand)

    offers_by_sku: dict[str, list[Offer]] = defaultdict(list)
    for offer in offers:
        offers_by_sku[offer.sku_id].append(offer)

    opportunities: list[BundleOpportunity] = []
    for sku_id, sku_demands in demand_by_sku.items():
        if len({d.brand for d in sku_demands}) < 2:
            continue  # not a portfolio play; leave it with the brand
        opportunity, item = build_opportunity(
            sku_id, sku_demands, offers_by_sku.get(sku_id, []), policy
        )
        if opportunity is not None:
            opportunities.append(opportunity)
        if item is not None:
            review.append(item)

    opportunities.sort(key=lambda o: -o.savings)

    # 4. Risk --------------------------------------------------------------
    flags = risk_mod.assess(
        demands=demands,
        offers=offers,
        opportunities=opportunities,
        signals=signals,
        price_history=load_price_history(raw_dir),
        vendor_history=load_vendor_history(raw_dir),
        policy=policy,
    )

    # 5. Gate --------------------------------------------------------------
    for opportunity in opportunities:
        if opportunity.savings >= policy.approval_threshold_inr:
            review.append(
                ReviewItem(
                    ref=opportunity.sku_id,
                    kind="approval_required",
                    reason=(
                        f"moves ₹{opportunity.savings:,.0f}/yr, above the "
                        f"₹{policy.approval_threshold_inr:,.0f} delegation limit"
                    ),
                    detail=(
                        f"{opportunity.sku_name}: re-allocate "
                        f"{opportunity.total_qty:,.0f} {opportunity.uom}/yr across "
                        f"{len(opportunity.brands)} brands to "
                        f"{', '.join(a.vendor for a in opportunity.allocations)}"
                    ),
                    value_at_stake=opportunity.savings,
                )
            )

    return RunResult(
        extractor=agent.name,
        documents=len(documents),
        quotes_found=quotes_found,
        offers_usable=len(offers),
        signals=signals,
        demands=demands,
        offers=offers,
        opportunities=opportunities,
        flags=flags,
        review=review,
        elapsed_s=round(time.perf_counter() - started, 2),
        spend_reviewed=round(
            sum(
                d.annual_qty
                * (
                    d.incumbent_unit_price
                    + VENDORS.get(d.incumbent_vendor, {})
                    .get("freight_per_uom", {})
                    .get(d.sku_id, 0.0)
                )
                for d in demands
            ),
            2,
        ),
        policy=policy,
    )
