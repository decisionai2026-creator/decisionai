"""The one shape every connection returns, whatever system the data came from."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Bundle:
    source: str                                            # the SalesLine.source of these lines
    products: list[dict] = field(default_factory=list)     # product_id, description, category, supplier_id, cost, price, active
    variants: list[dict] = field(default_factory=list)     # product_id, style, size, colour
    stock: dict[str, tuple[float, float | None]] = field(default_factory=dict)     # product_id -> (on hand, on order or None)
    suppliers: list[dict] = field(default_factory=list)    # supplier_id, supplier_name, lead_time_days, phone
    lines: list[dict] = field(default_factory=list)        # SalesLine fields
    seen_orders: set[str] = field(default_factory=set)     # every order read: its earlier lines are replaced
    deliveries: list[dict] = field(default_factory=list)   # Delivery fields
    notes: list[str] = field(default_factory=list)
    codes: set[str] = field(default_factory=set)           # product codes already listed


SIZE_NAMES = {"size", "sizes", "مقاس", "المقاس", "مقاسات", "القياس", "قياس", "الحجم", "length", "waist"}
COLOUR_NAMES = {"color", "colour", "colors", "colours", "لون", "اللون", "الالوان", "الألوان"}


def option_kind(name: str) -> str | None:
    n = (name or "").strip().lower()
    return "size" if n in SIZE_NAMES else "colour" if n in COLOUR_NAMES else None
