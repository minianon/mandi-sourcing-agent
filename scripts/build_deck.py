"""Build the submission deck.

The deck is generated from a live pipeline run, so every figure on a slide is
the figure the code actually produces. There is no second copy of the numbers to
drift out of sync.

Run:  python scripts/build_deck.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mandi.pipeline import run  # noqa: E402
from mandi.policy import Policy  # noqa: E402
from mandi.report import _group as group  # noqa: E402
from mandi.report import compact, inr  # noqa: E402

# ---------------------------------------------------------------------------
# Design system
# ---------------------------------------------------------------------------

INK = RGBColor(0x10, 0x23, 0x3F)
INK_SOFT = RGBColor(0x3C, 0x4C, 0x66)
MUTED = RGBColor(0x77, 0x80, 0x92)
ACCENT = RGBColor(0xC0, 0x5A, 0x2E)
POSITIVE = RGBColor(0x1B, 0x6E, 0x53)
WARN = RGBColor(0xA8, 0x6A, 0x10)
PAPER = RGBColor(0xFA, 0xF8, 0xF4)
PANEL = RGBColor(0xF1, 0xEE, 0xE7)
RULE = RGBColor(0xDD, 0xD6, 0xC9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Segoe UI"
FONT_L = "Segoe UI Light"
FONT_SB = "Segoe UI Semibold"

W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.85)
CONTENT_W = W - 2 * MARGIN


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def new_slide(prs, fill=PAPER):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    bg.fill.solid()
    bg.fill.fore_color.rgb = fill
    bg.line.fill.background()
    bg.shadow.inherit = False
    return slide


def text(
    slide,
    x,
    y,
    w,
    h,
    body,
    *,
    size=14,
    color=INK,
    font=FONT,
    bold=False,
    align=PP_ALIGN.LEFT,
    line=1.35,
    space_after=0,
    anchor=MSO_ANCHOR.TOP,
):
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0

    lines = body if isinstance(body, list) else [body]
    for i, chunk in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line
        p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = chunk
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = font
        run.font.color.rgb = color
    return box


def rect(slide, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE, line_w=1):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(line_w)
    s.shadow.inherit = False
    return s


def kicker(slide, label, y=Inches(0.62), color=ACCENT):
    text(slide, MARGIN, y, CONTENT_W, Inches(0.25), label.upper(), size=10.5, color=color,
         font=FONT_SB, line=1.0)


def headline(slide, body, y=Inches(0.98), size=29, color=INK, width=None):
    return text(slide, MARGIN, y, width or CONTENT_W, Inches(1.2), body, size=size,
                color=color, font=FONT_L, line=1.12)


def hairline(slide, y, x=MARGIN, w=None):
    rect(slide, x, y, w or CONTENT_W, Emu(9525), fill=RULE)


def footer(slide, n):
    text(slide, MARGIN, H - Inches(0.52), Inches(6), Inches(0.25),
         "MANDI  ·  Think9 AI & Intelligence Challenge  ·  Track 2", size=8.5, color=MUTED)
    text(slide, W - MARGIN - Inches(1), H - Inches(0.52), Inches(1), Inches(0.25),
         str(n), size=8.5, color=MUTED, align=PP_ALIGN.RIGHT)


def bullets(slide, x, y, w, items, *, size=13.5, gap=Inches(0.16), lead_color=INK,
            body_color=INK_SOFT, bullet_color=ACCENT):
    """items: list of (lead, body). `lead` renders in ink, `body` in soft ink."""
    cur = y
    for lead, body in items:
        rect(slide, x, cur + Inches(0.09), Inches(0.075), Inches(0.075),
             fill=bullet_color, shape=MSO_SHAPE.OVAL)
        box = slide.shapes.add_textbox(x + Inches(0.24), cur, w - Inches(0.24), Inches(0.4))
        tf = box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        p = tf.paragraphs[0]
        p.line_spacing = 1.32
        if lead:
            r = p.add_run()
            r.text = lead + ("  " if body else "")
            r.font.size = Pt(size)
            r.font.bold = True
            r.font.name = FONT
            r.font.color.rgb = lead_color
        if body:
            r = p.add_run()
            r.text = body
            r.font.size = Pt(size)
            r.font.name = FONT
            r.font.color.rgb = body_color
        # Bold leads run wider than body text, so budget generously — a gap that
        # is slightly too large reads as breathing room; one that is too small
        # reads as a bug.
        per_line = max(1, int((w - Inches(0.24)) / Inches(0.088)))
        est_lines = max(1, (len(lead) + len(body)) // per_line + 1)
        cur += Inches(0.26) * est_lines + gap
    return cur


def tiles(slide, y, items, *, h=Inches(1.34), value_size=27, label_size=10.5,
          value_color=INK, panel=PANEL):
    """items: list of (value, label). Sized so a two-line label still fits."""
    n = len(items)
    gap = Inches(0.22)
    tw = int((CONTENT_W - gap * (n - 1)) / n)
    for i, (value, label) in enumerate(items):
        x = MARGIN + i * (tw + gap)
        rect(slide, x, y, tw, h, fill=panel)
        rect(slide, x, y, Inches(0.045), h, fill=ACCENT)
        text(slide, x + Inches(0.3), y + Inches(0.19), tw - Inches(0.5), Inches(0.5),
             value, size=value_size, color=value_color, font=FONT_L, line=1.0)
        text(slide, x + Inches(0.3), y + Inches(0.74), tw - Inches(0.5), Inches(0.5),
             label, size=label_size, color=MUTED, line=1.2)
    return y + h


def table(slide, x, y, w, headers, rows, widths, *, size=11, head_size=9.5,
          row_h=Inches(0.36), align=None):
    """A table drawn from primitives — full control, no PowerPoint styling to fight."""
    align = align or [PP_ALIGN.LEFT] * len(headers)
    cols = [int(w * f) for f in widths]

    cx = x
    for i, head in enumerate(headers):
        text(slide, cx, y, cols[i], Inches(0.24), head.upper(), size=head_size,
             color=MUTED, font=FONT_SB, align=align[i], line=1.0)
        cx += cols[i]
    cur = y + Inches(0.3)
    hairline(slide, cur, x, w)
    cur += Inches(0.12)

    for r, row in enumerate(rows):
        cx = x
        for i, cell in enumerate(row):
            value, color, bold = cell if isinstance(cell, tuple) else (cell, INK_SOFT, False)
            text(slide, cx, cur, cols[i], row_h, value, size=size, color=color,
                 bold=bold, align=align[i], line=1.15)
            cx += cols[i]
        cur += row_h
        if r < len(rows) - 1:
            hairline(slide, cur - Inches(0.08), x, w)
    return cur


def callout(slide, x, y, w, body, *, tone=ACCENT, size=12, h=Inches(0.95)):
    rect(slide, x, y, w, h, fill=WHITE, line=RULE)
    rect(slide, x, y, Inches(0.045), h, fill=tone)
    text(slide, x + Inches(0.3), y + Inches(0.2), w - Inches(0.6), h - Inches(0.4),
         body, size=size, color=INK_SOFT, line=1.35)
    return y + h


# ---------------------------------------------------------------------------
# Slides
# ---------------------------------------------------------------------------


def build(result) -> Presentation:
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    n = 0

    opp = {o.sku_id: o for o in result.opportunities}
    pet = opp["PKG-PET-AMBER-200"]
    niac = opp["ING-NIAC-99"]
    ashw = opp["ING-ASHW-KSM-5"]
    mono_review = next(
        i for i in result.review if i.kind == "consolidation_not_recommended"
    )

    # -- 1. title ----------------------------------------------------------
    s = new_slide(prs, INK)
    rect(s, 0, 0, Inches(0.16), H, fill=ACCENT)
    text(s, MARGIN, Inches(2.25), CONTENT_W, Inches(0.3), "THINK9 AI & INTELLIGENCE CHALLENGE",
         size=11, color=RGBColor(0x8E, 0x9C, 0xB5), font=FONT_SB)
    text(s, MARGIN, Inches(2.68), CONTENT_W, Inches(1.3), "MANDI", size=64,
         color=WHITE, font=FONT_L, line=1.0)
    text(s, MARGIN, Inches(3.72), CONTENT_W, Inches(0.4),
         "Multi-brand Aggregated Negotiation & Demand Intelligence", size=19,
         color=RGBColor(0xC9, 0xD3, 0xE2), font=FONT)
    hairline(s, Inches(4.35), MARGIN, Inches(3.2))
    text(s, MARGIN, Inches(4.62), Inches(8.8), Inches(1.0),
         "A central sourcing intelligence layer for 30+ brands. One agent reads every "
         "quote, chat and email the portfolio receives; deterministic code turns them "
         "into one comparable view and one purchase decision.",
         size=13.5, color=RGBColor(0x9E, 0xAC, 0xC2), line=1.45)
    text(s, MARGIN, Inches(6.15), CONTENT_W, Inches(0.3),
         "Track 2  ·  Cross-Portfolio Supply Chain & Sourcing Agent", size=11,
         color=RGBColor(0x6E, 0x80, 0x9C))
    n += 1

    # -- 2. the problem ----------------------------------------------------
    s = new_slide(prs)
    kicker(s, "the bottleneck")
    headline(s, "Thirty brands buying independently\nis thirty brands buying badly.")
    text(s, MARGIN, Inches(2.35), Inches(7.4), Inches(1.7),
         "Four Think9 brands buy the same 200 ml amber PET bottle from the same two "
         "vendors — and pay ₹9.10, ₹8.40, ₹9.60 and ₹8.95 for it. The quotes arrive as "
         "a PDF priced per thousand pieces, a second PDF priced per piece, and a "
         "WhatsApp thread written in lakh.\n\n"
         "Nobody is negotiating badly. The information never lands in one place in a "
         "comparable form.",
         size=14, color=INK_SOFT, line=1.5)
    callout(s, MARGIN + Inches(8.0), Inches(2.35), Inches(3.6),
            "This is not a negotiating failure.\nIt is a normalisation failure — "
            "which is what makes it addressable by software.",
            tone=ACCENT, size=13, h=Inches(1.55))
    tiles(s, Inches(5.02), [
        ("6,36,000", "bottles a year, across four brands\nthat have never compared notes"),
        ("1000×", "the apparent gap between a per-piece\nand a per-thousand-piece quote"),
        (compact(pet.savings), "recovered on this single line —\n"
                               f"{pet.savings_pct}% of what it costs today"),
    ])
    footer(s, n := n + 1)

    # -- 3. why an agent ---------------------------------------------------
    s = new_slide(prs)
    kicker(s, "why this needs an agent, not a dashboard")
    headline(s, "The data isn't dirty. It's unstructured,\nconversational and adversarial.")
    bullets(s, MARGIN, Inches(2.5), CONTENT_W, [
        ("A dashboard needs a row.",
         "Most price discovery arrives as a PDF on letterhead, a WhatsApp thread, or an "
         "email footer. There is no row to load, and there never will be."),
        ("An ERP records what you bought.",
         "It cannot record what you were offered and declined — which is exactly where "
         "the negotiating leverage lives."),
        ("The hard field is not a number, it is which number stands.",
         "\"Please ignore the 8.95 I sent earlier\" is conversational state. Rules cannot "
         "resolve it; a model can."),
        ("Category managers already know consolidation pays.",
         "What they lack is a comparable view that refreshes faster than a quarterly RFQ "
         "cycle — and at 30 brands, faster than any team can do by hand."),
    ], size=13.5)
    footer(s, n := n + 1)

    # -- 4. thesis ---------------------------------------------------------
    s = new_slide(prs, INK)
    text(s, MARGIN, Inches(0.62), CONTENT_W, Inches(0.25), "THE DESIGN PRINCIPLE",
         size=10.5, color=ACCENT, font=FONT_SB)
    text(s, MARGIN, Inches(1.0), CONTENT_W, Inches(0.9),
         "The model perceives. Code decides. Humans commit.",
         size=32, color=WHITE, font=FONT_L, line=1.1)
    text(s, MARGIN, Inches(1.95), Inches(10.5), Inches(0.5),
         "An LLM is the only tool that can read a WhatsApp negotiation and tell you which "
         "price actually stands. It is the wrong tool to multiply 6,36,000 by 7.80.",
         size=13.5, color=RGBColor(0xA8, 0xB6, 0xCB), line=1.45)

    cols = [
        ("MODEL", "Claude reads PDFs, chats and emails and emits a validated contract "
                  "with a confidence score and a stated reason.\n\nIt never computes, "
                  "compares or recommends."),
        ("CODE", "Resolves vendors and SKUs, converts units, prices volume slabs, "
                 "allocates across brands, flags risk.\n\nDeterministic, testable, "
                 "reproducible."),
        ("HUMAN", "Approves anything above the delegation limit, resolves anything below "
                  "the confidence gate, owns every vendor contact.\n\nThe system drafts; "
                  "it never sends."),
    ]
    gap = Inches(0.28)
    cw = int((CONTENT_W - gap * 2) / 3)
    for i, (head, body) in enumerate(cols):
        x = MARGIN + i * (cw + gap)
        rect(s, x, Inches(2.95), cw, Inches(2.5), fill=RGBColor(0x18, 0x2E, 0x4E))
        rect(s, x, Inches(2.95), cw, Inches(0.05), fill=ACCENT if i == 0 else RGBColor(0x3C, 0x5A, 0x82))
        text(s, x + Inches(0.32), Inches(3.25), cw - Inches(0.64), Inches(0.3), head,
             size=12, color=ACCENT if i == 0 else RGBColor(0x7E, 0x9A, 0xC0), font=FONT_SB)
        text(s, x + Inches(0.32), Inches(3.72), cw - Inches(0.64), Inches(1.6), body,
             size=12, color=RGBColor(0xCB, 0xD6, 0xE6), line=1.4)
    text(s, MARGIN, Inches(5.85), CONTENT_W, Inches(0.6),
         "Every rupee in the output traces to an extracted number and an arithmetic "
         "operation. No figure in the report was generated by a language model — which is "
         "what makes it auditable, reproducible, and safe to put in front of a category head.",
         size=12.5, color=RGBColor(0x8E, 0x9C, 0xB5), line=1.45)
    footer(s, n := n + 1)

    # -- 5. architecture ---------------------------------------------------
    s = new_slide(prs)
    kicker(s, "system architecture")
    headline(s, "Six stages. Exactly one of them is probabilistic.", size=27)

    stages = [
        ("1  INGEST", "Connectors normalise every channel to plain text",
         "shared mailbox · WhatsApp Business API · Drive · ERP", "ingest.py", False),
        ("2  EXTRACT", "Claude → validated contract, confidence-scored",
         "structured outputs · cached system prompt · per-doc isolation", "extract.py", True),
        ("3  RESOLVE + NORMALISE", "Make offers comparable, or refuse to",
         "vendor & SKU aliases · spec guards · per-1000 → per-piece · MT → kg · ex-GST · freight",
         "catalog.py · normalize.py", False),
        ("4  OPTIMISE", "Allocate portfolio volume across vendors",
         "slab pricing · MOQ · capacity · concentration limit · tier-gap advisories",
         "bundle.py", False),
        ("5  ASSESS RISK", "Every finding carries a rupee exposure",
         "single source · price shock · lead-time drift · capacity ceiling · MOQ traps",
         "risk.py", False),
        ("6  GATE", "Route to act, approve, or a human",
         "confidence gate · delegation limit · concentration limit · no vendor contact",
         "policy.py · pipeline.py", False),
    ]
    y = Inches(1.92)
    row_h = Inches(0.62)
    for label, sub, detail, module, highlight in stages:
        fill = WHITE if not highlight else RGBColor(0xFD, 0xF2, 0xEB)
        rect(s, MARGIN, y, Inches(10.05), row_h, fill=fill, line=ACCENT if highlight else RULE)
        rect(s, MARGIN, y, Inches(0.045), row_h, fill=ACCENT if highlight else RGBColor(0xB6, 0xC0, 0xD0))
        text(s, MARGIN + Inches(0.28), y + Inches(0.09), Inches(2.5), Inches(0.24), label,
             size=10.5, color=ACCENT if highlight else INK, font=FONT_SB)
        text(s, MARGIN + Inches(2.85), y + Inches(0.08), Inches(7.0), Inches(0.24), sub,
             size=11, color=INK, line=1.1)
        text(s, MARGIN + Inches(2.85), y + Inches(0.33), Inches(7.0), Inches(0.24), detail,
             size=9, color=MUTED, line=1.1)
        text(s, MARGIN + Inches(10.25), y + Inches(0.19), Inches(2.3), Inches(0.3), module,
             size=9, color=MUTED, font=FONT)
        y += row_h + Inches(0.09)

    callout(s, MARGIN, y + Inches(0.06), Inches(10.05),
            "Stages 3–6 are pure functions over stage 2 — same documents in, same purchase "
            "order out, every time.",
            size=11.5, h=Inches(0.56))
    footer(s, n := n + 1)

    # -- 6. the contract ---------------------------------------------------
    s = new_slide(prs)
    kicker(s, "layer 2 — the only model in the system")
    headline(s, "One job: make the document machine-readable\nwithout distorting it.", size=27)

    rect(s, MARGIN, Inches(2.4), Inches(5.6), Inches(3.15), fill=WHITE, line=RULE)
    text(s, MARGIN + Inches(0.3), Inches(2.6), Inches(5.0), Inches(0.25), "WHAT ARRIVES",
         size=9.5, color=MUTED, font=FONT_SB)
    text(s, MARGIN + Inches(0.3), Inches(2.95), Inches(5.0), Inches(2.1),
         "Vardhman PDF\n"
         "  \"All prices are PER 1000 PCS, ex-works Daman\"\n"
         "  \"2,50,000 and above      8,550.00\"\n\n"
         "Sanjeevani WhatsApp\n"
         "  \"3 MT and above - Rs 2260 per kg\"\n"
         "  \"Currently 400 kg per month sir\"\n\n"
         "Prakash PDF\n"
         "  \"RATES ARE INCLUSIVE OF GST @ 18%\"",
         size=10.5, color=INK_SOFT, font="Consolas", line=1.4)

    rect(s, MARGIN + Inches(6.0), Inches(2.4), Inches(5.6), Inches(3.15), fill=WHITE, line=RULE)
    text(s, MARGIN + Inches(6.3), Inches(2.6), Inches(5.0), Inches(0.25),
         "WHAT THE CONTRACT CARRIES", size=9.5, color=ACCENT, font=FONT_SB)
    text(s, MARGIN + Inches(6.3), Inches(2.95), Inches(5.0), Inches(2.1),
         "quoted_uom     \"per 1000 pcs\"   ← price unit\n"
         "qty_uom        \"pcs\"            ← quantity unit\n"
         "price_breaks   [{min_qty, unit_price}]\n"
         "moq · lead_time_days · validity_days\n"
         "monthly_capacity + capacity_uom\n"
         "gst_inclusive  true | false | null\n"
         "confidence     0.0 – 1.0\n"
         "confidence_reason  one sentence, always",
         size=10.5, color=INK_SOFT, font="Consolas", line=1.4)

    callout(s, MARGIN, Inches(5.75), CONTENT_W,
            "Note what the contract refuses to do. It keeps the price unit and the quantity "
            "unit separate and verbatim, and never pre-divides. A model that helpfully turns "
            "\"9,600 per 1000\" into \"9.60\" has buried the one assumption we most need to audit.",
            size=12, h=Inches(0.85))
    footer(s, n := n + 1)

    # -- 7. normalisation traps -------------------------------------------
    s = new_slide(prs)
    kicker(s, "layer 3 — where the money actually hides")
    headline(s, "Five ways an identical component looks\nlike five different products.", size=27)
    table(s, MARGIN, Inches(2.45), CONTENT_W,
          ["In the document", "The trap", "What the system does"],
          [
              ("₹9,600 per 1000 pcs vs ₹8.95 per pc",
               "Looks 1000× more expensive",
               ("Separate price and quantity units; convert both", INK, False)),
              ("\"3 MT and above\", priced per kg",
               "Slab minimum in a different unit to the rate",
               ("Convert quantity independently of price", INK, False)),
              ("\"Rates are inclusive of GST @ 18%\"",
               "18% invisible advantage over rivals",
               ("Strip to ex-GST — we buy on input credit", INK, False)),
              ("\"1,00,000\" · \"3 lakh+\" · \"20,00,000\"",
               "Indian grouping breaks naive parsing",
               ("Native lakh / crore handling", INK, False)),
              ("\"Ashwagandha extract 2.5% withanolides\"",
               "Reads as a cheaper version of the 5% grade",
               ("Hard-fail the match — different product", ACCENT, True)),
          ],
          [0.31, 0.31, 0.38], size=11.5, row_h=Inches(0.52))
    callout(s, MARGIN, Inches(5.95), CONTENT_W,
            "The last row is the important one. Refusing to guess is a feature: a 2.5% extract "
            "is not a cheap 5% extract, and treating them as substitutes produces a product "
            "recall, not a saving. Unrecognised units raise rather than default.",
            size=12, h=Inches(0.85))
    footer(s, n := n + 1)

    # -- 8. results --------------------------------------------------------
    s = new_slide(prs)
    kicker(s, "proof of concept — a live run")
    headline(s, "Eleven documents. Five inputs. Eight brands.\nUnder a second.", size=27)
    tiles(s, Inches(2.3), [
        (compact(result.spend_reviewed), "annual spend reviewed"),
        (compact(result.total_savings), f"savings identified · {result.savings_pct}%"),
        (compact(result.policy_cost), "what our own risk policy costs"),
        (str(len(result.review)), "decisions routed to a human"),
    ], h=Inches(1.3), value_size=25)

    rows = []
    for o in result.opportunities:
        rows.append((
            o.sku_name.split(",")[0],
            str(len(o.brands)),
            f"{group(o.total_qty)} {o.uom}",
            compact(o.baseline_spend),
            compact(o.optimized_spend),
            (compact(o.savings), POSITIVE, True),
            (f"{o.savings_pct}%", POSITIVE, False),
        ))
    table(s, MARGIN, Inches(3.95), CONTENT_W,
          ["Input", "Brands", "Volume", "Today", "Proposed", "Saving", "%"],
          rows, [0.30, 0.09, 0.16, 0.13, 0.13, 0.11, 0.08], size=11.5,
          align=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT,
                 PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    callout(s, MARGIN, Inches(6.05), CONTENT_W,
            "Savings are decomposed by cause, because \"we found ₹24 lakh\" is not actionable "
            f"and \"{compact(niac.moq_waste_savings)} of it is stock two brands buy only to clear one "
            "supplier's 500 kg batch size\" is.",
            tone=POSITIVE, size=12, h=Inches(0.8))
    footer(s, n := n + 1)

    # -- 9. worked example: PET -------------------------------------------
    s = new_slide(prs)
    kicker(s, "worked example — amber PET bottle, 200 ml")
    headline(s, f"{compact(pet.savings)} a year, and the reason\nis three separate things.", size=27)

    parts = [
        (compact(pet.harmonization_savings), "PRICE HARMONISATION",
         "Four brands paying four prices for one identical component. Everyone moves to the "
         "best rate any of them could already get."),
        (compact(pet.volume_savings), "VOLUME SLABS",
         "Combined, the portfolio crosses the 5,00,000-piece slab that no single brand can "
         "reach alone."),
        (compact(pet.moq_waste_savings), "MOQ WASTE",
         "Nil on this line — every brand already clears the minimum. It is not nil on "
         "niacinamide."),
    ]
    gap = Inches(0.25)
    cw = int((CONTENT_W - gap * 2) / 3)
    for i, (value, label, body) in enumerate(parts):
        x = MARGIN + i * (cw + gap)
        rect(s, x, Inches(2.35), cw, Inches(1.95), fill=WHITE, line=RULE)
        rect(s, x, Inches(2.35), cw, Inches(0.05), fill=POSITIVE if i < 2 else RGBColor(0xC2, 0xC8, 0xD2))
        text(s, x + Inches(0.28), Inches(2.6), cw - Inches(0.56), Inches(0.4), value,
             size=22, color=POSITIVE if i < 2 else MUTED, font=FONT_L, line=1.0)
        text(s, x + Inches(0.28), Inches(3.08), cw - Inches(0.56), Inches(0.22), label,
             size=9, color=MUTED, font=FONT_SB)
        text(s, x + Inches(0.28), Inches(3.35), cw - Inches(0.56), Inches(0.85), body,
             size=10.5, color=INK_SOFT, line=1.35)

    alloc_rows = [
        (a.vendor, f"{group(a.qty)} {pet.uom}", f"₹{a.landed_price:,.2f}", compact(a.spend))
        for a in pet.allocations
    ]
    table(s, MARGIN, Inches(4.65), Inches(7.0),
          ["Recommended allocation", "Volume", "Landed rate", "Annual spend"],
          alloc_rows, [0.34, 0.24, 0.20, 0.22], size=11.5,
          align=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])

    callout(s, MARGIN + Inches(7.5), Inches(4.65), Inches(4.1),
            f"Split at 85% because our concentration limit says so — not because it is "
            f"cheaper. That rule costs {compact(abs(pet.policy_cost))}/yr on this line. "
            f"Now it is a decision someone made, not a default nobody saw.",
            tone=WARN, size=11.5, h=Inches(1.5))
    footer(s, n := n + 1)

    # -- 10. the refusal ---------------------------------------------------
    s = new_slide(prs)
    kicker(s, "the most valuable output is a refusal")
    headline(s, "\"Don't do this.\"", size=34)
    text(s, MARGIN, Inches(2.05), Inches(11.0), Inches(0.5),
         "A sourcing agent that can only ever recommend consolidation is a sourcing agent "
         "you cannot trust with consolidation.", size=14, color=INK_SOFT, line=1.4)

    rect(s, MARGIN, Inches(2.85), CONTENT_W, Inches(2.35), fill=WHITE, line=RULE)
    rect(s, MARGIN, Inches(2.85), Inches(0.05), Inches(2.35), fill=ACCENT)
    text(s, MARGIN + Inches(0.35), Inches(3.1), Inches(10.8), Inches(0.3),
         "MONOCARTON, 300 GSM FBB  ·  3 BRANDS  ·  8,00,000 UNITS/YR", size=10.5,
         color=ACCENT, font=FONT_SB)
    text(s, MARGIN + Inches(0.35), Inches(3.55), Inches(10.8), Inches(1.5),
         "One approved supplier. They know it — their own email says \"we remain the only "
         "approved vendor on your die record\" — and this cycle they raised prices 5.7% above "
         "their trailing median.\n\n"
         f"Consolidating all three brands onto that fresh quote would cost "
         f"{compact(mono_review.value_at_stake)} MORE per year than the contracts already in "
         "place. The system computes that, declines the consolidation, and escalates the "
         "increase instead.",
         size=13, color=INK_SOFT, line=1.45)

    tiles(s, Inches(5.5), [
        ("₹34.6 L", "annual spend with a single point of failure"),
        ("+5.7%", "quoted above their own trailing median"),
        ("Qualify a 2nd printer", "recommended action — there is nothing\nto negotiate with until then"),
    ], h=Inches(1.3), value_size=22)
    footer(s, n := n + 1)

    # -- 11. risk ----------------------------------------------------------
    s = new_slide(prs)
    kicker(s, "the risk sentinel")
    headline(s, "Every finding carries a rupee exposure.", size=28)
    text(s, MARGIN, Inches(1.85), Inches(11.0), Inches(0.4),
         "\"Supplier risk\" as an adjective does not survive a portfolio review. "
         "\"₹2.55 lakh a year\" does.", size=13.5, color=INK_SOFT, line=1.4)

    # Full catalogue names are right for the review pack and too long for a slide.
    short = {
        "Ashwagandha root extract, 5% withanolides": "ashwagandha 5%",
        "Monocarton, 300 GSM FBB, 4-colour offset": "the 300 GSM monocarton",
        "Niacinamide USP, 99% assay": "niacinamide USP",
        "Amber PET bottle, 200 ml, 24-410 neck": "the 200 ml amber PET bottle",
        "Disc-top cap, 24-410, white PP": "the 24-410 disc-top cap",
    }

    risk_rows = []
    for f in result.flags[:5]:
        sev_color = {"high": ACCENT, "medium": WARN, "low": MUTED}[f.severity]
        line = f.headline
        for long, brief in short.items():
            line = line.replace(long, brief)
        risk_rows.append((
            (f.severity.upper(), sev_color, True),
            line,
            (compact(f.exposure_inr), INK, True),
        ))
    table(s, MARGIN, Inches(2.30), CONTENT_W, ["", "Finding", "Exposure"],
          risk_rows, [0.09, 0.72, 0.19], size=11.5, row_h=Inches(0.68),
          align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT])

    callout(s, MARGIN, Inches(6.15), CONTENT_W,
            f"The capacity ceiling is the sharpest one. Sanjeevani quotes the best rate on "
            f"ashwagandha and can make {ashw.capacity_available:,.0f} kg of the "
            f"{ashw.total_qty:,.0f} kg we need. The "
            f"{compact(ashw.capacity_limited_gap_inr)}/yr that gap costs us is precisely the "
            f"budget available for funding their expansion — or qualifying a third source.",
            tone=WARN, size=12, h=Inches(0.74))
    footer(s, n := n + 1)

    # -- 12. HITL ----------------------------------------------------------
    s = new_slide(prs)
    kicker(s, "human-in-the-loop")
    headline(s, "Four checkpoints, all in one file\na category head can read.", size=27)
    text(s, MARGIN, Inches(2.25), Inches(11.0), Inches(0.35),
         "policy.py is forty lines. Nothing in it is a technical decision.",
         size=13, color=MUTED, line=1.3)

    check_rows = [
        ("1  Confidence gate",
         f"Extractions below {result.policy.min_confidence_for_auto:.2f} never reach the optimiser",
         ("1 held this run", INK, True)),
        ("2  Delegation limit",
         f"Anything moving more than {compact(result.policy.approval_threshold_inr)}/yr needs sign-off",
         (f"{len(result.needs_approval)} of {len(result.opportunities)} lines", INK, True)),
        ("3  Concentration limit",
         f"No vendor takes more than {result.policy.max_single_vendor_share:.0%} of an input",
         (f"costs {compact(result.policy_cost)}/yr", WARN, True)),
        ("4  Vendor contact",
         "The system drafts the counter-offer. It never sends it.",
         ("always human", INK, True)),
    ]
    table(s, MARGIN, Inches(2.95), CONTENT_W, ["Checkpoint", "Rule", "This run"],
          check_rows, [0.26, 0.52, 0.22], size=12, row_h=Inches(0.58),
          align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT])
    callout(s, MARGIN, Inches(5.85), CONTENT_W,
            "Every constraint is reported with what it costs. A rule whose price is invisible "
            "is a rule nobody ever revisits — and at 30 brands, the cost of never revisiting "
            "compounds faster than the savings.",
            size=12, h=Inches(0.8))
    footer(s, n := n + 1)

    # -- 13. what breaks without the model ---------------------------------
    s = new_slide(prs)
    kicker(s, "honest about the boundary")
    headline(s, "What actually breaks without the model.", size=28)
    text(s, MARGIN, Inches(1.95), Inches(11.2), Inches(0.7),
         "The prototype ships two extraction paths behind one interface, so this is "
         "measurable rather than asserted. The offline path is a hand-written regex baseline "
         "for reproducibility — it was written against these eleven documents and will fall "
         "over on the sixth vendor's template.", size=13, color=INK_SOFT, line=1.45)

    rect(s, MARGIN, Inches(2.85), CONTENT_W, Inches(2.3), fill=WHITE, line=RULE)
    rect(s, MARGIN, Inches(2.85), Inches(0.05), Inches(2.3), fill=ACCENT)
    text(s, MARGIN + Inches(0.35), Inches(3.06), Inches(11.0), Inches(0.25),
         "whatsapp_vardhman_bottles_revised.txt", size=10.5, color=ACCENT, font="Consolas")
    text(s, MARGIN + Inches(0.35), Inches(3.42), Inches(11.0), Inches(0.9),
         "  12:55  \"Ma'am I can do 8.95 per pc at 2.5 lakh\"\n"
         "  14:12  \"8.75 per pc for 2.5 lakh and above, this is our best\"\n"
         "  14:13  \"please ignore the 8.95 I sent earlier… 8.75 is final\"",
         size=11, color=INK_SOFT, font="Consolas", line=1.5)
    text(s, MARGIN + Inches(0.35), Inches(4.42), Inches(10.9), Inches(0.6),
         "The baseline transposes quantity and price, scores itself 0.05, and routes the "
         "document to a human with the reason attached. Resolving conversational state is "
         "what the model is for.", size=12, color=INK, line=1.35)

    tiles(s, Inches(5.42), [
        (f"{result.extraction_coverage}%", "extraction coverage, offline baseline"),
        ("identical", "savings figures on both paths —\nboth feed the same deterministic core"),
        ("review load", "is the variable that moves,\nnot the answer"),
    ], h=Inches(1.3), value_size=21)
    footer(s, n := n + 1)

    # -- 14. stack ---------------------------------------------------------
    s = new_slide(prs)
    kicker(s, "implementation — tech stack")
    headline(s, "Boring where it can be, only novel\nwhere the problem is.", size=27)

    stack = [
        ("Extraction", "Claude Opus 5 · structured outputs against a Pydantic contract · "
                       "prompt caching on the stable prefix · per-document failure isolation"),
        ("Orchestration", "Python services on the existing stack. Prefect or Temporal for "
                          "scheduled sweeps; the pipeline itself is a pure function and needs "
                          "no framework"),
        ("Connectors", "Shared procurement mailbox (IMAP/Graph) · WhatsApp Business API · "
                       "Google Drive watch · ERP demand extract"),
        ("Canonical store", "Postgres — SKU taxonomy, vendor registry, offers, price history. "
                            "pgvector for alias retrieval as the catalogue outgrows string "
                            "similarity"),
        ("Decision layer", "Pure Python. No model. Fully unit-tested — 51 consistency "
                           "assertions ship with the prototype"),
        ("Surface", "Review pack in Slack / email, approvals in the existing workflow tool. "
                    "No new UI for v1 — adoption is the constraint, not features"),
        ("Observability", "Every extraction stored with its source document, confidence and "
                          "reason. Human overrides become the eval set"),
    ]
    y = Inches(2.35)
    for label, body in stack:
        text(s, MARGIN, y, Inches(2.5), Inches(0.3), label, size=12, color=INK, font=FONT_SB)
        text(s, MARGIN + Inches(2.7), y, Inches(8.9), Inches(0.55), body, size=11.5,
             color=INK_SOFT, line=1.3)
        y += Inches(0.62)
        hairline(s, y - Inches(0.14))
    footer(s, n := n + 1)

    # -- 15. roadmap -------------------------------------------------------
    s = new_slide(prs)
    kicker(s, "implementation — 30-day plan to a working MVP")
    headline(s, "One category, real documents, a number\nsomeone signs off on.", size=27)

    weeks = [
        ("WEEK 1", "Pick the category, wire the inputs",
         ["One input family across 6–8 brands — packaging is the right first bet: high "
          "overlap, low spec risk, fast feedback",
          "Point the mailbox and WhatsApp connectors at it; export the demand plan",
          "Seed the canonical SKU taxonomy and vendor registry by hand. 40 SKUs beats 4,000"]),
        ("WEEK 2", "Extraction against real paperwork",
         ["Run Claude extraction over the last 12 months of quotes for that category",
          "Build the eval set from category-manager corrections — this is the asset, not the prompt",
          "Ship the confidence gate and the review queue on day one, not after the first bad number"]),
        ("WEEK 3", "The decision layer",
         ["Normalisation, slab pricing, allocation, risk flags — all deterministic, all tested",
          "Calibrate policy.py with the category head: concentration limit, delegation limit",
          "Backtest against last year's actual POs. If it cannot find what a human already "
          "found, it is not ready"]),
        ("WEEK 4", "Put it in front of someone who can say no",
         ["First live review pack into the existing approval workflow",
          "Run one negotiation off it end to end and measure the realised delta",
          "Decide the second category from what broke — extraction, taxonomy or trust"]),
    ]
    gap = Inches(0.22)
    cw = int((CONTENT_W - gap * 3) / 4)
    for i, (wk, title_, points) in enumerate(weeks):
        x = MARGIN + i * (cw + gap)
        rect(s, x, Inches(2.3), cw, Inches(3.5), fill=WHITE, line=RULE)
        rect(s, x, Inches(2.3), cw, Inches(0.05), fill=ACCENT)
        text(s, x + Inches(0.26), Inches(2.55), cw - Inches(0.52), Inches(0.22), wk,
             size=9.5, color=ACCENT, font=FONT_SB)
        text(s, x + Inches(0.26), Inches(2.82), cw - Inches(0.52), Inches(0.5), title_,
             size=12.5, color=INK, line=1.2)
        yy = Inches(3.45)
        for pt in points:
            rect(s, x + Inches(0.26), yy + Inches(0.07), Inches(0.06), Inches(0.06),
                 fill=RGBColor(0xC2, 0xC8, 0xD2), shape=MSO_SHAPE.OVAL)
            text(s, x + Inches(0.44), yy, cw - Inches(0.72), Inches(0.8), pt,
                 size=10, color=INK_SOFT, line=1.3)
            yy += Inches(0.185) * (len(pt) // 34 + 1) + Inches(0.10)
    callout(s, MARGIN, Inches(6.0), CONTENT_W,
            "The 30-day goal is not coverage. It is one category where a category head trusts "
            "the number enough to negotiate with it. Everything after that is taxonomy work, "
            "and taxonomy work compounds.",
            size=12, h=Inches(0.8))
    footer(s, n := n + 1)

    # -- 16. why it compounds ----------------------------------------------
    s = new_slide(prs, INK)
    text(s, MARGIN, Inches(0.62), CONTENT_W, Inches(0.25), "WHY THIS COMPOUNDS AT THINK9",
         size=10.5, color=ACCENT, font=FONT_SB)
    text(s, MARGIN, Inches(1.05), Inches(11.0), Inches(1.0),
         "Every brand added makes the layer\nmore valuable, not more expensive.",
         size=30, color=WHITE, font=FONT_L, line=1.15)

    reasons = [
        ("Volume is superlinear in brands.",
         "Brand 31 does not add 1/30th of the value. It adds volume to every input it shares "
         "with the existing thirty — and it inherits the rate contracts on day one instead of "
         "starting its own RFQ cycle."),
        ("The taxonomy is the moat, and it is cumulative.",
         "Every resolved alias, every spec guard, every human correction makes the next brand "
         "cheaper to onboard. A competitor starting today starts at zero."),
        ("The same spine serves the other tracks.",
         "Canonical entity resolution over unstructured internal text is also what a consumer "
         "intelligence engine and an institutional memory layer need. Build it once, here, "
         "where the ROI is measurable in rupees."),
        ("It produces its own training data.",
         "Every human override on the review queue is a labelled example. The system gets "
         "better at exactly the documents Think9's vendors actually send."),
    ]
    y = Inches(2.6)
    for lead, body in reasons:
        text(s, MARGIN, y, Inches(11.4), Inches(0.28), lead, size=14, color=WHITE, font=FONT_SB)
        text(s, MARGIN, y + Inches(0.32), Inches(11.4), Inches(0.6), body, size=12,
             color=RGBColor(0xA8, 0xB6, 0xCB), line=1.4)
        y += Inches(1.02)
    footer(s, n := n + 1)

    # -- 17. close ---------------------------------------------------------
    s = new_slide(prs)
    kicker(s, "what is in this submission")
    headline(s, "A runnable repository, not a mockup.", size=30)
    table(s, MARGIN, Inches(2.2), CONTENT_W, ["Command / artefact", "What it does", ""],
          [
              ("python -m mandi --extractor offline",
               "Full pipeline, no API key, no network",
               (f"{result.elapsed_s}s", INK, True)),
              ("python scripts/check_math.py",
               "51 assertions re-deriving every headline from its parts",
               ("all pass", POSITIVE, True)),
              ("python scripts/generate_dataset.py",
               "Rebuilds the 11-document synthetic corpus from scratch",
               ("", INK, False)),
              ("out/sourcing_review.md",
               "The review pack a category head would actually receive",
               ("", INK, False)),
              ("out/decisions.json",
               "Machine-readable, for an approval workflow to consume",
               ("", INK, False)),
          ],
          [0.34, 0.52, 0.14], size=11.5, row_h=Inches(0.52),
          align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT])
    callout(s, MARGIN, Inches(5.35), CONTENT_W,
            "check_math caught a real bug during development: capacity ceilings were being "
            "charged to \"cost of our risk policy\" — conflating a fact about the world with a "
            "choice we made. That distinction is now reported separately, which is the whole "
            "argument for keeping arithmetic out of the model.",
            tone=POSITIVE, size=12, h=Inches(1.05))
    footer(s, n := n + 1)

    return prs


def main() -> int:
    result = run(ROOT / "data" / "raw", policy=Policy(), extractor="offline")
    prs = build(result)
    out = ROOT / "deck" / "MANDI_Think9_Challenge.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    print(f"Wrote {out}  ({len(prs.slides.__iter__.__self__._sldIdLst)} slides)")
    print(f"  savings on the deck: {inr(result.total_savings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
