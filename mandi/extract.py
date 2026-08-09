"""The extraction layer — the only place in MANDI where a model is allowed to run.

Two implementations behind one interface:

  ClaudeExtractor     production path. Reads any procurement document and returns
                      a validated ExtractionEnvelope via structured outputs.

  HeuristicExtractor  a hand-written regex baseline so the demo runs with no API
                      key and no network. It is NOT a general solution — it was
                      written against these exact documents and will fall over on
                      the sixth vendor's template. That is the argument for the
                      model, and the pipeline measures the gap rather than hiding
                      it: watch the review-queue count change between modes.
"""

from __future__ import annotations

import os
import re
from typing import Protocol

from .catalog import UOMConversionError, parse_qty_uom, scan_vendor
from .ingest import SourceDoc
from .schema import ExtractedQuote, ExtractedSignal, ExtractionEnvelope, PriceBreakIn

DEFAULT_MODEL = "claude-opus-5"


class Extractor(Protocol):
    name: str

    def extract(self, doc: SourceDoc) -> ExtractionEnvelope: ...


# ---------------------------------------------------------------------------
# Production path — Claude
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are the extraction agent inside a cross-portfolio sourcing system for a house \
of Indian consumer brands. You read raw procurement documents — vendor quotation \
PDFs, WhatsApp threads with sales reps, and supplier emails — and return exactly \
what they say.

You extract. You do not evaluate, compare, recommend, or compute. A separate \
deterministic layer does the arithmetic and the vendor selection. Your only job is \
to make messy documents machine-readable without distorting them.

Rules that matter more than they look:

1. Quote the document, not your inference. If a rate is written as 9,600 per 1000 \
   pieces, quoted_uom is "per 1000 pcs" and unit_price is 9600 — never pre-divide. \
   Normalisation happens downstream and it needs the original units to be honest.

2. quoted_uom and qty_uom are usually different. "Rs 2380 per kg, 1 MT and above" \
   means quoted_uom "per kg" and qty_uom "MT" with min_qty 1. Do not silently \
   convert MT to kg.

3. Indian numbering is normal here. "1,00,000" is one hundred thousand. "3 lakh" is \
   300000. "1.2 lakh" is 120000. "20,00,000" is two million. Convert these to plain \
   integers.

4. A flat price with no slabs is one price break whose min_qty is the MOQ.

5. Conversations supersede themselves. If a rep quotes a price and later revises or \
   withdraws it, extract the FINAL standing offer and say so in confidence_reason. \
   If you cannot tell which price stands, extract your best reading and set \
   confidence below 0.5 — a flagged uncertainty costs a two-minute human check; a \
   confident wrong number reaches a purchase order.

6. Record gst_inclusive only when the document states it. Guessing here mis-states \
   every price by 18%.

7. Emails and chats often carry no price at all but do carry lead-time changes, \
   capacity limits, shortage warnings or price-increase notices. Those go in \
   `signals`. A document may legitimately produce zero quotes.

8. Never invent a field. Leave it null. Null is information; a plausible \
   fabrication is not.

Set confidence per quote, honestly. Reserve values above 0.9 for a clean printed \
quotation where every field is explicit.
"""

USER_TEMPLATE = """\
Source: {channel}
Document id: {doc_id}

--- BEGIN DOCUMENT ---
{text}
--- END DOCUMENT ---

