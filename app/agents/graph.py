"""LangGraph agent for autonomous wealth analysis.

This module implements a state graph that manages the flow of stock analysis,
from receiving user queries to generating comprehensive recommendations.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Any, Literal, TypedDict

import abacusai
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from app.core.config import get_settings
from app.core.logging import get_logger
from app.schemas.responses import (
    AnalysisResult,
    StockData,
    TechnicalIndicators,
)
from app.tools.finance import (
    CompleteAnalysisData,
    DataFetchError,
    InvalidTickerError,
    TimeoutError,
    finance_tool,
)

logger = get_logger("agent")


def _make_abacus_client() -> abacusai.ApiClient:
    """Create Abacus API client using ABACUS_API_KEY from settings when set."""
    key = get_settings().abacus_api_key
    return abacusai.ApiClient(api_key=key) if key else abacusai.ApiClient()


# Common crypto names/symbols to yfinance ticker (e.g. BTC-USD)
CRYPTO_QUERY_TO_TICKER: dict[str, str] = {
    "bitcoin": "BTC-USD",
    "btc": "BTC-USD",
    "ethereum": "ETH-USD",
    "eth": "ETH-USD",
    "solana": "SOL-USD",
    "sol": "SOL-USD",
    "xrp": "XRP-USD",
    "ripple": "XRP-USD",
    "cardano": "ADA-USD",
    "ada": "ADA-USD",
    "dogecoin": "DOGE-USD",
    "doge": "DOGE-USD",
    "avalanche": "AVAX-USD",
    "avax": "AVAX-USD",
    "polkadot": "DOT-USD",
    "dot": "DOT-USD",
    "chainlink": "LINK-USD",
    "link": "LINK-USD",
    "litecoin": "LTC-USD",
    "ltc": "LTC-USD",
    "bnb": "BNB-USD",
    "binance coin": "BNB-USD",
    "matic": "MATIC-USD",
    "polygon": "MATIC-USD",
}


class AgentState(TypedDict):
    """State definition for the wealth analysis agent.

    Attributes:
        messages: Conversation message history.
        user_query: Original user query.
        ticker: Extracted or provided ticker symbol.
        stock_data: Retrieved stock market data.
        analysis_result: Final analysis result.
        error: Error message if any step fails.
        current_step: Current processing step.
        language: Optional language code for response (e.g. en, pt, es).
        currency: Display currency for amounts (e.g. USD, BRL, EUR).
        asset_type: 'stock', 'fii', or 'crypto'.
    """

    messages: Annotated[list[dict[str, Any]], add_messages]
    user_query: str
    ticker: str | None
    stock_data: CompleteAnalysisData | None
    analysis_result: AnalysisResult | None
    error: str | None
    current_step: str
    language: str | None
    currency: str
    asset_type: Literal["stock", "fii", "crypto"]


@dataclass
class WealthAnalysisAgent:
    """Autonomous wealth analysis agent using LangGraph.

    This agent orchestrates the analysis workflow:
    1. Extract ticker from user query
    2. Fetch stock data and technical indicators
    3. Generate comprehensive analysis using Claude 3.5 Sonnet
    4. Return structured recommendation

    Attributes:
        client: Abacus AI client for LLM access.
        graph: Compiled state graph.
    """

    client: abacusai.ApiClient = field(default_factory=_make_abacus_client)
    graph: StateGraph = field(init=False)

    def __post_init__(self) -> None:
        """Initialize and compile the state graph."""
        self.graph = self._build_graph()

    def _extract_crypto_from_query(self, query: str) -> str | None:
        """Extract crypto ticker from natural language (e.g. 'bitcoin' -> BTC-USD).

        Args:
            query: User's natural language query.

        Returns:
            yfinance-style crypto ticker (e.g. BTC-USD) or None.
        """
        q = query.lower().strip()
        # Check for explicit XXX-USD or XXX-USDT
        usd_match = re.search(r"\b([A-Za-z]{2,10})-USD\b", query, re.IGNORECASE)
        if usd_match:
            return usd_match.group(1).upper() + "-USD"
        # Map common names/symbols
        for name, ticker in CRYPTO_QUERY_TO_TICKER.items():
            if re.search(rf"\b{re.escape(name)}\b", q):
                return ticker
        return None

    def _extract_ticker_from_query(
        self, query: str, asset_type: Literal["stock", "fii", "crypto"] = "stock"
    ) -> str | None:
        """Extract ticker symbol from natural language query.

        Args:
            query: User's natural language query.
            asset_type: When 'crypto', also try crypto name/symbol mapping.

        Returns:
            Extracted ticker symbol or None if not found.
        """
        if asset_type == "crypto":
            crypto = self._extract_crypto_from_query(query)
            if crypto:
                return crypto

        patterns = [
            r"\b([A-Z]{1,5}\.[A-Z]{1,3})\b",
            r"\b([A-Z]{2,5}[0-9]?(?:\.[A-Z]{2})?)\b",
            r"ticker[:\s]+([A-Za-z0-9]{1,6}(?:\.[A-Za-z]{2})?)",
            r"symbol[:\s]+([A-Za-z0-9]{1,6}(?:\.[A-Za-z]{2})?)",
            r"stock[:\s]+([A-Za-z0-9]{1,6}(?:\.[A-Za-z]{2})?)",
        ]

        common_words = {
            "IS", "IT", "AT", "TO", "OR", "AN", "AS", "IF", "ON", "IN",
            "THE", "AND", "FOR", "NOW", "BUY", "SELL", "HOLD", "RSI",
            "WORTH", "LOOKING", "STOCK", "PRICE", "ANALYZE", "ANALYSIS",
            "SA", "US", "UK", "EU", "MA", "PE", "EPS", "YTD", "QTD",
        }

        query_upper = query.upper()

        for pattern in patterns:
            matches = re.findall(pattern, query_upper)
            for match in matches:
                if match not in common_words and len(match) >= 2:
                    if "." in match or any(c.isdigit() for c in match):
                        return match
                    if match not in common_words:
                        return match

        return None

    def _normalize_crypto_ticker(self, ticker: str, currency: str = "USD") -> str:
        """Ensure crypto ticker is in yfinance format with quote currency (e.g. BTC -> BTC-USD or BTC-BRL)."""
        t = ticker.upper().strip()
        base = t.split("-")[0] if "-" in t else t
        quote = currency.upper()
        return f"{base}-{quote}"

    async def _node_extract_ticker(self, state: AgentState) -> dict[str, Any]:
        """Node: Extract ticker symbol from user query.

        Args:
            state: Current agent state.

        Returns:
            Updated state with extracted ticker.
        """
        logger.info("Extracting ticker from query")
        asset_type = state.get("asset_type") or "stock"

        ticker = state.get("ticker")
        if not ticker:
            ticker = self._extract_ticker_from_query(
                state["user_query"], asset_type=asset_type
            )

        if not ticker:
            hint = "e.g. AAPL, PETR4.SA, or for crypto: Bitcoin, BTC-USD"
            return {
                "error": f"Could not identify a ticker in your query. Please specify a ticker ({hint}).",
                "current_step": "error",
            }

        if asset_type == "crypto":
            currency = state.get("currency") or "USD"
            ticker = self._normalize_crypto_ticker(ticker, currency)

        logger.info(f"Extracted ticker: {ticker} (asset_type={asset_type})")
        return {
            "ticker": ticker,
            "current_step": "fetch_data",
            "messages": [{"role": "system", "content": f"Identified ticker: {ticker}"}],
        }

    async def _node_fetch_data(self, state: AgentState) -> dict[str, Any]:
        """Node: Fetch stock data and technical indicators.

        Args:
            state: Current agent state.

        Returns:
            Updated state with stock data.
        """
        ticker = state["ticker"]
        logger.info(f"Fetching data for {ticker}")

        try:
            stock_data = await finance_tool.get_stock_analysis(ticker)
            return {
                "stock_data": stock_data,
                "current_step": "analyze",
                "messages": [
                    {
                        "role": "system",
                        "content": f"Fetched data: price=${stock_data.stock_data.current_price}",
                    }
                ],
            }
        except InvalidTickerError as e:
            logger.warning(f"Invalid ticker: {ticker}")
            return {
                "error": str(e),
                "current_step": "error",
            }
        except TimeoutError as e:
            logger.error(f"Timeout fetching {ticker}")
            return {
                "error": str(e),
                "current_step": "error",
            }
        except DataFetchError as e:
            logger.error(f"Data fetch error for {ticker}: {e}")
            return {
                "error": str(e),
                "current_step": "error",
            }

    async def _node_analyze(self, state: AgentState) -> dict[str, Any]:
        """Node: Generate comprehensive analysis using Claude 3.5 Sonnet.

        Args:
            state: Current agent state.

        Returns:
            Updated state with analysis result.
        """
        stock_data = state["stock_data"]
        ticker = state["ticker"]
        user_query = state["user_query"]
        language = state.get("language")
        currency = state.get("currency") or "USD"
        asset_type = state.get("asset_type") or "stock"

        logger.info(
            f"Generating analysis for {ticker} (asset_type={asset_type}, language={language}, currency={currency})"
        )

        formatted_data = finance_tool.format_for_agent(stock_data, display_currency=currency)

        language_instruction = ""
        if language:
            language_instruction = f"\n\nIMPORTANT: Write the entire analysis (analysis_summary, trend_analysis, and any explanatory text) in the user's language. Use language code: {language} (e.g. 'en' = English, 'pt' or 'pt-BR' = Portuguese, 'es' = Spanish). All narrative fields in the JSON must be in that language."

        currency_instruction = f"\n\nWhen referring to monetary amounts in your analysis, use the user's display currency: {currency} (e.g. USD=$ or US$, BRL=R$, EUR=€, JPY=¥)."

        fii_instruction = ""
        if asset_type == "fii":
            fii_instruction = """
