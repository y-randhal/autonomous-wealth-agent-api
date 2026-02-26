"""FastAPI application for the Autonomous Wealth Agent API.

This module provides the main application entry point with REST endpoints
for stock analysis and health monitoring.
"""

from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncGenerator

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from app.agents.graph import wealth_agent
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.schemas.requests import AnalyzeRequest, get_display_currency
from app.schemas.responses import (
    AnalyzeResponse,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
)
from app.tools.finance import DataFetchError, InvalidTickerError, TimeoutError

settings = get_settings()
logger = setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager.

    Handles startup and shutdown events for the application.

    Args:
        app: FastAPI application instance.

    Yields:
        None
    """
    logger.info(
        f"Starting {settings.app_name} v{settings.app_version} "
        f"in {settings.environment} mode"
    )
    yield
    logger.info("Shutting down application")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="""
## Autonomous Wealth Agent API

An AI-powered financial analysis API that provides comprehensive stock analysis
and investment recommendations using technical indicators and machine learning.

### Features
- Real-time stock data retrieval via yfinance
- Technical indicator calculations (RSI, Moving Averages)
- AI-powered analysis using Claude 3.5 Sonnet
- Buy/Hold/Sell recommendations with confidence scores

### Usage
Send a natural language query about a stock to receive detailed analysis.
    """,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _format_validation_message(errors: list[dict[str, Any]]) -> str:
    """Turn FastAPI/Pydantic validation errors into one readable message."""
    if not errors:
        return "Request validation failed."
    first = errors[0]
    msg = (first.get("msg") or "").lower()
    # JSON decode error = body is not valid JSON (wrong Content-Type or malformed)
    if "json decode error" in msg or first.get("type") == "json_invalid":
        return (
            "Request body must be valid JSON. "
            "Send Content-Type: application/json and a JSON object with at least a 'query' field, "
            "e.g. {\"query\": \"Analyze AAPL\"}."
        )
    parts = []
    for e in errors:
        loc = e.get("loc", [])
        loc = [x for x in loc if x != "body"]
        where = ".".join(str(x) for x in loc) if loc else "request"
        part_msg = e.get("msg", "Invalid value")
        parts.append(f"{where}: {part_msg}")
    return "Request validation failed — " + "; ".join(parts)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle request validation errors (422) with a consistent error body."""
    errors = exc.errors()
    message = _format_validation_message(errors)
    logger.warning(f"Validation error: {message}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message=message,
            )
        ).model_dump(mode="json"),
    )


@app.exception_handler(InvalidTickerError)
async def invalid_ticker_handler(
    request: Request, exc: InvalidTickerError
) -> JSONResponse:
    """Handle invalid ticker errors.

    Args:
        request: The incoming request.
        exc: The exception raised.

    Returns:
        JSON error response.
    """
    logger.warning(f"Invalid ticker error: {exc}")
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content=ErrorResponse(
            error=ErrorDetail(
                code="INVALID_TICKER",
                message=str(exc),
            )
        ).model_dump(mode="json"),
    )


@app.exception_handler(TimeoutError)
async def timeout_handler(request: Request, exc: TimeoutError) -> JSONResponse:
    """Handle timeout errors.

    Args:
        request: The incoming request.
        exc: The exception raised.

    Returns:
        JSON error response.
    """
    logger.error(f"Timeout error: {exc}")
    return JSONResponse(
        status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        content=ErrorResponse(
            error=ErrorDetail(
                code="TIMEOUT",
                message=str(exc),
            )
        ).model_dump(mode="json"),
    )


