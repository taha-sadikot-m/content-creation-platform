/* ============================================================
   SuiteContent Platform — main.js
   Core utilities: toasts, API, clipboard, tabs, sidebar, etc.
   ============================================================ */

// ── Toast System ──────────────────────────────────────────────
function showToast(message, type = 'info', duration = 3500) {
  const container = document.getElementById('toast-container');
  if (!container) return;

  const toast = document.createElement('div');
  const icons = { success: '✅', error: '❌', info: 'ℹ️', warning: '⚠️' };
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `
    <div class="toast-icon">${icons[type] || icons.info}</div>
    <div class="toast-message">${message}</div>
    <button class="toast-close" onclick="this.parentElement.remove()">×</button>
  `;
  container.appendChild(toast);

  // Force reflow for animation
  toast.offsetHeight;
  toast.classList.add('show');

  setTimeout(() => {
    toast.classList.add('toast-exit');
    setTimeout(() => toast.remove(), 350);
  }, duration);
}

// ── API Fetch Helper ──────────────────────────────────────────
async function apiFetch(url, options = {}) {
  const defaults = {
    headers: { 'Content-Type': 'application/json' },
    ...options
  };
  // Don't override Content-Type if body is FormData
  if (options.body instanceof FormData) {
    delete defaults.headers['Content-Type'];
  }
  const res = await fetch(url, defaults);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
    throw new Error(err.error || `Request failed: ${res.status}`);
  }
  return res.json();
}

// ── Copy to Clipboard ─────────────────────────────────────────
function copyToClipboard(text, successMessage = 'Copied!') {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).then(() => showToast(successMessage, 'success'));
  }
  // Fallback
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.cssText = 'position:fixed;opacity:0;';
  document.body.appendChild(ta);
  ta.focus(); ta.select();
  try { document.execCommand('copy'); showToast(successMessage, 'success'); }
  catch(e) { showToast('Copy failed', 'error'); }
  document.body.removeChild(ta);
}

// ── Tab Switcher ──────────────────────────────────────────────
function initTabs(containerSelector) {
  document.querySelectorAll(containerSelector || '.tabs').forEach(tabGroup => {
    tabGroup.querySelectorAll('.tab').forEach(tab => {
      tab.addEventListener('click', () => {
        const target = tab.dataset.target;
        tabGroup.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        if (target) {
          const parent = tabGroup.closest('.tab-container') || document;
          parent.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
          parent.querySelector(`#${target}`)?.classList.add('active');
        }
      });
    });
  });
}

// ── Accordion ─────────────────────────────────────────────────
function initAccordion() {
  document.querySelectorAll('.accordion-header').forEach(header => {
    header.addEventListener('click', () => {
      const item = header.closest('.accordion-item');
      const body = item.querySelector('.accordion-body');
      const isOpen = item.classList.contains('open');
      // Close others
      document.querySelectorAll('.accordion-item.open').forEach(i => {
        i.classList.remove('open');
        i.querySelector('.accordion-body').style.maxHeight = '0';
      });
      if (!isOpen) {
        item.classList.add('open');
        body.style.maxHeight = body.scrollHeight + 'px';
      }
    });
  });
}

// ── Drag & Drop File Zone ─────────────────────────────────────
function initDropZone(zoneEl, inputEl, onFiles) {
  if (!zoneEl) return;
  ['dragenter','dragover'].forEach(e => {
    zoneEl.addEventListener(e, ev => {
      ev.preventDefault();
      zoneEl.classList.add('drag-over');
    });
  });
  ['dragleave','drop'].forEach(e => {
    zoneEl.addEventListener(e, ev => {
      ev.preventDefault();
      zoneEl.classList.remove('drag-over');
      if (e === 'drop' && ev.dataTransfer.files.length) {
        if (onFiles) onFiles(Array.from(ev.dataTransfer.files));
      }
    });
  });
}

// ── Format Pill Group ─────────────────────────────────────────
// Standalone selectPill (format-card groups call their own)
function selectPill(el, group) {
  const parent = el.closest('.format-pill-group') || el.closest('[data-pill-group="' + group + '"]');
  if (parent) parent.querySelectorAll('.format-pill').forEach(p => p.classList.remove('active'));
  el.classList.add('active');
}

// ── Auto-Grow Textareas ───────────────────────────────────────
function initAutoGrow() {
  document.querySelectorAll('textarea.auto-grow').forEach(ta => {
    ta.addEventListener('input', function() {
      this.style.height = 'auto';
      this.style.height = (this.scrollHeight + 2) + 'px';
    });
  });
}

// ── Skeleton Loaders ──────────────────────────────────────────
function showSkeletons(container, count = 3, height = 80) {
  container.innerHTML = Array(count).fill(0).map(() =>
    `<div class="skeleton" style="height:${height}px;border-radius:var(--r);margin-bottom:12px;"></div>`
  ).join('');
}

// ── Generating Bar ────────────────────────────────────────────
function showGeneratingBar(container, text = 'Generating...') {
  container.innerHTML = `
    <div style="padding:32px;text-align:center;">
      <div class="generating-bar" style="max-width:320px;margin:0 auto 12px;"><div class="generating-bar-fill"></div></div>
      <div style="font-size:13px;color:var(--text-muted);">${text}</div>
    </div>`;
}

