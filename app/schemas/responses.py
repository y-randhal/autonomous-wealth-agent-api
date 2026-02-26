"""Response schemas for the Autonomous Wealth Agent API.

This module defines Pydantic models for API response structures.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TechnicalIndicators(BaseModel):
    """Technical analysis indicators for a stock.

    Attributes:
        rsi: Relative Strength Index (0-100).
        ma_50: 50-day Moving Average.
        ma_200: 200-day Moving Average.
        price_vs_ma_50: Current price position relative to 50-day MA (percentage).
        price_vs_ma_200: Current price position relative to 200-day MA (percentage).
    """

    rsi: float | None = Field(None, ge=0, le=100, description="Relative Strength Index")
    ma_50: float | None = Field(None, description="50-day Moving Average")
    ma_200: float | None = Field(None, description="200-day Moving Average")
    price_vs_ma_50: float | None = Field(
        None, description="Price position vs 50-day MA (%)"
    )
    price_vs_ma_200: float | None = Field(
        None, description="Price position vs 200-day MA (%)"
    )


class StockData(BaseModel):
    """Raw stock market data.

    Attributes:
        ticker: Stock ticker symbol.
        current_price: Current trading price.
        daily_change: Daily price change in currency.
        daily_change_percent: Daily price change as percentage.
        volume: Trading volume.
        previous_close: Previous day's closing price.
        day_high: Highest price of the day.
        day_low: Lowest price of the day.
        market_cap: Market capitalization.
        pe_ratio: Price-to-Earnings ratio.
    """

    ticker: str = Field(..., description="Stock ticker symbol")
    current_price: float = Field(..., description="Current trading price")
    daily_change: float = Field(..., description="Daily price change")
    daily_change_percent: float = Field(..., description="Daily change percentage")
    volume: int = Field(..., description="Trading volume")
    previous_close: float = Field(..., description="Previous closing price")
    day_high: float | None = Field(None, description="Day's highest price")
    day_low: float | None = Field(None, description="Day's lowest price")
    market_cap: float | None = Field(None, description="Market capitalization")
    pe_ratio: float | None = Field(None, description="Price-to-Earnings ratio")


class AnalysisResult(BaseModel):
    """Complete stock analysis result.

    Attributes:
        ticker: Analyzed stock ticker.
        stock_data: Raw market data.
        technical_indicators: Calculated technical indicators.
        recommendation: Buy/Hold/Sell recommendation.
        confidence: Confidence level of the recommendation (0-100).
        analysis_summary: Detailed analysis explanation.
        trend_analysis: Current trend assessment.
        risk_assessment: Risk level assessment.
    """

    ticker: str = Field(..., description="Stock ticker symbol")
    stock_data: StockData = Field(..., description="Raw stock market data")
    technical_indicators: TechnicalIndicators = Field(
        ..., description="Technical analysis indicators"
    )
    recommendation: Literal["BUY", "HOLD", "SELL"] = Field(
        ..., description="Investment recommendation"
    )
    confidence: float = Field(
        ..., ge=0, le=100, description="Recommendation confidence level"
    )
    analysis_summary: str = Field(..., description="Detailed analysis explanation")
    trend_analysis: str = Field(..., description="Current trend assessment")
    risk_assessment: Literal["LOW", "MEDIUM", "HIGH"] = Field(
        ..., description="Risk level"
    )


class AnalyzeResponse(BaseModel):
    """API response for stock analysis endpoint.

    Attributes:
        success: Whether the analysis was successful.
        timestamp: Response timestamp.
        query: Original user query.
        display_currency: Currency used for amounts (e.g. USD, BRL, EUR).
        analysis: Complete analysis result.
    """

    success: bool = Field(True, description="Analysis success status")
    timestamp: datetime = Field(
        default_factory=datetime.utcnow, description="Response timestamp"
    )
    query: str = Field(..., description="Original user query")
    display_currency: str = Field(
        default="USD",
        description="Display currency for amounts (set from request or derived from language).",
    )
    analysis: AnalysisResult = Field(..., description="Complete analysis result")


class HealthResponse(BaseModel):
    """Health check endpoint response.

    Attributes:
        status: Service health status.
        version: Application version.
        timestamp: Health check timestamp.
        services: Status of dependent services.
    """

    status: Literal["healthy", "degraded", "unhealthy"] = Field(
        ..., description="Service health status"
    )
    version: str = Field(..., description="Application version")
    timestamp: datetime = Field(
        default_factory=datetime.utcnow, description="Health check timestamp"
    )
    services: dict[str, str] = Field(
        default_factory=dict, description="Dependent service statuses"
    )


class ErrorDetail(BaseModel):
    """Detailed error information.

    Attributes:
        code: Error code.
        message: Human-readable error message.
        field: Optional field that caused the error.
    """

    code: str = Field(..., description="Error code")
    message: str = Field(..., description="Error description")
    field: str | None = Field(None, description="Field that caused the error")


class ErrorResponse(BaseModel):
    """Standardized error response.

    Attributes:
        success: Always False for errors.
        timestamp: Error timestamp.
        error: Error details.
    """

    success: bool = Field(False, description="Always False for errors")
    timestamp: datetime = Field(
        default_factory=datetime.utcnow, description="Error timestamp"
    )
    error: ErrorDetail = Field(..., description="Error details")