This asset is a Brazilian FII (Fundo Imobiliário - Real Estate Investment Fund). When analyzing:
- Consider dividend yield and income focus; FIIs are often held for yield.
- Mention P/VP (price to book value) if relevant; liquidity and trading volume matter for FIIs.
- Keep standard technical indicators (RSI, MAs) but frame the recommendation in the context of income and real estate sector."""

        crypto_instruction = ""
        if asset_type == "crypto":
            crypto_instruction = """
This asset is a cryptocurrency. When analyzing:
- Consider volatility and 24/7 markets; technical levels can be more reactive.
- Mention typical crypto risk (regulation, adoption, correlation to BTC) in risk_assessment.
- Prices are in USD pairs; when mentioning amounts use the user's display currency context where relevant."""

        asset_label = (
            "FII (Brazilian Real Estate Fund)"
            if asset_type == "fii"
            else "cryptocurrency"
            if asset_type == "crypto"
            else "stock"
        )
        analysis_prompt = f"""You are an expert financial analyst. Analyze the following {asset_label} data and provide a comprehensive investment recommendation.

User Query: {user_query}

{formatted_data}
{fii_instruction}
{crypto_instruction}
{language_instruction}
{currency_instruction}

Provide your analysis in the following JSON format (respond ONLY with valid JSON, no markdown):
{{
    "recommendation": "BUY" or "HOLD" or "SELL",
    "confidence": <number between 0 and 100>,
    "analysis_summary": "<detailed explanation of your recommendation, 2-3 paragraphs>",
    "trend_analysis": "<assessment of current trend: bullish, bearish, or neutral with explanation>",
    "risk_assessment": "LOW" or "MEDIUM" or "HIGH"
}}

Base your recommendation on:
1. RSI levels (>70 overbought, <30 oversold)
2. Price position vs moving averages
3. Daily price movement and volume
4. Overall technical signals
{'- 5. For FIIs: yield, liquidity, and sector context.' if asset_type == 'fii' else ''}
{'- 5. For crypto: volatility and typical crypto risk factors.' if asset_type == 'crypto' else ''}

Be specific with numbers and provide actionable insights."""

        try:
            response = self.client.evaluate_prompt(
                prompt=analysis_prompt,
                system_message="You are a professional financial analyst. Respond only with valid JSON.",
                llm_name="CLAUDE_V3_5_SONNET",
            )

            response_text = response.content
            if response_text.startswith("```"):
                response_text = re.sub(r"```json?\n?", "", response_text)
                response_text = re.sub(r"```\n?", "", response_text)

            analysis_json = json.loads(response_text.strip())

            stock = stock_data.stock_data
            tech = stock_data.technical_indicators

            analysis_result = AnalysisResult(
                ticker=ticker,
                stock_data=StockData(
                    ticker=stock.ticker,
                    current_price=stock.current_price,
                    daily_change=stock.daily_change,
                    daily_change_percent=stock.daily_change_percent,
                    volume=stock.volume,
                    previous_close=stock.previous_close,
                    day_high=stock.day_high,
                    day_low=stock.day_low,
                    market_cap=stock.market_cap,
                    pe_ratio=stock.pe_ratio,
                ),
                technical_indicators=TechnicalIndicators(
                    rsi=tech.rsi,
                    ma_50=tech.ma_50,
                    ma_200=tech.ma_200,
                    price_vs_ma_50=tech.price_vs_ma_50,
                    price_vs_ma_200=tech.price_vs_ma_200,
                ),
                recommendation=analysis_json["recommendation"],
                confidence=analysis_json["confidence"],
                analysis_summary=analysis_json["analysis_summary"],
                trend_analysis=analysis_json["trend_analysis"],
                risk_assessment=analysis_json["risk_assessment"],
            )

            logger.info(
                f"Analysis complete for {ticker}: {analysis_result.recommendation}"
            )

            return {
                "analysis_result": analysis_result,
                "current_step": "complete",
                "messages": [
                    {
                        "role": "assistant",
                        "content": f"Analysis complete: {analysis_result.recommendation}",
                    }
                ],
            }

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response: {e}")
            return {
                "error": "Failed to generate analysis. Please try again.",
                "current_step": "error",
            }
        except Exception as e:
            logger.error(f"LLM error: {e}")
            return {
                "error": f"Analysis generation failed: {str(e)}",
                "current_step": "error",
            }

    def _route_after_extract(self, state: AgentState) -> str:
        """Route after ticker extraction.

        Args:
            state: Current agent state.

        Returns:
            Next node name.
        """
        if state.get("error"):
            return "end"
        return "fetch_data"

    def _route_after_fetch(self, state: AgentState) -> str:
        """Route after data fetch.

        Args:
            state: Current agent state.

        Returns:
            Next node name.
        """
        if state.get("error"):
            return "end"
        return "analyze"

    def _build_graph(self) -> StateGraph:
        """Build and compile the state graph.

        Returns:
            Compiled state graph.
        """
        workflow = StateGraph(AgentState)

        workflow.add_node("extract_ticker", self._node_extract_ticker)
        workflow.add_node("fetch_data", self._node_fetch_data)
        workflow.add_node("analyze", self._node_analyze)

        workflow.set_entry_point("extract_ticker")

        workflow.add_conditional_edges(
            "extract_ticker",
            self._route_after_extract,
            {"fetch_data": "fetch_data", "end": END},
        )

        workflow.add_conditional_edges(
            "fetch_data",
            self._route_after_fetch,
            {"analyze": "analyze", "end": END},
        )

        workflow.add_edge("analyze", END)

        return workflow.compile()

    async def analyze(
        self,
        query: str,
        ticker: str | None = None,
        language: str | None = None,
        currency: str = "USD",
        asset_type: Literal["stock", "fii", "crypto"] = "stock",
    ) -> AgentState:
        """Run the analysis workflow.

        Args:
            query: User's natural language query.
            ticker: Optional explicit ticker symbol.
            language: Optional language code for response (e.g. en, pt, es).
            currency: Display currency for amounts (e.g. USD, BRL, EUR).
            asset_type: 'stock', 'fii', or 'crypto'.

        Returns:
            Final agent state with analysis result or error.
        """
        initial_state: AgentState = {
            "messages": [{"role": "user", "content": query}],
            "user_query": query,
            "ticker": ticker,
            "stock_data": None,
            "analysis_result": None,
            "error": None,
            "current_step": "start",
            "language": language,
            "currency": currency,
            "asset_type": asset_type,
        }

        logger.info(f"Starting analysis workflow for query: {query[:50]}...")

        result = await self.graph.ainvoke(initial_state)

        return result


wealth_agent = WealthAnalysisAgent()
