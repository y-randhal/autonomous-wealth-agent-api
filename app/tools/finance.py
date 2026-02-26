"""Financial data retrieval tool using yfinance.

This module provides comprehensive stock data retrieval and technical
analysis calculations using the yfinance library.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np
import yfinance as yf

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("finance_tool")


class FinanceToolError(Exception):
    """Base exception for finance tool errors."""

    pass


class InvalidTickerError(FinanceToolError):
    """Raised when a ticker symbol is invalid or not found."""

    pass


class DataFetchError(FinanceToolError):
    """Raised when data fetching fails."""

    pass


class TimeoutError(FinanceToolError):
    """Raised when a request times out."""

    pass


@dataclass
class StockDataResult:
    """Result container for stock data retrieval."""

    ticker: str
    current_price: float
    previous_close: float
    daily_change: float
    daily_change_percent: float
    volume: int
    day_high: float | None
    day_low: float | None
    market_cap: float | None
    pe_ratio: float | None


@dataclass
class TechnicalIndicatorsResult:
    """Result container for technical indicators."""

    rsi: float | None
    ma_50: float | None
    ma_200: float | None
    price_vs_ma_50: float | None
    price_vs_ma_200: float | None


@dataclass
class CompleteAnalysisData:
    """Complete analysis data combining stock data and technical indicators."""

    stock_data: StockDataResult
    technical_indicators: TechnicalIndicatorsResult
    raw_history: dict[str, Any] | None = None


class FinanceTool:
    """Financial data retrieval and analysis tool.

    This class provides methods for fetching stock data from Yahoo Finance
    and calculating technical indicators for analysis.

    Attributes:
        executor: Thread pool executor for async operations.
        settings: Application settings.
    """

    def __init__(self) -> None:
        """Initialize the finance tool."""
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.settings = get_settings()

    def _calculate_rsi(self, prices: np.ndarray, period: int = 14) -> float | None:
        """Calculate Relative Strength Index.

        Args:
            prices: Array of closing prices.
            period: RSI period (default 14 days).

        Returns:
            RSI value between 0 and 100, or None if insufficient data.
        """
        if len(prices) < period + 1:
            return None

        deltas = np.diff(prices)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)

        avg_gain = np.mean(gains[:period])
        avg_loss = np.mean(losses[:period])

        if avg_loss == 0:
            return 100.0

        for i in range(period, len(gains)):
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period

        if avg_loss == 0:
            return 100.0

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        return round(float(rsi), 2)

    def _calculate_moving_average(
        self, prices: np.ndarray, period: int
    ) -> float | None:
        """Calculate Simple Moving Average.

        Args:
            prices: Array of closing prices.
            period: MA period (e.g., 50 or 200 days).

        Returns:
            Moving average value or None if insufficient data.
        """
        if len(prices) < period:
            return None
        return round(float(np.mean(prices[-period:])), 2)

    def _fetch_stock_data_sync(self, ticker: str) -> CompleteAnalysisData:
        """Synchronously fetch stock data and calculate indicators.

        Args:
            ticker: Stock ticker symbol.

        Returns:
            CompleteAnalysisData with stock data and technical indicators.

        Raises:
            InvalidTickerError: If ticker is invalid or not found.
            DataFetchError: If data fetching fails.
        """
        try:
            stock = yf.Ticker(ticker)
            info = stock.info

            if not info or info.get("regularMarketPrice") is None:
                fast_info = stock.fast_info
                if fast_info is None or not hasattr(fast_info, "last_price"):
                    raise InvalidTickerError(
                        f"Ticker '{ticker}' not found or invalid"
                    )
                current_price = fast_info.last_price
                previous_close = fast_info.previous_close or current_price
            else:
                current_price = info.get("regularMarketPrice") or info.get(
                    "currentPrice"
                )
                previous_close = info.get("regularMarketPreviousClose") or info.get(
                    "previousClose", current_price
                )

            if current_price is None:
                raise InvalidTickerError(f"Unable to get price for ticker '{ticker}'")

            daily_change = current_price - previous_close
            daily_change_percent = (
                (daily_change / previous_close * 100) if previous_close else 0
            )

            stock_data = StockDataResult(
                ticker=ticker.upper(),
                current_price=round(float(current_price), 2),
                previous_close=round(float(previous_close), 2),
                daily_change=round(float(daily_change), 2),
                daily_change_percent=round(float(daily_change_percent), 2),
                volume=int(info.get("regularMarketVolume") or info.get("volume") or 0),
                day_high=(
                    round(float(info.get("regularMarketDayHigh")), 2)
                    if info.get("regularMarketDayHigh")
                    else None
                ),
                day_low=(
                    round(float(info.get("regularMarketDayLow")), 2)
                    if info.get("regularMarketDayLow")
                    else None
                ),
                market_cap=(
                    float(info.get("marketCap")) if info.get("marketCap") else None
                ),
                pe_ratio=(
                    round(float(info.get("trailingPE")), 2)
                    if info.get("trailingPE")
                    else None
                ),
            )

            history = stock.history(period="1y")
            if history.empty:
                logger.warning(f"No historical data available for {ticker}")
                technical_indicators = TechnicalIndicatorsResult(
                    rsi=None,
                    ma_50=None,
                    ma_200=None,
                    price_vs_ma_50=None,
                    price_vs_ma_200=None,
                )
            else:
                close_prices = history["Close"].values

                rsi = self._calculate_rsi(close_prices)
                ma_50 = self._calculate_moving_average(close_prices, 50)
                ma_200 = self._calculate_moving_average(close_prices, 200)

                price_vs_ma_50 = None
                price_vs_ma_200 = None

                if ma_50:
                    price_vs_ma_50 = round(
                        (current_price - ma_50) / ma_50 * 100, 2
                    )
                if ma_200:
                    price_vs_ma_200 = round(
                        (current_price - ma_200) / ma_200 * 100, 2
                    )

                technical_indicators = TechnicalIndicatorsResult(
                    rsi=rsi,
                    ma_50=ma_50,
                    ma_200=ma_200,
                    price_vs_ma_50=price_vs_ma_50,
                    price_vs_ma_200=price_vs_ma_200,
                )

            logger.info(
                f"Successfully fetched data for {ticker}: "
                f"price=${stock_data.current_price}, RSI={technical_indicators.rsi}"
            )

            return CompleteAnalysisData(
                stock_data=stock_data,
                technical_indicators=technical_indicators,
            )

        except InvalidTickerError:
            raise
        except Exception as e:
            logger.error(f"Error fetching data for {ticker}: {str(e)}")
            raise DataFetchError(f"Failed to fetch data for '{ticker}': {str(e)}")

    async def get_stock_analysis(
        self, ticker: str, timeout: int | None = None
    ) -> CompleteAnalysisData:
        """Asynchronously fetch stock data and technical indicators.

        Args:
            ticker: Stock ticker symbol.
            timeout: Request timeout in seconds. Uses settings default if None.

        Returns:
            CompleteAnalysisData containing all stock information.

        Raises:
            InvalidTickerError: If ticker is invalid.
            DataFetchError: If data fetching fails.
            TimeoutError: If request times out.
        """
        timeout = timeout or self.settings.request_timeout
        ticker = ticker.upper().strip()

        logger.info(f"Fetching analysis data for ticker: {ticker}")

        loop = asyncio.get_event_loop()
        try:
            result = await asyncio.wait_for(
                loop.run_in_executor(self.executor, self._fetch_stock_data_sync, ticker),
                timeout=timeout,
            )
            return result
        except asyncio.TimeoutError:
            logger.error(f"Timeout fetching data for {ticker}")
            raise TimeoutError(
                f"Request timed out while fetching data for '{ticker}'"
            )

    def format_for_agent(
        self, data: CompleteAnalysisData, display_currency: str = "USD"
    ) -> str:
        """Format analysis data as a structured string for the LLM agent.

        Args:
            data: Complete analysis data.
            display_currency: Currency code for formatting amounts (e.g. USD, BRL, EUR).

        Returns:
            Formatted string representation for agent consumption.
        """
        stock = data.stock_data
        tech = data.technical_indicators
        cur = display_currency.upper()

        volume_formatted = f"{stock.volume:,}" if stock.volume else "N/A"
        market_cap_formatted = (
            _fmt_money(stock.market_cap, cur, decimals=0) if stock.market_cap else "N/A"
        )
        day_high_str = _fmt_money(stock.day_high, cur) if stock.day_high else "N/A"
        day_low_str = _fmt_money(stock.day_low, cur) if stock.day_low else "N/A"
        pe_ratio_str = f"{stock.pe_ratio:.2f}" if stock.pe_ratio else "N/A"
        rsi_str = f"{tech.rsi:.2f}" if tech.rsi else "N/A"
        ma_50_str = _fmt_money(tech.ma_50, cur) if tech.ma_50 else "N/A"
        ma_200_str = _fmt_money(tech.ma_200, cur) if tech.ma_200 else "N/A"
        price_vs_ma_50_str = (
            f"{tech.price_vs_ma_50:+.2f}%" if tech.price_vs_ma_50 is not None else "N/A"
        )
        price_vs_ma_200_str = (
            f"{tech.price_vs_ma_200:+.2f}%"
            if tech.price_vs_ma_200 is not None
            else "N/A"
        )

        return f"""Stock Analysis Data for {stock.ticker} (amounts in {cur}):

