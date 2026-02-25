"""Request schemas for the Autonomous Wealth Agent API.

This module defines Pydantic models for validating incoming API requests.
"""

from pydantic import BaseModel, Field, field_validator


class AnalyzeRequest(BaseModel):
    """Request model for stock analysis endpoint.

    Attributes:
        query: User's natural language query about a stock.
        ticker: Optional explicit ticker symbol for analysis.
    """

    query: str = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Natural language query about a stock (e.g., 'Is it worth looking at AAPL now?')",
        examples=["Is it worth looking at PETR4 now?", "Analyze AAPL stock performance"],
    )
    ticker: str | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="Optional explicit ticker symbol. If not provided, extracted from query.",
        examples=["AAPL", "PETR4.SA", "MSFT"],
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
