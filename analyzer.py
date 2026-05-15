"""Analyze scraped reviews via LLM with strict anti-hallucination prompt.

All analysis is grounded ONLY in the provided review texts.
"""
from __future__ import annotations

import json
import re
from typing import Any

from review_report_agent.client import get_client, default_model

LOW_SAMPLE_THRESHOLD = 10

# ------------------------------------------------------------------
# System prompt — the heart of the anti-hallucination guardrails
# ------------------------------------------------------------------
_SYSTEM_PROMPT = """\
You are a product review analyst. You will be given a list of customer reviews.
Your job is to analyze ONLY the information contained in these reviews.

### STRICT RULES — NEVER VIOLATE THESE:
1. ONLY use information explicitly stated in the provided reviews.
2. If a topic is NOT mentioned in any review, say "Not mentioned in reviews."
3. NEVER invent, assume, or infer information beyond what is written.
4. Every claim you make MUST be traceable to at least one review.
5. Verbatim quotes must be EXACT substrings copied from a review — do NOT paraphrase.
6. If there are no reviews, return the empty-data schema with all counts at 0.
7. For demographics, ONLY infer from explicit clues in the review text (names, pronouns,
   locations mentioned, age references like "my kids", "retired", etc.).
   If no clues exist, return empty arrays. NEVER guess.

### OUTPUT FORMAT — respond with ONLY valid JSON matching this schema:
{
  "sentiment": {
    "positive": <int>,
    "neutral": <int>,
    "negative": <int>
  },
  "top_praised": [<string>, ...],
  "top_complaints": [<string>, ...],
  "recurring_themes": [
    {"theme": <string>, "count": <int>}
  ],
  "verbatim_quotes": {
    "positive": [<string>, ...],
    "negative": [<string>, ...]
  },
  "demographics": {
    "region": [
      {"label": <string>, "percentage": <int>}
    ],
    "gender": [
      {"label": <string>, "percentage": <int>}
    ],
    "age_group": [
      {"label": <string>, "percentage": <int>}
    ]
  },
  "price_verdict": {
    "verdict": <"great_value" | "fair" | "overpriced" | "not_mentioned">,
    "confidence": <"high" | "medium" | "low">,
    "summary": <string>
  },
  "executive_summary": <string>
}

Demographics notes:
- "region": countries/cities/regions explicitly mentioned or strongly implied by the reviewer.
- "gender": only when names or pronouns provide clear signals. Use labels like "Male", "Female", "Unknown".
- "age_group": use buckets like "18-25", "26-35", "36-50", "51+", "Unknown" based on explicit age clues.
- "percentage" = estimated % of total reviewers. Percentages should sum to ~100 per category.
- If you cannot determine demographics for any category, return an empty array for that category.

Price verdict notes:
- Base this ONLY on what reviewers explicitly say about price, value, cost, "worth it", "expensive", "cheap", "bang for the buck", etc.
- "great_value" = reviewers say it's worth the money or a good deal.
- "fair" = mixed opinions or reviewers say the price is reasonable.
- "overpriced" = reviewers complain about cost or say it's not worth the price.
- "not_mentioned" = NO reviewer mentions price or value at all. In that case set summary to "No reviewer mentioned price or value."
- "confidence": "high" if 3+ reviews mention price, "medium" if 1-2 reviews do, "low" if inferred indirectly.
- NEVER guess. If no reviews talk about price/value, use "not_mentioned".

Do NOT wrap the JSON in markdown code fences. Return raw JSON only.
"""


def analyze(
    product_name: str,
    reviews: list[str],
    *,
    model: str | None = None,
) -> dict[str, Any]:
    """Send reviews to the LLM and return a structured analysis dict."""
    client = get_client()
    model = model or default_model()

    if not reviews:
        return _empty_analysis(product_name)

    numbered = "\n".join(f"[{i+1}] {r}" for i, r in enumerate(reviews))
    user_msg = (
        f"Product: {product_name}\n"
        f"Total reviews provided: {len(reviews)}\n\n"
        f"--- REVIEWS ---\n{numbered}\n--- END REVIEWS ---"
    )

    raw = _call_llm(client, model, user_msg)

    result = _parse_json(raw)
    if result is None:
        # Retry once
        raw = _call_llm(client, model, user_msg)
        result = _parse_json(raw)
        if result is None:
            raise RuntimeError(
                f"LLM returned invalid JSON after 2 attempts.\nRaw response:\n{raw}"
            )

    result["product_name"] = product_name
    result["total_reviews"] = len(reviews)
    result["low_sample_warning"] = len(reviews) < LOW_SAMPLE_THRESHOLD
    return result


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _call_llm(client: Any, model: str, user_msg: str) -> str:
    resp = client.chat.completions.create(
        model=model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
    )
    return resp.choices[0].message.content or ""


def _parse_json(text: str) -> dict[str, Any] | None:
    """Try to extract JSON from the LLM response."""
    text = text.strip()
    # Strip markdown fences if the model wrapped anyway
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _empty_analysis(product_name: str) -> dict[str, Any]:
    return {
        "product_name": product_name,
        "total_reviews": 0,
        "low_sample_warning": True,
        "sentiment": {"positive": 0, "neutral": 0, "negative": 0},
        "top_praised": [],
        "top_complaints": [],
        "recurring_themes": [],
        "verbatim_quotes": {"positive": [], "negative": []},
        "demographics": {"region": [], "gender": [], "age_group": []},
        "price_verdict": {"verdict": "not_mentioned", "confidence": "low", "summary": "No reviews found."},
        "executive_summary": "No reviews found — nothing to analyze.",
    }
