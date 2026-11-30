/**
 * Shared Tailwind Theme Config & API Client for AutoORB Desktop + Mobile + Capacitor Android
 */
(function (global) {
  'use strict';

  function readMetaUrl(name) {
    try {
      const el = document.querySelector(`meta[name="${name}"]`);
      return el ? (el.getAttribute('content') || '').trim().replace(/\/+$/, '') : '';
    } catch (_e) {
      return '';
    }
  }

  const FALLBACK_CLOUD_API_BASE = 'https://autoorb-eu.onrender.com';
  const FALLBACK_LOCAL_API_BASE = 'http://192.168.0.109:8000';

  function isPlaceholderUrl(url) {
    return /(^|\/\/|\.)yourdomain\.com(\/|$|:)|35\.209\.175\.6|balajidhanraj-shoonya-orb\.hf\.space|autoorb-xeha\.onrender\.com/i.test(String(url || ''));
  }

  function getDefaultApiBase() {
    const metaBase = readMetaUrl('autoorb-api-base');
    return (metaBase && !isPlaceholderUrl(metaBase)) ? metaBase : FALLBACK_CLOUD_API_BASE;
  }

  const DEFAULT_ANDROID_API_BASE = getDefaultApiBase();

  // Shared Tailwind CSS configuration referencing CSS RGB variables in theme.css
  global.AUTOORB_TAILWIND_CONFIG = {
    darkMode: 'class',
    theme: {
      extend: {
        colors: {
          background: 'rgb(var(--rgb-background) / <alpha-value>)',
          surface: 'rgb(var(--rgb-surface) / <alpha-value>)',
          'surface-dim': 'rgb(var(--rgb-surface-dim) / <alpha-value>)',
          'surface-bright': 'rgb(var(--rgb-surface-bright) / <alpha-value>)',
          'surface-container-lowest': 'rgb(var(--rgb-surface-container-lowest) / <alpha-value>)',
          'surface-container-low': 'rgb(var(--rgb-surface-container-low) / <alpha-value>)',
          'surface-container': 'rgb(var(--rgb-surface-container) / <alpha-value>)',
          'surface-container-high': 'rgb(var(--rgb-surface-container-high) / <alpha-value>)',
          'surface-container-highest': 'rgb(var(--rgb-surface-container-highest) / <alpha-value>)',
          'surface-variant': 'rgb(var(--rgb-surface-variant) / <alpha-value>)',
          'on-surface': 'rgb(var(--rgb-on-surface) / <alpha-value>)',
          'on-background': 'rgb(var(--rgb-on-background) / <alpha-value>)',
          'on-surface-variant': 'rgb(var(--rgb-on-surface-variant) / <alpha-value>)',
          'inverse-surface': 'rgb(var(--rgb-inverse-surface) / <alpha-value>)',
          'inverse-on-surface': 'rgb(var(--rgb-inverse-on-surface) / <alpha-value>)',
          outline: 'rgb(var(--rgb-outline) / <alpha-value>)',
          'outline-variant': 'rgb(var(--rgb-outline-variant) / <alpha-value>)',
          'surface-tint': 'rgb(var(--rgb-surface-tint) / <alpha-value>)',
          primary: 'rgb(var(--rgb-primary) / <alpha-value>)',
          'on-primary': 'rgb(var(--rgb-on-primary) / <alpha-value>)',
          'primary-container': 'rgb(var(--rgb-primary-container) / <alpha-value>)',
          'on-primary-container': 'rgb(var(--rgb-on-primary-container) / <alpha-value>)',
          'inverse-primary': 'rgb(var(--rgb-inverse-primary) / <alpha-value>)',
          'primary-fixed': 'rgb(var(--rgb-primary-fixed) / <alpha-value>)',
          'primary-fixed-dim': 'rgb(var(--rgb-primary-fixed-dim) / <alpha-value>)',
          'on-primary-fixed': 'rgb(var(--rgb-on-primary-fixed) / <alpha-value>)',
          'on-primary-fixed-variant': 'rgb(var(--rgb-on-primary-fixed-variant) / <alpha-value>)',
          secondary: 'rgb(var(--rgb-secondary) / <alpha-value>)',
          'on-secondary': 'rgb(var(--rgb-on-secondary) / <alpha-value>)',
          'secondary-container': 'rgb(var(--rgb-secondary-container) / <alpha-value>)',
          'on-secondary-container': 'rgb(var(--rgb-on-secondary-container) / <alpha-value>)',
          'secondary-fixed': 'rgb(var(--rgb-secondary-fixed) / <alpha-value>)',
          'secondary-fixed-dim': 'rgb(var(--rgb-secondary-fixed-dim) / <alpha-value>)',
          'on-secondary-fixed': 'rgb(var(--rgb-on-secondary-fixed) / <alpha-value>)',
          'on-secondary-fixed-variant': 'rgb(var(--rgb-on-secondary-fixed-variant) / <alpha-value>)',
          tertiary: 'rgb(var(--rgb-tertiary) / <alpha-value>)',
          'on-tertiary': 'rgb(var(--rgb-on-tertiary) / <alpha-value>)',
          'tertiary-container': 'rgb(var(--rgb-tertiary-container) / <alpha-value>)',
          'on-tertiary-container': 'rgb(var(--rgb-on-tertiary-container) / <alpha-value>)',
          'tertiary-fixed': 'rgb(var(--rgb-tertiary-fixed) / <alpha-value>)',
          'tertiary-fixed-dim': 'rgb(var(--rgb-tertiary-fixed-dim) / <alpha-value>)',
          'on-tertiary-fixed': 'rgb(var(--rgb-on-tertiary-fixed) / <alpha-value>)',
          'on-tertiary-fixed-variant': 'rgb(var(--rgb-on-tertiary-fixed-variant) / <alpha-value>)',
          error: 'rgb(var(--rgb-error) / <alpha-value>)',
          'on-error': 'rgb(var(--rgb-on-error) / <alpha-value>)',
          'error-container': 'rgb(var(--rgb-error-container) / <alpha-value>)',
          'on-error-container': 'rgb(var(--rgb-on-error-container) / <alpha-value>)'
        },
        borderRadius: {
          DEFAULT: '0.25rem',
          lg: '0.5rem',
          xl: '0.75rem',
          full: '9999px'
        },
        spacing: {
          margin: '0.75rem',
          'margin-desktop': '1.5rem',
          gutter: '0.5rem',
          'gutter-desktop': '0.75rem',
          'space-xs': '0.25rem',
          'space-sm': '0.5rem',
          'space-md': '0.75rem',
          'space-lg': '1rem',
          'space-xl': '1.5rem'
        },
        fontFamily: {
          headline: ['Space Grotesk', 'sans-serif'],
          display: ['Space Grotesk', 'sans-serif'],
          'display-lg': ['Space Grotesk', 'sans-serif'],
          'display-lg-mobile': ['Space Grotesk', 'sans-serif'],
          'headline-md': ['Space Grotesk', 'sans-serif'],
          body: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
          'body-md': ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
          'body-sm': ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
          'title-sm': ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
          label: ['JetBrains Mono', 'monospace'],
          'label-caps': ['JetBrains Mono', 'monospace'],
          'data-mono-lg': ['JetBrains Mono', 'monospace'],
          'data-mono-md': ['JetBrains Mono', 'monospace'],
          'data-mono-sm': ['JetBrains Mono', 'monospace']
        },
        fontSize: {
          'display-lg': ['var(--fs-display-lg)', { lineHeight: '1.15', letterSpacing: '-0.025em', fontWeight: '700' }],
          'display-lg-mobile': ['var(--fs-display-mobile)', { lineHeight: '1.18', letterSpacing: '-0.02em', fontWeight: '700' }],
          'headline-md': ['var(--fs-headline-md)', { lineHeight: '1.25', letterSpacing: '-0.01em', fontWeight: '600' }],
          'title-sm': ['var(--fs-title-sm)', { lineHeight: '1.32', letterSpacing: '0em', fontWeight: '600' }],
          'body-md': ['var(--fs-body-md)', { lineHeight: '1.45', letterSpacing: '0em', fontWeight: '400' }],
          'body-sm': ['var(--fs-body-sm)', { lineHeight: '1.4', letterSpacing: '0em', fontWeight: '400' }],
          'data-mono-lg': ['var(--fs-mono-lg)', { lineHeight: '1.25', letterSpacing: '-0.02em', fontWeight: '500' }],
          'data-mono-md': ['var(--fs-mono-md)', { lineHeight: '1.3', letterSpacing: '-0.01em', fontWeight: '500' }],
          'data-mono-sm': ['var(--fs-mono-sm)', { lineHeight: '1.35', letterSpacing: '0em', fontWeight: '400' }],
          'label-caps': ['var(--fs-label-caps)', { lineHeight: '1.2', letterSpacing: 'var(--ls-label-caps)', fontWeight: '600' }]
        }
      }
    }
  };

  if (global.tailwind) {
    global.tailwind.config = global.AUTOORB_TAILWIND_CONFIG;
  }

  function isNativeCapacitor() {
    try {
      const loc = global.location || {};
      const ua = (global.navigator && global.navigator.userAgent) || '';
      const isAndroidWebView = /;\s*wv\)/i.test(ua) || /Capacitor/i.test(ua);
      const isCapLocalhost = (loc.hostname === 'localhost' && !loc.port);
      return Boolean(
        (global.Capacitor && typeof global.Capacitor.isNativePlatform === 'function' && global.Capacitor.isNativePlatform()) ||
        (global.Capacitor && global.Capacitor.platform === 'android') ||
        loc.protocol === 'file:' ||
        loc.protocol === 'capacitor:' ||
        isAndroidWebView ||
        isCapLocalhost ||
        Boolean(readMetaUrl('autoorb-api-base'))
      );
    } catch (_e) {
      return false;
    }
  }

  function getPresetUrls() {
    const metaProd = readMetaUrl('autoorb-prod-api');
    const metaDev = readMetaUrl('autoorb-dev-api');
    const metaLocal = readMetaUrl('autoorb-local-api');
    return {
      prod: (metaProd && !isPlaceholderUrl(metaProd)) ? metaProd : FALLBACK_CLOUD_API_BASE,
      dev: (metaDev && !isPlaceholderUrl(metaDev)) ? metaDev : FALLBACK_CLOUD_API_BASE,
      local: (metaLocal && !isPlaceholderUrl(metaLocal)) ? metaLocal : FALLBACK_LOCAL_API_BASE
    };
  }

  function normalizeServerUrl(rawUrl) {
    let clean = String(rawUrl || '').trim().replace(/\/+$/, '');
    if (!clean) return '';
    if (!/^https?:\/\//i.test(clean)) {
      const isPrivateOrLocal = /^(localhost|127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?(\/.*)?$/i.test(clean);
      clean = `${isPrivateOrLocal ? 'http' : 'https'}://${clean}`;
    }
    try {
      const u = new URL(clean);
      const isBarePrivateIp = /^(10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)$/.test(u.hostname);
      if (isBarePrivateIp && !u.port && u.protocol === 'http:') {
        u.port = '8000';
      }
      if (isNativeCapacitor() && (u.hostname === 'localhost' || u.hostname === '127.0.0.1')) {
        return getPresetUrls().local;
      }
      return u.origin + (u.pathname === '/' ? '' : u.pathname.replace(/\/+$/, ''));
    } catch (_e) {
      return clean;
    }
  }

  function getApiBase() {
    let saved = (localStorage.getItem('autoorb_api_base') || '').trim().replace(/\/+$/, '');
    if (saved && isPlaceholderUrl(saved)) {
      localStorage.removeItem('autoorb_api_base');
      saved = '';
    }
    if (!isNativeCapacitor()) return '';
    if (saved) return normalizeServerUrl(saved);
    return getDefaultApiBase();
  }

  function setApiBase(url) {
    const clean = normalizeServerUrl(url);
    if (!clean || isPlaceholderUrl(clean)) {
      localStorage.removeItem('autoorb_api_base');
    } else {
      localStorage.setItem('autoorb_api_base', clean);
    }
    return getApiBase();
  }

  function getToken() {
    return localStorage.getItem('autoorb_token') || '';
  }

  function setToken(token) {
    if (token) {
      localStorage.setItem('autoorb_token', token);
    } else {
      localStorage.removeItem('autoorb_token');
      localStorage.removeItem('autoorb_user');
    }
  }

  function getCachedUser() {
    try {
      const raw = localStorage.getItem('autoorb_user');
      return raw ? JSON.parse(raw) : null;
    } catch (_e) {
      return null;
    }
  }

  function setCachedUser(userObj) {
    try {
      if (userObj && typeof userObj === 'object') {
        localStorage.setItem('autoorb_user', JSON.stringify(userObj));
      }
    } catch (_e) {}
  }

  function getCachedSnapshot() {
    try {
      const raw = localStorage.getItem('autoorb_last_snap');
      return raw ? JSON.parse(raw) : null;
    } catch (_e) {
      return null;
    }
  }

  function setCachedSnapshot(snapObj) {
    try {
      if (snapObj && typeof snapObj === 'object' && snapObj.indices) {
        const slim = Object.assign({}, snapObj);
        if (Array.isArray(slim.logs) && slim.logs.length > 40) {
          slim.logs = slim.logs.slice(-40);
        }
        localStorage.setItem('autoorb_last_snap', JSON.stringify(slim));
      }
    } catch (_e) {}
  }

  function getTheme() {
    return localStorage.getItem('autoorb_theme') || 'dark';
  }

  function setTheme(themeName) {
    const next = themeName === 'light' ? 'light' : 'dark';
    localStorage.setItem('autoorb_theme', next);
    if (next === 'light') {
      document.documentElement.setAttribute('data-theme', 'light');
      document.documentElement.classList.remove('dark');
    } else {
      document.documentElement.removeAttribute('data-theme');
      document.documentElement.classList.add('dark');
    }
    return next;
  }

  function toggleTheme() {
    return setTheme(getTheme() === 'dark' ? 'light' : 'dark');
  }

  const state = {
    lastPingMs: null,
    activeLoaderCount: 0
  };

  let lastClickedBtn = null;
  let lastClickedAt = 0;

  if (typeof document !== 'undefined') {
    document.addEventListener('click', (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest('button') : null;
      if (btn && !btn.classList.contains('desk-tab') && !btn.classList.contains('m-nav-btn') && !btn.classList.contains('book-tab') && !btn.classList.contains('log-cat') && !btn.classList.contains('mlcat')) {
        lastClickedBtn = btn;
        lastClickedAt = Date.now();
      }
    }, true);
    document.addEventListener('submit', (ev) => {
      const form = ev.target;
      if (form && form.querySelector) {
        const subBtn = form.querySelector('button[type="submit"], button:not([type])');
        if (subBtn) {
          lastClickedBtn = subBtn;
          lastClickedAt = Date.now();
        }
      }
    }, true);
  }

  function ensureGlobalLoaderEl() {
    if (typeof document === 'undefined' || !document.body) return null;
    let el = document.getElementById('autoorb-global-loader');
    if (!el) {
      el = document.createElement('div');
      el.id = 'autoorb-global-loader';
      el.setAttribute('role', 'status');
      el.setAttribute('aria-live', 'polite');
      el.innerHTML = '<span class="autoorb-spinner"></span><span id="autoorb-global-loader-text">PROCESSING...</span>';
      document.body.appendChild(el);
    }
    return el;
  }

  function showGlobalLoader(label = 'PROCESSING...') {
    state.activeLoaderCount += 1;
    const el = ensureGlobalLoaderEl();
    if (el) {
      const txt = document.getElementById('autoorb-global-loader-text');
      if (txt && label) txt.textContent = label;
      el.classList.add('is-active');
    }
  }

  function hideGlobalLoader() {
    state.activeLoaderCount = Math.max(0, state.activeLoaderCount - 1);
    if (state.activeLoaderCount === 0) {
      const el = typeof document !== 'undefined' ? document.getElementById('autoorb-global-loader') : null;
      if (el) el.classList.remove('is-active');
    }
  }

  function setButtonLoading(btnOrId, isLoading, loadingText = '') {
    const btn = typeof btnOrId === 'string'
      ? (typeof document !== 'undefined' ? document.getElementById(btnOrId) : null)
      : btnOrId;
    if (!btn) return;
    if (isLoading) {
      const count = Number(btn.dataset.loadingCount || 0) + 1;
      btn.dataset.loadingCount = String(count);
      if (count > 1) return;
      btn.dataset.origHtml = btn.innerHTML;
      btn.disabled = true;
      btn.classList.add('autoorb-btn-loading');
      const rawText = (loadingText || btn.textContent || '').replace(/\s+/g, ' ').trim();
      const isCompact = btn.offsetWidth > 0 && btn.offsetWidth < 54;
      if (isCompact || rawText.length <= 2) {
        btn.innerHTML = '<span class="autoorb-spinner"></span>';
      } else {
        btn.innerHTML = `<span class="inline-flex items-center justify-center gap-1.5"><span class="autoorb-spinner"></span><span>${escapeHtml(loadingText || rawText)}</span></span>`;
      }
    } else {
      const count = Math.max(0, Number(btn.dataset.loadingCount || 1) - 1);
      btn.dataset.loadingCount = String(count);
      if (count === 0) {
        if (btn.dataset.origHtml !== undefined) {
          btn.innerHTML = btn.dataset.origHtml;
          delete btn.dataset.origHtml;
        }
        btn.disabled = false;
        btn.classList.remove('autoorb-btn-loading');
      }
    }
  }

  function inferLoadingLabel(path, method) {
    const p = String(path || '').toLowerCase();
    const m = String(method || 'GET').toUpperCase();
    if (p.includes('/auth/login')) return { pill: 'SIGNING IN...', btn: 'SIGNING IN...' };
    if (p.includes('/auth/register')) return { pill: 'CREATING ACCOUNT...', btn: 'CREATING...' };
    if (p.includes('/auth/phone/send-otp')) return { pill: 'SENDING OTP...', btn: 'SENDING...' };
    if (p.includes('/auth/phone/verify-otp')) return { pill: 'VERIFYING OTP...', btn: 'VERIFYING...' };
    if (p.includes('/auth/google') || p.includes('/auth/facebook') || p.includes('/auth/neon') || p.includes('/auth/firebase')) return { pill: 'AUTHENTICATING SSO...', btn: 'SIGNING IN...' };
    if (p.includes('/auth/logout')) return { pill: 'SIGNING OUT...', btn: 'SIGNING OUT...' };
    if (p.includes('/auth/me')) return { pill: 'VERIFYING SESSION...', btn: '' };
    if (p.includes('/oauth-login') || p.includes('/broker/connect')) return { pill: 'CONNECTING SHOONYA...', btn: 'CONNECTING...' };
    if (p.includes('/broker/refresh')) return { pill: 'SYNCING BROKER BOOKS...', btn: 'SYNCING...' };
    if (p.includes('/broker/sync-backup-ip')) return { pill: 'SYNCING BACKUP IP...', btn: 'SYNCING IP...' };
    if (p.includes('/broker/order') || p.includes('/auto-trigger')) return { pill: 'TRANSMITTING ORDER...', btn: 'SENDING...' };
    if (p.includes('/positions/exit')) return { pill: 'SQUARING OFF POSITION...', btn: 'EXITING...' };
    if (p.includes('/positions/modify-sl')) return { pill: 'UPDATING STOP LOSS...', btn: 'UPDATING...' };
    if (p.includes('/kill-switch')) return { pill: 'EXECUTING KILL SWITCH...', btn: 'EXECUTING...' };
    if (p.includes('/toggle-mode')) return { pill: 'SWITCHING MODE...', btn: '' };
    if (p.includes('/schedule/milestone')) return { pill: 'UPDATING SCHEDULE...', btn: '' };
    if (p.includes('/risk/reset-halt') || p.includes('/trades/reset')) return { pill: 'RESETTING GUARDRAIL...', btn: 'RESETTING...' };
    if (p.includes('/settings/') || p.includes('/risk/settings') || p.includes('/broker/funds')) return { pill: 'SAVING SETTINGS...', btn: 'SAVING...' };
    if (p.includes('/backtest/trades')) return { pill: 'LOADING BACKTEST...', btn: 'SYNCING...' };
    if (p.includes('/health')) return { pill: 'CHECKING SERVER...', btn: 'TESTING...' };
    if (m !== 'GET') return { pill: 'PROCESSING...', btn: '' };
    return null;
  }

  async function probeHealth(candidateBase) {
    const clean = normalizeServerUrl(candidateBase);
    const url = `${clean}/health`;
    const activeBtn = (lastClickedBtn && (Date.now() - lastClickedAt) < 1200) ? lastClickedBtn : null;
    if (activeBtn) setButtonLoading(activeBtn, true, 'TESTING...');
    showGlobalLoader('CHECKING SERVER...');
    let res;
    try {
      const isLocal = /^http:\/\/(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|localhost)/i.test(clean);
      const timeoutMs = isLocal ? 4500 : 25000;
      const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
      res = await fetch(url, {
        headers: { Accept: 'application/json' },
        signal: ctrl ? ctrl.signal : undefined
      });
      if (timer) clearTimeout(timer);
    } catch (_err) {
      if (activeBtn) setButtonLoading(activeBtn, false);
      hideGlobalLoader();
      const targetDesc = clean || (global.location && global.location.origin) || 'local server';
      throw new Error(`Cannot reach ${targetDesc}/health`);
    }
    try {
      const contentType = res.headers.get('content-type') || '';
      const data = contentType.includes('application/json') ? await res.json() : await res.text();
      if (!res.ok) {
        const targetDesc = url.startsWith('http') ? url : `${global.location.origin}${url}`;
        const rawMsg = data && typeof data === 'object' && (data.detail || data.message || data.error);
        const msg = rawMsg
          ? (res.status === 404 ? `404 Not Found (${targetDesc}): ${rawMsg}` : rawMsg)
          : (res.status === 404
              ? `HTTP 404 at ${targetDesc}. Check Server Connection URL in app.`
              : `HTTP ${res.status}`);
        const err = new Error(msg);
        err.status = res.status;
        err.data = data;
        throw err;
      }
      return data;
    } finally {
      if (activeBtn) setButtonLoading(activeBtn, false);
      hideGlobalLoader();
    }
  }

  async function autoConnectNativeBackend() {
    if (!isNativeCapacitor()) return { url: '', health: null };
    const current = getApiBase();
    try {
      const h = await probeHealth(current);
      return { url: current, health: h };
    } catch (_e) {
      const presets = getPresetUrls();
      const candidates = [presets.local, presets.prod, presets.dev].filter(
        (u, idx, arr) => u && u !== current && arr.indexOf(u) === idx
      );
      for (const cand of candidates) {
        try {
          const h = await probeHealth(cand);
          setApiBase(cand);
          return { url: cand, health: h };
        } catch (_err) {}
      }
      return { url: current, health: null };
    }
  }

  async function request(path, options = {}) {
    const base = getApiBase();
    const url = path.startsWith('http') ? path : `${base}${path}`;
    const headers = Object.assign({ Accept: 'application/json' }, options.headers || {});
    if (options.body && !headers['Content-Type'] && !(options.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
    }
    const token = getToken();
    if (token && !headers.Authorization) {
      headers.Authorization = `Bearer ${token}`;
    }

    const method = (options.method || 'GET').toUpperCase();
    const userClickedRecently = lastClickedBtn && (Date.now() - lastClickedAt) < 900;
    const labelInfo = inferLoadingLabel(path, method);
    const shouldShowSpinner = !options.silent && (method !== 'GET' || userClickedRecently || Boolean(labelInfo));
    const activeBtn = (shouldShowSpinner && userClickedRecently) ? lastClickedBtn : null;
    if (activeBtn) {
      lastClickedBtn = null;
      setButtonLoading(activeBtn, true, (labelInfo && labelInfo.btn) || '');
    }
    if (shouldShowSpinner) {
      showGlobalLoader((labelInfo && labelInfo.pill) || 'SYNCING...');
    }

    const t0 = performance.now();
    let res;
    try {
      const timeoutMs = Number(options.timeoutMs) > 0
        ? Number(options.timeoutMs)
        : (method === 'GET' ? 15000 : 30000);
      const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
      try {
        const fetchOpts = Object.assign({}, options, { headers });
        if (ctrl && !fetchOpts.signal) fetchOpts.signal = ctrl.signal;
        res = await fetch(url, fetchOpts);
      } catch (fetchErr) {
        const targetDesc = url.startsWith('http') ? url : `${global.location.origin}${url}`;
        const isAbort = fetchErr && fetchErr.name === 'AbortError';
        throw new Error(isAbort
          ? `Request timed out (${targetDesc}). Reconnecting...`
          : `Cannot reach server (${targetDesc}). Verify AutoORB backend is running.`);
      } finally {
        if (timer) clearTimeout(timer);
      }
      state.lastPingMs = Math.max(1, Math.round(performance.now() - t0));

      const contentType = res.headers.get('content-type') || '';
      const data = contentType.includes('application/json') ? await res.json() : await res.text();
      if (!res.ok) {
        const targetDesc = url.startsWith('http') ? url : `${global.location.origin}${url}`;
        const rawMsg = data && typeof data === 'object' && (data.detail || data.message || data.error);
        const msg = rawMsg
          ? (res.status === 404 ? `404 Not Found (${targetDesc}): ${rawMsg}` : rawMsg)
          : (res.status === 404
              ? `HTTP 404 at ${targetDesc}. Check Server Connection URL in app.`
              : `HTTP ${res.status}`);
        const err = new Error(msg);
        err.status = res.status;
        err.data = data;
        throw err;
      }
      return data;
    } finally {
      if (activeBtn) setButtonLoading(activeBtn, false);
      if (shouldShowSpinner) hideGlobalLoader();
    }
  }

  function postJson(path, bodyObj) {
    return request(path, {
      method: 'POST',
      body: JSON.stringify(bodyObj || {})
    });
  }

  function putJson(path, bodyObj) {
    return request(path, {
      method: 'PUT',
      body: JSON.stringify(bodyObj || {})
    });
  }

  // Formatters
  function fmtNum(val, decimals = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '--';
    return Number(val).toLocaleString('en-IN', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals
    });
  }

  function fmtINR(val, decimals = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '₹--';
    const num = Number(val);
    const absStr = Math.abs(num).toLocaleString('en-IN', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals
    });
    return num < 0 ? `-₹${absStr}` : `₹${absStr}`;
  }

  function fmtSignedINR(val, decimals = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '₹--';
    const num = Number(val);
    const absStr = Math.abs(num).toLocaleString('en-IN', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals
    });
    if (num > 0) return `+₹${absStr}`;
    if (num < 0) return `-₹${absStr}`;
    return `₹${absStr}`;
  }

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function buildSparklineSvg(points, orh, orl, isBullish) {
    const pts = (points && points.length >= 2) ? points : [100, 100.5, 100.2, 101, 100.8, 101.4];
    const allVals = pts.slice();
    if (orh) allVals.push(Number(orh));
    if (orl) allVals.push(Number(orl));
    const min = Math.min(...allVals);
    const max = Math.max(...allVals);
    const span = max - min || 1;
    const w = 300;
    const h = 44;
    const pad = 4;
    const mapY = (v) => (h - pad) - ((v - min) / span) * (h - pad * 2);

    const coords = pts.map((v, i) => {
      const x = (i / Math.max(1, pts.length - 1)) * w;
      return `${x.toFixed(1)},${mapY(v).toFixed(1)}`;
    });
    const pathD = 'M' + coords.join(' L');
    const areaD = `${pathD} L${w},${h} L0,${h} Z`;
    const color = isBullish ? 'var(--c-profit)' : 'var(--c-loss)';
    const orhLine = orh ? `<line x1="0" y1="${mapY(orh).toFixed(1)}" x2="${w}" y2="${mapY(orh).toFixed(1)}" stroke="rgba(0,245,212,0.45)" stroke-dasharray="4 3" stroke-width="1"/>` : '';
    const orlLine = orl ? `<line x1="0" y1="${mapY(orl).toFixed(1)}" x2="${w}" y2="${mapY(orl).toFixed(1)}" stroke="rgba(255,51,102,0.45)" stroke-dasharray="4 3" stroke-width="1"/>` : '';

    return `<svg class="w-full h-full" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" fill="none">
      ${orhLine}${orlLine}
      <path d="${areaD}" fill="${color}" fill-opacity="0.10"></path>
      <path d="${pathD}" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
    </svg>`;
  }

  function buildEquityCurveSvg(equityPoints) {
    const pts = (equityPoints && equityPoints.length >= 2) ? equityPoints : [0, 0];
    const min = Math.min(...pts);
    const max = Math.max(...pts);
    const span = max - min || 1;
    const w = 700;
    const h = 160;
    const pad = 10;
    const coords = pts.map((v, i) => {
      const x = (i / Math.max(1, pts.length - 1)) * w;
      const y = (h - pad) - ((v - min) / span) * (h - pad * 2);
      return [x, y];
    });
    const polyline = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
    const area = `M0,${h} L${coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' L')} L${w},${h} Z`;
    const baseY = (h - pad) - ((pts[0] - min) / span) * (h - pad * 2);
    const last = coords[coords.length - 1];
    return `<svg class="w-full h-44 z-10" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" fill="none">
      <defs>
        <linearGradient id="alphaCurveGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#00f5d4" stop-opacity="0.34"/>
          <stop offset="100%" stop-color="#00f5d4" stop-opacity="0.0"/>
        </linearGradient>
      </defs>
      <line x1="0" y1="${baseY.toFixed(1)}" x2="${w}" y2="${baseY.toFixed(1)}" stroke="rgba(131,148,143,0.35)" stroke-dasharray="4 4" stroke-width="1"/>
      <path d="${area}" fill="url(#alphaCurveGrad)"/>
      <polyline points="${polyline}" stroke="var(--c-profit)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="4.5" fill="var(--c-profit)"/>
    </svg>`;
  }

  let toastTimer = null;
  function showToast(msg, type = 'info') {
    const el = document.getElementById('global-toast');
    if (!el) return;
    const textEl = document.getElementById('global-toast-text');
    const iconEl = document.getElementById('global-toast-icon');
    if (textEl) textEl.textContent = msg;
    if (iconEl) {
      iconEl.textContent = type === 'error' ? 'error' : type === 'warn' ? 'warning' : 'check_circle';
      iconEl.className = `material-symbols-outlined text-[18px] ${
        type === 'error' ? 'text-loss' : type === 'warn' ? 'text-amber-tactical' : 'text-profit'
      }`;
    }
    el.classList.remove('opacity-0', 'pointer-events-none', 'translate-y-2');
    el.classList.add('opacity-100', 'translate-y-0');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.add('opacity-0', 'pointer-events-none', 'translate-y-2');
      el.classList.remove('opacity-100', 'translate-y-0');
    }, 3400);
  }

  function normalizeLogEntry(entry) {
    if (entry && typeof entry === 'object') {
      const ts = String(entry.timestamp || '').trim();
      const level = String(entry.level || 'INFO').trim().toUpperCase();
      const rawLogger = String(entry.logger || 'engine').trim();
      const logger = rawLogger.replace(/^shoonya_orb\./i, '');
      const message = String(entry.message ?? '');
      const prefix = ts ? `[${ts}] ` : '';
      const raw = `${prefix}[${level}] [${logger}] ${message}`.trim();
      return { timestamp: ts, level, logger, message, raw };
    }
    const raw = String(entry ?? '');
    const m = raw.match(/^\[?(\d{2}:\d{2}:\d{2}|\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\]?\s*\|?\s*([A-Z]+)?\s*\|?\s*(.*)$/);
    if (m) {
      return {
        timestamp: (m[1] || '').trim(),
        level: (m[2] || 'INFO').trim().toUpperCase(),
        logger: '',
        message: (m[3] || raw).trim(),
        raw
      };
    }
    return { timestamp: '', level: 'INFO', logger: '', message: raw, raw };
  }

  function classifyLogLine(entry) {
    const norm = normalizeLogEntry(entry);
    const lvl = norm.level;
    const upper = norm.raw.toUpperCase();
    if (lvl === 'ERROR' || lvl === 'CRITICAL' || upper.includes('ERROR') || upper.includes('CRITICAL') || upper.includes('FAILED') || upper.includes('REJECTED')) return 'ERRORS';
    if (lvl === 'WARNING' || lvl === 'WARN' || upper.includes('WARNING') || upper.includes('WARN') || upper.includes('RETRY')) return 'WARNINGS';
    if (upper.includes('SIGNAL') || upper.includes('ORB LOCKED') || upper.includes('BREAKOUT') || upper.includes('GATES')) return 'SIGNALS';
    if (upper.includes('ORDER') || upper.includes('ENTRY') || upper.includes('TARGET') || upper.includes('SL ') || upper.includes('SQUARE')) return 'ORDERS';
    return 'INFO';
  }

  function renderLogRowHtml(entry, truncate = false) {
    const norm = normalizeLogEntry(entry);
    const cat = classifyLogLine(norm);
    const msgClr = cat === 'ERRORS'
      ? 'text-loss'
      : cat === 'WARNINGS'
        ? 'text-amber-tactical'
        : (cat === 'SIGNALS' || cat === 'ORDERS')
          ? 'text-profit font-medium'
          : 'text-on-surface';
    const badgeClr = cat === 'ERRORS'
      ? 'text-loss bg-error-container/25'
      : cat === 'WARNINGS'
        ? 'text-amber-tactical bg-tertiary-container/15'
        : (cat === 'SIGNALS' || cat === 'ORDERS')
          ? 'text-profit bg-primary-container/15'
          : 'text-on-surface-variant bg-surface-container';
    const tsPart = norm.timestamp
      ? `<span class="text-on-surface-variant opacity-70 shrink-0 tabular-nums">[${escapeHtml(norm.timestamp)}]</span>`
      : '';
    const badgeText = norm.logger ? norm.logger.toUpperCase() : norm.level;
    const badgePart = badgeText
      ? `<span class="${badgeClr} px-1.5 py-0.5 rounded text-[9.5px] leading-snug font-semibold shrink-0">[${escapeHtml(badgeText)}]</span>`
      : '';
    const msgCls = truncate ? `${msgClr} truncate` : `${msgClr} break-words min-w-0 flex-1`;
    return `<div class="flex items-start gap-1.5 py-0.5 leading-snug text-data-mono-sm">${tsPart}${badgePart}<span class="${msgCls}">${escapeHtml(norm.message)}</span></div>`;
  }

  function formatLogsForCopy(entries) {
    return (entries || []).map(e => normalizeLogEntry(e).raw).join('\n');
  }

  setTheme(getTheme());

  // ---------------------------------------------------------------------------
  // Background Keep-Alive (Web Worker + WakeLock) & Trading Action Notifications
  // ---------------------------------------------------------------------------
  const bg = {
    enabled: localStorage.getItem('autoorb_bg_enabled') !== 'false',
    wakeLock: null,
    worker: null,
    onTickCallback: null,
    prevSnap: null,
    swReg: null,

    init(onTick) {
      if (typeof onTick === 'function') this.onTickCallback = onTick;
      if ('serviceWorker' in navigator) {
        navigator.serviceWorker.register('/static/sw.js').then((reg) => {
          this.swReg = reg;
        }).catch(() => null);
      }
      this._bindLifecycleEvents();
      if (this.enabled) {
        this.startWorker();
        this.requestWakeLock();
      }
      this.updateIndicatorUi();
    },

    async enableInteractive() {
      this.enabled = true;
      localStorage.setItem('autoorb_bg_enabled', 'true');
      if ('Notification' in global && Notification.permission === 'default') {
        try { await Notification.requestPermission(); } catch (_e) {}
      }
      this.startWorker();
      await this.requestWakeLock();
      this.updateIndicatorUi();
      this.notify(
        'AutoORB Background Mode Active',
        'Connection stays alive when locked & alerts fire on any trade/order action.',
        'autoorb-bg-on',
        false
      );
      showToast('Background mode & trade notifications enabled');
    },

    async toggleInteractive() {
      if (this.enabled && 'Notification' in global && Notification.permission === 'granted') {
        this.enabled = false;
        localStorage.setItem('autoorb_bg_enabled', 'false');
        this.stopWorker();
        this.releaseWakeLock();
        this.updateIndicatorUi();
        showToast('Background alerts paused', 'warn');
      } else {
        await this.enableInteractive();
      }
    },

    startWorker() {
      if (this.worker) return;
      try {
        const code = `
          let timer = null;
          self.onmessage = function(e) {
            if (e.data === 'start') {
              if (timer) clearInterval(timer);
              timer = setInterval(() => self.postMessage('tick'), 3500);
            } else if (e.data === 'stop') {
              if (timer) clearInterval(timer);
              timer = null;
            }
          };
        `;
        const blob = new Blob([code], { type: 'application/javascript' });
        this.worker = new Worker(URL.createObjectURL(blob));
        this.worker.onmessage = () => {
          if (this.enabled && typeof this.onTickCallback === 'function') {
            this.onTickCallback();
          }
        };
        this.worker.postMessage('start');
      } catch (_e) {}
    },

    stopWorker() {
      if (this.worker) {
        try {
          this.worker.postMessage('stop');
          this.worker.terminate();
        } catch (_e) {}
        this.worker = null;
      }
    },

    async requestWakeLock() {
      try {
        if (this.enabled && navigator.wakeLock && typeof navigator.wakeLock.request === 'function' && !this.wakeLock) {
          this.wakeLock = await navigator.wakeLock.request('screen');
          this.wakeLock.addEventListener('release', () => { this.wakeLock = null; });
        }
      } catch (_e) {}
    },

    releaseWakeLock() {
      if (this.wakeLock) {
        try { this.wakeLock.release(); } catch (_e) {}
        this.wakeLock = null;
      }
    },

    _bindLifecycleEvents() {
      if (this._bound) return;
      this._bound = true;
      this._lastResumeTs = 0;
      const resumeNow = () => {
        if (this.enabled) {
          this.startWorker();
          if (document.visibilityState === 'visible') this.requestWakeLock();
        }
        const now = Date.now();
        if (typeof this.onTickCallback === 'function' && (now - this._lastResumeTs) > 900) {
          this._lastResumeTs = now;
          this.onTickCallback();
        }
      };
      document.addEventListener('visibilitychange', resumeNow);
      global.addEventListener('focus', resumeNow);
      global.addEventListener('pageshow', resumeNow);
      global.addEventListener('online', resumeNow);
    },

    updateIndicatorUi() {
      const permOk = ('Notification' in global) ? Notification.permission === 'granted' : true;
      const active = this.enabled && permOk;
      ['btn-desk-bg-notify', 'btn-mob-bg-notify'].forEach((id) => {
        const el = document.getElementById(id);
        if (!el) return;
        el.className = active
          ? 'h-7 px-2.5 rounded-full bg-primary-container/20 text-profit font-label-caps text-[10px] font-bold flex items-center gap-1 cursor-pointer'
          : 'h-7 px-2.5 rounded-full bg-surface-container-high text-on-surface-variant font-label-caps text-[10px] font-bold flex items-center gap-1 cursor-pointer';
        const lbl = el.querySelector('.bg-notify-label');
        if (lbl) lbl.textContent = active ? 'BG LIVE' : 'ENABLE ALERTS';
      });
    },

    notify(title, body, tag = '', urgent = false) {
      if (!this.enabled) return;
      try {
        if ('Notification' in global && Notification.permission === 'granted') {
          if (navigator.serviceWorker && navigator.serviceWorker.controller) {
            navigator.serviceWorker.controller.postMessage({
              type: 'AUTOORB_NOTIFY',
              title,
              body,
              tag: tag || `autoorb-${Date.now()}`,
              urgent,
              url: global.location ? global.location.pathname : '/app'
            });
            return;
          }
          if (this.swReg && this.swReg.showNotification) {
            this.swReg.showNotification(title, {
              body,
              icon: '/static/icon-192.png',
              badge: '/static/icon-192.png',
              tag: tag || `autoorb-${Date.now()}`,
              renotify: true,
              requireInteraction: urgent
            });
            return;
          }
          new Notification(title, { body, icon: '/static/icon-192.png', tag: tag || undefined });
        }
      } catch (_e) {}
    },

    inspectSnapshot(snap) {
      if (!snap || typeof snap !== 'object') return;
      const prev = this.prevSnap;
      this.prevSnap = JSON.parse(JSON.stringify(snap));
      this.updateIndicatorUi();
      if (!prev) return;

      // 1. Detect new open position or position state change (Breakeven / Target-1 / Trailing)
      const prevPosMap = {};
      (prev.positions || []).forEach(p => { prevPosMap[p.trade_id || p.tradingsymbol || p.index_name] = p; });
      (snap.positions || []).forEach(p => {
        const key = p.trade_id || p.tradingsymbol || p.index_name;
        const old = prevPosMap[key];
        if (!old) {
          this.notify(
            `🟢 ENTRY: ${p.tradingsymbol || p.index_name}`,
            `${p.signal_type || ''} Qty ${p.remaining_qty || p.initial_qty} @ ₹${fmtNum(p.entry_avg_price)} | SL ₹${fmtNum(p.sl_trigger_price)}`,
            `entry-${key}`,
            true
          );
        } else if (old.state !== p.state || Number(old.sl_trigger_price) !== Number(p.sl_trigger_price)) {
          this.notify(
            `⚡ POSITION UPDATE: ${p.tradingsymbol || p.index_name}`,
            `State: ${p.state} | SL moved to ₹${fmtNum(p.sl_trigger_price)} | P&L ${fmtSignedINR(p.unrealized_pnl, 0)}`,
            `pos-${key}-${p.state}-${p.sl_trigger_price}`,
            false
          );
        }
      });

      // 2. Detect newly completed / closed trade
      const prevDoneIds = new Set(
        (prev.completed_trades || []).filter(t => t.mode !== 'BACKTEST').map(t => t.trade_id || `${t.date}_${t.tradingsymbol}_${t.exit_time}`)
      );
      (snap.completed_trades || []).filter(t => t.mode !== 'BACKTEST').forEach(t => {
        const tid = t.trade_id || `${t.date}_${t.tradingsymbol}_${t.exit_time}`;
        if (!prevDoneIds.has(tid)) {
          const net = Number(t.net_pnl ?? t.net ?? 0);
          this.notify(
            `${net >= 0 ? '✅ PROFIT' : '🛑 CLOSED'}: ${t.tradingsymbol || t.index_name} (${fmtSignedINR(net, 0)})`,
            `Exit @ ₹${fmtNum(t.exit_price)} (${t.exit_reason || 'CLOSED'}) | Today MTM: ${fmtSignedINR(snap.mtm_pnl, 0)}`,
            `exit-${tid}`,
            true
          );
        }
      });

      // 3. Detect ORB range locked
      const prevIdx = prev.indices || {};
      const curIdx = snap.indices || {};
      Object.keys(curIdx).forEach(k => {
        const cI = curIdx[k] || {};
        const pI = prevIdx[k] || {};
        if (cI.is_locked && !pI.is_locked) {
          this.notify(
            `🔒 ${k} ORB Locked`,
            `ORH: ${fmtNum(cI.orh)} | ORL: ${fmtNum(cI.orl)} (${fmtNum(cI.range_pct)}%) ${cI.no_trade_reason ? '• ' + cI.no_trade_reason : '• READY'}`,
            `orb-${k}-${snap.session_date || ''}`,
            false
          );
        }
      });

      // 4. Detect System Halt / Kill Switch
      if (snap.halted && !prev.halted) {
        this.notify(
          '🚨 SYSTEM HALTED / KILL SWITCH',
          snap.halt_reason || `Daily MTM: ${fmtSignedINR(snap.mtm_pnl, 0)}`,
          `halt-${Date.now()}`,
          true
        );
      }

      // 5. Detect Broker Auth Status Change
      if (snap.login_status && prev.login_status && snap.login_status !== prev.login_status) {
        this.notify(
          `🔑 Shoonya Session: ${snap.login_status}`,
          `Mode: ${snap.mode || 'LIVE'} | Account connected`,
          `auth-${snap.login_status}`,
          false
        );
      }
    }
  };

  global.AutoORB = {
    DEFAULT_ANDROID_API_BASE,
    isPlaceholderUrl,
    normalizeServerUrl,
    probeHealth,
    autoConnectNativeBackend,
    getDefaultApiBase,
    getPresetUrls,
    isNativeCapacitor,
    getApiBase,
    setApiBase,
    getToken,
    setToken,
    getCachedUser,
    setCachedUser,
    getCachedSnapshot,
    setCachedSnapshot,
    getTheme,
    setTheme,
    toggleTheme,
    bg,
    state,
    showGlobalLoader,
    hideGlobalLoader,
    setButtonLoading,
    request,
    postJson,
    putJson,
    fmtNum,
    fmtINR,
    fmtSignedINR,
    escapeHtml,
    buildSparklineSvg,
    buildEquityCurveSvg,
    showToast,
    normalizeLogEntry,
    classifyLogLine,
    renderLogRowHtml,
    formatLogsForCopy,
    api: {
      getStatus: () => request('/api/status', { silent: true, timeoutMs: 15000 }),
      refreshDashboard: () => postJson('/api/dashboard/refresh'),
      getLogs: (limit = 150) => request(`/api/logs?limit=${limit}`, { silent: true, timeoutMs: 15000 }),
      getBacktestTrades: () => request('/api/backtest/trades'),
      runBacktest: (payload = {}) => postJson('/api/backtest/run', payload),
      getPublicConfig: () => request('/api/config/public'),
      health: () => request('/health'),
      toggleMode: () => postJson('/api/toggle-mode'),
      killSwitch: () => postJson('/api/kill-switch'),
      oauthLogin: () => postJson('/api/oauth-login'),
      refreshBroker: () => postJson('/api/broker/refresh'),
      syncBackupIp: (ip = '') => postJson('/api/broker/sync-backup-ip', { ip }),
      connectBrokerLegacy: (payload) => postJson('/api/broker/connect', payload),
      brokerFunds: (amount, action) => postJson('/api/broker/funds', { amount, action }),
      placeManualOrder: (payload) => postJson('/api/broker/order', payload),
      setOrbAnchor: (start_time, minutes) => postJson('/api/settings/orb-anchor', { start_time, minutes }),
      setOrbWindow: (minutes) => postJson('/api/settings/orb-window', { minutes }),
      setEntryCutoff: (cutoff_time) => postJson('/api/settings/entry-cutoff', { cutoff_time }),
      getStrategyConfig: () => request('/api/settings/strategy'),
      setStrategyConfig: (updates) => postJson('/api/settings/strategy', updates),
      setLots: (index_name, lots) => postJson('/api/settings/lots', { index_name, lots }),
      setProductType: (index_name, product_type) => postJson('/api/settings/product-type', { index_name, product_type }),
      autoTrigger: (index_name, signal_type = 'AUTO') => postJson('/api/strategy/auto-trigger', { index_name, signal_type }),
      exitPosition: (index_name) => postJson('/api/positions/exit', { index_name }),
      modifyPositionSl: (index_name, sl_trigger_price) => postJson('/api/positions/modify-sl', { index_name, sl_trigger_price }),
      resetTrades: () => postJson('/api/trades/reset'),
      setMaxDailyLoss: (amount) => postJson('/api/settings/max-daily-loss', { amount }),
      setEnabledIndices: (nifty, banknifty) => postJson('/api/settings/enabled-indices', { nifty, banknifty }),
      resetRiskHalt: (reset_type = 'all') => postJson('/api/risk/reset-halt', { reset_type }),
      controlMilestone: (milestone = 'all', action = 'restart') => postJson('/api/schedule/milestone', { milestone, action }),
      // Multi-user Auth & Config v1
      register: (email, password, name) => postJson('/api/v1/auth/register', { email, password, name }),
      login: (email, password) => postJson('/api/v1/auth/login', { email, password }),
      googleAuth: (payload) => postJson('/api/v1/auth/google', payload),
      facebookAuth: (payload) => postJson('/api/v1/auth/facebook', payload),
      firebaseAuth: (id_token, provider = 'firebase') => postJson('/api/v1/auth/firebase', { id_token, provider }),
      sendPhoneOtp: (phone) => postJson('/api/v1/auth/phone/send-otp', { phone }),
      verifyPhoneOtp: (phone, otp, name) => postJson('/api/v1/auth/phone/verify-otp', { phone, otp, name }),
      getMe: () => request('/api/v1/auth/me'),
      logout: () => postJson('/api/v1/auth/logout', {}),
      connectBrokerV1: (payload) => postJson('/api/v1/broker/connect', payload),
      toggleTradingV1: (enabled) => postJson('/api/v1/broker/toggle-trading', { enabled }),
      disconnectBrokerV1: () => postJson('/api/v1/broker/disconnect', {}),
      getRiskV1: () => request('/api/v1/risk/settings'),
      updateRiskV1: (payload) => putJson('/api/v1/risk/settings', payload),
      getTradesV1: (limit = 50) => request(`/api/v1/trades/my-trades?limit=${limit}`),
      getTradeStatsV1: () => request('/api/v1/trades/stats'),
      getTradesLiveQueryV1: () => postJson('/api/v1/trades/live-query', {}),
      recordTradeV1: (payload) => postJson('/api/v1/trades/record', payload),
      neonAuthStatus: () => request('/api/v1/auth/neon/status'),
      neonAuth: (payload) => postJson('/api/v1/auth/neon', payload)
    }
  };
})(window);
