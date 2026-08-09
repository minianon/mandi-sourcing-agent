"""Assert that the numbers in the report are internally consistent.

A savings figure nobody can check is a savings figure nobody will act on. This
script re-derives every headline from the parts and fails loudly on any drift.
It also exercises the policy levers, because a constraint that does not change
the answer is not a constraint.

Run:  python scripts/check_math.py
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mandi.pipeline import run  # noqa: E402
from mandi.policy import Policy  # noqa: E402

RAW = ROOT / "data" / "raw"
TOL = 0.01

_failures: list[str] = []
_checks = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global _checks
    _checks += 1
    if not condition:
        _failures.append(f"{label}{(' — ' + detail) if detail else ''}")


def close(a: float, b: float, tol: float = TOL) -> bool:
    return abs(a - b) <= tol


def main() -> int:
    result = run(RAW, policy=Policy(), extractor="offline")

    check("at least one opportunity was found", bool(result.opportunities))

    for o in result.opportunities:
        tag = o.sku_id

        check(
            f"[{tag}] savings = baseline - optimised",
            close(o.savings, o.baseline_spend - o.optimized_spend),
            f"{o.savings} vs {o.baseline_spend - o.optimized_spend}",
        )

        parts = o.harmonization_savings + o.volume_savings + o.moq_waste_savings
        check(
            f"[{tag}] savings decomposition sums to the total",
            close(parts, o.savings, 1.0),
            f"harmonisation+volume+moq = {parts} vs savings {o.savings}",
        )

        allocated = sum(a.qty for a in o.allocations)
        check(
            f"[{tag}] allocations cover exactly the demand",
            close(allocated, o.total_qty),
            f"{allocated} allocated vs {o.total_qty} demanded",
        )

        spend = sum(a.spend for a in o.allocations)
        check(
            f"[{tag}] allocation spend sums to the optimised spend",
            close(spend, o.optimized_spend, 1.0),
            f"{spend} vs {o.optimized_spend}",
        )

        check(
            f"[{tag}] policy cost = optimised - unconstrained",
            close(o.policy_cost, o.optimized_spend - o.unconstrained_spend, 1.0),
        )

        check(
            f"[{tag}] the policy never makes us better off than the price sheet",
            o.policy_cost >= -TOL,
            f"policy_cost = {o.policy_cost}",
        )

        check(
            f"[{tag}] recommendation clears the materiality threshold",
            o.savings >= result.policy.min_savings_to_recommend,
        )

        for a in o.allocations:
            check(f"[{tag}] {a.vendor} allocation is positive", a.qty > 0)
            check(
                f"[{tag}] {a.vendor} spend is consistent with its landed rate",
                a.spend >= a.qty * a.landed_price - 1.0,
                "spend below qty x rate implies a pricing error",
            )

    # Portfolio roll-ups ---------------------------------------------------
    check(
        "portfolio savings = sum of line savings",
        close(result.total_savings, sum(o.savings for o in result.opportunities), 1.0),
    )
    check(
        "addressed spend never exceeds reviewed spend",
        result.baseline_spend <= result.spend_reviewed + TOL,
    )
    check(
        "every low-confidence extraction was withheld from the optimiser",
        all(o.confidence >= result.policy.min_confidence_for_auto for o in result.offers),
    )

    # Policy levers must actually move the answer --------------------------
    loose = run(RAW, policy=replace(Policy(), max_single_vendor_share=1.0), extractor="offline")
    check(
        "removing the concentration limit increases identified savings",
        loose.total_savings > result.total_savings,
        f"{loose.total_savings} vs {result.total_savings}",
    )
    check(
        "removing the concentration limit drives policy cost to zero",
        close(loose.policy_cost, 0.0, 1.0),
        f"policy_cost = {loose.policy_cost}",
    )
    check(
        "with the limit removed, the run equals its own unconstrained reference",
        close(
            loose.optimized_spend,
            sum(o.unconstrained_spend for o in loose.opportunities),
            1.0,
        ),
    )
    check(
        "capacity gaps are reported separately from policy cost",
        all(
            o.capacity_limited_gap_inr >= 0
            and (not o.capacity_limited_vendor or o.capacity_available < o.total_qty)
            for o in result.opportunities
        ),
    )

    strict = run(RAW, policy=replace(Policy(), min_confidence_for_auto=0.95), extractor="offline")
    check(
        "raising the confidence bar sends more work to humans",
        len(strict.review) > len(result.review),
        f"{len(strict.review)} vs {len(result.review)}",
    )

    # Report ---------------------------------------------------------------
    if _failures:
        print(f"FAILED {len(_failures)} of {_checks} checks:\n")
        for f in _failures:
            print(f"  x {f}")
        return 1

    print(f"All {_checks} consistency checks passed.")
    print(f"  savings identified   : Rs {result.total_savings:,.0f}/yr")
    print(f"  on reviewed spend of : Rs {result.spend_reviewed:,.0f}/yr")
    print(f"  cost of risk policy  : Rs {result.policy_cost:,.0f}/yr")
    print(f"  held for a human     : {len(result.review)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
