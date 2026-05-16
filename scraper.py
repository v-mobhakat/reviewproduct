"""Scrape a product page for its title and review texts.

Uses requests + BeautifulSoup. No JS rendering (out-of-scope).
Flipkart support: extracts product info from JSON-LD and reviews
from the server-rendered /product-reviews/ page.
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def scrape(url: str) -> dict[str, Any]:
    """Fetch *url* and return product name + review texts.

    Returns
    -------
    dict with keys:
        product_name : str   – best-effort product name (from <h1> or <title>)
        page_title   : str   – raw <title> tag text
        reviews      : list[str] – list of review body strings
        found        : bool  – True if at least one review was extracted
    """
    # Flipkart fast-path: JS-rendered pages need special handling
    if _detect_site(url) == "flipkart":
        return _scrape_flipkart(url)

    resp = requests.get(url, headers=_HEADERS, timeout=10, allow_redirects=True)
    resp.raise_for_status()

    # Guard: if we landed on a login / captcha page, bail early
    if _looks_like_login(resp.text):
        return {
            "product_name": "",
            "page_title": "",
            "reviews": [],
            "found": False,
        }

    soup = BeautifulSoup(resp.text, "html.parser")

    page_title = (soup.title.string or "").strip() if soup.title else ""
    product_name = _extract_product_name(soup, page_title)
    reviews = _extract_reviews(soup)

    return {
        "product_name": product_name,
        "page_title": page_title,
        "reviews": reviews,
        "found": len(reviews) > 0,
    }


def scrape_products(url: str) -> dict[str, Any]:
    """Fetch *url* and detect whether it's a single product page or a listing.

    Returns
    -------
    dict with keys:
        is_product_page : bool
        products        : list[dict]  – each with name, url, review_hint
        scrape_result   : dict | None – full scrape() result if single product
    """
    site = _detect_site(url)

    # ── Flipkart ──
    if site == "flipkart":
        return _scrape_products_flipkart(url)

    # ── Amazon ──
    if site == "amazon":
        return _scrape_products_amazon(url)

    # ── Generic (Magento, WooCommerce, Shopify, Snapdeal, etc.) ──
    resp = requests.get(url, headers=_HEADERS, timeout=15, allow_redirects=True)
    resp.raise_for_status()

    if _looks_like_login(resp.text):
        return {"is_product_page": False, "products": [], "scrape_result": None}

    soup = BeautifulSoup(resp.text, "html.parser")

    # Check JSON-LD first (works for JS-rendered sites like Myntra)
    ld = _extract_jsonld_product(soup)

    # Check if this is a single product page
    if _is_product_page(soup) or ld:
        single = scrape(url)
        product_name = single["product_name"] or "Unknown Product"
        return {
            "is_product_page": True,
            "products": [{
                "name": product_name,
                "url": url,
                "review_hint": f"{len(single['reviews'])} review{'s' if len(single['reviews']) != 1 else ''}",
            }],
            "scrape_result": single,
        }

    # It's a listing / category / search page — extract product links
    products = _extract_product_links(soup, url)
    return {
        "is_product_page": False,
        "products": products,
        "scrape_result": None,
    }


# ---------------------------------------------------------------------------
# Site detection
# ---------------------------------------------------------------------------

def _detect_site(url: str) -> str:
    """Return a site key based on the URL hostname."""
    host = (urlparse(url).hostname or "").lower()
    if "flipkart.com" in host:
        return "flipkart"
    if "amazon." in host:
        return "amazon"
    if "myntra.com" in host:
        return "myntra"
    if "snapdeal.com" in host:
        return "snapdeal"
    if "meesho.com" in host:
        return "meesho"
    return "generic"


# ---------------------------------------------------------------------------
# Per-site scrape_products
# ---------------------------------------------------------------------------

def _scrape_products_flipkart(url: str) -> dict[str, Any]:
    """Handle Flipkart: product pages (/p/itm), search pages (/search), category pages."""
    resp = requests.get(url, headers=_HEADERS, timeout=15, allow_redirects=True)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # Is it a product page? Check URL pattern /p/itm and JSON-LD
    if "/p/itm" in url:
        ld = _extract_jsonld_product(soup)
        if ld:
            single = _scrape_flipkart(url)
            return {
                "is_product_page": True,
                "products": [{"name": single["product_name"] or "Unknown Product",
                              "url": url,
                              "review_hint": f"{len(single['reviews'])} reviews"}],
                "scrape_result": single,
            }

    # Search/category page — extract product links
    products: list[dict[str, str]] = []
    seen: set[str] = set()

    for a in soup.select("a[href*='/p/itm']"):
        href = a.get("href", "")
        full_url = urljoin("https://www.flipkart.com", href)
        # Normalize: strip tracking params, keep pid
        pid_m = re.search(r"pid=([^&]+)", full_url)
        key = pid_m.group(1) if pid_m else full_url
        if key in seen:
            continue

        # Extract product name — Flipkart embeds it in the link text
        raw_name = a.get_text(strip=True)
        # Clean up: remove "Add to Compare" prefix and trailing ratings
        name = re.sub(r"^Add to Compare", "", raw_name).strip()
        name = re.split(r"\d+\.\d[\d,]+\s*Rati", name)[0].strip()  # "4.46,170 Rati..."
        name = re.split(r"\d+\s*Ratings?", name)[0].strip()

        if not name or len(name) < 3:
            continue
        if _is_nav_link(name, full_url):
            continue

        seen.add(key)
        products.append({"name": name, "url": full_url, "review_hint": ""})

    return {
        "is_product_page": False,
        "products": products[:20],
        "scrape_result": None,
    }


def _scrape_products_amazon(url: str) -> dict[str, Any]:
    """Handle Amazon: product pages (/dp/), search pages (/s?)."""
    resp = requests.get(url, headers=_HEADERS, timeout=15, allow_redirects=True)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # Is it a product page? Check for #productTitle (reliable signal)
    # Also check URL pattern /dp/ASIN as fallback
    if soup.select_one("#productTitle") or (re.search(r"/dp/[A-Z0-9]{10}", url) and not re.search(r"/s[?/]", url)):
        single = scrape(url)
        return {
            "is_product_page": True,
            "products": [{"name": single["product_name"] or "Unknown Product",
                          "url": url,
                          "review_hint": f"{len(single['reviews'])} reviews"}],
            "scrape_result": single,
        }

    # Search/listing page — extract product links
    products: list[dict[str, str]] = []
    seen: set[str] = set()

    # Amazon search result cards
    for card in soup.select("[data-component-type='s-search-result']"):
        link = card.select_one("h2 a")
        if not link:
            continue
        href = link.get("href", "")
        full_url = urljoin(url, href)

        # Extract ASIN to deduplicate
        asin_m = re.search(r"/dp/([A-Z0-9]{10})", full_url)
        key = asin_m.group(1) if asin_m else full_url
        if key in seen:
            continue

        name = link.get_text(strip=True)
        if not name or len(name) < 10 or _is_meta_text(name):
            continue

        seen.add(key)
        # Build clean product URL
        clean_url = f"https://{urlparse(url).hostname}/dp/{key}" if asin_m else full_url
        products.append({"name": name, "url": clean_url, "review_hint": ""})

    # Fallback: look for any /dp/ links
    if not products:
        for a in soup.select("a[href*='/dp/']"):
            href = a.get("href", "")
            full_url = urljoin(url, href)
            asin_m = re.search(r"/dp/([A-Z0-9]{10})", full_url)
            if not asin_m:
                continue
            key = asin_m.group(1)
            if key in seen:
                continue

            name = a.get_text(strip=True)
            if not name or len(name) < 5 or _is_nav_link(name, full_url):
                continue

            seen.add(key)
            clean_url = f"https://{urlparse(url).hostname}/dp/{key}"
            products.append({"name": name, "url": clean_url, "review_hint": ""})

    return {
        "is_product_page": False,
        "products": products[:20],
        "scrape_result": None,
    }


def _is_product_page(soup: BeautifulSoup) -> bool:
    """Heuristic: does this page look like a single product detail page?"""
    signals = 0

    # Negative signals — search / category / listing pages
    neg = 0
    if soup.select_one(
        "[data-component-type='s-search-result'], .s-search-results, "
        ".search-results, #searchResults, [class*='search-result']"
    ):
        neg += 3
    if soup.select_one(
        ".category-products, .products-grid, .product-items, "
        ".collection-products, [class*='product-list'], "
        "[class*='product-grid'], .woocommerce ul.products"
    ):
        neg += 3
    # Multiple product cards / items
    product_cards = soup.select(
        ".product-item, .s-result-item, .product-card, "
        "[class*='productCard'], .grid-product, .product-miniature"
    )
    if len(product_cards) > 2:
        neg += 3

    if neg >= 3:
        return False

    # Add-to-cart button
    if soup.select_one(
        "[id*='add-to-cart'], [id*='addtocart'], [class*='add-to-cart'], "
        "[class*='addtocart'], button[name='add'], .tocart, #product-addtocart-button"
    ):
        signals += 2

    # Price element (only if it looks like a *single* product price block)
    price_el = soup.select_one(
        ".product-info-price, .price-box, #priceblock_ourprice, "
        "#price_inside_buybox, [id*='corePriceDisplay']"
    )
    if price_el:
        signals += 1

    # Product detail schema
    if soup.find("div", itemtype=re.compile(r"schema\.org/Product", re.I)):
        signals += 2

    # Product-specific containers
    if soup.select_one(
        "#productTitle, .product-info-main, .product-essential, "
        ".product_title, [class*='product-detail'], [class*='pdp-']"
    ):
        signals += 2

    # Review section present
    if soup.select_one(
        "#customer-reviews, #reviews, .reviews, [class*='review-list'], "
        "[id*='reviews'], .product-reviews"
    ):
        signals += 1

    return signals >= 2


def _extract_product_links(soup: BeautifulSoup, base_url: str) -> list[dict[str, str]]:
    """Extract product links from a category/search/listing page."""
    products: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    # Common product card selectors across platforms
    card_selectors = [
        # Amazon
        "[data-component-type='s-search-result'] h2 a",
        ".s-result-item h2 a",
        # Flipkart
        "a[href*='/p/itm']",
        # Snapdeal
        ".product-tuple-listing a.dp-widget-link",
        ".product-tuple-image a[href*='/product/']",
        # Magento 2
        ".product-item-info .product-item-link",
        ".products-grid .product-item-link",
        ".products-list .product-item-link",
        # WooCommerce
        ".products .woocommerce-loop-product__link",
        ".products .woocommerce-LoopProduct-link",
        "ul.products li.product a.woocommerce-loop-product__link",
        # Shopify
        ".product-card a[href*='/products/']",
        ".grid-product a[href*='/products/']",
        ".collection-product-card a[href*='/products/']",
        ".product-grid-item a",
        # Generic
        ".product-card a",
        ".product-list a.product-link",
        ".product-grid a",
        "[class*='product-item'] a[href]",
        "[class*='productCard'] a[href]",
        ".category-products a.product-image",
    ]

    for sel in card_selectors:
        for el in soup.select(sel):
            href = el.get("href", "")
            if not href or href == "#":
                continue
            full_url = urljoin(base_url, href)
            if full_url in seen_urls:
                continue

            # Get product name from link text or nearby heading
            name = el.get_text(strip=True)
            if not name or len(name) < 3:
                # Try to find a sibling/child heading
                parent = el.parent
                if parent:
                    h = parent.find(["h2", "h3", "h4", "span"])
                    if h:
                        name = h.get_text(strip=True)
            if not name or len(name) < 3:
                continue

            # Skip non-product links
            if _is_nav_link(name, full_url):
                continue

            seen_urls.add(full_url)
            products.append({"name": name, "url": full_url, "review_hint": ""})

        if products:
            break  # Use the first selector that matched

    # Fallback: look for any <a> inside product-like containers
    if not products:
        containers = soup.select(
            ".product-items li, .products li, .search-results .item, "
            "[class*='product-list'] [class*='product'], "
            "[class*='catalog-product'] [class*='item']"
        )
        for container in containers:
            link = container.find("a", href=True)
            if not link:
                continue
            href = link.get("href", "")
            full_url = urljoin(base_url, href)
            if full_url in seen_urls:
                continue

            name_tag = container.find(["h2", "h3", "h4", "a"])
            name = name_tag.get_text(strip=True) if name_tag else ""
            if not name or len(name) < 3 or _is_nav_link(name, full_url):
                continue

            seen_urls.add(full_url)
            products.append({"name": name, "url": full_url, "review_hint": ""})

    return products[:20]  # Cap at 20 products


def _is_nav_link(name: str, url: str) -> bool:
    """Filter out navigation/utility links that aren't products."""
    lower = name.lower()
    skip_words = [
        "sign in", "log in", "register", "cart", "wishlist", "compare",
        "account", "contact", "help", "about", "home", "menu", "search",
        "privacy", "terms", "cookie", "subscribe", "newsletter",
    ]
    return any(w in lower for w in skip_words) or len(name) > 200