Extract every priced offer and every operational signal in this document."""


class ClaudeExtractor:
    """Structured extraction over the Messages API.

    The system prompt is a stable prefix and is cached; across 30 brands and
    thousands of documents a month, that is most of the token bill.
    """

    name = "claude"

    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        import anthropic  # imported lazily so the offline path needs no SDK

        self.client = anthropic.Anthropic()
        self.model = model

    def extract(self, doc: SourceDoc) -> ExtractionEnvelope:
        response = self.client.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[
                {
                    "role": "user",
                    "content": USER_TEMPLATE.format(
                        channel=doc.channel, doc_id=doc.doc_id, text=doc.text
                    ),
                }
            ],
            output_format=ExtractionEnvelope,
        )
        if response.stop_reason == "refusal":
            raise RuntimeError(f"Extraction refused for {doc.doc_id}")
        return response.parsed_output or ExtractionEnvelope(quotes=[], signals=[])


# ---------------------------------------------------------------------------
# Offline path — deterministic baseline
# ---------------------------------------------------------------------------

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SCALE = {
    "k": 1e3,
    "lakh": 1e5,
    "lakhs": 1e5,
    "lac": 1e5,
    "lacs": 1e5,
    "cr": 1e7,
    "crore": 1e7,
    "crores": 1e7,
}
_SLAB_CUE = re.compile(r"\b(?:and\s+above|&\s*above|above|onwards?)\b", re.I)
_PAIR = re.compile(
    r"(\d+(?:\.\d+)?)\s*(k|lakhs?|lacs?|crores?|cr)?\s*\+?\s*=\s*(\d+(?:\.\d+)?)", re.I
)

_PRICE_UOM_PATTERNS = [
    (r"per\s*1,?000\s*(?:pcs|pieces|nos)", "per 1000 pcs"),
    (r"per\s*100\s*(?:g|gm|gms|grams?)\b", "per 100 g"),
    (r"per\s*kgs?\b", "per kg"),
    (r"per\s*(?:mt|metric\s*tons?|tonnes?)\b", "per MT"),
    (r"per\s*(?:pcs?|pieces?|nos?|each)\b", "per piece"),
    (r"per\s*cartons?\b", "per carton"),
    (r"per\s*bottles?\b", "per piece"),
]
_QTY_UNIT_TOKEN = re.compile(r"\b(mt|metric\s*tons?|tonnes?|kgs?|pcs?|pieces?|nos?|cartons?)\b", re.I)

_MOQ = re.compile(
    r"(?:moq|minimum\s+order\s+quantity)\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*"
    r"(mt|kgs?|pcs?|pieces?|cartons?|nos?)?",
    re.I,
)
_LEAD = re.compile(r"(?:lead\s*time|delivery)\s*[:\-]?\s*(?:is\s*)?(\d+)\s*days", re.I)
# Language that means "the number I gave you earlier no longer stands".
# Deliberately narrow: a printed quotation saying "rates revised this cycle" is
# not ambiguous, it is just a price increase.
_SUPERSEDE = re.compile(
    r"\b(?:please\s+ignore|ignore\s+the|disregard|supersede[sd]?|instead\s+of|"
    r"final\s+from\s+our\s+side|this\s+is\s+our\s+best)\b",
    re.I,
)


def _f(raw: str) -> float:
    return float(raw.replace(",", ""))


def _scale_of(token: str | None) -> float:
    if not token:
        return 1.0
    return _SCALE.get(token.lower(), _SCALE.get(token.lower().rstrip("s"), 1.0))


def _scaled(raw: str, tail: str) -> float:
    """Apply an Indian magnitude suffix if one immediately follows the number."""
    m = re.match(r"\s*(k|lakhs?|lacs?|crores?|cr)\b", tail, re.I)
    return _f(raw) * _scale_of(m.group(1) if m else None)


def _first(pattern: str, text: str, group: int = 1) -> str | None:
    m = re.search(pattern, text, re.I)
    return m.group(group) if m else None


def _detect_price_uom(text: str) -> str | None:
    low = text.lower()
    for pattern, label in _PRICE_UOM_PATTERNS:
        if re.search(pattern, low):
            return label
    return None


def _detect_qty_uom(text: str, line_hints: list[str]) -> str:
    for hint in line_hints:
        if m := _QTY_UNIT_TOKEN.search(hint):
            return m.group(1)
    if m := _MOQ.search(text):
        if m.group(2):
            return m.group(2)
    if m := _QTY_UNIT_TOKEN.search(text):
        return m.group(1)
    return "pcs"


def _detect_gst_inclusive(text: str) -> bool | None:
    low = text.lower()
    if re.search(r"inclusive of gst|gst inclusive|incl\.? gst", low):
        return True
    if re.search(r"gst extra|exclusive of gst|plus gst|gst\s*@?\s*\d+%?\s*extra", low):
        return False
    return None


def _detect_validity(text: str) -> int | None:
    for m in re.finditer(r"valid", text, re.I):
        window = text[m.end() : m.end() + 120]
        if d := re.search(r"(\d+)\s*days", window, re.I):
            return int(d.group(1))
    return None


_CAPACITY_PATTERNS = [
    # "Capacity: 1,20,000 pcs per month", "capacity 1 lakh pcs per month"
    # The \b after the magnitude group matters: without it, the 'k' of 'kg'
    # parses as 'thousand' and every ingredient capacity is 1000x too large.
    r"(?:capacit\w*|capabilit\w*)[^\d]{0,60}?([\d,]+(?:\.\d+)?)\s*(k|lakhs?|lacs?|crores?|cr)?\b"
    r"\s*(kgs?|mt|pcs?|pieces?|nos?|cartons?)?",
    # "...remains 400 kg per month..."
    r"([\d,]+(?:\.\d+)?)\s*(k|lakhs?|lacs?|crores?|cr)?\b\s*"
    r"(kgs?|mt|pcs?|pieces?|nos?|cartons?)?\s*per\s*month",
]


def _detect_capacity(text: str) -> tuple[float | None, str]:
    """Monthly output the vendor says it can actually deliver, and its unit.

    The unit is captured separately because it routinely differs from the unit
    the slabs are written in — a vendor will quote volume in MT and capacity in
    kg in the same breath. Line wrapping in emails also splits 'per month'
    across a newline, so this runs against whitespace-collapsed text.
    """
    flat = re.sub(r"\s+", " ", text)
    for pattern in _CAPACITY_PATTERNS:
        if m := re.search(pattern, flat, re.I):
            return _f(m.group(1)) * _scale_of(m.group(2)), (m.group(3) or "")
    return None, ""


def _price_breaks(text: str) -> tuple[list[PriceBreakIn], list[str]]:
    """Pull volume slabs out of a document. Returns (breaks, lines_they_came_from)."""
    breaks: list[PriceBreakIn] = []
    hints: list[str] = []

    # Form A: several slabs compressed onto one chat line, "1 lakh+ = 2.35, 3 lakh+ = 2.15"
    pairs = _PAIR.findall(text)
    if len(pairs) >= 2:
        for qty_raw, scale, price_raw in pairs:
            qty = _f(qty_raw) * (_SCALE.get(scale.lower().rstrip("s"), 1.0) if scale else 1.0)
            breaks.append(PriceBreakIn(min_qty=qty, unit_price=_f(price_raw)))
        return breaks, hints

    # Form B: one slab per line, "50,000 and above ... 9,600.00"
    for line in text.splitlines():
        if "+/-" in line or "±" in line:
            continue
        if not _SLAB_CUE.search(line):
            continue
        nums = list(_NUM.finditer(line))
        if len(nums) < 2:
            continue
        qty_m, price_m = nums[0], nums[-1]
        qty = _scaled(qty_m.group(0), line[qty_m.end() : qty_m.end() + 10])
        breaks.append(PriceBreakIn(min_qty=qty, unit_price=_f(price_m.group(0))))
        hints.append(line)

    return breaks, hints


def _plausibility(breaks: list[PriceBreakIn], qty_uom: str) -> tuple[float, list[str]]:
    """How much should we distrust what we just parsed?"""
    penalty, notes = 0.0, []
    if not breaks:
        return 1.0, ["no price slabs found"]

    try:
        _, qty_mult = parse_qty_uom(qty_uom)
    except UOMConversionError:
        qty_mult = 1.0

    canonical_qty = [b.min_qty * qty_mult for b in breaks]
    if any(q < 50 for q in canonical_qty):
        penalty += 0.45
        notes.append("a slab minimum is implausibly small — quantity and price may be transposed")

    ordered = sorted(zip(canonical_qty, [b.unit_price for b in breaks]))
    prices = [p for _, p in ordered]
    if len(prices) > 1 and any(b > a for a, b in zip(prices, prices[1:])):
        penalty += 0.25
        notes.append("unit price does not fall monotonically with volume")

    return penalty, notes


def _item_description(doc: SourceDoc) -> tuple[str, str]:
    if doc.channel == "quote_pdf":
        lines = doc.text.splitlines()
        for i, line in enumerate(lines):
            if line.strip().lower().startswith("item:"):
                desc = line.split(":", 1)[1].strip()
                return desc, " ".join(l.strip() for l in lines[i + 1 : i + 5])
    return doc.text[:1200], ""


class HeuristicExtractor:
    """Regex baseline. Deliberately brittle, deliberately honest about it."""

    name = "offline"

    def extract(self, doc: SourceDoc) -> ExtractionEnvelope:
        text = doc.text
        vendor, vendor_conf = scan_vendor(text)
        if vendor is None and doc.channel == "quote_pdf":
            vendor = text.splitlines()[0].strip() if text.strip() else "unknown"
            vendor_conf = 0.5
        vendor = vendor or "unknown"

        description, spec_notes = _item_description(doc)
        breaks, hint_lines = _price_breaks(text)

        signals = self._signals(doc, vendor, description)
        if not breaks:
            return ExtractionEnvelope(quotes=[], signals=signals)

        qty_uom = _detect_qty_uom(text, hint_lines)
        price_uom = _detect_price_uom(text)
        moq_m = _MOQ.search(text)
        moq = _f(moq_m.group(1)) if moq_m else min(b.min_qty for b in breaks)
        lead = _LEAD.search(text)
        capacity, capacity_uom = _detect_capacity(text)

        base = 0.90 if doc.channel == "quote_pdf" else 0.80
        penalty, notes = _plausibility(breaks, qty_uom)
        if price_uom is None:
            penalty += 0.4
            notes.append("could not identify the unit the price is quoted against")
        if doc.channel == "whatsapp" and _SUPERSEDE.search(text):
            penalty += 0.35
            notes.append("thread contains withdrawn prices; the standing offer is ambiguous")
        if vendor_conf < 0.75:
            penalty += 0.1
            notes.append("vendor identity uncertain")

        confidence = max(0.05, round(base - penalty, 2))
        clean = (
            "printed quotation, every field stated explicitly"
            if doc.channel == "quote_pdf"
            else "unambiguous chat quote, slabs and terms all stated"
        )
        reason = "; ".join(notes) if notes else clean

        quote = ExtractedQuote(
            vendor_name=vendor,
            item_description=description,
            quoted_uom=price_uom or "unknown",
            qty_uom=qty_uom,
            price_breaks=sorted(breaks, key=lambda b: b.min_qty),
            moq=moq,
            lead_time_days=int(lead.group(1)) if lead else None,
            payment_terms=_first(r"(?:payment(?:\s*terms)?)\s*[:\-]?\s*([^\n\.]{3,60})", text),
            freight_terms=_first(r"(ex-?works[^\n\.]{0,40}|for destination|cif[^\n\.]{0,20})", text),
            gst_inclusive=_detect_gst_inclusive(text),
            validity_days=_detect_validity(text),
            monthly_capacity=capacity,
            capacity_uom=capacity_uom or qty_uom,
            spec_notes=spec_notes,
            confidence=confidence,
            confidence_reason=reason,
        )
        return ExtractionEnvelope(quotes=[quote], signals=signals)

    def _signals(self, doc: SourceDoc, vendor: str, description: str) -> list[ExtractedSignal]:
        text = doc.text
        out: list[ExtractedSignal] = []

        revised = re.search(
            r"lead\s*time[^\.]{0,80}?from\s*(\d+)\s*days?\s*to\s*(\d+)\s*days", text, re.I
        )
        capacity, capacity_uom = _detect_capacity(text)
        going_up = bool(re.search(r"price\s*(?:revision|increase)|revised upward|moved up", text, re.I))

        if revised:
            out.append(
                ExtractedSignal(
                    vendor_name=vendor,
                    item_description=description[:180],
                    lead_time_days=int(revised.group(2)),
                    monthly_capacity=capacity,
                    capacity_uom=capacity_uom or _detect_qty_uom(text, []),
                    note=(
                        f"lead time revised from {revised.group(1)} to {revised.group(2)} days"
                    ),
                    confidence=0.8,
                )
            )
        if going_up and doc.channel == "email":
            out.append(
                ExtractedSignal(
                    vendor_name=vendor,
                    item_description=description[:180],
                    price_direction="up",
                    note="vendor has issued a price increase notice",
                    confidence=0.8,
                )
            )
        return out


# ---------------------------------------------------------------------------


def get_extractor(mode: str = "auto") -> Extractor:
    """mode: auto | claude | offline."""
    if mode == "offline":
        return HeuristicExtractor()
    if mode == "claude":
        return ClaudeExtractor()
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return ClaudeExtractor()
        except Exception:  # SDK missing, bad credentials — fall back rather than fail
            return HeuristicExtractor()
    return HeuristicExtractor()
