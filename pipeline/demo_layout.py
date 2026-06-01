"""Built-in demo store layout.

Used by the CLI when `data/store_layout.json` isn't provisioned. Three zones
spanning a notional 1920x1080 image, designed so the synthetic scenarios in
`pipeline.synthetic_backend` cleanly transition through them.

Coordinates use image-space convention: origin top-left, y grows downward.
"""

from __future__ import annotations

from app.domain.zones import StoreLayout, Zone


def demo_layout(store_id: str = "STORE_DEMO_001") -> StoreLayout:
    return StoreLayout(
        store_id=store_id,
        zones=(
            Zone(
                zone_id="Z_ENTRY",
                name="Entry / Exit",
                polygon=((0.0, 950.0), (1920.0, 950.0), (1920.0, 1080.0), (0.0, 1080.0)),
                is_billing=False,
            ),
            Zone(
                zone_id="Z_AISLE",
                name="Floor / Aisle",
                polygon=((0.0, 400.0), (1920.0, 400.0), (1920.0, 949.0), (0.0, 949.0)),
                is_billing=False,
            ),
            Zone(
                zone_id="Z_BILLING",
                name="Billing Counter",
                polygon=(
                    (1400.0, 50.0),
                    (1920.0, 50.0),
                    (1920.0, 399.0),
                    (1400.0, 399.0),
                ),
                is_billing=True,
            ),
        ),
    )
