"""Save analysis results + chart PNGs to a reports/ folder."""
from __future__ import annotations

import json
import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

# reports/ lives next to the package root
_REPORTS_ROOT = Path(__file__).resolve().parent.parent / "reports"


def save(
    product_name: str,
    analysis: dict[str, Any],
    chart_paths: list[Path],
    output_dir: str | Path | None = None,
) -> Path:
    """Persist the report and return the output directory path."""
    slug = _slugify(product_name) or "unknown_product"
    today = date.today().isoformat()
    folder_name = f"{slug}_{today}"

    out = Path(output_dir) if output_dir else _REPORTS_ROOT / folder_name
    out.mkdir(parents=True, exist_ok=True)

    # Save JSON report
    report_path = out / "report.json"
    report_path.write_text(json.dumps(analysis, indent=2, ensure_ascii=False), encoding="utf-8")

    # Copy chart PNGs
    for src in chart_paths:
        if src and Path(src).exists():
            shutil.copy2(src, out / Path(src).name)

    print(f"\n📁 Report saved to: {out}")
    return out


def _slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "_", text)
    return text[:60]
