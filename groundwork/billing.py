"""What a team pays for its model usage in a month."""
from decimal import ROUND_HALF_UP, Decimal

FREE_TOKENS = 1_000_000
TIERS = [  # (tokens up to, USD per million tokens)
    (10_000_000, Decimal("0.60")),
    (50_000_000, Decimal("0.45")),
]
LAST_TIER_PRICE = Decimal("0.30")


def monthly_charge(tokens, *, prepaid=Decimal("0")):
    """USD to charge for `tokens`, after the free allowance and any prepaid credit. Never below 0."""
    charge, start = Decimal("0"), FREE_TOKENS
    for limit, price in TIERS:
        if tokens <= start:
            break
        charge += (min(tokens, limit) - start) * price / 1_000_000
        start = limit
    if tokens > start:
        charge += (tokens - start) * LAST_TIER_PRICE / 1_000_000
    return max(Decimal("0"), charge - prepaid).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
