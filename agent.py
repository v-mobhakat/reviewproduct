"""Main orchestrator for the Product Review Report Agent.

Flow: scrape → confirm → analyze → chart → save → print summary

Run (CLI):  uv run python -m review_report_agent <url>
Run (Web):  uv run python -m review_report_agent --serve
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from review_report_agent.scraper import scrape
from review_report_agent.analyzer import analyze
from review_report_agent.charts import (
    plot_feature_compare,
    plot_sentiment_pie,
    plot_themes_bar,
    plot_rating_bar,
)
from review_report_agent.report import save


def run(url: str, *, model: str | None = None) -> Path:
    """End-to-end: scrape → confirm → analyze → chart → save."""

    # ── Phase 1: Scrape ─────────────────────────────────────────────
    print(f"🔍 Scraping: {url}")
    data = scrape(url)

    product_name = data["product_name"]
    reviews = data["reviews"]
    page_title = data.get("page_title", "")

    # ── Phase 2: Confirm ────────────────────────────────────────────
    if not reviews or not product_name:
        product_name = _confirm_with_user(page_title, product_name, reviews)

    print(f"📦 Product : {product_name}")
    print(f"📝 Reviews : {len(reviews)} found")

    # ── Phase 3: Analyze ────────────────────────────────────────────
    print("🤖 Analyzing reviews with LLM …")
    analysis = analyze(product_name, reviews, model=model)

    if analysis.get("low_sample_warning"):
        print(f"⚠️  LOW SAMPLE WARNING — only {len(reviews)} review(s) (threshold: 10)")

    # ── Phase 4: Charts ─────────────────────────────────────────────
    print("📊 Generating charts …")
    tmp = Path(tempfile.mkdtemp(prefix="review_charts_"))
    chart_paths: list[Path] = []

    p = plot_sentiment_pie(analysis["sentiment"], len(reviews), tmp / "sentiment_pie.png")
    chart_paths.append(p)

    p = plot_rating_bar(None, len(reviews), tmp / "rating_bar.png")  # ratings not extracted yet
    if p:
        chart_paths.append(p)

    themes = analysis.get("recurring_themes", [])
    p = plot_themes_bar(themes, len(reviews), tmp / "themes_bar.png")
    if p:
        chart_paths.append(p)

    praised = analysis.get("top_praised", [])
    complaints = analysis.get("top_complaints", [])
    p = plot_feature_compare(praised, complaints, len(reviews), tmp / "feature_compare.png")
    if p:
        chart_paths.append(p)

    # ── Phase 5: Save ───────────────────────────────────────────────
    out_dir = save(product_name, analysis, chart_paths)

    # ── Summary ─────────────────────────────────────────────────────
    _print_summary(analysis)
    return out_dir


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────

def _confirm_with_user(
    page_title: str, product_name: str, reviews: list[str]
) -> str:
    """Ask the user whether we scraped the right page."""
    display = page_title or product_name or "(unknown page)"
    print(f"\nFound page: '{display}'.")

    if not reviews:
        print("⚠️  No reviews could be extracted from this page.")

    answer = input("Is this the product you meant? (yes/no): ").strip().lower()

    if answer in {"yes", "y", ""}:
        return product_name or page_title or "Unknown Product"

    # Let user supply a different name or URL
    alt = input("Enter the correct product name (or a new URL): ").strip()
    if alt.startswith("http://") or alt.startswith("https://"):
        # Re-scrape the new URL
        print(f"\n🔍 Re-scraping: {alt}")
        new_data = scrape(alt)
        return new_data["product_name"] or alt
    return alt or "Unknown Product"


def _print_summary(analysis: dict) -> None:
    s = analysis.get("sentiment", {})
    print("\n" + "─" * 50)
    print("📋 EXECUTIVE SUMMARY")
    print("─" * 50)
    print(f"  Positive : {s.get('positive', 0)}")
    print(f"  Neutral  : {s.get('neutral', 0)}")
    print(f"  Negative : {s.get('negative', 0)}")
    print()
    print(analysis.get("executive_summary", ""))
    print("─" * 50)


# ──────────────────────────────────────────────────────────────────────
# __main__ entry point
# ──────────────────────────────────────────────────────────────────────

def _main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "--serve":
        _start_server()
        return
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m review_report_agent <product-url>   # CLI mode")
        print("  python -m review_report_agent --serve          # Web UI mode")
        sys.exit(1)
    run(sys.argv[1])


def _start_server() -> None:
    """Launch the web UI server and open the browser."""
    import os
    import webbrowser
    import uvicorn

    port = int(os.environ.get("PORT", 5050))
    print(f"🚀 Starting Review Report Agent UI on http://localhost:{port}")
    print("   Open the browser and paste a product URL to get started.\n")
    webbrowser.open(f"http://localhost:{port}")
    uvicorn.run(
        "review_report_agent.server:app",
        host="127.0.0.1",
        port=port,
        log_level="info",
    )


if __name__ == "__main__":
    _main()
