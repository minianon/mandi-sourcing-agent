"""Turn a run into something a category head will actually read.

Console output for the demo, Markdown for the review pack, JSON for whatever
comes next. The Markdown file is the artefact that matters — it is written to be
forwarded, not admired.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .pipeline import RunResult

SEVERITY_STYLE = {"high": "bold red", "medium": "yellow", "low": "dim"}


# ---------------------------------------------------------------------------
# Indian number formatting — lakh/crore grouping, because that is how the
# people making these decisions read numbers.
# ---------------------------------------------------------------------------


def _group(value: float) -> str:
    digits = f"{abs(int(round(value))):d}"
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    chunks: list[str] = []
    while len(head) > 2:
        chunks.insert(0, head[-2:])
        head = head[:-2]
    if head:
        chunks.insert(0, head)
    return ",".join(chunks + [tail])


def inr(value: float) -> str:
    return f"{'-' if value < 0 else ''}₹{_group(value)}"


def compact(value: float) -> str:
    sign = "-" if value < 0 else ""
    v = abs(value)
    if v >= 1e7:
        return f"{sign}₹{v / 1e7:.2f} Cr"
    if v >= 1e5:
        return f"{sign}₹{v / 1e5:.1f} L"
    return f"{sign}₹{_group(v)}"


def qty(value: float, uom: str) -> str:
    return f"{_group(value)} {uom}"


# ---------------------------------------------------------------------------
# Console
# ---------------------------------------------------------------------------


def to_console(result: RunResult, console: Console | None = None) -> None:
    c = console or Console()

    c.print()
    c.print(
        Panel.fit(
            f"[bold]MANDI[/bold] — cross-portfolio sourcing run\n"
            f"extraction: [cyan]{result.extractor}[/cyan]   "
            f"documents: {result.documents}   "
            f"quotes read: {result.quotes_found}   "
            f"usable offers: {result.offers_usable} "
            f"([cyan]{result.extraction_coverage}%[/cyan] coverage)   "
            f"{result.elapsed_s}s",
            border_style="cyan",
        )
    )

    head = Table.grid(padding=(0, 3))
    head.add_column(style="dim")
    head.add_column(justify="right", style="bold")
    head.add_row("Spend reviewed", compact(result.spend_reviewed))
    head.add_row("Contracted spend today", compact(result.baseline_spend))
    head.add_row("Spend under recommendation", compact(result.optimized_spend))
    head.add_row("Annual savings identified", f"[green]{compact(result.total_savings)}[/green]")
    head.add_row("as % of addressed spend", f"[green]{result.savings_pct}%[/green]")
    head.add_row(
        "Cost of our own risk policy",
        f"[yellow]{compact(result.policy_cost)}[/yellow]",
    )
    head.add_row("Decisions awaiting a human", str(len(result.review)))
    c.print(Panel(head, title="Portfolio position", border_style="green"))

    # --- opportunities ----------------------------------------------------
    if result.opportunities:
        table = Table(title="Consolidation opportunities", header_style="bold", expand=True)
        table.add_column("Input", overflow="fold")
        table.add_column("Brands", justify="right")
        table.add_column("Volume", justify="right")
        table.add_column("Today", justify="right")
        table.add_column("Proposed", justify="right")
        table.add_column("Saving", justify="right", style="green")
        table.add_column("%", justify="right", style="green")
        for opp in result.opportunities:
            table.add_row(
                opp.sku_name,
                str(len(opp.brands)),
                qty(opp.total_qty, opp.uom),
                compact(opp.baseline_spend),
                compact(opp.optimized_spend),
                compact(opp.savings),
                f"{opp.savings_pct}%",
            )
        c.print(table)

    for opp in result.opportunities:
        detail = Table.grid(padding=(0, 2))
        detail.add_column(style="dim", width=26)
        detail.add_column()
        detail.add_row("brands", ", ".join(opp.brands))
        detail.add_row(
            "why the saving exists",
            f"price harmonisation {compact(opp.harmonization_savings)}  ·  "
            f"volume slabs {compact(opp.volume_savings)}  ·  "
            f"MOQ waste removed {compact(opp.moq_waste_savings)}",
        )
        for a in opp.allocations:
            detail.add_row(
                f"→ {a.vendor}",
                f"{qty(a.qty, opp.uom)} @ ₹{a.landed_price:,.4f} landed "
                f"= {compact(a.spend)}   [dim]{a.reason}[/dim]",
            )
        if opp.binding_constraint:
            detail.add_row(
                "constrained by",
                f"{opp.binding_constraint} — costs {compact(abs(opp.policy_cost))}/yr "
                f"against the best allocation without it",
            )
        if opp.capacity_limited_vendor:
            detail.add_row(
                "capacity ceiling",
                f"{opp.capacity_limited_vendor} quotes the best rate but can only make "
                f"{qty(opp.capacity_available, opp.uom)}/yr of "
                f"{qty(opp.total_qty, opp.uom)} — the gap is worth "
                f"{compact(opp.capacity_limited_gap_inr)}/yr",
            )
        for gap in opp.tier_gaps:
            detail.add_row(
                "within reach",
                f"{qty(gap.gap_qty, opp.uom)} more with {gap.vendor} crosses the "
                f"{_group(gap.next_min_qty)} slab — worth {compact(gap.annual_value)}/yr"
                + (f" [dim](blocked by {gap.blocked_by})[/dim]" if gap.blocked_by else ""),
            )
        for note in opp.notes:
            detail.add_row("note", note)
        c.print(Panel(detail, title=f"[bold]{opp.sku_name}[/bold]", border_style="blue"))

    # --- risk -------------------------------------------------------------
    if result.flags:
        table = Table(title="Risk register", header_style="bold", expand=True)
        table.add_column("Sev", width=7)
        table.add_column("Finding", overflow="fold")
        table.add_column("Exposure", justify="right")
        for flag in result.flags:
            table.add_row(
                f"[{SEVERITY_STYLE[flag.severity]}]{flag.severity}[/]",
                f"{flag.headline}\n[dim]{flag.detail}[/dim]\n[italic]→ {flag.recommended_action}[/italic]",
                compact(flag.exposure_inr),
            )
        c.print(table)

    # --- humans -----------------------------------------------------------
    if result.review:
        table = Table(title="Held for a human", header_style="bold", expand=True)
        table.add_column("Type", width=30)
        table.add_column("Why", overflow="fold")
        table.add_column("At stake", justify="right")
        for item in result.review:
            table.add_row(
                item.kind,
                f"{item.reason}\n[dim]{item.detail}[/dim]",
                compact(item.value_at_stake) if item.value_at_stake else "—",
            )
        c.print(table)
    c.print()


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def to_markdown(result: RunResult) -> str:
    L: list[str] = []
    add = L.append

    add("# Cross-portfolio sourcing review")
    add("")
    add(
        f"Generated by MANDI · extraction path `{result.extractor}` · "
        f"{result.documents} source documents · {result.quotes_found} quotes read · "
        f"{result.offers_usable} usable ({result.extraction_coverage}% coverage) · "
        f"{result.elapsed_s}s"
    )
    add("")
    add("## Position")
    add("")
    add("| | |")
    add("|---|---:|")
    add(f"| Spend reviewed | {inr(result.spend_reviewed)} |")
    add(f"| Contracted spend today (lines with a recommendation) | {inr(result.baseline_spend)} |")
    add(f"| Spend under recommendation | {inr(result.optimized_spend)} |")
    add(f"| **Annual savings identified** | **{inr(result.total_savings)}** |")
    add(f"| as % of addressed spend | {result.savings_pct}% |")
    add(f"| Cost of our own risk policy | {inr(result.policy_cost)} |")
    add(f"| Extraction coverage | {result.extraction_coverage}% |")
    add(f"| Recommendations above the delegation limit | {len(result.needs_approval)} |")
    add(f"| Items held for a human | {len(result.review)} |")
    add("")

    if result.opportunities:
        add("## Consolidation opportunities")
        add("")
        add("| Input | Brands | Volume | Today | Proposed | Saving | % |")
        add("|---|---:|---:|---:|---:|---:|---:|")
        for o in result.opportunities:
            add(
                f"| {o.sku_name} | {len(o.brands)} | {qty(o.total_qty, o.uom)} | "
                f"{inr(o.baseline_spend)} | {inr(o.optimized_spend)} | "
                f"**{inr(o.savings)}** | {o.savings_pct}% |"
            )
        add("")

        for o in result.opportunities:
            add(f"### {o.sku_name}")
            add("")
            add(f"*{', '.join(o.brands)} · {qty(o.total_qty, o.uom)}/yr*")
            add("")
            add(
                f"Where the {inr(o.savings)} comes from: "
                f"{inr(o.harmonization_savings)} because brands were paying different prices "
                f"for the same input, {inr(o.volume_savings)} from volume slabs that only open "
                f"when the demand is combined, {inr(o.moq_waste_savings)} from stock bought "
                f"only to clear a minimum order quantity."
            )
            add("")
            add("| Allocation | Volume | Landed rate | Annual spend | Basis |")
            add("|---|---:|---:|---:|---|")
            for a in o.allocations:
                add(
                    f"| {a.vendor} | {qty(a.qty, o.uom)} | ₹{a.landed_price:,.4f} | "
                    f"{inr(a.spend)} | {a.reason} |"
                )
            add("")
            if o.binding_constraint:
                add(
                    f"> Constrained by **{o.binding_constraint}**. Holding to it costs "
                    f"{inr(abs(o.policy_cost))}/yr against the best allocation the same "
                    f"optimiser reaches without the limit ({inr(o.unconstrained_spend)}). "
                    f"That number is the price of the rule, and it is a decision, not a "
                    f"technical constraint."
                )
                add("")
            if o.capacity_limited_vendor:
                add(
                    f"> **Capacity ceiling.** {o.capacity_limited_vendor} quotes the best "
                    f"rate on this line but can make only "
                    f"{qty(o.capacity_available, o.uom)}/yr of the "
                    f"{qty(o.total_qty, o.uom)}/yr we need. Sourcing from a supplier who "
                    f"can cover the whole line costs {inr(o.capacity_limited_gap_inr)}/yr more."
                )
                add("")
            for g in o.tier_gaps:
                add(
                    f"- **Within reach:** {qty(g.gap_qty, o.uom)} more with {g.vendor} crosses "
                    f"the {_group(g.next_min_qty)} slab — worth {inr(g.annual_value)}/yr."
                )
            for n in o.notes:
                add(f"- {n}")
            add("")

    if result.flags:
        add("## Risk register")
        add("")
        for f in result.flags:
            add(f"### [{f.severity.upper()}] {f.headline}")
            add("")
            add(f.detail)
            add("")
            add(f"**Exposure:** {inr(f.exposure_inr)} · **Action:** {f.recommended_action}")
            add("")

    if result.review:
        add("## Held for a human")
        add("")
        add("| Type | Why | Detail | At stake |")
        add("|---|---|---|---:|")
        for i in result.review:
            add(
                f"| {i.kind} | {i.reason} | {i.detail} | "
                f"{inr(i.value_at_stake) if i.value_at_stake else '—'} |"
            )
        add("")

    add("---")
    add("")
    add(
        "*Figures are computed from the source documents in `data/raw/` by "
        "`mandi/bundle.py`. Every rupee traces to an extracted number and an "
        "arithmetic operation; no figure in this document was generated by a "
        "language model.*"
    )
    return "\n".join(L)


def write_artifacts(result: RunResult, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []

    md = out_dir / "sourcing_review.md"
    md.write_text(to_markdown(result), encoding="utf-8")
    written.append(md)

    payload = {
        "run": {
            "extractor": result.extractor,
            "documents": result.documents,
            "quotes_found": result.quotes_found,
            "offers_usable": result.offers_usable,
            "extraction_coverage_pct": result.extraction_coverage,
            "elapsed_s": result.elapsed_s,
        },
        "position": {
            "spend_reviewed": result.spend_reviewed,
            "baseline_spend": result.baseline_spend,
            "optimized_spend": result.optimized_spend,
            "total_savings": result.total_savings,
            "savings_pct": result.savings_pct,
            "policy_cost": result.policy_cost,
        },
        "policy": asdict(result.policy),
        "opportunities": [asdict(o) for o in result.opportunities],
        "risk_flags": [asdict(f) for f in result.flags],
        "review_queue": [asdict(i) for i in result.review],
        "offers": [asdict(o) for o in result.offers],
    }
    js = out_dir / "decisions.json"
    js.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    written.append(js)

    return written
