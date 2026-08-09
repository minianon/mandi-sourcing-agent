# Submission notes

## What to send

| File | What it is |
|---|---|
| `deck/MANDI_Think9_Challenge.pdf` | 17-slide pitch — problem, architecture, PoC results, 30-day plan |
| Repository link (or a zip of this folder) | The working prototype |
| `out/sourcing_review.md` | The review pack the pipeline generates — worth attaching, it makes the deck's numbers checkable |

The four things the brief asks for map to:

- **Problem & opportunity** — deck slides 2–3, `README.md` opening
- **Architecture & workflow** — deck slides 4–7, `mandi/pipeline.py` (read it top to bottom and you have the architecture)
- **Proof of concept** — the repo. `python -m mandi --extractor offline` runs the whole thing in under a second with no API key
- **Implementation plan** — deck slides 14–15

---

## Draft reply

> **Subject:** Re: Think9 AI & Intelligence Challenge — Track 2 submission
>
> Hi <name>,
>
> Attached is my submission for the challenge — Track 2, the cross-portfolio sourcing agent.
>
> **What it is.** MANDI is a central sourcing intelligence layer. One agent reads every quote, WhatsApp thread and supplier email the portfolio receives; deterministic code turns them into one comparable view and one purchase decision.
>
> The design principle I'd most want to defend in person: **the model perceives, code decides, humans commit.** Claude does exactly one job — turning messy procurement documents into a validated, confidence-scored contract. Everything downstream — unit conversion, landed cost, slab pricing, allocation, risk — is ordinary deterministic code. Every rupee in the output traces to an extracted number and an arithmetic operation, which is what makes it auditable enough to put in front of a category head.
>
> **What's in the box.** A runnable repository, not a mockup. Against a synthetic corpus of 11 documents covering 5 inputs, 8 brands and 6 vendors, it identifies **₹24.6 L of annual savings on ₹2.78 Cr of reviewed spend** — and decomposes them by cause, because "we found ₹24 lakh" isn't actionable and "₹4.8 L of that is stock two brands buy only to clear one supplier's 500 kg batch size" is.
>
> It also declines to consolidate one line. The monocarton is single-sourced, the vendor knows it, and they've raised prices 5.7% above their own trailing median; consolidating onto that quote would cost ₹1.4 L *more* than the contracts already in place. The system computes that and recommends qualifying a second printer instead. A sourcing agent that can only ever say "consolidate" isn't one you can trust with consolidation.
>
> **To run it** (no API key needed — the full pipeline runs offline in ~0.2s):
>
> ```
> pip install -r requirements.txt
> python scripts/generate_dataset.py
> python -m mandi --extractor offline
> python scripts/check_math.py
> ```
>
> That last command runs 51 assertions that re-derive every headline number from its parts. It caught a real bug while I was building this — capacity ceilings were being charged to "cost of our risk policy", conflating a fact about the world with a choice we'd made. Those are now reported separately.
>
> The README covers the design decisions I'd expect pushback on, including an honest account of where the offline extraction baseline breaks and why that's the argument for the model rather than against it.
>
> Happy to walk through any of it live, or to run it against real Think9 paperwork if that's useful.
>
> Best,
> <name>

---

## If you get 10 minutes to present

Lead with slide 10 — the refusal — not the savings number. Everyone pitching this challenge will have a savings number. Almost nobody will have built a system that says "don't do this," and that is the thing that signals you understand procurement rather than optimisation.

Second point to land: the model/code boundary. It answers "how do I know your AI didn't make the number up" before it's asked.

Third: `check_math.py` caught a real conceptual bug. That's a story about engineering judgment, not tooling.

## Likely questions

**"Your data is synthetic — does this work on real documents?"**
The offline extraction baseline is hand-written against these eleven documents and would not generalise; the README says so plainly. The Claude path is the one designed to generalise, and the honest answer is that week 2 of the 30-day plan exists precisely to find out — run it over 12 months of real quotes and build the eval set from category-manager corrections.

**"Why not just use an ERP module / e-procurement suite?"**
They need a row. The price discovery that matters arrives as a PDF, a WhatsApp thread or an email footer, and an ERP records what you bought rather than what you were offered and declined — which is where the leverage is.

**"Why should the LLM not do the optimisation?"**
Because then no figure is reproducible, none is auditable, and the first wrong purchase order ends the project. Also it isn't needed: slab pricing under capacity and MOQ constraints is a solved arithmetic problem.

**"What's the hardest part to actually build?"**
Not the extraction. The canonical taxonomy — deciding that these four descriptions are one SKU and that fifth one isn't. That's why the plan starts with 40 SKUs in one category rather than the whole catalogue.
