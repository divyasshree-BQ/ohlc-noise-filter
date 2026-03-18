"""
Bitquery Price Index Algorithm – trade filters and OHLC from rules.

Applies the rules from:
https://docs.bitquery.io/docs/blockchain/Price-Index-Algorithm/

A trade is excluded from price and volume calculations only if:
1. Zero amount: the trade amount is 0.
2. Below decimal precision: the trade amount is so small it would be lost to
   precision. For a token with D decimal places, trades with amount less than
   ­10^D / 10,000 (in smallest units) are excluded — i.e. at least 10,000 units
   of decimal precision (e.g. for 9 decimals, at least 0.00001 of the token).

OHLC is then computed from the filtered trades: open = first price, high = max,
low = min, close = last price (by Block_Time), plus volume.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

MIN_PRECISION_UNITS = 10_000

# Known mint -> decimals for filter rule (optional; fallback default_decimals)
MINT_DECIMALS = {
    "So11111111111111111111111111111111111111112": 9,   # SOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": 6,  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": 6,  # USDT
    "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN": 6,   # JUP
    "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm": 6,  # wBTC
}


def min_amount_smallest_units(decimals: int) -> float:
    """Minimum trade amount in smallest units to avoid precision loss."""
    return (10 ** decimals) / MIN_PRECISION_UNITS


def min_amount_token_units(decimals: int) -> float:
    """Minimum trade amount in token units (human-readable). Equals 1/10_000 = 0.0001."""
    return 1.0 / MIN_PRECISION_UNITS


def should_include_trade(
    amount: float,
    decimals: int,
    *,
    in_smallest_units: bool = False,
) -> bool:
    """
    Return True if the trade should be included per Bitquery rules.

    Args:
        amount: Trade amount (in token units or smallest units; see in_smallest_units).
        decimals: Token decimals (e.g. 9 for SOL, 6 for USDC).
        in_smallest_units: If True, amount is in smallest units; else in token units.

    Returns:
        True if the trade is not zero and meets the precision threshold.
    """
    if amount is None or amount <= 0:
        return False
    if in_smallest_units:
        return amount >= min_amount_smallest_units(decimals)
    return amount >= min_amount_token_units(decimals)


def _decimals_for_trade(trade_row: dict, default_decimals: int = 9) -> int:
    """Infer decimals from Trade.Currency or Side.Currency mint; default 9."""
    trade = (trade_row or {}).get("Trade") or {}
    currency = trade.get("Currency") or {}
    mint = currency.get("MintAddress")
    if mint and mint in MINT_DECIMALS:
        return MINT_DECIMALS[mint]
    side = trade.get("Side") or {}
    side_currency = side.get("Currency") or {}
    side_mint = side_currency.get("MintAddress")
    if side_mint and side_mint in MINT_DECIMALS:
        return MINT_DECIMALS[side_mint]
    return default_decimals


def _amount_for_trade(trade_row: dict) -> float:
    """Trade amount in token units (base currency). Uses Trade.Amount, fallback Side.Amount."""
    trade = (trade_row or {}).get("Trade") or {}
    amt = trade.get("Amount")
    if amt is not None:
        try:
            return float(amt)
        except (TypeError, ValueError):
            pass
    side = trade.get("Side") or {}
    amt = side.get("Amount")
    if amt is not None:
        try:
            return float(amt)
        except (TypeError, ValueError):
            pass
    return 0.0


def _price_for_trade(trade_row: dict) -> float | None:
    """Price for OHLC; prefer PriceInUSD."""
    trade = (trade_row or {}).get("Trade") or {}
    price = trade.get("PriceInUSD")
    if price is not None:
        try:
            return float(price)
        except (TypeError, ValueError):
            pass
    return None


def _time_for_trade(trade_row: dict) -> str:
    """Block time for ordering."""
    block = (trade_row or {}).get("Block") or {}
    return block.get("Time") or ""


def _volume_usd_for_trade(trade_row: dict) -> float:
    """Amount in USD for volume."""
    trade = (trade_row or {}).get("Trade") or {}
    usd = trade.get("AmountInUSD")
    if usd is not None:
        try:
            return float(usd)
        except (TypeError, ValueError):
            pass
    return 0.0


def filter_trades(
    trades: list[dict],
    *,
    amount_key: str = "amount",
    decimals_key: str = "decimals",
    in_smallest_units: bool = False,
    default_decimals: int = 9,
) -> list[dict]:
    """
    Filter a list of trades: drop zero amount and below-precision trades.

    Each trade is a dict (or dict-like) with keys for amount and decimals.
    If decimals are missing, default_decimals is used.

    Args:
        trades: List of trade dicts.
        amount_key: Key for trade amount.
        decimals_key: Key for token decimals.
        in_smallest_units: True if amount is in smallest units.
        default_decimals: Used when decimals_key is missing (e.g. 9 for SOL-style).

    Returns:
        New list of trades that pass the filter.
    """
    out = []
    for t in trades:
        amt = t.get(amount_key)
        dec = t.get(decimals_key)
        if dec is None:
            dec = default_decimals
        if should_include_trade(amt, dec, in_smallest_units=in_smallest_units):
            out.append(t)
    return out


def filter_dex_trades_by_rules(
    trade_rows: list[dict],
    *,
    default_decimals: int = 9,
) -> list[dict]:
    """
    Filter Bitquery DEXTradeByTokens rows using Bitquery rules.

    Uses Trade.Amount (or Side.Amount) and inferred decimals. Returns only
    rows that pass the zero-amount and precision rules.
    """
    out = []
    for row in trade_rows:
        amt = _amount_for_trade(row)
        dec = _decimals_for_trade(row, default_decimals=default_decimals)
        if should_include_trade(amt, dec, in_smallest_units=False):
            out.append(row)
    return out


def calc_ohlc_from_trades(
    trade_rows: list[dict],
    *,
    price_key: str = "PriceInUSD",
    time_key: str = "Block.Time",
) -> dict:
    """
    Compute OHLC (and volume) from a list of trade rows.

    Rows are sorted by Block.Time ascending. Open = first price, High = max,
    Low = min, Close = last price. Volume = sum of AmountInUSD.

    Args:
        trade_rows: List of DEXTradeByTokens-style rows (each has Block, Trade).
        price_key: Unused; price is read via _price_for_trade (PriceInUSD).
        time_key: Unused; time is read via _time_for_trade (Block.Time).

    Returns:
        {"open", "high", "low", "close", "volume_usd", "trade_count"}.
    """
    if not trade_rows:
        return {
            "open": None,
            "high": None,
            "low": None,
            "close": None,
            "volume_usd": 0.0,
            "trade_count": 0,
        }

    sorted_rows = sorted(trade_rows, key=_time_for_trade)
    prices = []
    volume_usd = 0.0
    for row in sorted_rows:
        p = _price_for_trade(row)
        if p is not None:
            prices.append(p)
        volume_usd += _volume_usd_for_trade(row)

    if not prices:
        return {
            "open": None,
            "high": None,
            "low": None,
            "close": None,
            "volume_usd": volume_usd,
            "trade_count": len(trade_rows),
        }

    return {
        "open": prices[0],
        "high": max(prices),
        "low": min(prices),
        "close": prices[-1],
        "volume_usd": volume_usd,
        "trade_count": len(trade_rows),
    }


def _bucket_key_seconds(time_iso: str, interval_seconds: int) -> int | None:
    """Parse ISO time and return bucket start as Unix timestamp (None if unparseable)."""
    if not time_iso:
        return None
    try:
        # Handle Z suffix and optional fractional seconds
        if time_iso.endswith("Z"):
            time_iso = time_iso[:-1] + "+00:00"
        dt = datetime.fromisoformat(time_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ts = int(dt.timestamp())
        return (ts // interval_seconds) * interval_seconds
    except (ValueError, TypeError):
        return None


def calc_second_level_ohlc(
    trade_rows: list[dict],
    interval_seconds: int = 60,
    *,
    price_key: str = "PriceInUSD",
    time_key: str = "Block.Time",
) -> list[dict]:
    """
    Compute second-level OHLC: one candle per time bucket (e.g. per minute).

    Trades are grouped by interval_seconds (e.g. 60 = 1m). Each bucket gets
    open = first price, high = max, low = min, close = last price (by time).

    Returns:
        List of dicts, each: {"bucket_ts", "open", "high", "low", "close", "volume_usd", "trade_count"}.
    """
    if not trade_rows or interval_seconds <= 0:
        return []

    buckets: dict[int, list[dict]] = defaultdict(list)
    for row in trade_rows:
        key = _bucket_key_seconds(_time_for_trade(row), interval_seconds)
        if key is not None:
            buckets[key].append(row)

    result = []
    for bucket_ts in sorted(buckets.keys()):
        rows = buckets[bucket_ts]
        candle = calc_ohlc_from_trades(rows, price_key=price_key, time_key=time_key)
        candle["bucket_ts"] = bucket_ts
        result.append(candle)
    return result


def apply_to_fetch_response(
    response_data: dict,
    *,
    ohlc_interval_seconds: int = 60,
) -> dict:
    """
    Apply Bitquery rules to LatestTrades (DEXTradeByTokens) and compute second-level OHLC.

    - Reads trades from response_data["data"]["Solana"]["DEXTradeByTokens"].
    - First: computes second-level OHLC (one candle per time bucket) from raw trades.
    - Then: filters trades by Bitquery rules and computes second-level OHLC from filtered trades.

    Returns a dict with:
      - "ohlc_raw": list of candles (second-level OHLC from raw trades)
      - "ohlc": list of candles (second-level OHLC from filtered trades)
      - "filtered_trades", "raw_trade_count", "filtered_trade_count"
    """
    if not isinstance(response_data, dict):
        return response_data

    out = dict(response_data)
    data = out.get("data") or {}
    solana = data.get("Solana") or {}
    raw_trades = solana.get("DEXTradeByTokens")
    if not isinstance(raw_trades, list):
        return out

    # First: calc second-level OHLC from raw trades (before rules) — one candle per bucket
    ohlc_raw = calc_second_level_ohlc(raw_trades, interval_seconds=ohlc_interval_seconds)
    print("OHLC complete", len(ohlc_raw), "candles")
    print(ohlc_raw)
    # Apply rules, then calc second-level OHLC from filtered trades
    filtered = filter_dex_trades_by_rules(raw_trades, default_decimals=9)
    ohlc = calc_second_level_ohlc(filtered, interval_seconds=ohlc_interval_seconds)
    print("new OHLC complete", len(ohlc), "candles")
    print(ohlc)
    result = {
        "raw_trade_count": len(raw_trades),
        "filtered_trade_count": len(filtered),
        "ohlc_raw": ohlc_raw,
        "filtered_trades": filtered,
        "ohlc": ohlc,
    }
    # Replace top-level response with result so print shows OHLC + filtered trades
    return result
