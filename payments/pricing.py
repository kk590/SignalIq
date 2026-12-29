"""Subscription tiers for SignalIQ (mirrors Measulor plan shape for Lösung)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class Tier:
    name: str
    amount_month: int
    amount_year: int
    description: str
    features: List[str]
    highlighted: bool = False

    def amount(self, interval: str) -> int:
        return self.amount_year if str(interval).lower() in {"year", "yearly", "annual"} else self.amount_month


TIERS: List[Tier] = [
    Tier(
        name="Starter",
        amount_month=499,
        amount_year=4990,
        description="For solo founders testing lead & site intelligence.",
        features=[
            "30 agent runs / month",
            "Lead Hunter + Deep Audit",
            "Standard models",
            "Email support",
        ],
    ),
    Tier(
        name="Pro",
        amount_month=1499,
        amount_year=14990,
        description="For growth teams that run audits daily.",
        features=[
            "Unlimited agent runs",
            "Priority models",
            "Full report download",
            "Priority support",
        ],
        highlighted=True,
    ),
    Tier(
        name="Advanced",
        amount_month=3999,
        amount_year=39990,
        description="For agencies and multi-seat teams.",
        features=[
            "Everything in Pro",
            "Multi-seat access",
            "API access (coming soon)",
            "Onboarding call",
        ],
    ),
]


def get_tier(name: str) -> Tier | None:
    key = (name or "").strip().lower()
    for t in TIERS:
        if t.name.lower() == key:
            return t
    return None


def public_tiers() -> list[dict]:
    return [
        {
            "name": t.name,
            "description": t.description,
            "features": list(t.features),
            "amount_month": t.amount_month,
            "amount_year": t.amount_year,
            "highlighted": t.highlighted,
        }
        for t in TIERS
    ]
