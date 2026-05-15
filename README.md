# Product Review Report Agent

Paste any product URL → get an AI-powered review analysis with sentiment charts, demographics, price verdict, and more.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

---

## What It Does

1. **Scrapes** product reviews from any public shopping page (Amazon, Flipkart, Shopify, Magento, WooCommerce, etc.)
2. **Analyzes** reviews using an LLM with strict anti-hallucination guardrails
3. **Generates** sentiment pie charts, theme bars, feature comparisons
4. **Reports** on demographics, price verdict, top praised/complained features
5. **Saves** a JSON report + PNG charts to `reports/`

---

## Quick Start (5 minutes)

### Step 1 — Install Python (if you don't have it)

**Check if you already have Python:**
```bash
python --version
```
If it prints `Python 3.11` or higher, skip to Step 2.

**Install Python:**
- **Windows:** Download from https://www.python.org/downloads/ → run the installer → **check "Add Python to PATH"**
- **Mac:** `brew install python` or download from https://www.python.org/downloads/
- **Linux:** `sudo apt install python3 python3-pip` (Ubuntu/Debian)

### Step 2 — Install `uv` (fast Python package manager)

```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Mac / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Close and reopen your terminal after installing.

**Verify:** `uv --version` should print something like `uv 0.11.x`.

### Step 3 — Set up the API key

```bash
cd review_report_agent
```

Copy the example env file and add your API key:

```bash
# Windows
copy .env.example .env

# Mac/Linux
cp .env.example .env
```

Open `.env` in any text editor and replace `sk-replace-me-with-your-key` with your actual API key:

```
GENAI_BASE_URL=https://your-gateway-url-here
GENAI_API_KEY=sk-your-actual-key-here
GENAI_DEFAULT_MODEL=gpt-4.1
```

### Step 4 — Run it

**Web UI (recommended):**
```bash
uv run python -m review_report_agent --serve
```
This opens a browser at `http://localhost:5050`. Paste a product URL and click Analyze.

**CLI mode:**
```bash
uv run python -m review_report_agent "https://www.amazon.in/dp/B0..."
```

> **Note:** The first run will automatically install all dependencies — no manual `pip install` needed. `uv` handles everything.

---

## Custom Port

Default port is `5050`. Change it with the `PORT` environment variable:

```bash
# Windows PowerShell
$env:PORT = 3000; uv run python -m review_report_agent --serve

# Mac/Linux
PORT=3000 uv run python -m review_report_agent --serve
```

---

## Project Structure

```
review_report_agent/
├── __init__.py        # Package entry
├── __main__.py        # CLI entry point
├── agent.py           # Orchestrator (scrape → analyze → chart → save)
├── analyzer.py        # LLM analysis with anti-hallucination prompt
├── charts.py          # Matplotlib chart generators
├── client.py          # GenAI Hub client setup
├── report.py          # JSON + chart report saver
├── scraper.py         # Product page scraper (multi-site support)
├── server.py          # FastAPI web server
├── pyproject.toml     # Dependencies (auto-installed by uv)
├── .env.example       # API key template (copy to .env)
├── .gitignore         # Keeps secrets & build files out of git
└── web/
    ├── index.html     # Aurora-themed UI
    ├── styles.css     # Glassmorphism dark theme
    └── app.js         # Frontend logic
```

---

## Features

| Feature | Details |
|---|---|
| **Sentiment analysis** | Positive / Neutral / Negative counts |
| **Top praised & complaints** | Key themes from reviews |
| **Price verdict** | Is the price justified? (based only on what reviewers say) |
| **Demographics** | Region, gender, age — inferred from review text only |
| **Verbatim quotes** | Exact reviewer quotes, never paraphrased |
| **Charts** | Sentiment pie, theme bars, feature comparison |
| **Multi-product detection** | Category/search pages show product picker |
| **Anti-hallucination** | Strict rules — every claim must trace to a review |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `uv: command not found` | Close and reopen terminal after installing uv |
| `python: command not found` | Install Python 3.11+ and check "Add to PATH" |
| Port already in use | Set a different port: `$env:PORT = 3000` (PowerShell) |
| SSL errors on some sites | Corporate proxy/firewall issue — try a different product URL |
| No reviews found | The site may use JavaScript rendering. Try Amazon or Flipkart direct product links |

---

## License

MIT
