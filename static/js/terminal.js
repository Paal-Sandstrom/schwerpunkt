/* ==========================================================================
   Schwerpunkt Bottom Command Dock Controller
   History (↑/↓), expandable log drawer, global shortcuts, hints & toasts
   ========================================================================== */

import { createAutocomplete } from './autocomplete.js';

const HISTORY_KEY = 'schwerpunkt_cmd_history';

function loadHistory() {
  try {
    const raw = sessionStorage.getItem(HISTORY_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.slice(-50) : [];
  } catch {
    return [];
  }
}

export function createTerminal({ onCommand, onWizardInput, isWizardActive, onCancelWizard }) {
  const formEl = document.getElementById('command-form');
  const inputEl = document.getElementById('terminal-input');
  const sigilEl = document.getElementById('prompt-sigil');
  const contextBadgeEl = document.getElementById('context-badge');
  const hintStripEl = document.getElementById('hint-strip');

  const drawerEl = document.getElementById('command-drawer');
  const drawerLogEl = document.getElementById('drawer-log');
  const drawerCountEl = document.getElementById('drawer-count');
  const drawerToggleBtn = document.getElementById('drawer-toggle-btn');
  const drawerClearBtn = document.getElementById('drawer-clear-btn');
  const drawerCloseBtn = document.getElementById('drawer-close-btn');

  const toastEl = document.getElementById('inline-toast');
  const toastTextEl = document.getElementById('inline-toast-text');
  const toastCloseBtn = document.getElementById('inline-toast-close');

  const popoverEl = document.getElementById('autocomplete-popover');
  const acListEl = document.getElementById('autocomplete-list');

  const history = loadHistory();
  let historyCursor = history.length;
  let draftInput = '';
  let logCount = 0;

  const autocomplete = createAutocomplete({
    inputEl,
    popoverEl,
    listEl: acListEl,
    isSuppressed: isWizardActive,
    onRun: (cmd) => {
      inputEl.value = '';
      onCommand(cmd);
    },
    onFill: (cmd) => {
      inputEl.value = cmd;
      inputEl.focus();
      inputEl.setSelectionRange(cmd.length, cmd.length);
    },
  });

  function pushHistory(cmd) {
    if (!cmd) return;
    if (history[history.length - 1] !== cmd) {
      history.push(cmd);
      if (history.length > 50) history.shift();
      try {
        sessionStorage.setItem(HISTORY_KEY, JSON.stringify(history));
      } catch {
        // Ignore storage quota errors
      }
    }
    historyCursor = history.length;
    draftInput = '';
  }

  function log(text, type = 'info') {
    if (logCount === 0) drawerLogEl.innerHTML = '';
    logCount += 1;
    drawerCountEl.textContent = `(${logCount})`;

    const prefixMap = { cmd: '›', result: '=', info: '·', wizard: '?', error: '!' };
    const row = document.createElement('div');
    row.className = `log-entry log-entry--${type}`;

    const pre = document.createElement('span');
    pre.className = 'log-prefix';
    pre.textContent = prefixMap[type] || '·';

    const body = document.createElement('span');
    body.className = 'log-body';
    body.textContent = String(text);

    row.append(pre, body);
    drawerLogEl.appendChild(row);
    drawerLogEl.scrollTop = drawerLogEl.scrollHeight;
  }

  function clearLog() {
    logCount = 0;
    drawerCountEl.textContent = '(0)';
    drawerLogEl.innerHTML = '<div class="log-empty">Command log cleared.</div>';
    hideToast();
  }

  function openDrawer() {
    autocomplete.close();
    drawerEl.classList.add('is-open');
    drawerEl.setAttribute('aria-hidden', 'false');
    drawerToggleBtn.classList.add('is-active');
    drawerToggleBtn.setAttribute('aria-expanded', 'true');
    drawerLogEl.scrollTop = drawerLogEl.scrollHeight;
  }

  function closeDrawer() {
    drawerEl.classList.remove('is-open');
    drawerEl.setAttribute('aria-hidden', 'true');
    drawerToggleBtn.classList.remove('is-active');
    drawerToggleBtn.setAttribute('aria-expanded', 'false');
  }

  function toggleDrawer() {
    if (drawerEl.classList.contains('is-open')) closeDrawer();
    else openDrawer();
  }

  function showToast(text, tone = 'info') {
    toastEl.hidden = false;
    toastEl.className = `inline-toast${tone !== 'info' ? ` inline-toast--${tone}` : ''}`;
    toastTextEl.textContent = String(text);
  }

  function hideToast() {
    toastEl.hidden = true;
    toastTextEl.textContent = '';
  }

  function setContextBadge(label) {
    if (label) {
      contextBadgeEl.textContent = label;
      contextBadgeEl.hidden = false;
    } else {
      contextBadgeEl.textContent = '';
      contextBadgeEl.hidden = true;
    }
  }

  function setPromptMode({ isWizard = false, badge = '›', placeholder } = {}) {
    formEl.classList.toggle('is-wizard', isWizard);
    sigilEl.className = isWizard ? 'prompt-sigil prompt-sigil--wizard' : 'prompt-sigil';
    sigilEl.textContent = badge;
    inputEl.placeholder =
      placeholder ||
      'Type ticker, metric, or command (e.g. AAPL, screen, compare, help)…';
  }

  function setHints(hints = [], { isWizard = false, onChipClick } = {}) {
    hintStripEl.innerHTML = '';
    for (const h of hints) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = isWizard ? 'hint-chip hint-chip--wizard' : 'hint-chip';

      if (isWizard) {
        btn.textContent = h.label;
      } else {
        const cmdSpan = document.createElement('span');
        cmdSpan.textContent = h.cmd;
        btn.appendChild(cmdSpan);
        if (h.label && h.label.toLowerCase() !== h.cmd.toLowerCase()) {
          const lblSpan = document.createElement('span');
          lblSpan.className = 'hint-chip-label';
          lblSpan.textContent = h.label;
          btn.appendChild(lblSpan);
        }
      }

      btn.addEventListener('click', () => {
        if (onChipClick) onChipClick(h);
        else onCommand(h.cmd);
      });
      hintStripEl.appendChild(btn);
    }
  }

  function prefill(cmd) {
    autocomplete.close();
    inputEl.value = cmd;
    inputEl.focus();
    inputEl.setSelectionRange(cmd.length, cmd.length);
  }

  function focus() {
    inputEl.focus();
  }

  formEl.addEventListener('submit', (e) => {
    e.preventDefault();
    autocomplete.close();
    const val = inputEl.value;
    inputEl.value = '';

    if (isWizardActive()) {
      onWizardInput(val);
      return;
    }

    const trimmed = val.trim();
    if (!trimmed) return;
    pushHistory(trimmed);
    onCommand(trimmed);
  });

  inputEl.addEventListener('keydown', (e) => {
    if (autocomplete.handleKeyDown(e)) return;

    if (e.key === 'Escape') {
      if (isWizardActive()) {
        e.preventDefault();
        inputEl.value = '';
        onCancelWizard();
      } else if (drawerEl.classList.contains('is-open')) {
        e.preventDefault();
        closeDrawer();
      } else if (inputEl.value) {
        e.preventDefault();
        inputEl.value = '';
      } else {
        inputEl.blur();
      }
      return;
    }

    if (!isWizardActive() && history.length) {
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (historyCursor === history.length) draftInput = inputEl.value;
        historyCursor = Math.max(0, historyCursor - 1);
        inputEl.value = history[historyCursor] || '';
        inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        historyCursor = Math.min(history.length, historyCursor + 1);
        inputEl.value = historyCursor === history.length ? draftInput : history[historyCursor] || '';
        inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
      }
    }
  });

  // Global keyboard shortcuts: `/` focuses terminal, `Ctrl+L` toggles log drawer
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'l') {
      e.preventDefault();
      toggleDrawer();
      return;
    }

    const tag = document.activeElement?.tagName;
    const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || document.activeElement?.isContentEditable;
    if (e.key === '/' && !isTyping && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      focus();
    } else if (e.key === 'Escape' && !isTyping) {
      if (isWizardActive()) onCancelWizard();
      else if (drawerEl.classList.contains('is-open')) closeDrawer();
    }
  });

  drawerToggleBtn.addEventListener('click', toggleDrawer);
  drawerCloseBtn.addEventListener('click', closeDrawer);
  drawerClearBtn.addEventListener('click', clearLog);
  toastCloseBtn.addEventListener('click', hideToast);

  return {
    log,
    clearLog,
    openDrawer,
    closeDrawer,
    toggleDrawer,
    showToast,
    hideToast,
    setContextBadge,
    setPromptMode,
    setHints,
    prefill,
    focus,
  };
}
