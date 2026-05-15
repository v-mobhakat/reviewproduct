"""Generate matplotlib charts from the analysis data.

Each function saves a PNG to *path* and closes the figure.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # non-interactive backend
import matplotlib.pyplot as plt


# Shared palette
_GREEN = "#4ade80"
_YELLOW = "#facc15"
_RED = "#f87171"
_VIOLET = "#a78bfa"
_CYAN = "#22d3ee"
_PINK = "#f472b6"


def plot_sentiment_pie(
    sentiment: dict[str, int],
    total_reviews: int,
    path: str | Path,
) -> Path:
    """Pie chart of positive / neutral / negative counts."""
    path = Path(path)
    labels = ["Positive", "Neutral", "Negative"]
    sizes = [sentiment.get("positive", 0), sentiment.get("neutral", 0), sentiment.get("negative", 0)]
    colors = [_GREEN, _YELLOW, _RED]

    # Skip if all zeros
    if sum(sizes) == 0:
        sizes = [1, 1, 1]  # equal placeholder

    fig, ax = plt.subplots(figsize=(6, 5))
    wedges, texts, autotexts = ax.pie(
        sizes,
        labels=labels,
        colors=colors,
        autopct="%1.0f%%",
        startangle=140,
        textprops={"fontsize": 12},
    )
    for t in autotexts:
        t.set_fontweight("bold")
    ax.set_title("Sentiment Distribution", fontsize=15, fontweight="bold", pad=18)
    ax.text(
        0.5, -0.05,
        f"Based on {total_reviews} review{'s' if total_reviews != 1 else ''}",
        transform=ax.transAxes,
        ha="center",
        fontsize=10,
        color="grey",
    )
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def plot_rating_bar(
    rating_counts: dict[int, int] | None,
    total_reviews: int,
    path: str | Path,
) -> Path | None:
    """Bar chart of 1★–5★ distribution. Returns None if no rating data."""
    if not rating_counts:
        return None

    path = Path(path)
    stars = [1, 2, 3, 4, 5]
    counts = [rating_counts.get(s, 0) for s in stars]
    colors = [_RED, _RED, _YELLOW, _GREEN, _GREEN]

    fig, ax = plt.subplots(figsize=(6, 4))
    bars = ax.bar([f"{s}★" for s in stars], counts, color=colors, edgecolor="white", linewidth=0.5)
    for bar, c in zip(bars, counts):
        if c > 0:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3, str(c),
                    ha="center", fontsize=11, fontweight="bold")
    ax.set_ylabel("Count")
    ax.set_title("Rating Distribution", fontsize=15, fontweight="bold")
    ax.text(
        0.5, -0.12,
        f"Based on {total_reviews} review{'s' if total_reviews != 1 else ''}",
        transform=ax.transAxes,
        ha="center",
        fontsize=10,
        color="grey",
    )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def plot_themes_bar(
    themes: list[dict[str, Any]],
    total_reviews: int,
    path: str | Path,
) -> Path | None:
    """Horizontal bar chart of recurring theme frequency."""
    if not themes:
        return None

    path = Path(path)
    # Sort by count descending, take top 10
    themes = sorted(themes, key=lambda t: t.get("count", 0), reverse=True)[:10]
    labels = [t["theme"] for t in themes]
    counts = [t.get("count", 0) for t in themes]

    fig, ax = plt.subplots(figsize=(8, max(3, len(labels) * 0.5 + 1.5)))
    ax.barh(labels[::-1], counts[::-1], color=_VIOLET, edgecolor="white", linewidth=0.5)
    for i, c in enumerate(counts[::-1]):
        ax.text(c + 0.2, i, str(c), va="center", fontweight="bold", fontsize=11)
    ax.set_xlabel("Mentions")
    ax.set_title("Recurring Themes", fontsize=15, fontweight="bold")
    ax.text(
        0.5, -0.10,
        f"Based on {total_reviews} review{'s' if total_reviews != 1 else ''}",
        transform=ax.transAxes,
        ha="center",
        fontsize=10,
        color="grey",
    )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def plot_feature_compare(
    praised: list[str],
    complaints: list[str],
    total_reviews: int,
    path: str | Path,
) -> Path | None:
    """Side-by-side bar chart: praised features vs complaints."""
    if not praised and not complaints:
        return None

    path = Path(path)

    # Pad to equal length for a cleaner chart
    max_len = max(len(praised), len(complaints), 1)
    praised = (praised + [""] * max_len)[:max_len]
    complaints = (complaints + [""] * max_len)[:max_len]

    import numpy as np

    y = np.arange(max_len)
    height = 0.35

    fig, ax = plt.subplots(figsize=(9, max(3, max_len * 0.55 + 2)))

    # Praised bars (right) — values are just index position for visual weight
    ax.barh(y + height / 2, [1] * max_len, height, color=_CYAN, label="Praised")
    ax.barh(y - height / 2, [1] * max_len, height, color=_PINK, label="Complaints")

    for i in range(max_len):
        if praised[i]:
            ax.text(0.05, y[i] + height / 2, f"✓ {praised[i]}", va="center", fontsize=10, fontweight="500")
        if complaints[i]:
            ax.text(0.05, y[i] - height / 2, f"✗ {complaints[i]}", va="center", fontsize=10, fontweight="500")

    ax.set_xlim(0, 1.1)
    ax.set_yticks([])
    ax.set_xticks([])
    ax.legend(loc="upper right", framealpha=0.8)
    ax.set_title("Praised vs Complaints", fontsize=15, fontweight="bold")
    ax.text(
        0.5, -0.08,
        f"Based on {total_reviews} review{'s' if total_reviews != 1 else ''}",
        transform=ax.transAxes,
        ha="center",
        fontsize=10,
        color="grey",
    )
    ax.spines[["top", "right", "bottom"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path
