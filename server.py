"""FastAPI server for the Review Report Agent web UI.

Exposes:
  GET  /              → HTML UI
  GET  /api/models    → available model list
  POST /api/scrape    → scrape page and return product info
  POST /api/analyze   → run the full scrape → analyze → chart pipeline
  GET  /reports/<path> → serve generated report files
"""
from __future__ import annotations

import base64
import traceback
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from review_report_agent.client import AVAILABLE_MODELS, default_model

PKG_DIR = Path(__file__).resolve().parent
WEB_DIR = PKG_DIR / "web"
REPORTS_DIR = PKG_DIR.parent / "reports"

app = FastAPI(title="Product Review Report Agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Models ──────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    url: str
    model: str = Field(default_factory=default_model)
    product_name: str | None = None
    product_index: int | None = None


class ScrapeRequest(BaseModel):
    url: str


class AnalyzeResponse(BaseModel):
    product_name: str
    total_reviews: int
    low_sample_warning: bool
    analysis: dict[str, Any]
    charts: list[dict[str, str]]  # [{name, url, base64}]
    report_dir: str


# ── Routes ──────────────────────────────────────────────────────────

@app.get("/api/models")
def list_models() -> dict:
    return {"models": AVAILABLE_MODELS, "default": default_model()}


@app.post("/api/scrape")
def scrape_url(req: ScrapeRequest) -> dict:
    """Scrape a URL and detect single product vs. multi-product listing."""
    from review_report_agent.scraper import scrape_products

    try:
        data = scrape_products(req.url)

        if data["is_product_page"]:
            # Single product page — return it directly
            sr = data["scrape_result"]
            return {
                "type": "single",
                "product_name": sr["product_name"] or "Unknown Product",
                "review_count": len(sr["reviews"]),
                "found": sr["found"],
                "products": data["products"],
            }

        products = data["products"]
        if not products:
            # No products detected at all
            return {
                "type": "none",
                "product_name": "",
                "review_count": 0,
                "found": False,
                "products": [],
            }

        # Multiple products on the page
        return {
            "type": "multiple",
            "product_name": "",
            "review_count": 0,
            "found": False,
            "products": products,
        }

    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze_product(req: AnalyzeRequest) -> AnalyzeResponse:
    """Run the full pipeline: scrape → analyze → chart → save."""
    from review_report_agent.scraper import scrape
    from review_report_agent.analyzer import analyze
    from review_report_agent.charts import (
        plot_feature_compare,
        plot_sentiment_pie,
        plot_themes_bar,
        plot_rating_bar,
    )
    from review_report_agent.report import save

    import tempfile

    try:
        # Scrape
        data = scrape(req.url)
        product_name = data["product_name"] or "Unknown Product"
        reviews = data["reviews"]

        # Analyze
        result = analyze(product_name, reviews, model=req.model)

        # Charts
        tmp = Path(tempfile.mkdtemp(prefix="review_charts_"))
        chart_paths: list[Path] = []

        p = plot_sentiment_pie(result["sentiment"], len(reviews), tmp / "sentiment_pie.png")
        chart_paths.append(p)

        p = plot_rating_bar(None, len(reviews), tmp / "rating_bar.png")
        if p:
            chart_paths.append(p)

        themes = result.get("recurring_themes", [])
        p = plot_themes_bar(themes, len(reviews), tmp / "themes_bar.png")
        if p:
            chart_paths.append(p)

        praised = result.get("top_praised", [])
        complaints = result.get("top_complaints", [])
        p = plot_feature_compare(praised, complaints, len(reviews), tmp / "feature_compare.png")
        if p:
            chart_paths.append(p)

        # Save
        out_dir = save(product_name, result, chart_paths)

        # Build chart response with base64-encoded PNGs
        charts_out: list[dict[str, str]] = []
        for cp in chart_paths:
            if cp and cp.exists():
                b64 = base64.b64encode(cp.read_bytes()).decode()
                charts_out.append({
                    "name": cp.stem.replace("_", " ").title(),
                    "url": f"/reports/{out_dir.name}/{cp.name}",
                    "base64": f"data:image/png;base64,{b64}",
                })

        return AnalyzeResponse(
            product_name=product_name,
            total_reviews=len(reviews),
            low_sample_warning=result.get("low_sample_warning", False),
            analysis=result,
            charts=charts_out,
            report_dir=str(out_dir),
        )

    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ── Static files ────────────────────────────────────────────────────

@app.get("/")
def index() -> HTMLResponse:
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


@app.get("/styles.css")
def styles() -> FileResponse:
    return FileResponse(WEB_DIR / "styles.css", media_type="text/css")


@app.get("/app.js")
def js() -> FileResponse:
    return FileResponse(WEB_DIR / "app.js", media_type="application/javascript")


@app.get("/reports/{report_name}/{filename}")
def serve_report_file(report_name: str, filename: str) -> FileResponse:
    # Sanitise to prevent path traversal
    safe_name = Path(report_name).name
    safe_file = Path(filename).name
    target = REPORTS_DIR / safe_name / safe_file
    if not target.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(target)
