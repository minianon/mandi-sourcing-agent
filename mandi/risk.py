"""The risk sentinel.

Savings and risk are the same conversation. A recommendation that concentrates
70% of a critical extract with a vendor whose lead time just doubled is not a
saving, it is a stockout with a discount attached.

Every flag here carries a rupee exposure. "Supplier risk" as an adjective does
not survive a portfolio review; "₹7.2L of additional working capital" does.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from .catalog import CATALOG, VENDORS
from .policy import Policy
from .schema import BundleOpportunity, Demand, ExtractedSignal, Offer, RiskFlag


def assess(
    demands: list[Demand],
    offers: list[Offer],
    opportunities: list[BundleOpportunity],
    signals: list[ExtractedSignal],
    price_history: list[dict],
    vendor_history: list[dict],
    policy: Policy,
) -> list[RiskFlag]:
    flags: list[RiskFlag] = []

    by_sku: dict[str, list[Offer]] = defaultdict(list)
    for offer in offers:
        by_sku[offer.sku_id].append(offer)

    demand_by_sku: dict[str, list[Demand]] = defaultdict(list)
    for demand in demands:
        demand_by_sku[demand.sku_id].append(demand)

    opp_by_sku = {o.sku_id: o for o in opportunities}

    flags += _single_source(by_sku, demand_by_sku)
    shock = _price_shock(by_sku, demand_by_sku, price_history, policy)
    flags += shock
    flags += _lead_time_drift(offers, signals, opportunities, vendor_history, policy)
    flags += _capacity_ceiling(opportunities)
    flags += _moq_trap(by_sku, demand_by_sku)
    flags += _expiring_quotes(opportunities, offers, policy)

    # A sole supplier raising prices is not two coincidences.
    shocked = {f.sku_id for f in shock}
    for flag in flags:
        if flag.kind == "single_source" and flag.sku_id in shocked:
            flag.severity = "high"
            flag.headline = (
                f"{flag.headline} — and is exercising it: a price increase landed this cycle"
            )
            flag.recommended_action = (
                "Qualify a second printer before renegotiating. Without an alternate on the "
                "die record there is nothing to negotiate with."
            )

    order = {"high": 0, "medium": 1, "low": 2}
    flags.sort(key=lambda f: (order[f.severity], -f.exposure_inr))
    return flags


def _sku_baseline(demands: list[Demand], sku_id: str) -> float:
    """Landed spend on this input today, across every brand that buys it."""
    total = 0.0
    for d in demands:
        freight = (
            VENDORS.get(d.incumbent_vendor, {}).get("freight_per_uom", {}).get(sku_id, 0.0)
        )
        total += d.annual_qty * (d.incumbent_unit_price + freight)
    return total


def _single_source(by_sku, demand_by_sku) -> list[RiskFlag]:
    out = []
    for sku_id, offers in by_sku.items():
        vendors = {o.vendor for o in offers}
        if len(vendors) > 1:
            continue
        vendor = next(iter(vendors))
        spend = _sku_baseline(demand_by_sku.get(sku_id, []), sku_id)
        brands = sorted({d.brand for d in demand_by_sku.get(sku_id, [])})
        out.append(
            RiskFlag(
                sku_id=sku_id,
                kind="single_source",
                severity="high" if spend > 2_000_000 else "medium",
                headline=f"{CATALOG[sku_id].name} has exactly one approved supplier",
                detail=(
                    f"{vendor} is the only vendor with a live quote. "
                    f"{len(brands)} brands ({', '.join(brands)}) depend on it for "
                    f"₹{spend:,.0f}/yr of spend."
                ),
                exposure_inr=round(spend, 2),
                recommended_action=(
                    f"Qualify a second source for {sku_id}. Until then this line has no "
                    f"negotiating position and no continuity plan."
                ),
            )
        )
    return out


def _price_shock(by_sku, demand_by_sku, price_history, policy) -> list[RiskFlag]:
    hist: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in price_history:
        hist[(row["sku_id"], row["vendor"])].append(float(row["unit_price_ex_gst"]))

    out = []
    for sku_id, offers in by_sku.items():
        total_qty = sum(d.annual_qty for d in demand_by_sku.get(sku_id, []))
        if not total_qty:
            continue
        for offer in offers:
            past = hist.get((sku_id, offer.vendor))
            if not past or len(past) < 2:
                continue
            reference = median(past)
            quoted = offer.ex_works_price(total_qty)
            if quoted <= reference * (1 + policy.price_shock_pct):
                continue
            delta_pct = 100 * (quoted - reference) / reference
            out.append(
                RiskFlag(
                    sku_id=sku_id,
                    kind="price_shock",
                    severity="high" if delta_pct > 15 else "medium",
                    headline=(
                        f"{offer.vendor} has quoted {delta_pct:.1f}% above its own "
                        f"trailing price for {CATALOG[sku_id].name}"
                    ),
                    detail=(
                        f"Quoted ₹{quoted:,.4f}/{CATALOG[sku_id].uom} at portfolio volume "
                        f"against a trailing median of ₹{reference:,.4f}. At "
                        f"{total_qty:,.0f} {CATALOG[sku_id].uom}/yr that is "
                        f"₹{(quoted - reference) * total_qty:,.0f} of incremental cost."
                    ),
                    exposure_inr=round((quoted - reference) * total_qty, 2),
                    recommended_action=(
                        "Do not consolidate onto this quote. Challenge the increase against "
                        "the published index for the input cost the vendor is citing."
                    ),
                )
            )
    return out


def _lead_time_drift(offers, signals, opportunities, vendor_history, policy) -> list[RiskFlag]:
    prior = {
        (row["vendor"], row["sku_id"]): int(row["prior_lead_time_days"]) for row in vendor_history
    }

    # Latest known lead time per (vendor, sku): a signal outranks the quote it revises.
    latest: dict[tuple[str, str], tuple[int, str]] = {}
    for offer in offers:
        if offer.lead_time_days:
            latest[(offer.vendor, offer.sku_id)] = (offer.lead_time_days, offer.source_doc)
    for signal in signals:
        if not signal.lead_time_days:
            continue
        for (vendor, sku_id) in list(prior):
            if vendor.lower() in signal.vendor_name.lower() or signal.vendor_name.lower() in vendor.lower():
                if (vendor, sku_id) in latest or (vendor, sku_id) in prior:
                    latest[(vendor, sku_id)] = (signal.lead_time_days, "supplier correspondence")

    alloc: dict[tuple[str, str], tuple[float, float]] = {}
    for opp in opportunities:
        for a in opp.allocations:
            alloc[(a.vendor, opp.sku_id)] = (a.qty, a.landed_price)

    out = []
    for (vendor, sku_id), (now, source) in latest.items():
        was = prior.get((vendor, sku_id))
        if was is None or now - was <= policy.lead_time_drift_days:
            continue
        qty, price = alloc.get((vendor, sku_id), (0.0, 0.0))
        extra_wc = qty * ((now - was) / 365.0) * price
        out.append(
            RiskFlag(
                sku_id=sku_id,
                kind="lead_time_drift",
                severity="high" if now >= was * 2 else "medium",
                headline=(
                    f"{vendor} lead time on {CATALOG[sku_id].name} has moved "
                    f"{was} → {now} days"
                ),
                detail=(
                    f"Picked up from {source}, not from a system of record. Covering the "
                    f"additional {now - was} days on the {qty:,.0f} "
                    f"{CATALOG[sku_id].uom}/yr allocated to this vendor ties up roughly "
                    f"₹{extra_wc:,.0f} of extra working capital in safety stock."
                ),
                exposure_inr=round(extra_wc, 2),
                recommended_action=(
                    "Re-plan on a rolling schedule and hold the allocation split until the "
                    "vendor's expansion line is commissioned."
                ),
            )
        )
    return out


def _capacity_ceiling(opportunities) -> list[RiskFlag]:
    out = []
    for opp in opportunities:
        if not opp.capacity_limited_vendor or opp.capacity_limited_gap_inr <= 0:
            continue
        uom = CATALOG[opp.sku_id].uom
        out.append(
            RiskFlag(
                sku_id=opp.sku_id,
                kind="capacity_ceiling",
                severity="medium",
                headline=(
                    f"{opp.capacity_limited_vendor} has the best price sheet for "
                    f"{opp.sku_name} and cannot make the volume"
                ),
                detail=(
                    f"They quote the lowest landed rate at our {opp.total_qty:,.0f} "
                    f"{uom}/yr but can produce {opp.capacity_available:,.0f} {uom}/yr. "
                    f"Buying instead from a supplier that can cover the whole line costs "
                    f"₹{opp.capacity_limited_gap_inr:,.0f}/yr more."
                ),
                exposure_inr=round(opp.capacity_limited_gap_inr, 2),
                recommended_action=(
                    "That figure is the annual budget available for funding the vendor's "
                    "capacity expansion, or for qualifying a third source at their rate."
                ),
            )
        )
    return out


def _moq_trap(by_sku, demand_by_sku) -> list[RiskFlag]:
    out = []
    for sku_id, offers in by_sku.items():
        moq = min(o.moq for o in offers)
        stranded = [d for d in demand_by_sku.get(sku_id, []) if d.annual_qty < moq]
        if not stranded:
            continue
        overbuy = sum(moq - d.annual_qty for d in stranded)
        price = min(o.landed_price(moq) for o in offers)
        out.append(
            RiskFlag(
                sku_id=sku_id,
                kind="moq_trap",
                severity="medium",
                headline=(
                    f"{len(stranded)} brands individually cannot clear the "
                    f"{moq:,.0f} {CATALOG[sku_id].uom} minimum on {CATALOG[sku_id].name}"
                ),
                detail=(
                    f"{', '.join(d.brand for d in stranded)} each buy up to the minimum and "
                    f"carry the difference — {overbuy:,.0f} {CATALOG[sku_id].uom}/yr, roughly "
                    f"₹{overbuy * price:,.0f} of stock bought to satisfy a supplier's batch "
                    f"size rather than a consumer."
                ),
                exposure_inr=round(overbuy * price, 2),
                recommended_action=(
                    "Raise one portfolio order against a single MOQ and allocate internally."
                ),
            )
        )
    return out


def _expiring_quotes(opportunities, offers, policy) -> list[RiskFlag]:
    """One flag for the whole portfolio, not one per line.

    Every quote in a procurement inbox is expiring; a register with eight rows
    saying so is a register nobody reads. What matters is the single number:
    how much of the recommendation goes away if we do not act this month.
    """
    validity = {(o.vendor, o.sku_id): o.valid_until_days for o in offers if o.valid_until_days}

    at_risk, lines, soonest = 0.0, [], None
    for opp in opportunities:
        windows = [
            validity[(a.vendor, opp.sku_id)]
            for a in opp.allocations
            if (a.vendor, opp.sku_id) in validity
        ]
        if not windows or min(windows) > policy.quote_expiry_warning_days:
            continue
        at_risk += opp.savings
        lines.append(f"{opp.sku_name} ({min(windows)}d)")
        soonest = min(windows) if soonest is None else min(soonest, min(windows))

    if not lines:
        return []

    return [
        RiskFlag(
            sku_id="portfolio",
            kind="quote_expiry",
            severity="medium" if (soonest or 99) <= 15 else "low",
            headline=(
                f"₹{at_risk:,.0f}/yr of the recommended savings is priced off quotes that "
                f"lapse within {policy.quote_expiry_warning_days} days"
            ),
            detail=(
                f"Affected: {', '.join(lines)}. Once validity runs out each vendor is free "
                f"to reprice, and the negotiating position built by combining volume goes "
                f"back to zero."
            ),
            exposure_inr=round(at_risk, 2),
            recommended_action=(
                "Convert these into rate contracts inside the validity window. The internal "
                "allocation split between brands can be settled afterwards."
            ),
        )
    ]
