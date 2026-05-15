// Review Report Agent — Web UI
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

const els = {
  urlForm: $('#url-form'),
  urlInput: $('#url-input'),
  submitBtn: $('#submit-btn'),
  btnText: $('.btn-text'),
  btnSpinner: $('.btn-spinner'),
  modelSelect: $('#model-select'),
  inputSection: $('#input-section'),
  progressSection: $('#progress-section'),
  confirmSection: $('#confirm-section'),
  productList: $('#product-list'),
  errorSection: $('#error-section'),
  errorMessage: $('#error-message'),
  errorRetry: $('#error-retry'),
  resultsSection: $('#results-section'),
  newAnalysis: $('#new-analysis'),
};

let abortController = null;  // to cancel in-flight requests on back

// ── Init ──────────────────────────────────────────────────
init();

async function init() {
  try {
    const r = await fetch('/api/models');
    const d = await r.json();
    els.modelSelect.innerHTML = d.models
      .map(m => `<option value="${m}" ${m === d.default ? 'selected' : ''}>${m}</option>`)
      .join('');
  } catch (e) {
    console.error('Failed to load models', e);
  }

  els.urlForm.addEventListener('submit', (e) => { e.preventDefault(); startAnalysis(); });

  $$('.chip[data-url]').forEach(c => {
    c.addEventListener('click', () => { els.urlInput.value = c.dataset.url; els.urlInput.focus(); });
  });

  // Back buttons
  $('#error-back').addEventListener('click', showInput);
  $('#error-retry').addEventListener('click', showInput);
  $('#progress-back').addEventListener('click', cancelAndGoBack);
  $('#confirm-back').addEventListener('click', showInput);
  $('#results-back').addEventListener('click', showInput);
  $('#new-analysis').addEventListener('click', showInput);
}

// ── View toggling ─────────────────────────────────────────
function hideAll() {
  els.inputSection.hidden = true;
  els.progressSection.hidden = true;
  els.confirmSection.hidden = true;
  els.errorSection.hidden = true;
  els.resultsSection.hidden = true;
}

function showInput() {
  cancelPending();
  hideAll();
  els.inputSection.hidden = false;
  els.urlInput.focus();
}

function showProgress() {
  hideAll();
  els.progressSection.hidden = false;
  $$('.p-step').forEach((s, i) => { s.classList.remove('done', 'active'); if (i === 0) s.classList.add('active'); });
}

function showConfirm(products) {
  hideAll();
  els.confirmSection.hidden = false;
  // Reset header text to multi-product mode
  els.confirmSection.querySelector('h2').textContent = 'Multiple products found';
  els.confirmSection.querySelector('.text-dim').textContent =
    `We found ${products.length} product${products.length !== 1 ? 's' : ''} on this page. Select the one you want to analyze:`;
  els.confirmSection.querySelector('.confirm-icon').textContent = '🔍';
  els.productList.innerHTML = '';
  products.forEach((p) => {
    const div = document.createElement('div');
    div.className = 'product-option';
    div.innerHTML = `
      <div class="po-icon">📦</div>
      <div>
        <div class="po-name">${escapeHtml(p.name)}</div>
        <div class="po-meta">${p.review_hint || ''}</div>
      </div>
    `;
    div.addEventListener('click', () => runAnalysis(p.url));
    els.productList.appendChild(div);
  });
}

function showNoProduct() {
  hideAll();
  els.confirmSection.hidden = false;
  els.confirmSection.querySelector('.confirm-icon').textContent = '😔';
  els.confirmSection.querySelector('h2').textContent = 'No products found';
  els.confirmSection.querySelector('.text-dim').textContent =
    'Sorry, we couldn\'t find any products on this page. Please come back with a valid product URL from a shopping website like Amazon, Flipkart, Shopify stores, etc.';
  els.productList.innerHTML = `
    <div style="text-align:center; margin-top: 16px;">
      <button class="btn btn-primary" onclick="document.querySelector('#confirm-back').click()" style="font-size:14px; padding:10px 28px;">
        ← Try another URL
      </button>
    </div>
  `;
}

function showError(msg) {
  hideAll();
  els.errorSection.hidden = false;
  els.errorMessage.textContent = msg;
}

function showResults() {
  hideAll();
  els.resultsSection.hidden = false;
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function cancelPending() {
  if (abortController) { abortController.abort(); abortController = null; }
}

function cancelAndGoBack() {
  cancelPending();
  showInput();
  resetBtn();
}

function resetBtn() {
  els.submitBtn.disabled = false;
  els.btnText.hidden = false;
  els.btnSpinner.hidden = true;
}

// ── Animate progress steps ────────────────────────────────
function advanceStep(idx) {
  const steps = $$('.p-step');
  steps.forEach((s, i) => {
    s.classList.remove('active', 'done');
    if (i < idx) s.classList.add('done');
    if (i === idx) s.classList.add('active');
  });
}

// ── Start analysis (scrape first, then optionally confirm) ──
async function startAnalysis() {
  const url = els.urlInput.value.trim();
  if (!url) return;

  els.submitBtn.disabled = true;
  els.btnText.hidden = true;
  els.btnSpinner.hidden = false;
  showProgress();

  abortController = new AbortController();

  try {
    // Step 1: Scrape to check for products
    const r = await fetch('/api/scrape', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
      signal: abortController.signal,
    });

    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.detail || `HTTP ${r.status}`);
    }

    const scrapeData = await r.json();

    // No products found at all
    if (scrapeData.type === 'none' || (scrapeData.products && scrapeData.products.length === 0)) {
      resetBtn();
      showNoProduct();
      return;
    }

    // Multiple products — ask user to pick
    if (scrapeData.type === 'multiple' && scrapeData.products.length > 1) {
      resetBtn();
      showConfirm(scrapeData.products);
      return;
    }

    // Single product — proceed directly
    await runAnalysis(url);

  } catch (e) {
    if (e.name === 'AbortError') return;
    resetBtn();
    showError(e.message || String(e));
  }
}