=== PRICE DATA ===
- Current Price: {_fmt_money(stock.current_price, cur)}
- Previous Close: {_fmt_money(stock.previous_close, cur)}
- Daily Change: {_fmt_money(stock.daily_change, cur)} ({stock.daily_change_percent:+.2f}%)
- Day High: {day_high_str}
- Day Low: {day_low_str}
- Volume: {volume_formatted}
- Market Cap: {market_cap_formatted}
- P/E Ratio: {pe_ratio_str}

=== TECHNICAL INDICATORS ===
- RSI (14-day): {rsi_str}
- 50-day MA: {ma_50_str}
- 200-day MA: {ma_200_str}
- Price vs 50-day MA: {price_vs_ma_50_str}
- Price vs 200-day MA: {price_vs_ma_200_str}

=== INTERPRETATION GUIDE ===
- RSI > 70: Overbought (potential sell signal)
- RSI < 30: Oversold (potential buy signal)
- Price above 50-day MA: Short-term bullish
- Price above 200-day MA: Long-term bullish
- Golden Cross (50-day > 200-day MA): Bullish signal
- Death Cross (50-day < 200-day MA): Bearish signal
"""


# Display currency symbol for agent/output formatting (symbol, position: prefix/suffix)
CURRENCY_SYMBOLS: dict[str, tuple[str, str]] = {
    "USD": ("$", "prefix"),
    "BRL": ("R$", "prefix"),
    "EUR": ("€", "prefix"),
    "GBP": ("£", "prefix"),
    "JPY": ("¥", "prefix"),
    "CNY": ("¥", "prefix"),
    "KRW": ("₩", "prefix"),
    "MXN": ("$", "prefix"),
    "ARS": ("$", "prefix"),
    "CAD": ("C$", "prefix"),
    "CHF": ("CHF ", "prefix"),
    "AUD": ("A$", "prefix"),
}


def _fmt_money(
    amount: float, currency: str = "USD", decimals: int = 2
) -> str:
    """Format a monetary amount with the given currency symbol."""
    sym, pos = CURRENCY_SYMBOLS.get(currency.upper(), ("$", "prefix"))
    fmt = f"{{:,.{decimals}f}}"
    s = fmt.format(amount)
    if pos == "prefix":
        return f"{sym}{s}"
    return f"{s} {sym}"


finance_tool = FinanceTool()
