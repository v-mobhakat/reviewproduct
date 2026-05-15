"""Scrape a product page for its title and review texts.

Uses requests + BeautifulSoup. No JS rendering (out-of-scope).
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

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
    resp = requests.get(url, headers=_HEADERS, timeout=15, allow_redirects=True)
    resp.raise_for_status()

    if _looks_like_login(resp.text):
        return {"is_product_page": False, "products": [], "scrape_result": None}

    soup = BeautifulSoup(resp.text, "html.parser")

    # Check if this is a single product page
    if _is_product_page(soup):
        page_title = (soup.title.string or "").strip() if soup.title else ""
        product_name = _extract_product_name(soup, page_title)
        reviews = _extract_reviews(soup)
        single = {
            "product_name": product_name,
            "page_title": page_title,
            "reviews": reviews,
            "found": len(reviews) > 0,
        }
        return {
            "is_product_page": True,
            "products": [{
                "name": product_name or "Unknown Product",
                "url": url,
                "review_hint": f"{len(reviews)} review{'s' if len(reviews) != 1 else ''}",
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
