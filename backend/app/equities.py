"""Bloomberg-style Equities & Stock Analysis modules backed by yfinance."""

from __future__ import annotations

from typing import Any
import yfinance as yf


def _safe_dict(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return {}


def get_equity_module(symbol: str, module: str) -> dict[str, Any]:
    """Fetch structured equity analytics for a given symbol and module code."""
    mod = module.upper()
    ticker = yf.Ticker(symbol)
    info = _safe_dict(getattr(ticker, "info", {}))

    if mod == "DES":
        return {
            "module": "DES",
            "symbol": symbol,
            "name": info.get("longName") or info.get("shortName") or symbol,
            "sector": info.get("sector", "N/A"),
            "industry": info.get("industry", "N/A"),
            "country": info.get("country", "N/A"),
            "market_cap": info.get("marketCap"),
            "shares_outstanding": info.get("sharesOutstanding"),
            "float_shares": info.get("floatShares"),
            "summary": info.get("longBusinessSummary", "No description available."),
        }

    if mod == "FA":
        return {
            "module": "FA",
            "symbol": symbol,
            "revenue": info.get("totalRevenue"),
            "gross_margins": info.get("grossMargins"),
            "operating_margins": info.get("operatingMargins"),
            "profit_margins": info.get("profitMargins"),
            "ebitda": info.get("ebitda"),
            "total_debt": info.get("totalDebt"),
            "total_cash": info.get("totalCash"),
            "free_cashflow": info.get("freeCashflow"),
            "roe": info.get("returnOnEquity"),
        }

    if mod == "GP":
        hist = ticker.history(period="3mo")
        bars = [
            {
                "date": str(idx.date()),
                "open": round(float(row["Open"]), 2),
                "high": round(float(row["High"]), 2),
                "low": round(float(row["Low"]), 2),
                "close": round(float(row["Close"]), 2),
                "volume": int(row["Volume"]),
            }
            for idx, row in hist.iterrows()
        ]
        return {"module": "GP", "symbol": symbol, "bars": bars[-30:]}

    if mod == "ANR":
        return {
            "module": "ANR",
            "symbol": symbol,
            "recommendation": info.get("recommendationKey", "N/A"),
            "recommendation_mean": info.get("recommendationMean"),
            "analyst_count": info.get("numberOfAnalystOpinions"),
            "target_low": info.get("targetLowPrice"),
            "target_mean": info.get("targetMeanPrice"),
            "target_high": info.get("targetHighPrice"),
            "current_price": info.get("currentPrice"),
        }

    if mod == "ERN":
        return {
            "module": "ERN",
            "symbol": symbol,
            "trailing_eps": info.get("trailingEps"),
            "forward_eps": info.get("forwardEps"),
            "earnings_growth": info.get("earningsGrowth"),
            "revenue_growth": info.get("revenueGrowth"),
            "next_earnings_date": str(info.get("earningsTimestampStart", "N/A")),
        }

    if mod == "EE":
        return {
            "module": "EE",
            "symbol": symbol,
            "forward_eps": info.get("forwardEps"),
            "forward_pe": info.get("forwardPE"),
            "revenue_growth": info.get("revenueGrowth"),
            "ebitda": info.get("ebitda"),
        }

    if mod == "RV":
        return {
            "module": "RV",
            "symbol": symbol,
            "trailing_pe": info.get("trailingPE"),
            "forward_pe": info.get("forwardPE"),
            "ev_to_ebitda": info.get("enterpriseToEbitda"),
            "price_to_book": info.get("priceToBook"),
            "peg_ratio": info.get("pegRatio"),
        }

    if mod == "DVD":
        return {
            "module": "DVD",
            "symbol": symbol,
            "dividend_rate": info.get("dividendRate"),
            "dividend_yield": info.get("dividendYield"),
            "payout_ratio": info.get("payoutRatio"),
            "ex_dividend_date": str(info.get("exDividendDate", "N/A")),
        }

    if mod == "OWN":
        return {
            "module": "OWN",
            "symbol": symbol,
            "held_percent_insiders": info.get("heldPercentInsiders"),
            "held_percent_institutions": info.get("heldPercentInstitutions"),
            "short_percent_of_float": info.get("shortPercentOfFloat"),
        }

    if mod == "MEMB":
        return {
            "module": "MEMB",
            "symbol": symbol,
            "exchange": info.get("exchange", "N/A"),
            "quote_type": info.get("quoteType", "N/A"),
            "note": "Index constituent lookup available for index tickers",
        }

    if mod == "EQS":
        return {
            "module": "EQS",
            "symbol": symbol,
            "sector": info.get("sector", "N/A"),
            "market_cap": info.get("marketCap"),
            "trailing_pe": info.get("trailingPE"),
            "beta": info.get("beta"),
            "country": info.get("country", "N/A"),
        }

    if mod == "SPLC":
        return {
            "module": "SPLC",
            "symbol": symbol,
            "sector": info.get("sector", "N/A"),
            "industry": info.get("industry", "N/A"),
            "supply_chain_exposure": "Linked via Tremor Ontology Exposure Graph",
        }

    if mod == "BETA":
        return {
            "module": "BETA",
            "symbol": symbol,
            "beta": info.get("beta"),
            "52w_change": info.get("52WeekChange"),
            "sp500_52w_change": info.get("SandP52WeekChange"),
        }

    if mod == "HDS":
        holders = getattr(ticker, "institutional_holders", None)
        top = holders.head(5).to_dict(orient="records") if holders is not None and hasattr(holders, "to_dict") else []
        return {"module": "HDS", "symbol": symbol, "top_institutional_holders": top}

    if mod == "COMP":
        return {
            "module": "COMP",
            "symbol": symbol,
            "52w_change": info.get("52WeekChange"),
            "sp500_52w_change": info.get("SandP52WeekChange"),
            "50d_avg": info.get("fiftyDayAverage"),
            "200d_avg": info.get("twoHundredDayAverage"),
        }

    raise ValueError(f"Unsupported equity module: {module}")