# ---------------------------------------------------------------------------
# Flipkart support
# ---------------------------------------------------------------------------


def _scrape_flipkart(url: str) -> dict[str, Any]:
    """Scrape a Flipkart product: JSON-LD for name, /product-reviews/ for text."""
    resp = requests.get(url, headers=_HEADERS, timeout=15, allow_redirects=True)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    page_title = (soup.title.string or "").strip() if soup.title else ""

    # Extract product name + rating from JSON-LD
    product_name = ""
    ld = _extract_jsonld_product(soup)
    if ld:
        product_name = ld.get("name", "")

    if not product_name:
        product_name = page_title.split(" Online at")[0].split(" - ")[0].strip()

    # Build reviews page URL
    # Product URL:  /slug/p/itemId?pid=XXX
    # Reviews URL:  /slug/product-reviews/itemId?pid=XXX&page=N
    reviews_url = _flipkart_reviews_url(url)
    reviews: list[str] = []

    if reviews_url:
        for page_num in range(1, 4):  # Scrape up to 3 pages (≈30 reviews)
            page_url = reviews_url + f"&page={page_num}" if "?" in reviews_url else reviews_url + f"?page={page_num}"
            try:
                r = requests.get(page_url, headers=_HEADERS, timeout=15)
                if r.status_code != 200:
                    break
                page_reviews = _extract_flipkart_reviews(BeautifulSoup(r.text, "html.parser"))
                if not page_reviews:
                    break
                reviews.extend(page_reviews)
            except Exception:
                break

    reviews = _dedupe(reviews)

    return {
        "product_name": product_name,
        "page_title": page_title,
        "reviews": reviews,
        "found": len(reviews) > 0,
    }