// ── Empty State ───────────────────────────────────────────────
function showEmptyState(container, icon, title, desc, actionHtml = '') {
  container.innerHTML = `
    <div class="empty-state">
      <div class="empty-state-icon">${icon}</div>
      <div class="empty-state-title">${title}</div>
      <div class="empty-state-desc">${desc}</div>
      ${actionHtml}
    </div>`;
}

// ── Format Time ───────────────────────────────────────────────
function timeAgo(dateStr) {
  const d = new Date(dateStr);
  const now = new Date();
  const diff = Math.floor((now - d) / 1000);
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff/60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff/3600)}h ago`;
  return `${Math.floor(diff/86400)}d ago`;
}

// ── Character Counter ─────────────────────────────────────────
function initCharCounters() {
  document.querySelectorAll('[data-max-chars]').forEach(el => {
    const max = parseInt(el.dataset.maxChars);
    const counter = document.querySelector(el.dataset.counter);
    el.addEventListener('input', () => {
      const len = el.value.length;
      if (counter) counter.textContent = `${len}/${max}`;
      el.classList.toggle('input-warning', len > max * 0.9);
      el.classList.toggle('input-error', len > max);
    });
  });
}

// ── Step Indicator ────────────────────────────────────────────
function setStep(stepNum, total) {
  for (let i = 1; i <= total; i++) {
    const el = document.getElementById(`step-ind-${i}`);
    if (!el) continue;
    el.classList.remove('active', 'completed');
    if (i === stepNum) el.classList.add('active');
    else if (i < stepNum) el.classList.add('completed');
  }
}

// ── Confirm Dialog ────────────────────────────────────────────
function confirmAction(message) {
  return new Promise(resolve => {
    const modal = document.createElement('div');
    modal.style.cssText = `position:fixed;inset:0;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;z-index:1000;`;
    modal.innerHTML = `
      <div style="background:var(--surface);border-radius:var(--r-xl);padding:28px;max-width:380px;width:90%;box-shadow:var(--shadow-xl);">
        <div style="font-size:15px;font-weight:700;color:var(--text-primary);margin-bottom:8px;">Confirm</div>
        <div style="font-size:13px;color:var(--text-secondary);margin-bottom:20px;line-height:1.6;">${message}</div>
        <div style="display:flex;gap:10px;justify-content:flex-end;">
          <button class="btn btn-ghost btn-sm" id="modal-cancel">Cancel</button>
          <button class="btn btn-danger btn-sm" id="modal-confirm">Confirm</button>
        </div>
      </div>`;
    document.body.appendChild(modal);
    modal.querySelector('#modal-confirm').onclick = () => { modal.remove(); resolve(true); };
    modal.querySelector('#modal-cancel').onclick = () => { modal.remove(); resolve(false); };
    modal.addEventListener('click', e => { if (e.target === modal) { modal.remove(); resolve(false); } });
  });
}

// ── Sidebar Mobile ────────────────────────────────────────────
function toggleSidebar() {
  document.getElementById('sidebar').classList.toggle('mobile-open');
  document.getElementById('sb-overlay').classList.toggle('hidden');
}
function closeSidebar() {
  document.getElementById('sidebar').classList.remove('mobile-open');
  document.getElementById('sb-overlay').classList.add('hidden');
}

// ── Loading Button State ──────────────────────────────────────
function btnLoading(btn, text = 'Loading...') {
  btn._originalHTML = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<div class="spinner"></div> ${text}`;
}
function btnReset(btn) {
  btn.disabled = false;
  if (btn._originalHTML) btn.innerHTML = btn._originalHTML;
}

// ── Streaming Text ────────────────────────────────────────────
function streamText(el, text, speed = 15) {
  el.textContent = '';
  let i = 0;
  const int = setInterval(() => {
    el.textContent += text[i++];
    if (i >= text.length) clearInterval(int);
  }, speed);
}

// ── Format Bytes ──────────────────────────────────────────────
function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

// ── Init on DOM Ready ─────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initTabs();
  initAutoGrow();
  initCharCounters();

  // Mobile sidebar button visibility
  const mobileBtn = document.getElementById('mobile-menu-btn');
  if (mobileBtn && window.innerWidth <= 900) {
    mobileBtn.style.display = 'flex';
  }

  // Drop zone hint drag style for logo/doc zones
  const logoZone = document.getElementById('logo-drop-zone');
  const docZone = document.getElementById('doc-drop-zone');
  if (logoZone) {
    initDropZone(logoZone, document.getElementById('logo-input'), files => {
      const dt = new DataTransfer();
      dt.items.add(files[0]);
      document.getElementById('logo-input').files = dt.files;
      if (typeof previewLogo === 'function') previewLogo(document.getElementById('logo-input'));
    });
  }
  if (docZone) {
    initDropZone(docZone, document.getElementById('doc-input'), files => {
      const dt = new DataTransfer();
      files.forEach(f => dt.items.add(f));
      document.getElementById('doc-input').files = dt.files;
      if (typeof uploadDocs === 'function') uploadDocs(document.getElementById('doc-input'));
    });
  }

  // Fade in page content
  const pc = document.getElementById('page-content');
  if (pc) { pc.style.opacity = '0'; pc.style.transition = 'opacity .3s'; requestAnimationFrame(() => { pc.style.opacity = '1'; }); }
});
