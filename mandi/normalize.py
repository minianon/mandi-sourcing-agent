"""Turn probabilistic extractions into comparable, deterministic Offers.

Nothing here is clever. It is arithmetic and refusal: convert units, strip GST,
add freight, and reject anything that cannot be made comparable rather than
guessing. Every rejection becomes a review item with a human-readable reason —
silent coercion is how a per-1000-pieces quote gets compared against a per-piece
quote and a brand signs a purchase order at a thousand times the intended price.
"""

from __future__ import annotations

from .catalog import (
    CATALOG,
    VENDORS,
    UOMConversionError,
    parse_qty_uom,
    parse_uom,
    resolve_sku,
    resolve_vendor,
    to_ex_gst,
)
from .policy import Policy
from .schema import ExtractedQuote, Offer, PriceBreak, ReviewItem


def normalize_quote(
    quote: ExtractedQuote, source_doc: str, policy: Policy
) -> tuple[Offer | None, ReviewItem | None]:
    """Best effort, loudly. Returns (offer, review_item) — at most one is set."""

    def reject(kind: str, reason: str) -> tuple[None, ReviewItem]:
        return None, ReviewItem(
            ref=source_doc,
            kind=kind,
            reason=reason,
            detail=f"{quote.vendor_name} — {quote.item_description[:90]}",
        )

    vendor, vendor_conf = resolve_vendor(quote.vendor_name)
    if vendor is None:
        return reject(
            "unknown_vendor",
            f"vendor {quote.vendor_name!r} does not match any approved supplier "
            f"(best match scored {vendor_conf})",
        )

    sku_id, sku_conf, sku_note = resolve_sku(quote.item_description, quote.spec_notes or "")
    if sku_id is None:
        return reject("unresolved_sku", sku_note or "item did not match the canonical catalogue")

    sku = CATALOG[sku_id]

    try:
        price_uom, price_mult = parse_uom(quote.quoted_uom)
        qty_uom, qty_mult = parse_qty_uom(quote.qty_uom)
    except UOMConversionError as exc:
        return reject("unparseable_unit", str(exc))

    if price_uom != sku.uom or qty_uom != sku.uom:
        return reject(
            "unit_mismatch",
            f"quote is priced in {price_uom} and counted in {qty_uom}, "
            f"but {sku_id} is tracked in {sku.uom}",
        )

    if not quote.price_breaks:
        return reject("no_price", "no price slab could be read from this document")

    breaks = [
        PriceBreak(
            min_qty=round(b.min_qty * qty_mult, 4),
            unit_price=round(to_ex_gst(b.unit_price, quote.gst_inclusive) * price_mult, 6),
        )
        for b in quote.price_breaks
    ]
    breaks.sort(key=lambda b: b.min_qty)

    meta = VENDORS[vendor]
    freight = meta["freight_per_uom"].get(sku_id)
    if freight is None:
        return reject(
            "no_freight_basis",
            f"no freight rate on record for {vendor} → {sku_id}; landed cost is not computable",
        )

    if quote.monthly_capacity:
        try:
            _, cap_mult = parse_qty_uom(quote.capacity_uom or quote.qty_uom)
        except UOMConversionError:
            cap_mult = qty_mult
        annual_capacity = quote.monthly_capacity * cap_mult * 12
    else:
        annual_capacity = meta["annual_capacity"].get(sku_id, float("inf"))

    moq = (quote.moq or breaks[0].min_qty) * qty_mult

    notes = []
    if quote.gst_inclusive:
        notes.append("quoted GST-inclusive; converted to ex-GST for comparison")
    if price_mult != 1.0:
        notes.append(f"priced {quote.quoted_uom}; converted to per {sku.uom}")
    if qty_mult != 1.0:
        notes.append(f"volumes stated in {quote.qty_uom}; converted to {sku.uom}")
    if sku_conf < 0.8:
        notes.append(f"item matched to {sku_id} at {sku_conf} similarity")

    offer = Offer(
        offer_id=f"{source_doc}:{vendor}:{sku_id}",
        vendor=vendor,
        sku_id=sku_id,
        price_breaks=breaks,
        freight_per_uom=freight,
        moq=moq,
        lead_time_days=quote.lead_time_days or 0,
        annual_capacity=annual_capacity,
        valid_until_days=quote.validity_days or 0,
        confidence=min(quote.confidence, vendor_conf, max(sku_conf, 0.5)),
        source_doc=source_doc,
        notes="; ".join(notes),
    )

    if offer.confidence < policy.min_confidence_for_auto:
        return None, ReviewItem(
            ref=source_doc,
            kind="low_confidence_extraction",
            reason=quote.confidence_reason,
            detail=(
                f"{vendor} — {sku_id} — extraction confidence {offer.confidence:.2f} "
                f"is below the {policy.min_confidence_for_auto:.2f} threshold for "
                f"automatic use; held out of the optimisation"
            ),
        )

    return offer, None