def _flipkart_reviews_url(product_url: str) -> str:
    """Convert a Flipkart product URL to its reviews page URL.

    Product:  https://www.flipkart.com/slug-here/p/itmXXX?pid=MOBYYY
    Reviews:  https://www.flipkart.com/slug-here/product-reviews/itmXXX?pid=MOBYYY
    """
    parsed = urlparse(product_url)
    path = parsed.path  # e.g. /vivo-t5x-5g-.../p/itm7da8aa253e72b

    match = re.match(r"^(/.+)/p/(itm\w+)", path)
    if not match:
        return ""

    slug, item_id = match.group(1), match.group(2)
    new_path = f"{slug}/product-reviews/{item_id}"

    # Preserve pid query param
    pid_match = re.search(r"pid=([^&]+)", product_url)
    query = f"?pid={pid_match.group(1)}" if pid_match else ""

    return f"https://www.flipkart.com{new_path}{query}"


def _extract_flipkart_reviews(soup: BeautifulSoup) -> list[str]:
    """Extract review texts from a Flipkart /product-reviews/ page."""
    reviews: list[str] = []

    # Flipkart review body divs: long text leaf divs on the reviews page
    # They use React Native Web CSS classes like css-146c3p1
    for div in soup.find_all("div"):
        text = div.get_text(strip=True)
        if len(text) < 40 or len(text) > 2000:
            continue

        # Must be a leaf-ish div (no child divs with substantial text)
        child_divs = div.find_all("div", recursive=False)
        if any(len(c.get_text(strip=True)) > 30 for c in child_divs):
            continue

        # Filter out nav, footer, header junk
        lower = text.lower()
        if any(skip in lower for skip in [
            "flipkart", "sign up", "login", "customer care", "cancellation",
            "seller", "consumer policy", "privacy", "sitemap", "embassy tech",
            "fssai", "helpcentre", "advertise", "download app", "notification",
            "copyright", "grievance",
        ]):
            continue

        # Filter out very short rating-only texts like "5 ★"
        if re.match(r"^\d\s*★?$", text):
            continue

        # Filter out rating summary rows like "6,170 ratings and 407 reviews1★3642★..."
        if re.search(r"\d+\s*ratings?\s*and\s*\d+\s*reviews?", lower):
            continue

        # Filter out "Review for:" variant/option headers
        if lower.startswith("review for:"):
            continue

        # Filter out reviewer name/date lines like "Rishabh Singh, Surat3441KVerified..."
        if re.search(r"verified\s*purchase", lower) and len(text) < 150:
            continue

        # Filter out lines that are just ratings like "Front Camera 9/10\nBack Camera 7/10..."
        if text.count("/10") >= 3:
            continue

        reviews.append(text)

    return reviews