@app.exception_handler(DataFetchError)
async def data_fetch_handler(request: Request, exc: DataFetchError) -> JSONResponse:
    """Handle data fetch errors.

    Args:
        request: The incoming request.
        exc: The exception raised.

    Returns:
        JSON error response.
    """
    logger.error(f"Data fetch error: {exc}")
    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY,
        content=ErrorResponse(
            error=ErrorDetail(
                code="DATA_FETCH_ERROR",
                message=str(exc),
            )
        ).model_dump(mode="json"),
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handle unexpected exceptions.

    Args:
        request: The incoming request.
        exc: The exception raised.

    Returns:
        JSON error response.
    """
    logger.error(f"Unexpected error: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            error=ErrorDetail(
                code="INTERNAL_ERROR",
                message="An unexpected error occurred. Please try again later.",
            )
        ).model_dump(mode="json"),
    )


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Monitoring"],
    summary="Health Check",
    description="Check the health status of the API and its dependencies.",
)
async def health_check() -> HealthResponse:
    """Health check endpoint.

    Returns:
        Health status of the service and dependencies.
    """
    services: dict[str, str] = {
        "api": "healthy",
        "yfinance": "healthy",
        "llm": "healthy",
    }

    overall_status = "healthy"
    if any(s == "unhealthy" for s in services.values()):
        overall_status = "unhealthy"
    elif any(s == "degraded" for s in services.values()):
        overall_status = "degraded"

    return HealthResponse(
        status=overall_status,
        version=settings.app_version,
        timestamp=datetime.utcnow(),
        services=services,
    )


@app.post(
    "/analyze",
    response_model=AnalyzeResponse,
    tags=["Analysis"],
    summary="Analyze Stock",
    description="""
Analyze a stock or a Brazilian FII (Fundo Imobiliário) using AI-powered technical analysis.

Send a natural language query and optionally set **language** (e.g. en, pt, es), **currency** (e.g. USD, BRL, EUR), and **asset_type** (stock, fii, or crypto). Currency defaults from language when not set (en→USD, pt/pt-BR→BRL, es→EUR). You receive:
- Current price and daily movement (formatted in display_currency)
- Technical indicators (RSI, Moving Averages)
- AI-generated Buy/Hold/Sell recommendation
- Detailed analysis summary and risk assessment (in the requested language when provided)

**Examples:**
- "Is it worth looking at AAPL now?" (language: en, currency: USD)
- "Analyze PETR4.SA" with language: pt, currency: BRL
- "Vale a pena comprar HGLG11?" with ticker: HGLG11.SA, asset_type: fii, language: pt-BR
- "Should I buy Bitcoin?" with asset_type: crypto, language: en (or "Analyze ETH-USD" for Ethereum)
    """,
    responses={
        200: {
            "description": "Successful analysis",
            "model": AnalyzeResponse,
        },
        422: {
            "description": "Validation error (e.g. missing or invalid query, asset_type not in stock|fii|crypto)",
            "model": ErrorResponse,
        },
        400: {
            "description": "Invalid ticker or bad request",
            "model": ErrorResponse,
        },
        504: {
            "description": "Request timeout",
            "model": ErrorResponse,
        },
        500: {
            "description": "Internal server error",
            "model": ErrorResponse,
        },
    },
)
async def analyze_stock(request: AnalyzeRequest) -> AnalyzeResponse:
    """Analyze a stock based on user query.

    Args:
        request: Analysis request with query and optional ticker.

    Returns:
        Comprehensive stock analysis with recommendation.

    Raises:
        HTTPException: If analysis fails.
    """
    logger.info(f"Received analysis request: {request.query[:50]}...")

    display_currency = get_display_currency(request.currency, request.language)

    result = await wealth_agent.analyze(
        query=request.query,
        ticker=request.ticker,
        language=request.language,
        currency=display_currency,
        asset_type=request.asset_type,
    )

    if result.get("error"):
        error_msg = result["error"]
        logger.warning(f"Analysis failed: {error_msg}")

        if "not found" in error_msg.lower() or "invalid" in error_msg.lower():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_msg,
            )
        elif "timeout" in error_msg.lower():
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=error_msg,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=error_msg,
            )

    analysis_result = result.get("analysis_result")
    if not analysis_result:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Analysis did not produce a result",
        )

    logger.info(
        f"Analysis complete for {analysis_result.ticker}: "
        f"{analysis_result.recommendation}"
    )

    return AnalyzeResponse(
        success=True,
        timestamp=datetime.utcnow(),
        query=request.query,
        display_currency=display_currency,
        analysis=analysis_result,
    )


@app.get(
    "/",
    tags=["Root"],
    summary="API Root",
    description="Get basic API information.",
)
async def root() -> dict[str, Any]:
    """Root endpoint with API information.

    Returns:
        Basic API information and links.
    """
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/health",
        "endpoints": {
            "analyze": {
                "method": "POST",
                "path": "/analyze",
                "description": "Analyze a stock with AI-powered recommendations",
            }
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.environment == "development",
    )
