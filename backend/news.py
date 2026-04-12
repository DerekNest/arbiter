"""
news.py — news context tool for the Arbiter agentic loop.

fetches live headlines from newsapi.org and summarizes them using gemini flash.
falls back to neutral stub if api key is missing or request fails.
"""

import logging
import os
import requests

logger = logging.getLogger("arbiter.news")

NEWS_API_KEY = os.environ.get("NEWS_API_KEY", "")
NEWS_ENDPOINT = "https://newsapi.org/v2/everything"


def _fetch_headlines(query: str, page_size: int = 5) -> list[str]:
    """fetches top headlines from newsapi for a given query string."""
    if not NEWS_API_KEY:
        return []
    try:
        resp = requests.get(NEWS_ENDPOINT, params={
            "q": query,
            "pageSize": page_size,
            "sortBy": "publishedAt",
            "language": "en",
            "apiKey": NEWS_API_KEY,
        }, timeout=5)
        if resp.status_code != 200:
            logger.warning(f"[news] newsapi returned {resp.status_code}")
            return []
        articles = resp.json().get("articles", [])
        return [a["title"] for a in articles if a.get("title")]
    except Exception as e:
        logger.warning(f"[news] fetch failed: {e}")
        return []


def _summarize(headlines: list[str], equity_context: str, market_question: str) -> dict:
    """uses gemini flash to compress headlines into structured signal."""
    from google import genai
    
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    
    headlines_text = "\n".join(f"- {h}" for h in headlines)
    prompt = f"""You are a macro news analyst. Given these headlines and context, return ONLY valid JSON:
{{
  "headline_summary": "<one sentence synthesis of what the news means for this trade>",
  "sentiment": "<positive | negative | neutral>",
  "source_count": {len(headlines)},
  "key_themes": ["<theme1>", "<theme2>"]
}}

equity context: {equity_context}
polymarket question: {market_question}
headlines:
{headlines_text}

return only JSON, no preamble."""

    try:
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=prompt,
        )
        import json
        raw = response.text.strip()
        if "```" in raw:
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw.strip())
    except Exception as e:
        logger.warning(f"[news] gemini summarization failed: {e}")
        return None


def get_news_context(equity_context: str, market_question: str) -> dict:
    """
    returns compressed news signal for the given equity pair + polymarket question.
    fetches live headlines and summarizes with gemini. falls back to stub on failure.
    """
    logger.debug(f"[news] context request: {equity_context[:60]}")

    # build a tight search query from both contexts
    query = f"{equity_context[:40]} fed rates"
    headlines = _fetch_headlines(query)

    if headlines:
        result = _summarize(headlines, equity_context, market_question)
        if result:
            logger.info(f"[news] synthesized {len(headlines)} headlines for: {equity_context[:40]}")
            return result

    # fallback
    return {
        "headline_summary": (
            f"No live news feed connected. Equity context: {equity_context[:80]}. "
            f"Monitoring: {market_question[:80]}."
        ),
        "sentiment": "neutral",
        "source_count": 0,
        "key_themes": [],
    }