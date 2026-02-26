"""Request schemas for the Autonomous Wealth Agent API.

This module defines Pydantic models for validating incoming API requests.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


# Default display currency by language (used when currency is not set)
LANGUAGE_TO_CURRENCY: dict[str, str] = {
    "en": "USD",
    "pt": "BRL",
    "pt-br": "BRL",
    "es": "EUR",
    "fr": "EUR",
    "de": "EUR",
    "it": "EUR",
    "ja": "JPY",
    "zh": "CNY",
    "zh-cn": "CNY",
    "ko": "KRW",
}


class AnalyzeRequest(BaseModel):
    """Request model for stock analysis endpoint.

    Attributes:
        query: User's natural language query about a stock, FII, or crypto.
        ticker: Optional explicit ticker symbol for analysis.
        language: Optional language code for the analysis response (e.g. en, pt, es).
        currency: Optional display currency (e.g. USD, BRL, EUR). Defaults from language when not set.
        asset_type: Type of asset: 'stock', 'fii', or 'crypto'.
    """

    query: str = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Natural language query about a stock, FII, or crypto (e.g., 'Is it worth looking at AAPL now?', 'Analyze Bitcoin').",
        examples=["Is it worth looking at PETR4 now?", "Analyze HGLG11 FII", "Should I buy Bitcoin?"],
    )
    ticker: str | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description="Optional explicit ticker. Stocks: AAPL, PETR4.SA. Crypto: BTC-USD, ETH-USD. If omitted, extracted from query.",
        examples=["AAPL", "PETR4.SA", "HGLG11.SA", "BTC-USD", "ETH-USD"],
    )
    language: str | None = Field(
        default=None,
        min_length=2,
        max_length=10,
        description="Optional language code so the analysis is returned in the user's language (e.g. en, pt, pt-BR, es). Also used to default display currency when currency is not set.",
        examples=["en", "pt", "pt-BR", "es"],
    )
    currency: str | None = Field(
        default=None,
        min_length=3,
        max_length=6,
        description="Optional display currency for amounts (e.g. USD, BRL, EUR). If not set, derived from language (en→USD, pt/pt-BR→BRL, es→EUR).",
        examples=["USD", "BRL", "EUR"],
    )
    asset_type: Literal["stock", "fii", "crypto"] = Field(
        default="stock",
        description="Asset type: 'stock' for equities, 'fii' for Brazilian FIIs, 'crypto' for cryptocurrency (e.g. BTC-USD, ETH-USD).",
    )

    @field_validator("ticker", mode="before")
    @classmethod
    def uppercase_ticker(cls, v: str | None) -> str | None:
        """Convert ticker to uppercase."""
        if v is not None:
            return v.upper().strip()
        return v

    @field_validator("query", mode="before")
    @classmethod
    def clean_query(cls, v: str) -> str:
        """Clean and normalize the query string."""
        return v.strip()

    @field_validator("language", mode="before")
    @classmethod
    def normalize_language(cls, v: str | None) -> str | None:
        """Normalize language code to lowercase."""
        if v is not None:
            return v.strip().lower() or None
        return v

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, v: str | None) -> str | None:
        """Normalize currency code to uppercase."""
        if v is not None:
            return v.strip().upper() or None
        return v


def get_display_currency(currency: str | None, language: str | None) -> str:
    """Resolve display currency: use currency if set, else derive from language.

    Args:
        currency: Optional explicit currency code (e.g. USD, BRL).
        language: Optional language code (e.g. en, pt-br).

    Returns:
        Currency code (default USD when neither maps).
    """
    if currency:
        return currency.upper()
    if language:
        key = language.strip().lower().replace("-", "_")
        return LANGUAGE_TO_CURRENCY.get(key, LANGUAGE_TO_CURRENCY.get(language.split("-")[0], "USD"))
    return "USD"
