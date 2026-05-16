"""Test script to verify AgentInsight integration for ReviewProduct.

Sends test traces for all 3 ReviewProduct agents to AgentInsight.
Run with: python test_agentinsight.py
"""
import asyncio
import sys
import os

# Add the package to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

from agentinsight_tracer import trace_request, TraceCollector, _ws_conn, shutdown_tracer


async def test_all_agents():
    """Send test traces for all 3 ReviewProduct agents."""
    print("🧪 Testing AgentInsight integration for ReviewProduct...")
    print(f"   Target: {os.getenv('AGENTINSIGHT_WS_URL', 'ws://localhost:8001/ws/traces')}")
    print()

    # Agent 1: Review Scraper Agent
    print("1️⃣  Review Scraper Agent...")
    async with trace_request("/api/scrape", "https://amazon.in/dp/B0TEST", "Review Scraper Agent") as c:
        c.add_thought("Detecting page type for Amazon product URL", action="classify_url")
        c.add_tool_call(
            "web_scraper",
            {"url": "https://amazon.in/dp/B0TEST", "type": "product_page"},
            {"product_name": "Test Product", "reviews_found": 25},
            duration_ms=1200,
        )
        c.add_thought("Found single product with 25 reviews", action="result")
    await asyncio.sleep(1)
    print("   ✅ Trace sent")

    # Agent 2: Sentiment Analyzer Agent
    print("2️⃣  Sentiment Analyzer Agent...")
    async with trace_request("/api/analyze", "https://amazon.in/dp/B0TEST", "Sentiment Analyzer Agent") as c:
        c.add_thought("Scraping product page for reviews", action="scrape")
        c.add_tool_call("web_scraper", {"url": "https://amazon.in/dp/B0TEST"}, {"reviews_found": 25}, duration_ms=1100)
        c.add_thought("Analyzing 25 reviews with LLM (gpt-4.1)", action="llm_analyze")
        c.record_llm_call(
            "Analyze 25 reviews for: Test Product",
            "Overall positive sentiment. Product praised for build quality and value.",
            {"prompt_tokens": 1250, "completion_tokens": 480, "total_tokens": 1730},
            duration_ms=3200,
        )
        c.add_thought("Generating visualization charts", action="chart_generation")
        c.add_tool_call("chart_generator", {"charts": 4}, {"charts_generated": 3}, duration_ms=500)
    await asyncio.sleep(1)
    print("   ✅ Trace sent")

    # Agent 3: Report Generator Agent
    print("3️⃣  Report Generator Agent...")
    async with trace_request("/report/generate", "Test Product report", "Report Generator Agent") as c:
        c.add_thought("Compiling analysis results into report format", action="compile")
        c.add_tool_call(
            "chart_generator",
            {"type": "sentiment_pie", "data": {"positive": 18, "neutral": 4, "negative": 3}},
            {"output_path": "/tmp/sentiment_pie.png"},
            duration_ms=200,
        )
        c.add_tool_call(
            "chart_generator",
            {"type": "themes_bar", "themes": ["quality", "price", "delivery"]},
            {"output_path": "/tmp/themes_bar.png"},
            duration_ms=180,
        )
        c.add_tool_call(
            "json_saver",
            {"product": "Test Product", "output_dir": "reports/"},
            {"saved": True, "path": "reports/test_product/report.json"},
            duration_ms=50,
        )
        c.add_thought("Report saved with 3 charts", action="save")
    await asyncio.sleep(1)
    print("   ✅ Trace sent")

    print()
    print("🎉 All 3 agent traces sent to AgentInsight!")
    print("   Check: http://localhost:3002 → ReviewProduct")

    await asyncio.sleep(2)
    await shutdown_tracer()


if __name__ == "__main__":
    asyncio.run(test_all_agents())
