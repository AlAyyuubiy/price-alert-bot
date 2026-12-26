import yfinance as yf

SYMBOLS = {
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "GBPAUD": "GBPAUD=X",
    "XAUUSD": "GC=F",
    "BTC": "BTC-USD",
    "JPN225": "^N225",
}


def get_price(symbol: str) -> float:
    ticker_symbol = SYMBOLS.get(symbol.upper())
    if not ticker_symbol:
        raise ValueError(f"Unsupported symbol: {symbol}")

    ticker = yf.Ticker(ticker_symbol)
    info = ticker.info
    price = info.get("regularMarketPrice") or info.get("currentPrice")

    if price is None:
        raise RuntimeError(f"Could not fetch price for {symbol} ({ticker_symbol})")
    return float(price)


def get_all_prices() -> dict[str, float]:
    return {name: get_price(name) for name in SYMBOLS}


if __name__ == "__main__":
    for name, price in get_all_prices().items():
        print(f"{name}: {price:,.4f}")