// ── Run full analysis ─────────────────────────────────────
async function runAnalysis(productUrl) {
  showProgress();
  els.submitBtn.disabled = true;
  els.btnText.hidden = true;
  els.btnSpinner.hidden = false;

  const actualUrl = productUrl || els.urlInput.value.trim();
  abortController = new AbortController();

  const stepTimer = setInterval(() => {
    const current = document.querySelector('.p-step.active');
    if (current && current.nextElementSibling) {
      advanceStep([...$$('.p-step')].indexOf(current) + 1);
    }
  }, 4000);

  try {
    const body = { url: actualUrl, model: els.modelSelect.value };

    const r = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: abortController.signal,
    });

    clearInterval(stepTimer);

    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.detail || `HTTP ${r.status}`);
    }

    const data = await r.json();
    renderResults(data);
    showResults();
  } catch (e) {
    clearInterval(stepTimer);
    if (e.name === 'AbortError') return;
    showError(e.message || String(e));
  } finally {
    resetBtn();
  }
}

// ── Render results ────────────────────────────────────────
function renderResults(data) {
  const a = data.analysis;

  // Product info
  $('#result-product-name').textContent = data.product_name;
  $('#result-review-count').textContent = `${data.total_reviews} review${data.total_reviews !== 1 ? 's' : ''}`;
  $('#result-model-badge').textContent = els.modelSelect.value;
  $('#result-low-sample').hidden = !data.low_sample_warning;

  // Sentiment
  const s = a.sentiment || {};
  $('#s-positive').textContent = s.positive || 0;
  $('#s-neutral').textContent = s.neutral || 0;
  $('#s-negative').textContent = s.negative || 0;

  // Demographics
  const demo = a.demographics || {};
  renderDemoList('#demo-region', demo.region || []);
  renderDemoList('#demo-gender', demo.gender || []);
  renderDemoList('#demo-age', demo.age_group || []);

  // Price verdict
  const pv = a.price_verdict || {};
  const verdict = pv.verdict || 'not_mentioned';
  const verdictLabels = { great_value: '✅ Great Value', fair: '⚖️ Fair Price', overpriced: '❌ Overpriced', not_mentioned: '— Not Mentioned' };
  const badge = $('#verdict-badge');
  badge.textContent = verdictLabels[verdict] || verdict;
  badge.className = 'verdict-badge ' + verdict;
  $('#verdict-text').textContent = pv.summary || 'No reviewer mentioned price or value.';

  // Summary
  $('#executive-summary').textContent = a.executive_summary || 'No summary available.';

  // Lists
  renderList('#top-praised', a.top_praised || []);
  renderList('#top-complaints', a.top_complaints || []);

  // Quotes
  const vq = a.verbatim_quotes || {};
  renderList('#quotes-positive', vq.positive || []);
  renderList('#quotes-negative', vq.negative || []);

  // Charts
  const grid = $('#charts-grid');
  grid.innerHTML = '';
  (data.charts || []).forEach(ch => {
    const card = document.createElement('div');
    card.className = 'chart-card';
    card.innerHTML = `<div class="chart-title">${escapeHtml(ch.name)}</div><img src="${ch.base64}" alt="${escapeHtml(ch.name)}" />`;
    grid.appendChild(card);
  });

  // Report path
  $('#report-path').textContent = `Saved to: ${data.report_dir}`;
}

function renderList(selector, items) {
  const ul = document.querySelector(selector);
  ul.innerHTML = '';
  if (!items.length) {
    ul.innerHTML = '<li style="color:var(--text-faint)">Not mentioned in reviews</li>';
    return;
  }
  items.forEach(t => {
    const li = document.createElement('li');
    li.textContent = typeof t === 'string' ? t : JSON.stringify(t);
    ul.appendChild(li);
  });
}

function renderDemoList(selector, items) {
  const ul = document.querySelector(selector);
  ul.innerHTML = '';
  if (!items.length) {
    ul.innerHTML = '<li style="color:var(--text-faint)">Not enough data</li>';
    return;
  }
  // Find max percentage for bar scaling
  const maxPct = Math.max(...items.map(i => i.percentage || 0), 1);
  items.forEach(item => {
    const pct = item.percentage || 0;
    const barWidth = Math.round((pct / maxPct) * 100);
    const li = document.createElement('li');
    li.innerHTML = `
      <span class="demo-label">${escapeHtml(item.label)}</span>
      <div class="demo-bar" style="width:${barWidth}%"></div>
      <span class="demo-pct">${pct}%</span>
    `;
    ul.appendChild(li);
  });
}

function escapeHtml(s) {
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}
