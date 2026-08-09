"""The rules the system will not break on its own.

Every number here is a business decision, not a technical one, which is exactly
why it lives in one small file that a category head can read and change without
touching the optimiser.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Policy:
    # --- what the system may act on unaided -------------------------------
    min_confidence_for_auto: float = 0.75
    """Extractions below this never reach the optimiser. They go to a human."""

    approval_threshold_inr: float = 500_000.0
    """Any recommendation moving more than this much annual spend needs sign-off."""

    # --- supply risk ------------------------------------------------------
    max_single_vendor_share: float = 0.85
    """No vendor takes more than this share of one input across the portfolio."""

    lead_time_drift_days: int = 7
    """A quoted lead time moving by more than this against history is a flag."""

    price_shock_pct: float = 0.05
    """A quote this far above the trailing median is a flag, not a bargain."""

    quote_expiry_warning_days: int = 30
    """Quotes lapsing inside this window are chased before they cost us the price."""

    # --- what is worth a human's attention --------------------------------
    min_savings_to_recommend: float = 25_000.0
    """Below this, the coordination cost across brands exceeds the prize."""

    near_miss_pct: float = 0.30
    """Flag a volume slab we are within this fraction of reaching."""