def _extract_jsonld_product(soup: BeautifulSoup) -> dict | None:
    """Extract the first Product JSON-LD block from a page."""
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "Product":
                return item
    return None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _looks_like_login(html: str) -> bool:
    """Heuristic: is the page *primarily* a login/captcha page?

    Many e-commerce sites include a login modal in the header of every page.
    We only bail if the page looks like it's *entirely* a sign-in / captcha
    page — i.e. it has a login form but NO product-like content.
    """
    lower = html.lower()
    has_login_form = bool(
        re.search(r'<form[^>]*action=["\'][^"\']*sign.?in', lower)
        or re.search(r'<form[^>]*action=["\'][^"\']*log.?in', lower)
    )
    has_captcha = "captcha" in lower and "verify" in lower

    if not has_login_form and not has_captcha:
        return False

    # If the page also has product indicators, it's NOT a login page
    # (the login form is just a header modal)
    product_signals = [
        "add to cart", "add-to-cart", "addtocart",
        "product-info", "product-detail", "productTitle",
        "price", "buy now",
    ]
    has_product = any(sig in lower for sig in product_signals)
    if has_product:
        return False

    return True


def _extract_product_name(soup: BeautifulSoup, page_title: str) -> str:
    """Best-effort product name from heading tags."""
    # Try common selectors used by e-commerce sites
    for selector in [
        "#productTitle",                      # Amazon
        "h1.product-title",                   # generic
        "h1[data-testid='product-title']",
        ".page-title .base",                  # Magento 2 (TTK Prestige, etc.)
        "h1.product-name",                    # Magento 1
        "[data-ui-id='page-title-wrapper']",  # Magento 2 alt
        "h1[itemprop='name']",                # schema.org
        ".product-info-main h1",              # Magento theme
        ".product_title",                     # WooCommerce
        "h1",
    ]:
        tag = soup.select_one(selector)
        if tag:
            text = tag.get_text(strip=True)
            if text and len(text) < 300:
                return text

    # Fall back to <title>, strip common suffixes
    if page_title:
        name = page_title.split("|")[0].split(" - ")[0].split(" — ")[0].strip()
        return name
    return ""


