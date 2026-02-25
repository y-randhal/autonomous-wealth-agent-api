"""Request schemas for the Autonomous Wealth Agent API.

This module defines Pydantic models for validating incoming API requests.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AnalyzeRequest(BaseModel):
    """Request model for stock analysis endpoint.

    Attributes:
        query: User's natural language query about a stock or FII.
        ticker: Optional explicit ticker symbol for analysis.
        language: Optional language code for the analysis response (e.g. en, pt, es).
        asset_type: Type of asset: 'stock' or 'fii' (Brazilian Real Estate Fund).
    """

    query: str = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Natural language query about a stock or FII (e.g., 'Is it worth looking at AAPL now?')",
        examples=["Is it worth looking at PETR4 now?", "Analyze HGLG11 FII"],
    )
    ticker: str | None = Field(
        default=None,
        min_length=1,
        max_length=15,
        description="Optional explicit ticker symbol. If not provided, extracted from query. Use .SA suffix for Brazilian assets (e.g. HGLG11.SA, PETR4.SA).",
        examples=["AAPL", "PETR4.SA", "HGLG11.SA", "MSFT"],
    )
    language: str | None = Field(
        default=None,
        min_length=2,
        max_length=10,
        description="Optional language code so the analysis is returned in the user's language (e.g. en, pt, pt-BR, es).",
        examples=["en", "pt", "pt-BR", "es"],
    )
    asset_type: Literal["stock", "fii"] = Field(
        default="stock",
        description="Asset type: 'stock' for equities, 'fii' for Brazilian Real Estate Funds (Fundos Imobiliários).",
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
