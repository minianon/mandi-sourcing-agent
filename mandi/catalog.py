"""The canonical layer: SKU taxonomy, vendor registry, unit conversion, alias resolution.

This is the unglamorous part of the system and also the part that actually creates
the moat. Two brands buying "the same" amber bottle from two vendors under two
different names is invisible to an ERP; it is the entire opportunity here.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .schema import CanonicalSKU

# ---------------------------------------------------------------------------
# Canonical SKU taxonomy
# ---------------------------------------------------------------------------

CATALOG: dict[str, CanonicalSKU] = {
    s.sku_id: s
    for s in [
        CanonicalSKU(
            sku_id="PKG-PET-AMBER-200",
            name="Amber PET bottle, 200 ml, 24-410 neck",
            category="primary_packaging",
            uom="piece",
            spec={"material": "PET", "colour": "amber", "volume_ml": 200, "neck": "24-410"},
            aliases=(
                "amber pet bottle 200ml",
                "200 ml amber pet 24/410",
                "pet bottle amber 200ml 24-410",
                "amber bottle 200 ml",
                "200ml amber pet bottle",
                "amber pet bottle",
                # Reps abbreviate. The system has to meet them where they type.
                "amber 200ml",
                "amber 200 ml",
            ),
        ),
        CanonicalSKU(
            sku_id="PKG-CAP-DISC-24",
            name="Disc-top cap, 24-410, white PP",
            category="primary_packaging",
            uom="piece",
            spec={"material": "PP", "colour": "white", "neck": "24-410", "type": "disc-top"},
            aliases=(
                "disc top cap 24-410 white",
                "24mm disc cap white",
                "white pp disctop 24/410",
                "24-410 disc top closure",
                "disc top cap",
            ),
        ),
        CanonicalSKU(
            sku_id="ING-ASHW-KSM-5",
            name="Ashwagandha root extract, 5% withanolides",
            category="active_ingredient",
            uom="kg",
            spec={"botanical": "Withania somnifera", "part": "root", "assay_pct": 5.0},
            aliases=(
                "ashwagandha extract 5% withanolides",
                "ashwagandha root ext 5%",
                "withania somnifera 5% withanolides",
                "ashwa extract 5 percent",
                "ashwagandha extract",
            ),
        ),
        CanonicalSKU(
            sku_id="ING-NIAC-99",
            name="Niacinamide USP, 99% assay",
            category="active_ingredient",
            uom="kg",
            spec={"inci": "Niacinamide", "grade": "USP", "assay_pct": 99.0},
            aliases=(
                "niacinamide usp 99%",
                "vitamin b3 niacinamide usp",
                "niacinamide 99 pct usp grade",
                "niacinamide usp",
            ),
        ),
        CanonicalSKU(
            sku_id="PKG-MONO-CTN-300",
            name="Monocarton, 300 GSM FBB, 4-colour offset",
            category="secondary_packaging",
            uom="piece",
            spec={"board": "FBB", "gsm": 300, "print": "4-colour offset"},
            aliases=(
                "monocarton 300 gsm fbb 4 colour",
                "mono carton 300gsm 4c",
                "300 gsm fbb carton four colour",
                "monocarton",
            ),
        ),
    ]
}

# Specs we will NOT silently treat as equivalent. If a quote's spec conflicts on
# any of these, it is a different SKU and must not enter the same bundle.
SPEC_GUARDS = {
    "ING-ASHW-KSM-5": ("assay_pct",),
    "ING-NIAC-99": ("assay_pct",),
    "PKG-MONO-CTN-300": ("gsm",),
}

# ---------------------------------------------------------------------------
# Vendor registry
# ---------------------------------------------------------------------------

VENDORS: dict[str, dict] = {
    "Vardhman Polymers": {
        "aliases": ("vardhman polymers pvt ltd", "vardhman poly", "vardhman"),
        "location": "Daman",
        "freight_per_uom": {"PKG-PET-AMBER-200": 0.22, "PKG-CAP-DISC-24": 0.08},
        "annual_capacity": {"PKG-PET-AMBER-200": 900_000, "PKG-CAP-DISC-24": 1_200_000},
    },
    "Shakti Plastopack": {
        "aliases": ("shakti plastopack llp", "shakti plasto", "shakti"),
        "location": "Vadodara",
        "freight_per_uom": {"PKG-PET-AMBER-200": 0.35, "PKG-CAP-DISC-24": 0.12},
        "annual_capacity": {"PKG-PET-AMBER-200": 1_400_000, "PKG-CAP-DISC-24": 900_000},
    },
    "Nutra Herbals India": {
        "aliases": ("nutra herbals india pvt ltd", "nutra herbals", "nutraherbals"),
        "location": "Indore",
        "freight_per_uom": {"ING-ASHW-KSM-5": 18.0},
        "annual_capacity": {"ING-ASHW-KSM-5": 12_000},
    },
    "Sanjeevani Botanicals": {
        "aliases": ("sanjeevani botanicals pvt ltd", "sanjeevani botanical", "sanjeevani"),
        "location": "Neemuch",
        "freight_per_uom": {"ING-ASHW-KSM-5": 26.0},
        # Deliberately tight: 400 kg/month. The optimizer will want more than this.
        "annual_capacity": {"ING-ASHW-KSM-5": 4_800},
    },
    "Prakash Printers": {
        "aliases": ("prakash printers & packaging", "prakash printers and packaging", "prakash"),
        "location": "Sivakasi",
        "freight_per_uom": {"PKG-MONO-CTN-300": 0.18},
        "annual_capacity": {"PKG-MONO-CTN-300": 2_000_000},
    },
    "Zenith Fine Chem": {
        "aliases": ("zenith fine chem pvt ltd", "zenith finechem", "zenith"),
        "location": "Ankleshwar",
        "freight_per_uom": {"ING-NIAC-99": 22.0},
        "annual_capacity": {"ING-NIAC-99": 9_000},
    },
}

BRANDS = [
    "Aurea",
    "Bramha",
    "Curio",
    "Dhara",
    "Ember",
    "Flora",
    "Gully",
    "Halo",
]

# ---------------------------------------------------------------------------
# Unit conversion
# ---------------------------------------------------------------------------

# Multiplier converts "price per quoted unit" -> "price per canonical unit".
# e.g. quoted per 1000 pcs at 8400 -> per piece = 8400 / 1000, so factor 1/1000.
_UOM_PATTERNS: list[tuple[str, str, float]] = [
    # (regex, canonical uom, price multiplier)
    (r"per\s*(?:1000|1,000|thousand|k)\s*(?:pcs?|pieces?|nos?|units?)", "piece", 1 / 1000),
    (r"/\s*(?:1000|1,000)\s*(?:pcs?|pieces?|nos?)", "piece", 1 / 1000),
    (r"per\s*(?:100)\s*(?:pcs?|pieces?|nos?)", "piece", 1 / 100),
    (r"per\s*(?:pc|pcs|piece|pieces|no|nos|unit|units|each|ea)\b", "piece", 1.0),
    (r"\bper\s*bottle\b", "piece", 1.0),
    (r"\bper\s*cap\b", "piece", 1.0),
    (r"\bper\s*carton\b", "piece", 1.0),
    (r"per\s*(?:mt|metric\s*ton|tonne|ton)\b", "kg", 1 / 1000),
    (r"per\s*kgs?\b", "kg", 1.0),
    (r"per\s*kilo(?:gram)?s?\b", "kg", 1.0),
    (r"per\s*500\s*(?:g|gm|gms|gram|grams)\b", "kg", 2.0),
    (r"per\s*250\s*(?:g|gm|gms|gram|grams)\b", "kg", 4.0),
    (r"per\s*100\s*(?:g|gm|gms|gram|grams)\b", "kg", 10.0),
    (r"per\s*(?:g|gm|gms|gram|grams)\b", "kg", 1000.0),
]

# Quantity multiplier converts "qty in quoted unit" -> "qty in canonical unit".
# It is the reciprocal of the price multiplier.
GST_RATE = 0.18


class UOMConversionError(ValueError):
    pass


def parse_uom(quoted_uom: str) -> tuple[str, float]:
    """Return (canonical_uom, price_multiplier) for a verbatim vendor unit string.

    Raises UOMConversionError when the unit is not recognised — silently guessing
    here is how a 10x pricing error reaches a purchase order.
    """
    text = quoted_uom.strip().lower().replace("₹", "").replace("rs.", "").replace("rs", "")
    text = re.sub(r"\s+", " ", text)
    if not text.startswith("per") and "/" not in text:
        text = "per " + text
    for pattern, uom, mult in _UOM_PATTERNS:
        if re.search(pattern, text):
            return uom, mult
    raise UOMConversionError(f"Unrecognised unit of measure: {quoted_uom!r}")


_QTY_UOM_PATTERNS: list[tuple[str, str, float]] = [
    # (regex, canonical uom, quantity multiplier)
    (r"\b(?:mt|metric\s*tons?|tonnes?|tons?)\b", "kg", 1000.0),
    (r"\bkgs?\b|\bkilo(?:gram)?s?\b", "kg", 1.0),
    (r"\b(?:gm?s?|grams?)\b", "kg", 0.001),
    (r"\b(?:pcs?|pieces?|nos?|units?|bottles?|caps?|cartons?|each|ea)\b", "piece", 1.0),
]


def parse_qty_uom(qty_uom: str) -> tuple[str, float]:
    """Return (canonical_uom, quantity_multiplier) for a verbatim quantity unit."""
    text = re.sub(r"\s+", " ", qty_uom.strip().lower())
    for pattern, uom, mult in _QTY_UOM_PATTERNS:
        if re.search(pattern, text):
            return uom, mult
    raise UOMConversionError(f"Unrecognised quantity unit: {qty_uom!r}")


def scan_vendor(text: str) -> tuple[str | None, float]:
    """Find the vendor a free-text document is about, by mention frequency.

    Used for chats and emails, where there is no letterhead to read.
    """
    hay = _norm(text)
    counts: dict[str, int] = {}
    for canonical, meta in VENDORS.items():
        total = 0
        for candidate in (canonical, *meta["aliases"]):
            total += hay.count(_norm(candidate))
        if total:
            counts[canonical] = total
    if not counts:
        return None, 0.0
    winner = max(counts, key=lambda k: counts[k])
    share = counts[winner] / sum(counts.values())
    return winner, round(min(0.99, 0.6 + 0.4 * share), 3)


def to_ex_gst(price: float, gst_inclusive: bool | None) -> float:
    """We buy on input-tax-credit terms, so all comparison happens ex-GST."""
    return round(price / (1 + GST_RATE), 4) if gst_inclusive else price


# ---------------------------------------------------------------------------
# Entity resolution
# ---------------------------------------------------------------------------


def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9%\s]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def resolve_vendor(raw_name: str) -> tuple[str | None, float]:
    """Map a vendor string to the canonical vendor. Returns (vendor, confidence)."""
    n = _norm(raw_name)
    for canonical, meta in VENDORS.items():
        if n == _norm(canonical):
            return canonical, 1.0
        for alias in meta["aliases"]:
            if n == _norm(alias):
                return canonical, 0.98
    best, best_score = None, 0.0
    for canonical, meta in VENDORS.items():
        for candidate in (canonical, *meta["aliases"]):
            score = _similarity(raw_name, candidate)
            if score > best_score:
                best, best_score = canonical, score
    return (best, round(best_score, 3)) if best_score >= 0.72 else (None, round(best_score, 3))


_ASSAY_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_GSM_RE = re.compile(r"(\d{2,4})\s*gsm")


def _extract_spec_signals(text: str) -> dict:
    """Pull spec-bearing numbers out of free text.

    Percentages that belong to a tax rate are not assay values; treating
    'GST @ 18%' as an 18% assay would silently reject every matching SKU.
    """
    out: dict = {}
    low = text.lower()
    for m in _ASSAY_RE.finditer(low):
        prefix = low[max(0, m.start() - 14) : m.start()]
        if "gst" in prefix or "tax" in prefix or "discount" in prefix:
            continue
        out["assay_pct"] = float(m.group(1))
        break
    if m := _GSM_RE.search(low):
        out["gsm"] = float(m.group(1))
    return out


def resolve_sku(description: str, spec_notes: str = "") -> tuple[str | None, float, str]:
    """Map a vendor's free-text item description to a canonical SKU.

    Returns (sku_id, confidence, note). A spec conflict on a guarded field
    (assay %, GSM) hard-fails the match rather than degrading it — a 2.5%
    ashwagandha extract is not a cheap 5% extract, it is a different product.
    """
    haystack = f"{description} {spec_notes}".strip()
    best_sku, best_score = None, 0.0
    for sku in CATALOG.values():
        for candidate in (sku.name, *sku.aliases):
            score = _similarity(haystack, candidate)
            # Token-overlap boost: descriptions carry extra words we don't care about.
            cand_tokens = set(_norm(candidate).split())
            hay_tokens = set(_norm(haystack).split())
            if cand_tokens:
                score = max(score, len(cand_tokens & hay_tokens) / len(cand_tokens) * 0.95)
            if score > best_score:
                best_sku, best_score = sku.sku_id, score

    if best_sku is None or best_score < 0.55:
        return None, round(best_score, 3), "no canonical SKU matched"

    signals = _extract_spec_signals(haystack)
    for guarded in SPEC_GUARDS.get(best_sku, ()):
        expected = CATALOG[best_sku].spec.get(guarded)
        found = signals.get(guarded)
        if expected is not None and found is not None and abs(found - float(expected)) > 1e-6:
            return (
                None,
                round(best_score, 3),
                f"spec conflict on {guarded}: quote says {found}, canonical SKU is {expected}",
            )

    return best_sku, round(best_score, 3), ""