def _extract_reviews(soup: BeautifulSoup) -> list[str]:
    """Pull review body text using broad heuristics."""
    reviews: list[str] = []

    # Try common selectors first (most specific → least specific)
    selectors = [
        "[data-hook='review-body']",          # Amazon
        ".review-text-content",               # Amazon alt
        ".review-body",                       # generic
        ".review-content-text",               # generic alt
        "[class*='reviewText']",
        "[class*='review-content']",
        "[class*='ReviewBody']",
        "[itemprop='reviewBody']",            # schema.org
        "[itemprop='description']",           # schema.org (inside Review)
        ".bv-content-summary-body-text",      # Bazaarvoice
        ".review-description",               # Magento
        ".review-content .review-text",       # Magento alt
        ".review-item .review-details",       # Magento themes
        ".review-comment",                    # generic
        ".woocommerce-review__content p",     # WooCommerce
        ".spr-review-content-body",           # Shopify SPR
        ".jdgm-rev__body",                    # Shopify Judge.me
        ".yotpo-review-content p",            # Yotpo
    ]

    for sel in selectors:
        for el in soup.select(sel):
            text = el.get_text(strip=True)
            if text and len(text) > 15:
                reviews.append(text)
        if reviews:
            return _dedupe(reviews)

    # Magento / generic: look inside review list items for text content
    review_containers = soup.select(
        ".review-items .review-item, "
        ".reviews-list .review-item, "
        ".customer-review, "
        "[class*='review-list'] [class*='review-item'], "
        ".review-list li, "
        "#customer-reviews .review"
    )
    for container in review_containers:
        # Grab the longest text block inside each review container
        texts = [p.get_text(strip=True) for p in container.find_all(["p", "div", "span"])
                 if p.get_text(strip=True) and len(p.get_text(strip=True)) > 20]
        if texts:
            reviews.append(max(texts, key=len))
    if reviews:
        return _dedupe(reviews)

    # Fallback: look for any <p> or <div> inside elements whose class contains "review"
    for container in soup.find_all(class_=re.compile(r"review", re.I)):
        for child in container.find_all(["p", "div"]):
            text = child.get_text(strip=True)
            # Skip very short text and navigation/metadata text
            if text and len(text) > 30 and not _is_meta_text(text):
                reviews.append(text)

    return _dedupe(reviews)


def _dedupe(texts: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for t in texts:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _is_meta_text(text: str) -> bool:
    """Filter out navigation, button, and metadata strings."""
    lower = text.lower()
    meta_patterns = [
        "write a review", "add to cart", "add to compare",
        "sign in", "log in", "verified buyer", "helpful",
        "report abuse", "was this review", "show more",
    ]
    return any(p in lower for p in meta_patterns)
