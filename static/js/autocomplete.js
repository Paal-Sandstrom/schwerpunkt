/* ==========================================================================
   Schwerpunkt IntelliSense Autocomplete Controller
   Debounced GET /api/autocomplete with keyboard & pointer navigation
   ========================================================================== */

export function createAutocomplete({
  inputEl,
  popoverEl,
  listEl,
  isSuppressed,
  onRun,
  onFill,
}) {
  let items = [];
  let selectedIdx = -1;
  let userMoved = false;
  let debounceTimer = null;
  let controller = null;

  function isOpen() {
    return popoverEl.classList.contains('is-open');
  }

  function close() {
    clearTimeout(debounceTimer);
    debounceTimer = null;
    if (controller) {
      controller.abort();
      controller = null;
    }
    items = [];
    selectedIdx = -1;
    userMoved = false;
    popoverEl.classList.remove('is-open');
    popoverEl.setAttribute('aria-hidden', 'true');
    inputEl.setAttribute('aria-expanded', 'false');
    listEl.innerHTML = '';
  }

  function render() {
    if (!items.length) {
      close();
      return;
    }

    listEl.innerHTML = items
      .map((item, idx) => {
        const selected = idx === selectedIdx ? ' is-selected' : '';
        const subtitle = item.subtitle
          ? `<span class="ac-subtitle">${escapeHtml(item.subtitle)}</span>`
          : '';
        const type = item.type
          ? `<span class="ac-type">${escapeHtml(item.type)}</span>`
          : '';
        return `
          <li class="ac-item${selected}" role="option" aria-selected="${idx === selectedIdx}" data-idx="${idx}">
            <span class="ac-main">
              <span class="ac-cmd">${escapeHtml(item.cmd)}</span>
              <span class="ac-label">${escapeHtml(item.label || '')}</span>
            </span>
            <span class="ac-meta">
              ${subtitle}
              ${type}
            </span>
          </li>
        `;
      })
      .join('');

    popoverEl.classList.add('is-open');
    popoverEl.setAttribute('aria-hidden', 'false');
    inputEl.setAttribute('aria-expanded', 'true');

    const activeEl = listEl.querySelector('.ac-item.is-selected');
    if (activeEl) activeEl.scrollIntoView({ block: 'nearest' });
  }

  async function fetchSuggestions(query) {
    if (inputEl.value.trim() !== query || (isSuppressed && isSuppressed())) {
      close();
      return;
    }
    if (controller) controller.abort();
    controller = new AbortController();

    try {
      const res = await fetch(`/api/autocomplete?q=${encodeURIComponent(query)}`, {
        signal: controller.signal,
      });
      if (!res.ok) return;
      const payload = await res.json();
      if (inputEl.value.trim() !== query || (isSuppressed && isSuppressed())) {
        close();
        return;
      }
      const list = Array.isArray(payload)
        ? payload
        : payload.suggestions || payload.results || payload.items || [];
      items = list.slice(0, 10);
      selectedIdx = items.length ? 0 : -1;
      userMoved = false;
      render();
    } catch (err) {
      if (err.name !== 'AbortError') close();
    }
  }

  function handleInput() {
    clearTimeout(debounceTimer);
    if (isSuppressed && isSuppressed()) {
      close();
      return;
    }

    const q = inputEl.value.trim();
    if (!q) {
      close();
      return;
    }

    debounceTimer = setTimeout(() => fetchSuggestions(q), 120);
  }

  // Returns true if key event was handled by autocomplete
  function handleKeyDown(e) {
    if (!isOpen() || !items.length) return false;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      selectedIdx = (selectedIdx + 1) % items.length;
      userMoved = true;
      render();
      return true;
    }

    if (e.key === 'ArrowUp') {
      e.preventDefault();
      selectedIdx = (selectedIdx - 1 + items.length) % items.length;
      userMoved = true;
      render();
      return true;
    }

    if (e.key === 'Tab') {
      const target = items[selectedIdx >= 0 ? selectedIdx : 0];
      if (!target) return false;
      e.preventDefault();
      close();
      onFill(target.cmd);
      return true;
    }

    if (e.key === 'Escape') {
      e.preventDefault();
      close();
      return true;
    }

    if (e.key === 'Enter') {
      const raw = inputEl.value.trim();
      const target = items[selectedIdx >= 0 ? selectedIdx : 0];
      if (!target) return false;

      // Always accept explicit arrow selection; for untouched Enter, accept single-token
      // prefix/ticker matches (e.g. "aap" -> "AAPL") without hijacking multi-word commands.
      const singleToken = !raw.includes(' ');
      const smartMatch =
        singleToken &&
        (target.type === 'ticker' ||
          target.cmd.toLowerCase().startsWith(raw.toLowerCase()));

      if (userMoved || smartMatch) {
        e.preventDefault();
        close();
        onRun(target.cmd);
        return true;
      }
      close();
      return false;
    }

    return false;
  }

  listEl.addEventListener('mousedown', (e) => {
    // Prevent input blur before click triggers
    e.preventDefault();
  });

  listEl.addEventListener('click', (e) => {
    const row = e.target.closest('.ac-item');
    if (!row) return;
    const item = items[Number(row.dataset.idx)];
    if (!item) return;
    close();
    onRun(item.cmd);
  });

  document.addEventListener('click', (e) => {
    if (!isOpen()) return;
    if (!popoverEl.contains(e.target) && e.target !== inputEl) {
      close();
    }
  });

  inputEl.addEventListener('input', handleInput);

  return {
    isOpen,
    close,
    handleKeyDown,
  };
}

function escapeHtml(str) {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}
