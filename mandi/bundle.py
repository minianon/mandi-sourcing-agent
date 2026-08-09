"""The bundling optimiser.

Given canonical demand across brands and comparable offers, decide who buys what
from whom. Deliberately deterministic: no model participates in this step, so
every rupee in the recommendation can be traced to an arithmetic operation on an
extracted number, and the same inputs always produce the same purchase order.

The optimiser answers three questions at once:

  1. Are brands paying different prices for the same input? (harmonisation)
  2. Does combining their volume unlock a lower slab?     (volume)
  3. Is anyone buying stock they don't need to clear an MOQ? (MOQ waste)

and it reports what our own risk policy costs us, which is usually the most
useful number on the page.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace

from .catalog import CATALOG, VENDORS
from .policy import Policy
from .schema import Allocation, BundleOpportunity, Demand, Offer, ReviewItem, TierGap


@dataclass
class _Option:
    offer: Offer
    purchase_qty: float  # what we would actually have to buy (MOQ may exceed need)
    total_cost: float
    effective_unit: float  # cost per unit of demand actually served


def _option(offers: list[Offer], served_qty: float) -> _Option | None:
    """Cheapest way this vendor can serve `served_qty`, MOQ overbuy included."""
    if served_qty <= 0:
        return None
    best: _Option | None = None
    for offer in offers:
        purchase = max(served_qty, offer.moq)
        cost = purchase * offer.landed_price(purchase)
        candidate = _Option(offer, purchase, cost, cost / served_qty)
        if best is None or candidate.effective_unit < best.effective_unit:
            best = candidate
    return best


def _incumbent_landed(demand: Demand, sku_id: str) -> float:
    meta = VENDORS.get(demand.incumbent_vendor, {})
    freight = meta.get("freight_per_uom", {}).get(sku_id, 0.0)
    return demand.incumbent_unit_price + freight


def _baseline(demands: list[Demand], by_vendor: dict[str, list[Offer]], sku_id: str):
    """What the portfolio spends today, buying brand by brand.

    Returns (actual_spend, spend_if_moq_did_not_exist, overbought_qty).
    The gap between the first two is stock nobody ordered because they wanted it.
    """
    actual = pure = overbuy = 0.0
    for demand in demands:
        landed = _incumbent_landed(demand, sku_id)
        moqs = [o.moq for o in by_vendor.get(demand.incumbent_vendor, [])]
        moq = min(moqs) if moqs else 0.0
        purchased = max(demand.annual_qty, moq)
        actual += purchased * landed
        pure += demand.annual_qty * landed
        overbuy += purchased - demand.annual_qty
    return actual, pure, overbuy


def _allocate(
    total_qty: float, by_vendor: dict[str, list[Offer]], policy: Policy
) -> tuple[dict[str, float], list[str], str]:
    """Greedy allocation under capacity and single-vendor-share limits.

    Greedy is the right tool here and not a shortcut: slab pricing is a step
    function of volume, so concentrating volume is always weakly better, and the
    only reason to split is a constraint. Walking constraints in cost order gives
    the optimum for this structure.
    """
    notes: list[str] = []
    binding = ""

    share_cap = total_qty * policy.max_single_vendor_share
    if len(by_vendor) == 1:
        share_cap = total_qty
        notes.append(
            "single approved source for this input — the concentration limit cannot be "
            "applied without qualifying an alternate vendor"
        )

    used: dict[str, float] = defaultdict(float)
    capacity = {
        v: min((o.annual_capacity for o in offers), default=float("inf"))
        for v, offers in by_vendor.items()
    }
    remaining = total_qty
    exhausted: set[str] = set()

    while remaining > 1e-6:
        ranked: list[tuple[float, str, float]] = []
        for vendor, offers in by_vendor.items():
            if vendor in exhausted:
                continue
            headroom = min(share_cap - used[vendor], capacity[vendor] - used[vendor], remaining)
            if headroom <= 1e-6:
                exhausted.add(vendor)
                continue
            option = _option(offers, headroom)
            if option is None:
                exhausted.add(vendor)
                continue
            ranked.append((option.effective_unit, vendor, headroom))

        if not ranked:
            if share_cap < total_qty:
                # Nobody left with headroom, but demand is unmet: the cap is the
                # thing standing between us and supply. Relax it and say so.
                share_cap = total_qty
                exhausted.clear()
                notes.append(
                    "concentration limit relaxed — no combination of approved vendors "
                    "can cover this demand within it"
                )
                binding = binding or "single-vendor concentration limit"
                continue
            notes.append(
                f"{remaining:,.0f} units of demand cannot be covered by approved capacity"
            )
            binding = "vendor capacity"
            break

        ranked.sort()
        _, vendor, headroom = ranked[0]
        used[vendor] += headroom
        remaining -= headroom
        exhausted.add(vendor)

        if used[vendor] >= capacity[vendor] - 1e-6 and remaining > 1e-6:
            binding = binding or "vendor capacity"
        elif used[vendor] >= share_cap - 1e-6 and remaining > 1e-6:
            binding = binding or "single-vendor concentration limit"

    # Vendors we merely evaluated pick up a zero entry from the defaultdict;
    # they are not allocations and must not reach the pricing step.
    return {v: q for v, q in used.items() if q > 1e-6}, notes, binding


def _price_allocation(
    used: dict[str, float], by_vendor: dict[str, list[Offer]], uom: str
) -> tuple[list[Allocation], float]:
    """Price a finished allocation, largest share first."""
    allocations: list[Allocation] = []
    total = 0.0
    for vendor, qty in sorted(used.items(), key=lambda kv: -kv[1]):
        option = _option(by_vendor[vendor], qty)
        if option is None:
            continue
        total += option.total_cost
        reason = f"lowest landed cost at {qty:,.0f} {uom}"
        if option.purchase_qty > qty + 1e-6:
            reason += f"; buying {option.purchase_qty:,.0f} to clear MOQ"
        allocations.append(
            Allocation(
                vendor=vendor,
                qty=round(qty, 2),
                landed_price=option.offer.landed_price(option.purchase_qty),
                spend=round(option.total_cost, 2),
                reason=reason,
            )
        )
    return allocations, total


def _tier_gaps(
    allocations: dict[str, float], by_vendor: dict[str, list[Offer]], policy: Policy, binding: str
) -> list[TierGap]:
    gaps: list[TierGap] = []
    for vendor, qty in allocations.items():
        option = _option(by_vendor[vendor], qty)
        if option is None:
            continue
        breaks = sorted(option.offer.price_breaks, key=lambda b: b.min_qty)
        current = option.offer.ex_works_price(option.purchase_qty)
        nxt = next((b for b in breaks if b.min_qty > option.purchase_qty), None)
        if nxt is None:
            continue
        gap = nxt.min_qty - option.purchase_qty
        if gap / nxt.min_qty > policy.near_miss_pct:
            continue
        gaps.append(
            TierGap(
                vendor=vendor,
                current_qty=round(option.purchase_qty, 2),
                next_min_qty=nxt.min_qty,
                gap_qty=round(gap, 2),
                annual_value=round(option.purchase_qty * (current - nxt.unit_price), 2),
                blocked_by=binding,
            )
        )
    return gaps


def build_opportunity(
    sku_id: str, demands: list[Demand], offers: list[Offer], policy: Policy
) -> tuple[BundleOpportunity | None, ReviewItem | None]:
    sku = CATALOG[sku_id]
    brands = sorted({d.brand for d in demands})
    total_qty = sum(d.annual_qty for d in demands)

    by_vendor: dict[str, list[Offer]] = defaultdict(list)
    for offer in offers:
        by_vendor[offer.vendor].append(offer)
    by_vendor = dict(by_vendor)

    if not by_vendor:
        return None, ReviewItem(
            ref=sku_id,
            kind="no_usable_quote",
            reason="no quote for this input survived extraction and normalisation",
            detail=f"{sku.name} — {len(brands)} brands, {total_qty:,.0f} {sku.uom}/yr unpriced",
            value_at_stake=0.0,
        )

    baseline, baseline_pure, overbought = _baseline(demands, by_vendor, sku_id)

    # The naive optimum: what the price sheets alone say, ignoring whether any
    # vendor can physically make it or whether we would want them to.
    naive = min(
        (o for o in (_option(v, total_qty) for v in by_vendor.values()) if o is not None),
        key=lambda o: o.total_cost,
    )

    # Is the cheapest price sheet even buildable? A vendor that quotes the best
    # rate at portfolio volume but can only make a third of it is not a saving,
    # and the difference is the honest price of that constraint.
    cap_vendor, cap_gap, cap_available = "", 0.0, 0.0
    naive_capacity = min(o.annual_capacity for o in by_vendor[naive.offer.vendor])
    if naive_capacity < total_qty:
        buildable = [
            option
            for option in (_option(v, total_qty) for v in by_vendor.values())
            if option is not None
            and min(o.annual_capacity for o in by_vendor[option.offer.vendor]) >= total_qty
        ]
        if buildable:
            best_buildable = min(buildable, key=lambda o: o.total_cost)
            cap_vendor = naive.offer.vendor
            cap_gap = best_buildable.total_cost - naive.total_cost
            cap_available = naive_capacity

    used, notes, binding = _allocate(total_qty, by_vendor, policy)
    allocations, optimized = _price_allocation(used, by_vendor, sku.uom)

    # What the same optimiser would do without our concentration limit, still
    # respecting what vendors can physically make. The difference between this
    # and `optimized` is what our own rule costs — no more, and importantly no
    # less. Capacity gaps are a fact about the world and are reported apart.
    unconstrained_used, _, _ = _allocate(
        total_qty, by_vendor, replace(policy, max_single_vendor_share=1.0)
    )
    _, unconstrained = _price_allocation(unconstrained_used, by_vendor, sku.uom)

    savings = baseline - optimized

    # Decompose. `reference_price` is the best landed rate the single largest
    # brand could have negotiated on its own — everything below it is genuinely
    # a portfolio effect rather than one brand's good buying.
    #
    # This is the slab rate, not the effective cost including MOQ overbuy: the
    # overbuy is already counted as `moq_waste`, and charging it here as well
    # would push harmonisation negative and misattribute the cause.
    largest = max(d.annual_qty for d in demands)
    reference_price = min(
        offer.landed_price(max(largest, offer.moq))
        for offers_for_vendor in by_vendor.values()
        for offer in offers_for_vendor
    )

    harmonization = sum(
        d.annual_qty * (_incumbent_landed(d, sku_id) - reference_price) for d in demands
    )
    moq_waste = baseline - baseline_pure
    volume = savings - harmonization - moq_waste

    if savings < policy.min_savings_to_recommend:
        return None, ReviewItem(
            ref=sku_id,
            kind="consolidation_not_recommended",
            reason=(
                "consolidating this input at the currently quoted rates would cost more "
                "than the contracts already in place"
                if savings < 0
                else "savings do not justify the cross-brand coordination"
            ),
            detail=(
                f"{sku.name}: today ₹{baseline:,.0f}/yr across {len(brands)} brands; "
                f"consolidated at the fresh quotes ₹{optimized:,.0f}/yr "
                f"({savings:+,.0f})"
            ),
            value_at_stake=round(abs(savings), 2),
        )

    if overbought > 0:
        notes.append(
            f"{overbought:,.0f} {sku.uom}/yr is bought today only to clear minimum order "
            f"quantities; a single portfolio order removes it"
        )

    return (
        BundleOpportunity(
            sku_id=sku_id,
            sku_name=sku.name,
            uom=sku.uom,
            brands=brands,
            total_qty=total_qty,
            baseline_spend=round(baseline, 2),
            optimized_spend=round(optimized, 2),
            savings=round(savings, 2),
            savings_pct=round(100 * savings / baseline, 2) if baseline else 0.0,
            harmonization_savings=round(harmonization, 2),
            volume_savings=round(volume, 2),
            moq_waste_savings=round(moq_waste, 2),
            reference_price=round(reference_price, 4),
            allocations=allocations,
            unconstrained_spend=round(unconstrained, 2),
            unconstrained_savings=round(baseline - unconstrained, 2),
            policy_cost=round(optimized - unconstrained, 2),
            binding_constraint=binding,
            capacity_limited_vendor=cap_vendor,
            capacity_limited_gap_inr=round(cap_gap, 2),
            capacity_available=round(cap_available, 2),
            tier_gaps=_tier_gaps(used, by_vendor, policy, binding),
            notes=notes,
        ),
        None,
    )
