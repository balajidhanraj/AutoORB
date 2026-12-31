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
          sans: ['var(--font-ui)', 'sans-serif'],
          headline: ['var(--font-display)', 'sans-serif'],
          display: ['var(--font-display)', 'sans-serif'],
          'display-lg': ['var(--font-display)', 'sans-serif'],
          'display-lg-mobile': ['var(--font-display)', 'sans-serif'],
          'headline-md': ['var(--font-display)', 'sans-serif'],
          body: ['var(--font-ui)', 'sans-serif'],
          'body-md': ['var(--font-ui)', 'sans-serif'],
          'body-sm': ['var(--font-ui)', 'sans-serif'],
          'title-sm': ['var(--font-ui)', 'sans-serif'],
          label: ['var(--font-mono)', 'monospace'],
          'label-caps': ['var(--font-mono)', 'monospace'],
          'data-mono-lg': ['var(--font-mono)', 'monospace'],
          'data-mono-md': ['var(--font-mono)', 'monospace'],
          'data-mono-sm': ['var(--font-mono)', 'monospace']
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

  const ACCENT_THEMES = [
    { id: 'emerald', label: 'Emerald', swatch: '#10B981' },
    { id: 'cyan', label: 'Cyan', swatch: '#06B6D4' },
    { id: 'indigo', label: 'Indigo', swatch: '#6366F1' },
    { id: 'amber', label: 'Amber Gold', swatch: '#F59E0B' }
  ];

  const FONT_THEMES = [
    { id: 'inter', label: 'Inter (Default)', group: 'Sans-Serif', family: "'Inter', sans-serif", ui: "'Inter', -apple-system, BlinkMacSystemFont, sans-serif", display: "'Space Grotesk', 'Inter', sans-serif", mono: "'JetBrains Mono', monospace" },
    { id: 'josefin', label: 'Josefin Sans', group: 'Sans-Serif', family: "'Josefin Sans', sans-serif", ui: "'Josefin Sans', sans-serif", display: "'Josefin Sans', sans-serif", mono: "'Josefin Sans', sans-serif" },
    { id: 'poppins', label: 'Poppins', group: 'Sans-Serif', family: "'Poppins', sans-serif", ui: "'Poppins', sans-serif", display: "'Poppins', sans-serif", mono: "'Poppins', sans-serif" },
    { id: 'jakarta', label: 'Plus Jakarta Sans', group: 'Sans-Serif', family: "'Plus Jakarta Sans', sans-serif", ui: "'Plus Jakarta Sans', sans-serif", display: "'Plus Jakarta Sans', sans-serif", mono: "'Plus Jakarta Sans', sans-serif" },
    { id: 'outfit', label: 'Outfit', group: 'Sans-Serif', family: "'Outfit', sans-serif", ui: "'Outfit', sans-serif", display: "'Outfit', sans-serif", mono: "'Outfit', sans-serif" },
    { id: 'caveat', label: 'Caveat (Script)', group: 'Scripting', family: "'Caveat', cursive", ui: "'Caveat', cursive", display: "'Caveat', cursive", mono: "'Caveat', cursive" },
    { id: 'dancing', label: 'Dancing Script', group: 'Scripting', family: "'Dancing Script', cursive", ui: "'Dancing Script', cursive", display: "'Dancing Script', cursive", mono: "'Dancing Script', cursive" },
    { id: 'pacifico', label: 'Pacifico (Brush)', group: 'Scripting', family: "'Pacifico', cursive", ui: "'Pacifico', cursive", display: "'Pacifico', cursive", mono: "'Pacifico', cursive" }
  ];

  function getFont() {
    const saved = localStorage.getItem('autoorb_font') || 'inter';
    return FONT_THEMES.some(f => f.id === saved) ? saved : 'inter';
  }

  function setFont(fontId) {
    const picked = FONT_THEMES.find(f => f.id === fontId) || FONT_THEMES[0];
    localStorage.setItem('autoorb_font', picked.id);
    if (typeof document !== 'undefined') {
      const root = document.documentElement;
      root.setAttribute('data-font', picked.id);
      root.style.setProperty('--font-ui', picked.ui);
      root.style.setProperty('--font-display', picked.display);
      root.style.setProperty('--font-mono', picked.mono);
    }
    return picked.id;
  }

  function getAccent() {
    const saved = localStorage.getItem('autoorb_accent') || 'emerald';
    return ACCENT_THEMES.some(a => a.id === saved) ? saved : 'emerald';
  }

  function setAccent(accentId) {
    const next = ACCENT_THEMES.some(a => a.id === accentId) ? accentId : 'emerald';
    localStorage.setItem('autoorb_accent', next);
    if (typeof document !== 'undefined') {
      document.documentElement.setAttribute('data-accent', next);
    }
    return next;
  }

  function getTheme() {
    return localStorage.getItem('autoorb_theme') || 'light';
  }

  function setTheme(themeName) {
    const next = themeName === 'dark' ? 'dark' : 'light';
    localStorage.setItem('autoorb_theme', next);
    if (typeof document !== 'undefined') {
      if (next === 'light') {
        document.documentElement.setAttribute('data-theme', 'light');
        document.documentElement.classList.remove('dark');
      } else {
        document.documentElement.removeAttribute('data-theme');
        document.documentElement.classList.add('dark');
      }
      document.documentElement.setAttribute('data-accent', getAccent());
      const metaTheme = document.querySelector('meta[name="theme-color"]');
      if (metaTheme) metaTheme.setAttribute('content', next === 'light' ? '#ECEFF4' : '#0E121C');
    }
    return next;
  }

  function toggleTheme() {
    return setTheme(getTheme() === 'dark' ? 'light' : 'dark');
  }

  function icon(name, cls = 'w-4 h-4 shrink-0') {
    const paths = {
      desk: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/>',
      positions: '<path d="M12 2 2 7l10 5 10-5-10-5Z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
      backtest: '<path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/>',
      settings: '<line x1="4" x2="20" y1="21" y2="21"/><line x1="4" x2="20" y1="14" y2="14"/><line x1="4" x2="20" y1="7" y2="7"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="14" r="2"/><circle cx="11" cy="21" r="2"/>',
      wallet: '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
      shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
      calendar: '<rect width="18" height="18" x="3" y="4" rx="2" ry="2"/><line x1="16" x2="16" y1="2" y2="6"/><line x1="8" x2="8" y1="2" y2="6"/><line x1="3" x2="21" y1="10" y2="10"/>',
      power: '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" x2="12" y1="2" y2="12"/>',
      sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
      moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
      trending: '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
      refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
      clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
      gauge: '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
      bolt: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
      check: '<polyline points="20 6 9 17 4 12"/>',
      copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
      activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
      terminal: '<polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/>',
      palette: '<circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/>'
    };
    return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.activity}</svg>`;
  }

  function renderThemePalettePicker(containerOrId, onChange, opts = {}) {
    const el = typeof containerOrId === 'string' ? document.getElementById(containerOrId) : containerOrId;
    if (!el) return;
    const mode = getTheme();
    const curAccent = getAccent();
    const curFont = getFont();
    const inline = Boolean(opts && opts.inline);
    const hideModeBtn = Boolean(opts && opts.hideModeBtn);
    const activeFontObj = FONT_THEMES.find(f => f.id === curFont) || FONT_THEMES[0];
    const sansOpts = FONT_THEMES.filter(f => f.group === 'Sans-Serif').map(f => `<option value="${f.id}" ${f.id === curFont ? 'selected' : ''}>${f.label}</option>`).join('');
    const scriptOpts = FONT_THEMES.filter(f => f.group === 'Scripting').map(f => `<option value="${f.id}" ${f.id === curFont ? 'selected' : ''}>${f.label}</option>`).join('');

    const modeBtnHtml = hideModeBtn ? '' : `<button type="button" data-v2-mode-btn class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full clay-pill text-on-surface text-[11px] font-semibold cursor-pointer whitespace-nowrap" title="Switch Dark / Light mode">
          ${icon(mode === 'dark' ? 'sun' : 'moon', 'w-3.5 h-3.5 text-amber-tactical')}
          <span>${mode === 'dark' ? 'Light' : 'Dark'}</span>
        </button>`;
    const swatchesHtml = `<div class="inline-flex items-center gap-1.5 shrink-0">
          ${ACCENT_THEMES.map(a => `<button type="button" data-v2-accent="${a.id}" class="v2-swatch ${a.id === curAccent ? 'is-active' : ''}" style="background:${a.swatch}" title="${a.label} Theme"></button>`).join('')}
        </div>`;
    const fontSelectHtml = `<div class="${inline ? 'inline-flex items-center gap-1 shrink-0' : 'flex items-center gap-1.5 pt-1'}">
      <span class="font-label-caps text-[9.5px] text-on-surface-variant shrink-0" title="UI Typography &amp; Scripting Font">Aa</span>
      <select data-v2-font-select class="v2-font-select ${inline ? 'max-w-[116px]' : 'w-full min-w-0 flex-1'}" style="font-family:${activeFontObj.family}" title="Select UI / Scripting Font">
        <optgroup label="Sans-Serif">${sansOpts}</optgroup>
        <optgroup label="Scripting &amp; Cursive">${scriptOpts}</optgroup>
      </select>
    </div>`;

    if (inline) {
      el.innerHTML = `<div class="inline-flex items-center gap-2 whitespace-nowrap h-8">${modeBtnHtml}${swatchesHtml}${fontSelectHtml}</div>`;
    } else {
      el.innerHTML = `<div class="space-y-1.5"><div class="flex items-center justify-between gap-2">${modeBtnHtml}${swatchesHtml}</div>${fontSelectHtml}</div>`;
    }
    const mBtn = el.querySelector('[data-v2-mode-btn]');
    if (mBtn) {
      mBtn.onclick = () => {
        const next = toggleTheme();
        renderThemePalettePicker(el, onChange, opts);
        if (typeof onChange === 'function') onChange({ theme: next, accent: getAccent(), font: getFont() });
      };
    }
    el.querySelectorAll('[data-v2-accent]').forEach(btn => {
      btn.onclick = () => {
        const next = setAccent(btn.getAttribute('data-v2-accent'));
        renderThemePalettePicker(el, onChange, opts);
        if (typeof onChange === 'function') onChange({ theme: getTheme(), accent: next, font: getFont() });
      };
    });
    const fSel = el.querySelector('[data-v2-font-select]');
    if (fSel) {
      fSel.onchange = () => {
        const next = setFont(fSel.value);
        renderThemePalettePicker(el, onChange, opts);
        if (typeof onChange === 'function') onChange({ theme: getTheme(), accent: getAccent(), font: next });
      };
    }
  }

  if (typeof document !== 'undefined') {
    setTheme(getTheme());
    setAccent(getAccent());
    setFont(getFont());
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
      let fallbackText = '';
      if (!loadingText) {
        const clone = btn.cloneNode(true);
        clone.querySelectorAll('.material-symbols-outlined, svg').forEach((n) => n.remove());
        fallbackText = (clone.textContent || '').replace(/\s+/g, ' ').trim();
      }
      const rawText = (loadingText || fallbackText).replace(/\s+/g, ' ').trim();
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
    if (p.includes('/backtest/run')) return { pill: 'FETCHING FINVASIA & BACKTESTING...', btn: 'RUNNING...' };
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

  function postJson(path, bodyObj, opts) {
    return request(
      path,
      Object.assign(
        {
          method: 'POST',
          body: JSON.stringify(bodyObj || {})
        },
        opts || {}
      )
    );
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

  function renderInteractiveEquityCurve(containerOrId, trades, opts = {}) {
    const el = typeof containerOrId === 'string' ? document.getElementById(containerOrId) : containerOrId;
    if (!el) return;
    const heightPx = Number(opts.height || 185);
    const list = Array.isArray(trades) ? trades : [];
    const byDate = new Map();
    list.forEach((t) => {
      const d = String(t.date || t.entry_date || '').slice(0, 10) || 'Session';
      const net = Number(t.net ?? t.net_pnl ?? t.pnl ?? 0);
      const cur = byDate.get(d) || { date: d, dayPnl: 0, count: 0, weekday: t.weekday || '' };
      cur.dayPnl += net;
      cur.count += 1;
      byDate.set(d, cur);
    });
    const days = Array.from(byDate.values()).sort((a, b) => a.date.localeCompare(b.date));
    const series = [];
    let cum = 0;
    if (days.length > 0) {
      series.push({ date: 'Start', weekday: '', dayPnl: 0, cum: 0, count: 0 });
      days.forEach((d) => {
        cum = Math.round((cum + d.dayPnl) * 100) / 100;
        series.push({ date: d.date, weekday: d.weekday, dayPnl: Math.round(d.dayPnl * 100) / 100, cum, count: d.count });
      });
    } else {
      series.push({ date: 'Start', weekday: '', dayPnl: 0, cum: 0, count: 0 });
      series.push({ date: 'Now', weekday: '', dayPnl: 0, cum: 0, count: 0 });
    }

    const w = 720;
    const h = 180;
    const padX = 10;
    const padY = 16;
    const vals = series.map(p => p.cum);
    const min = Math.min(0, ...vals);
    const max = Math.max(0, ...vals);
    const span = (max - min) || 1;
    const coords = series.map((p, i) => {
      const x = padX + (i / Math.max(1, series.length - 1)) * (w - padX * 2);
      const y = (h - padY) - ((p.cum - min) / span) * (h - padY * 2);
      return { x, y, ...p };
    });
    const gradId = `v2EqGrad_${Math.random().toString(36).slice(2, 8)}`;
    const lineColor = series[series.length - 1].cum >= 0 ? 'var(--v2-accent, #10B981)' : 'var(--c-loss, #F05252)';
    const zeroY = (h - padY) - ((0 - min) / span) * (h - padY * 2);
    const poly = coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
    const area = `M${coords[0].x.toFixed(1)},${(h - padY).toFixed(1)} L${coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' L')} L${coords[coords.length - 1].x.toFixed(1)},${(h - padY).toFixed(1)} Z`;
    const last = coords[coords.length - 1];

    const shId = `clayEqSh_${Math.random().toString(36).slice(2, 8)}`;
    el.innerHTML = `<div class="v2-eq-wrap" style="height:${heightPx}px">
      <svg class="block w-full h-full" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" fill="none">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${lineColor}" stop-opacity="0.30"/>
            <stop offset="100%" stop-color="${lineColor}" stop-opacity="0.0"/>
          </linearGradient>
          <filter id="${shId}" x="-5%" y="-10%" width="110%" height="145%">
            <feDropShadow dx="0" dy="6" stdDeviation="4" flood-color="${lineColor}" flood-opacity="0.35"/>
          </filter>
        </defs>
        <line x1="${padX}" y1="${zeroY.toFixed(1)}" x2="${w - padX}" y2="${zeroY.toFixed(1)}" stroke="rgba(148,163,184,0.28)" stroke-dasharray="4 4" stroke-width="1"/>
        <path d="${area}" fill="url(#${gradId})"/>
        <g filter="url(#${shId})">
          <polyline points="${poly}" stroke="${lineColor}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
        <polyline points="${poly}" stroke="rgba(255,255,255,0.45)" stroke-width="1" stroke-linecap="round" stroke-linejoin="round" transform="translate(0,-1)"/>
        <line data-eq-xhair x1="0" y1="${padY}" x2="0" y2="${h - padY}" stroke="rgba(148,163,184,0.55)" stroke-dasharray="3 3" stroke-width="1.2" style="display:none"/>
        <circle data-eq-dot cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="5" fill="${lineColor}" stroke="#FFFFFF" stroke-width="2.5"/>
      </svg>
      <div data-eq-tip class="v2-eq-tooltip"></div>
    </div>`;

    const wrap = el.querySelector('.v2-eq-wrap');
    const svg = wrap && wrap.querySelector('svg');
    const xhair = wrap && wrap.querySelector('[data-eq-xhair]');
    const dot = wrap && wrap.querySelector('[data-eq-dot]');
    const tip = wrap && wrap.querySelector('[data-eq-tip]');
    if (!wrap || !svg || !xhair || !dot || !tip) return;

    const showAt = (clientX) => {
      const rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      const rel = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      const idx = Math.round(rel * (coords.length - 1));
      const pt = coords[idx];
      if (!pt) return;
      xhair.setAttribute('x1', pt.x.toFixed(1));
      xhair.setAttribute('x2', pt.x.toFixed(1));
      xhair.style.display = '';
      dot.setAttribute('cx', pt.x.toFixed(1));
      dot.setAttribute('cy', pt.y.toFixed(1));
      const wdTxt = pt.weekday ? ` (${pt.weekday})` : '';
      const cumCls = pt.cum >= 0 ? 'text-profit' : 'text-loss';
      const dayCls = pt.dayPnl >= 0 ? 'text-profit' : 'text-loss';
      tip.innerHTML = `<div class="text-on-surface-variant text-[10px] font-bold">${escapeHtml(pt.date)}${escapeHtml(wdTxt)}</div>
        <div class="font-bold text-[12px] ${cumCls}">Equity: ${fmtSignedINR(pt.cum, 0)}</div>
        ${pt.count > 0 ? `<div class="text-[10.5px] ${dayCls}">Day P&amp;L: ${fmtSignedINR(pt.dayPnl, 0)} &bull; ${pt.count}T</div>` : ''}`;
      tip.style.display = 'block';
      const tipW = tip.offsetWidth || 160;
      const leftPx = rel * rect.width;
      const clamped = leftPx + tipW + 14 > rect.width ? Math.max(4, leftPx - tipW - 12) : Math.min(rect.width - tipW - 4, leftPx + 12);
      tip.style.left = `${clamped.toFixed(0)}px`;
    };

    const hide = () => {
      xhair.style.display = 'none';
      dot.setAttribute('cx', last.x.toFixed(1));
      dot.setAttribute('cy', last.y.toFixed(1));
      tip.style.display = 'none';
    };

    wrap.addEventListener('mousemove', (ev) => showAt(ev.clientX));
    wrap.addEventListener('mouseleave', hide);
    wrap.addEventListener('touchmove', (ev) => {
      if (ev.touches && ev.touches[0]) showAt(ev.touches[0].clientX);
    }, { passive: true });
    wrap.addEventListener('touchend', hide);
  }

  function patchHtml(elOrId, html) {
    const el = typeof elOrId === 'string'
      ? (typeof document !== 'undefined' ? document.getElementById(elOrId) : null)
      : elOrId;
    if (!el) return false;
    const next = String(html == null ? '' : html);
    if (el.__lastHtml === next) return false;
    el.__lastHtml = next;
    el.innerHTML = next;
    return true;
  }

  function renderIntradayMtmChart(containerOrId, points, opts = {}) {
    const el = typeof containerOrId === 'string' ? document.getElementById(containerOrId) : containerOrId;
    if (!el) return;
    const heightPx = Number(opts.height || 92);
    const zenMode = (typeof zen !== 'undefined' && zen.getMode) ? zen.getMode() : '1LOT';
    if (zenMode === 'HIDE') {
      const hideHtml = `<div class="v2-eq-wrap flex items-center justify-center rounded-xl bg-surface-container-low/60 border border-outline-variant/25 px-3 text-center" style="height:${heightPx}px">
        <div class="font-data-mono-sm text-[11px] text-on-surface-variant">
          <span class="font-bold v2-accent-text">ZEN HIDE ACTIVE</span> &bull; Live &rupee; curve masked &mdash; Strategy &amp; Supertrend running normally
        </div>
      </div>`;
      el.__mtmSig = `HIDE:${heightPx}`;
      patchHtml(el, hideHtml);
      return;
    }
    const list = (Array.isArray(points) && points.length >= 2)
      ? points
      : [{ time: '09:15', mtm: 0 }, { time: 'Now', mtm: Number((points && points[0] && points[0].mtm) || 0) }];
    const spatial3d = Boolean(opts.spatial3d);
    const mtmSig = JSON.stringify([zenMode, heightPx, spatial3d, list]);
    if (el.__mtmSig === mtmSig && el.children.length > 0) {
      return;
    }
    el.__mtmSig = mtmSig;
    const w = 480;
    const h = 96;
    const padX = 6;
    const padY = 10;
    const vals = list.map(p => Number(p.mtm || 0));
    const min = Math.min(0, ...vals);
    const max = Math.max(0, ...vals);
    const span = (max - min) || 1;
    const coords = list.map((p, i) => ({
      x: padX + (i / Math.max(1, list.length - 1)) * (w - padX * 2),
      y: (h - padY) - ((Number(p.mtm || 0) - min) / span) * (h - padY * 2),
      time: String(p.time || ''),
      mtm: Number(p.mtm || 0)
    }));
    const last = coords[coords.length - 1];
    const stroke = last.mtm >= 0 ? 'var(--v2-accent, #10B981)' : 'var(--c-loss, #F05252)';
    const safeId = String(el.id || 'mtm').replace(/[^a-zA-Z0-9_-]/g, '');
    const gid = `v2Mtm_${safeId}`;
    const zeroY = (h - padY) - ((0 - min) / span) * (h - padY * 2);
    const poly = coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
    const area = `M${coords[0].x.toFixed(1)},${(h - padY).toFixed(1)} L${coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' L')} L${last.x.toFixed(1)},${(h - padY).toFixed(1)} Z`;

    const shId = `clayMtmSh_${safeId}`;
    let perspGrid = '';
    let liveCallout = '';
    let endpointHalo = `<circle data-mtm-dot cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="4.8" fill="${stroke}" stroke="#FFFFFF" stroke-width="2.4"/>`;
    if (spatial3d) {
      const floorY = h - 4;
      perspGrid = `<g opacity="0.28">
        <line x1="26" y1="${(padY + 14).toFixed(1)}" x2="${w - 26}" y2="${(padY + 14).toFixed(1)}" stroke="rgba(148,163,184,0.45)" stroke-width="0.7"/>
        <line x1="16" y1="${(padY + 34).toFixed(1)}" x2="${w - 16}" y2="${(padY + 34).toFixed(1)}" stroke="rgba(148,163,184,0.52)" stroke-width="0.8"/>
        <line x1="6" y1="${(padY + 56).toFixed(1)}" x2="${w - 6}" y2="${(padY + 56).toFixed(1)}" stroke="rgba(148,163,184,0.60)" stroke-width="0.9"/>
        <line x1="90" y1="${(padY + 10).toFixed(1)}" x2="22" y2="${floorY}" stroke="rgba(148,163,184,0.34)" stroke-width="0.7"/>
        <line x1="${(w / 2).toFixed(1)}" y1="${(padY + 10).toFixed(1)}" x2="${(w / 2).toFixed(1)}" y2="${floorY}" stroke="rgba(148,163,184,0.38)" stroke-width="0.7"/>
        <line x1="${w - 90}" y1="${(padY + 10).toFixed(1)}" x2="${w - 22}" y2="${floorY}" stroke="rgba(148,163,184,0.34)" stroke-width="0.7"/>
        <line x1="${last.x.toFixed(1)}" y1="${last.y.toFixed(1)}" x2="${last.x.toFixed(1)}" y2="${(h - padY).toFixed(1)}" stroke="${stroke}" stroke-dasharray="3 3" stroke-width="1" opacity="0.65"/>
      </g>`;
      const tagTxt = `${fmtSignedINR(last.mtm, 0)}${zenMode === '1LOT' ? ' · 1L' : ''}`;
      const tagW = Math.max(76, tagTxt.length * 6.8 + 14);
      const tagX = Math.max(8, Math.min(w - tagW - 6, last.x - tagW + 6));
      const tagY = Math.max(3, last.y - 24);
      liveCallout = `<g>
        <rect x="${tagX.toFixed(1)}" y="${tagY.toFixed(1)}" width="${tagW.toFixed(1)}" height="17" rx="8.5" fill="rgba(6,16,28,0.82)" stroke="${stroke}" stroke-width="1"/>
        <text x="${(tagX + tagW / 2).toFixed(1)}" y="${(tagY + 11.8).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" font-family="JetBrains Mono, monospace" fill="#F8FAFC">${escapeHtml(tagTxt)}</text>
      </g>`;
      endpointHalo = `<circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="9" fill="${stroke}" opacity="0.28"/>
        <circle data-mtm-dot cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="4.8" fill="${stroke}" stroke="#FFFFFF" stroke-width="2.2"/>`;
    }
    el.innerHTML = `<div class="v2-eq-wrap" style="height:${heightPx}px">
      <svg class="block w-full h-full" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" fill="none">
        <defs>
          <linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${stroke}" stop-opacity="${spatial3d ? '0.46' : '0.28'}"/>
            <stop offset="65%" stop-color="${stroke}" stop-opacity="${spatial3d ? '0.14' : '0.06'}"/>
            <stop offset="100%" stop-color="${stroke}" stop-opacity="0.0"/>
          </linearGradient>
          <filter id="${shId}" x="-5%" y="-15%" width="110%" height="160%">
            <feDropShadow dx="0" dy="6" stdDeviation="4" flood-color="${stroke}" flood-opacity="${spatial3d ? '0.52' : '0.38'}"/>
          </filter>
        </defs>
        ${perspGrid}
        <line x1="${padX}" y1="${zeroY.toFixed(1)}" x2="${w - padX}" y2="${zeroY.toFixed(1)}" stroke="rgba(148,163,184,0.24)" stroke-dasharray="3 3" stroke-width="1"/>
        <path d="${area}" fill="url(#${gid})"/>
        <g filter="url(#${shId})">
          <polyline points="${poly}" stroke="${stroke}" stroke-width="${spatial3d ? '3.6' : '3.4'}" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
        <polyline points="${poly}" stroke="rgba(255,255,255,0.55)" stroke-width="1" stroke-linecap="round" stroke-linejoin="round" transform="translate(0,-1)"/>
        ${endpointHalo}
        ${liveCallout}
      </svg>
      <div data-mtm-tip class="v2-eq-tooltip"></div>
    </div>`;

    const wrap = el.querySelector('.v2-eq-wrap');
    const svg = wrap && wrap.querySelector('svg');
    const dot = wrap && wrap.querySelector('[data-mtm-dot]');
    const tip = wrap && wrap.querySelector('[data-mtm-tip]');
    if (!wrap || !svg || !dot || !tip) return;
    wrap.addEventListener('mousemove', (ev) => {
      const rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      const rel = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const pt = coords[Math.round(rel * (coords.length - 1))];
      if (!pt) return;
      dot.setAttribute('cx', pt.x.toFixed(1));
      dot.setAttribute('cy', pt.y.toFixed(1));
      tip.innerHTML = `<div class="text-[10px] text-on-surface-variant">${escapeHtml(pt.time)} IST</div><div class="font-bold ${pt.mtm >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(pt.mtm, 0)}${zenMode === '1LOT' ? ' (1L)' : ''}</div>`;
      tip.style.display = 'block';
      const tipW = tip.offsetWidth || 105;
      const lx = rel * rect.width;
      tip.style.left = `${(lx + tipW + 10 > rect.width ? Math.max(2, lx - tipW - 8) : lx + 8).toFixed(0)}px`;
    });
    wrap.addEventListener('mouseleave', () => {
      dot.setAttribute('cx', last.x.toFixed(1));
      dot.setAttribute('cy', last.y.toFixed(1));
      tip.style.display = 'none';
    });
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

      // 6. Detect Newly Raised Live Execution Alerts
      const prevAlertKeys = new Set((prev.execution_alerts || []).map(a => a && a.key).filter(Boolean));
      (snap.execution_alerts || []).forEach(al => {
        if (al && al.key && !prevAlertKeys.has(al.key)) {
          this.notify(
            `🚨 ${al.title || 'LIVE EXECUTION ALERT'}`,
            `${al.detail || ''}${al.action ? ' | Action: ' + al.action : ''}`,
            `exec-alert-${al.key}`,
            true
          );
        }
      });
    }
  };

  function computeBacktestInsights(trades, capital = 100000) {
    const effCap = Math.max(1, Number(capital) || 100000);
    const ordered = (trades || []).slice().sort((a, b) => {
      const ka = `${a.date || ''} ${a.in_t || a.entry_time || ''}`;
      const kb = `${b.date || ''} ${b.in_t || b.entry_time || ''}`;
      return ka.localeCompare(kb);
    });
    const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    const makeBucket = (name) => ({ name, hits: 0, misses: 0, gross_profit: 0, gross_loss: 0, net_pnl: 0 });
    const pushBucket = (b, net) => {
      if (net > 0) { b.hits += 1; b.gross_profit += net; }
      else if (net < 0) { b.misses += 1; b.gross_loss += Math.abs(net); }
      b.net_pnl += net;
    };

    let wins = 0, losses = 0, breakeven = 0;
    let grossProfit = 0, grossLoss = 0, netTotal = 0;
    let maxProfit = 0, maxLoss = 0;
    let curW = 0, winStreak = 0, curL = 0, lossStreak = 0;
    let cumTrade = 0, peakTrade = 0, maxDd = 0;

    const dailyMap = {};
    const yearMap = {};
    const monthRaw = {};
    const instMap = {};
    const typeMap = {};
    const dowMap = {};
    const reasonMap = {};

    ordered.forEach((tr) => {
      const net = Number(tr.net ?? tr.net_pnl ?? tr.pnl ?? 0) || 0;
      netTotal += net;
      cumTrade += net;
      if (cumTrade > peakTrade) peakTrade = cumTrade;
      maxDd = Math.max(maxDd, peakTrade - cumTrade);

      if (net > 0) {
        wins += 1;
        grossProfit += net;
        maxProfit = Math.max(maxProfit, net);
        curW += 1;
        winStreak = Math.max(winStreak, curW);
        curL = 0;
      } else if (net < 0) {
        losses += 1;
        const absL = Math.abs(net);
        grossLoss += absL;
        maxLoss = Math.max(maxLoss, absL);
        curL += 1;
        lossStreak = Math.max(lossStreak, curL);
        curW = 0;
      } else {
        breakeven += 1;
        curW = 0;
        curL = 0;
      }

      const dStr = String(tr.date || '');
      if (dStr) {
        dailyMap[dStr] = (dailyMap[dStr] || 0) + net;
      }
      if (dStr.length >= 7) {
        const yr = dStr.slice(0, 4);
        const mo = Number(dStr.slice(5, 7));
        if (!yearMap[yr]) yearMap[yr] = makeBucket(yr);
        pushBucket(yearMap[yr], net);
        const mk = `${yr}-${mo}`;
        if (!monthRaw[mk]) monthRaw[mk] = { net: 0, trades: 0, wins: 0, losses: 0 };
        monthRaw[mk].net += net;
        monthRaw[mk].trades += 1;
        if (net > 0) monthRaw[mk].wins += 1;
        else if (net < 0) monthRaw[mk].losses += 1;

        const dt = new Date(`${dStr}T12:00:00Z`);
        if (!Number.isNaN(dt.getTime())) {
          const jsDay = dt.getUTCDay();
          const dowName = weekdays[(jsDay + 6) % 7];
          if (!dowMap[dowName]) dowMap[dowName] = makeBucket(dowName);
          pushBucket(dowMap[dowName], net);
        }
      }

      const idx = String(tr.idx || tr.index_name || 'OTHER').toUpperCase();
      if (!instMap[idx]) instMap[idx] = makeBucket(idx);
      pushBucket(instMap[idx], net);

      const side = String(tr.side || tr.signal_type || '').toUpperCase();
      const sideLabel = side === 'CE' ? 'Call Option Long' : (side === 'PE' ? 'Put Option Long' : (side || 'Other'));
      if (!typeMap[sideLabel]) typeMap[sideLabel] = makeBucket(sideLabel);
      pushBucket(typeMap[sideLabel], net);

      const rsn = String(tr.reason || tr.exit_reason || 'OTHER');
      if (!reasonMap[rsn]) reasonMap[rsn] = makeBucket(rsn);
      pushBucket(reasonMap[rsn], net);
    });

    let cumDay = 0, peakDay = 0, curUw = 0, drawdownDays = 0;
    const equityCurve = Object.keys(dailyMap).sort().map((dStr) => {
      const p = dailyMap[dStr];
      cumDay += p;
      if (cumDay >= peakDay) {
        peakDay = cumDay;
        curUw = 0;
      } else {
        curUw += 1;
        drawdownDays = Math.max(drawdownDays, curUw);
      }
      const dd = Math.max(0, peakDay - cumDay);
      maxDd = Math.max(maxDd, dd);
      return { date: dStr, pnl: p, equity: cumDay, drawdown: dd };
    });

    const total = ordered.length;
    const winProb = total ? (wins / total) * 100 : 0;
    const avgProfit = wins ? (grossProfit / wins) : 0;
    const avgLoss = losses ? (grossLoss / losses) : 0;
    const riskPerTradePct = avgLoss ? (avgLoss / effCap) * 100 : 0;
    const pf = grossLoss > 0 ? (grossProfit / grossLoss) : (grossProfit > 0 ? 9.99 : 0);
    const retDd = maxDd > 0 ? (netTotal / maxDd) : (netTotal > 0 ? 9.99 : 0);

    const yearsSorted = Object.keys(yearMap).sort();
    const byYear = yearsSorted.map((y) => Object.assign({ year: y }, yearMap[y]));
    const monthlyHeatmap = {};
    yearsSorted.forEach((y) => {
      monthlyHeatmap[y] = {};
      for (let m = 1; m <= 12; m += 1) {
        monthlyHeatmap[y][String(m)] = monthRaw[`${y}-${m}`] || null;
      }
    });

    const byInstrument = Object.keys(instMap).sort().map((k) => instMap[k]);
    const typeOrder = ['Call Option Long', 'Put Option Long'];
    const byTradeType = typeOrder.filter((k) => typeMap[k]).map((k) => typeMap[k]).concat(
      Object.keys(typeMap).filter((k) => !typeOrder.includes(k)).sort().map((k) => typeMap[k])
    );
    const byDayOfWeek = weekdays.slice(0, 5).filter((d) => dowMap[d]).map((d) => dowMap[d]);

    return {
      kpis: {
        total_trades: total,
        wins,
        losses,
        breakeven,
        winning_probability: winProb,
        win_loss_ratio: `${wins}:${losses}`,
        risk_per_trade_pct: riskPerTradePct,
        max_drawdown: maxDd,
        drawdown_days: drawdownDays,
        avg_profit: avgProfit,
        avg_loss: avgLoss,
        win_streak: winStreak,
        loss_streak: lossStreak,
        max_profit: maxProfit,
        max_loss: maxLoss,
        net_pnl: netTotal,
        gross_profit: grossProfit,
        gross_loss: grossLoss,
        profit_factor: pf,
        return_to_dd: retDd,
        roi_pct: (netTotal / effCap) * 100,
        peak_equity: Math.max(peakTrade, peakDay),
        capital: effCap
      },
      equity_curve: equityCurve,
      by_year: byYear,
      monthly_heatmap: monthlyHeatmap,
      by_instrument: byInstrument,
      by_trade_type: byTradeType,
      by_day_of_week: byDayOfWeek,
      by_exit_reason: Object.values(reasonMap)
    };
  }

  function _buildDualBarHtml(label, b, labelWidthClass = 'w-28') {
    const totTrades = (b.hits || 0) + (b.misses || 0);
    const hitPct = totTrades ? Math.round((b.hits / totTrades) * 100) : 50;
    const totMoney = (b.gross_profit || 0) + (b.gross_loss || 0);
    const profPct = totMoney ? Math.round((b.gross_profit / totMoney) * 100) : 50;
    return `<div class="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-3 py-1">
      <div class="${labelWidthClass} shrink-0 text-[12px] font-medium text-on-surface-variant sm:text-right truncate">${escapeHtml(label)}</div>
      <div class="flex-1 grid grid-cols-1 sm:grid-cols-2 gap-2.5 sm:gap-3">
        <div>
          <div class="flex justify-between text-[11px] font-data-mono-sm mb-1">
            <span class="text-on-surface font-medium">Hit <b class="text-profit">${b.hits || 0}</b></span>
            <span class="text-on-surface-variant">Miss <b class="text-amber-tactical">${b.misses || 0}</b></span>
          </div>
          <div class="h-2 rounded-full overflow-hidden flex bg-surface-container-highest">
            <div style="width:${hitPct}%;background:#0d9488"></div>
            <div style="width:${100 - hitPct}%;background:#f59e0b"></div>
          </div>
        </div>
        <div>
          <div class="flex justify-between text-[11px] font-data-mono-sm mb-1">
            <span class="text-profit font-medium">${fmtINR(b.gross_profit || 0, 0)}</span>
            <span class="text-loss font-medium">${b.gross_loss > 0 ? `- ${fmtINR(b.gross_loss, 0)}` : '₹0'}</span>
          </div>
          <div class="h-2 rounded-full overflow-hidden flex bg-surface-container-highest">
            <div style="width:${profPct}%;background:#10b981"></div>
            <div style="width:${100 - profPct}%;background:#ef4444"></div>
          </div>
        </div>
      </div>
    </div>`;
  }

  function _buildInsightEquitySvg(equityCurve, compact = false) {
    const pts = (equityCurve && equityCurve.length) ? [{ date: 'Start', pnl: 0, equity: 0, drawdown: 0 }].concat(equityCurve) : [{ date: '', pnl: 0, equity: 0, drawdown: 0 }, { date: '', pnl: 0, equity: 0, drawdown: 0 }];
    const vals = pts.map((p) => p.equity);
    let minV = Math.min(0, ...vals);
    let maxV = Math.max(0, ...vals);
    if (maxV === minV) { maxV = minV + 1000; }
    const padSpan = (maxV - minV) * 0.08;
    minV -= padSpan;
    maxV += padSpan;
    const span = maxV - minV || 1;
    const W = compact ? 340 : 920;
    const H = compact ? 168 : 230;
    const padL = compact ? 42 : 62;
    const padR = compact ? 18 : 20;
    const padT = 14;
    const padB = 26;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const coords = pts.map((p, i) => {
      const x = padL + (i / Math.max(1, pts.length - 1)) * plotW;
      const y = padT + (1 - ((p.equity - minV) / span)) * plotH;
      return { x, y, p };
    });
    const poly = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
    const areaD = `M${padL},${(padT + plotH).toFixed(1)} L${coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' L')} L${(padL + plotW).toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

    const ticks = 4;
    let gridHtml = '';
    for (let i = 0; i <= ticks; i += 1) {
      const val = minV + (span * i) / ticks;
      const y = padT + (1 - i / ticks) * plotH;
      const lbl = Math.abs(val) >= 100000 ? `${(val / 100000).toFixed(1)}L` : (Math.abs(val) >= 1000 ? `${Math.round(val / 1000)}k` : Math.round(val));
      gridHtml += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="rgba(148,163,184,0.16)" stroke-dasharray="3 3" stroke-width="1"/>
        <text x="${padL - 6}" y="${(y + 3).toFixed(1)}" text-anchor="end" font-size="10" font-family="JetBrains Mono, monospace" fill="#94a3b8">${lbl}</text>`;
    }

    const mNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const labelCount = Math.min(compact ? 4 : 7, Math.max(2, coords.length));
    let xLbls = '';
    for (let i = 1; i < labelCount; i += 1) {
      const idx = Math.min(coords.length - 1, Math.round((i * (coords.length - 1)) / (labelCount - 1)));
      const item = coords[idx];
      const ds = String(item.p.date || '');
      let lbl = ds;
      if (ds.length >= 7 && ds !== 'Start') {
        const mo = Number(ds.slice(5, 7));
        lbl = `${mNames[Math.max(0, mo - 1)]} '${ds.slice(2, 4)}`;
      }
      const anchor = (i === labelCount - 1) ? 'end' : 'middle';
      xLbls += `<text x="${item.x.toFixed(1)}" y="${H - 6}" text-anchor="${anchor}" font-size="${compact ? 9.5 : 10}" font-family="JetBrains Mono, monospace" fill="#94a3b8">${escapeHtml(lbl)}</text>`;
    }

    const dotsHtml = coords.slice(1).map((c) => {
      const tip = `${c.p.date}: Day ${fmtSignedINR(c.p.pnl, 0)} | Cum ${fmtSignedINR(c.p.equity, 0)} | DD -${fmtINR(c.p.drawdown, 0)}`;
      return `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4" fill="transparent"><title>${escapeHtml(tip)}</title></circle>`;
    }).join('');
    const last = coords[coords.length - 1];
    return `<svg viewBox="0 0 ${W} ${H}" class="block w-full h-auto max-w-full" preserveAspectRatio="xMidYMid meet">
      <defs>
        <linearGradient id="insRunEqGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#10b981" stop-opacity="0.32"/>
          <stop offset="100%" stop-color="#10b981" stop-opacity="0.02"/>
        </linearGradient>
        <filter id="insClayRibbonSh" x="-5%" y="-10%" width="110%" height="145%">
          <feDropShadow dx="0" dy="6" stdDeviation="4" flood-color="#10b981" flood-opacity="0.35"/>
        </filter>
      </defs>
      ${gridHtml}
      <path d="${areaD}" fill="url(#insRunEqGrad)"/>
      <g filter="url(#insClayRibbonSh)">
        <polyline points="${poly}" fill="none" stroke="#10b981" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
      <polyline points="${poly}" fill="none" stroke="rgba(255,255,255,0.45)" stroke-width="1" stroke-linecap="round" stroke-linejoin="round" transform="translate(0,-1)"/>
      <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="5" fill="#10b981" stroke="#ffffff" stroke-width="2.2"/>
      ${xLbls}
      ${dotsHtml}
    </svg>`;
  }

  function renderBacktestInsights(containerOrId, trades, opts = {}) {
    const el = typeof containerOrId === 'string'
      ? (typeof document !== 'undefined' ? document.getElementById(containerOrId) : null)
      : containerOrId;
    if (!el) return null;

    const cap = Number(opts.capital) || 100000;
    const compact = Boolean(opts.compact);
    const ins = computeBacktestInsights(trades || [], cap);
    const k = ins.kpis;
    const mNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

    // Heatmap color scale helper
    const heatVals = [];
    Object.values(ins.monthly_heatmap).forEach((row) => {
      Object.values(row).forEach((cell) => { if (cell) heatVals.push(Math.abs(cell.net)); });
    });
    const maxHeat = Math.max(1, ...heatVals);
    const heatColor = (net) => {
      const ratio = Math.min(1, Math.max(0.22, Math.abs(net) / maxHeat));
      if (net >= 0) {
        if (ratio > 0.68) return '#059669';
        if (ratio > 0.40) return '#10b981';
        return '#6ee7b7';
      }
      if (ratio > 0.68) return '#dc2626';
      if (ratio > 0.40) return '#ef4444';
      return '#fca5a5';
    };

    const yearsHtml = ins.by_year.map((y) => _buildDualBarHtml(y.year, y, 'w-14')).join('')
      || '<div class="text-on-surface-variant text-xs py-3">No yearly data.</div>';

    const heatRowsHtml = Object.keys(ins.monthly_heatmap).sort().map((yr) => {
      const row = ins.monthly_heatmap[yr];
      const cells = Array.from({ length: 12 }, (_u, idx) => {
        const cell = row[String(idx + 1)];
        if (!cell) {
          return `<div class="h-6 rounded-sm bg-surface-container-highest/50" title="${yr}-${String(idx + 1).padStart(2, '0')}: No trades"></div>`;
        }
        const bg = heatColor(cell.net);
        const tip = `${mNames[idx]} ${yr}: ${fmtSignedINR(cell.net, 0)} (${cell.trades} trades &bull; ${cell.wins}W/${cell.losses}L)`;
        return `<div class="h-6 rounded-sm cursor-default transition-transform hover:scale-105 flex items-center justify-center text-[9px] font-data-mono-sm font-bold text-slate-950/90" style="background:${bg}" title="${escapeHtml(tip)}">${Math.abs(cell.net) >= 1000 ? `${cell.net >= 0 ? '+' : '-'}${Math.round(Math.abs(cell.net) / 1000)}k` : ''}</div>`;
      }).join('');
      return `<div class="grid items-center gap-1" style="grid-template-columns:38px repeat(12, minmax(0,1fr))">
        <span class="font-data-mono-sm text-[11px] text-on-surface-variant font-bold">${escapeHtml(yr)}</span>
        ${cells}
      </div>`;
    }).join('') || '<div class="text-on-surface-variant text-xs py-3">No monthly heatmap data.</div>';

    const cardCls = compact
      ? 'p-2.5 rounded-lg bg-surface-container border border-outline-variant/25'
      : 'p-3.5 rounded-xl bg-surface-container-low glass-panel border border-outline-variant/25';

    el.innerHTML = `<div class="space-y-4 tabular-nums">
      <!-- 7 KPI Insight Cards (Matching 4-Top + 3-Bottom Portfolio Layout) -->
      <div class="grid grid-cols-2 ${compact ? 'gap-2' : 'lg:grid-cols-4 gap-3'}">
        <div class="${cardCls} min-w-0">
          <span class="text-[11px] font-medium text-on-surface-variant block">Winning Probability</span>
          <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold ${k.winning_probability >= 50 ? 'text-profit' : 'text-amber-tactical'} mt-1 block whitespace-nowrap">${k.winning_probability.toFixed(2)}%</span>
        </div>
        <div class="${cardCls} min-w-0">
          <span class="text-[11px] font-medium text-on-surface-variant block">Win Loss Ratio</span>
          <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold text-on-surface mt-1 block whitespace-nowrap">${escapeHtml(k.win_loss_ratio)}</span>
        </div>
        <div class="${cardCls} min-w-0">
          <span class="text-[11px] font-medium text-on-surface-variant block">Risk Per Trade</span>
          <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold text-profit mt-1 block whitespace-nowrap">${k.risk_per_trade_pct.toFixed(2)} %</span>
        </div>
        <div class="${cardCls} min-w-0 flex items-start justify-between gap-2">
          <div class="min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">Max Drawdown</span>
            <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold text-on-surface mt-1 block whitespace-nowrap">${fmtINR(k.max_drawdown, 0)}</span>
          </div>
          <div class="text-right shrink-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">Drawdown Days</span>
            <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold text-on-surface mt-1 block whitespace-nowrap">${k.drawdown_days}</span>
          </div>
        </div>
      </div>

      <div class="grid grid-cols-1 ${compact ? 'gap-2' : 'md:grid-cols-2 xl:grid-cols-4 gap-3'}">
        <div class="${cardCls} min-w-0 flex items-start justify-between gap-2">
          <div class="min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">AVG Profit</span>
            <span class="font-data-mono-md text-[14px] xl:text-[15px] font-bold text-profit mt-1 block whitespace-nowrap">${fmtINR(k.avg_profit, 2)}</span>
          </div>
          <div class="text-right min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">Avg Loss</span>
            <span class="font-data-mono-md text-[14px] xl:text-[15px] font-bold text-loss mt-1 block whitespace-nowrap">${fmtINR(k.avg_loss, 2)}</span>
          </div>
        </div>
        <div class="${cardCls} min-w-0 flex items-start justify-between gap-2">
          <div class="min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">Win Streak</span>
            <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold text-on-surface mt-1 block whitespace-nowrap">${k.win_streak}</span>
          </div>
          <div class="text-right min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">Loss Streak</span>
            <span class="font-data-mono-lg text-[15px] xl:text-[17px] font-bold text-on-surface mt-1 block whitespace-nowrap">${k.loss_streak}</span>
          </div>
        </div>
        <div class="${cardCls} min-w-0 flex items-start justify-between gap-2">
          <div class="min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">MAX Profit</span>
            <span class="font-data-mono-md text-[14px] xl:text-[15px] font-bold text-profit mt-1 block whitespace-nowrap">${fmtINR(k.max_profit, 0)}</span>
          </div>
          <div class="text-right min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">Max Loss</span>
            <span class="font-data-mono-md text-[14px] xl:text-[15px] font-bold text-loss mt-1 block whitespace-nowrap">${fmtINR(k.max_loss, 2)}</span>
          </div>
        </div>
        <div class="${cardCls} min-w-0 flex items-start justify-between gap-2">
          <div class="min-w-0">
            <span class="text-[11px] font-medium text-on-surface-variant block truncate">Net PnL (${k.roi_pct.toFixed(0)}% ROI)</span>
            <span class="font-data-mono-md text-[14px] xl:text-[15px] font-bold ${k.net_pnl >= 0 ? 'text-profit' : 'text-loss'} mt-1 block whitespace-nowrap">${fmtSignedINR(k.net_pnl, 0)}</span>
          </div>
          <div class="text-right shrink-0">
            <span class="text-[11px] font-medium text-on-surface-variant block">PF / R:DD</span>
            <span class="font-data-mono-md text-[14px] font-bold text-primary mt-1 block whitespace-nowrap">${k.profit_factor.toFixed(2)} / ${k.return_to_dd.toFixed(1)}</span>
          </div>
        </div>
      </div>

      <!-- Run Summary Equity Area Chart -->
      <div class="${cardCls} space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant/25 pb-2">
          <h3 class="font-headline-md text-[14px] font-bold text-on-surface">Run Summary</h3>
          <span class="font-data-mono-sm text-[11px] text-profit font-bold whitespace-nowrap">PEAK ${fmtSignedINR(k.peak_equity, 0)} &bull; ${k.total_trades} TRADES</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/60 p-2 overflow-hidden">${_buildInsightEquitySvg(ins.equity_curve, compact)}</div>
      </div>

      <!-- Year Breakdown & Monthly Profit Loss Heatmap -->
      <div class="grid grid-cols-1 ${compact ? '' : 'lg:grid-cols-12'} gap-3">
        <div class="${compact ? '' : 'lg:col-span-6'} ${cardCls} space-y-2">
          <h3 class="font-headline-md text-[14px] font-bold text-on-surface">Year</h3>
          <div class="space-y-2">${yearsHtml}</div>
        </div>
        <div class="${compact ? '' : 'lg:col-span-6'} ${cardCls} space-y-2 overflow-x-auto">
          <h3 class="font-headline-md text-[14px] font-bold text-on-surface">Profit Loss</h3>
          <div class="min-w-[340px] space-y-1.5">
            ${heatRowsHtml}
            <div class="grid items-center gap-1 pt-1" style="grid-template-columns:38px repeat(12, minmax(0,1fr))">
              <span></span>
              ${mNames.map((m) => `<span class="text-center font-data-mono-sm text-[10px] text-on-surface-variant">${m}</span>`).join('')}
            </div>
          </div>
        </div>
      </div>

      <!-- Transactions Analytics (Instruments, Trade Type, Day Of Week) -->
      <div class="${cardCls} space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant/25 pb-2">
          <h3 class="font-headline-md text-[14px] font-bold text-on-surface">Transactions Analytics</h3>
          <div class="flex items-center gap-3 text-[10px] font-label-caps text-on-surface-variant">
            <span class="inline-flex items-center gap-1"><i class="w-2.5 h-2.5 rounded-sm inline-block" style="background:#0d9488"></i>HIT</span>
            <span class="inline-flex items-center gap-1"><i class="w-2.5 h-2.5 rounded-sm inline-block" style="background:#f59e0b"></i>MISS</span>
            <span class="inline-flex items-center gap-1"><i class="w-2.5 h-2.5 rounded-sm inline-block" style="background:#10b981"></i>PROFIT</span>
            <span class="inline-flex items-center gap-1"><i class="w-2.5 h-2.5 rounded-sm inline-block" style="background:#ef4444"></i>LOSS</span>
          </div>
        </div>
        <div class="space-y-1">
          <span class="text-[12px] font-bold text-on-surface block">Instruments</span>
          ${ins.by_instrument.map((b) => _buildDualBarHtml(b.name, b)).join('') || '<div class="text-xs text-on-surface-variant">No trades.</div>'}
        </div>
        <div class="grid grid-cols-1 ${compact ? '' : 'lg:grid-cols-2'} gap-4 pt-1">
          <div class="space-y-1">
            <span class="text-[12px] font-bold text-on-surface block">Trade Type</span>
            ${ins.by_trade_type.map((b) => _buildDualBarHtml(b.name, b)).join('') || '<div class="text-xs text-on-surface-variant">No trades.</div>'}
          </div>
          <div class="space-y-1">
            <span class="text-[12px] font-bold text-on-surface block">Day Of Week</span>
            ${ins.by_day_of_week.map((b) => _buildDualBarHtml(b.name, b, 'w-20')).join('') || '<div class="text-xs text-on-surface-variant">No trades.</div>'}
          </div>
        </div>
      </div>
    </div>`;
    return ins;
  }

  const _dayWiseState = {};
  const _dayWisePayload = {};

  function _shortExitReason(reason) {
    const r = String(reason || '').trim().toUpperCase();
    if (!r) return '';
    if (r === 'BE_PROFIT_LOCK') return 'BE';
    if (r === 'DAILY_LOSS_CAP') return 'CAP';
    if (r === 'SUPERTREND_SL' || r === 'SUPERTREND_TRAIL') return 'ST';
    if (r === 'EOD_SQUAREOFF') return 'EOD';
    return r.slice(0, 10);
  }

  function _normalizeDayWiseTrade(t) {
    return {
      date: String(t.date || '').trim(),
      idx: String(t.idx || t.index_name || 'OTHER').toUpperCase(),
      side: String(t.side || t.signal_type || '').toUpperCase(),
      in_t: String(t.in_t || t.entry_time || ''),
      out_t: String(t.out_t || t.exit_time || ''),
      in_px: Number(t.in_px ?? t.entry_price ?? 0),
      out_px: Number(t.out_px ?? t.exit_price ?? 0),
      qty: Number(t.qty ?? t.quantity ?? 0),
      tsym: String(t.tradingsymbol || t.tsym || ''),
      reason: String(t.reason || t.exit_reason || ''),
      net: Number(t.net ?? t.net_pnl ?? t.pnl ?? 0),
      weekday: String(t.weekday || '').trim()
    };
  }

  function buildDayWiseSummary(trades) {
    const dayMap = {};
    const wdShort = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    (trades || []).forEach((raw) => {
      if (!raw) return;
      const tr = _normalizeDayWiseTrade(raw);
      if (!tr.date) return;
      if (!dayMap[tr.date]) dayMap[tr.date] = [];
      dayMap[tr.date].push(tr);
    });

    const sortedDates = Object.keys(dayMap).sort();
    let cum = 0;
    let nfTotal = 0;
    let bnfTotal = 0;
    let sxTotal = 0;
    let hasNf = false;
    let hasBnf = false;
    let hasSx = false;
    let greenDays = 0;
    let redDays = 0;
    let bothDays = 0;
    let bothGreen = 0;
    let bothRed = 0;
    let bestDay = -Infinity;
    let worstDay = Infinity;
    let bestDate = '';
    let worstDate = '';

    const days = sortedDates.map((dStr) => {
      const list = dayMap[dStr].slice().sort((a, b) => a.in_t.localeCompare(b.in_t));
      const nfTrades = [];
      const bnfTrades = [];
      const sxTrades = [];
      const otherTrades = [];
      let wd = '';
      list.forEach((tr) => {
        if (!wd && tr.weekday) wd = tr.weekday;
        if (tr.idx === 'NIFTY') nfTrades.push(tr);
        else if (tr.idx === 'BANKNIFTY') bnfTrades.push(tr);
        else if (tr.idx === 'SENSEX') sxTrades.push(tr);
        else otherTrades.push(tr);
      });
      if (!wd) {
        const dt = new Date(`${dStr}T12:00:00Z`);
        wd = Number.isNaN(dt.getTime()) ? '' : wdShort[dt.getUTCDay()];
      }
      const nfPnl = nfTrades.length ? nfTrades.reduce((s, x) => s + x.net, 0) : null;
      const bnfPnl = bnfTrades.length ? bnfTrades.reduce((s, x) => s + x.net, 0) : null;
      const sxPnl = sxTrades.length ? sxTrades.reduce((s, x) => s + x.net, 0) : null;
      const otherPnl = otherTrades.length ? otherTrades.reduce((s, x) => s + x.net, 0) : null;
      const dayPnl = (nfPnl || 0) + (bnfPnl || 0) + (sxPnl || 0) + (otherPnl || 0);
      cum += dayPnl;
      if (nfPnl !== null) { nfTotal += nfPnl; hasNf = true; }
      if (bnfPnl !== null) { bnfTotal += bnfPnl; hasBnf = true; }
      if (sxPnl !== null) { sxTotal += sxPnl; hasSx = true; }
      if (dayPnl > 0) greenDays += 1;
      else if (dayPnl < 0) redDays += 1;
      const activePnls = [nfPnl, bnfPnl, sxPnl].filter((v) => v !== null);
      const bothTraded = activePnls.length >= 2;
      if (bothTraded) {
        bothDays += 1;
        if (activePnls.every((v) => v > 0)) bothGreen += 1;
        else if (activePnls.every((v) => v < 0)) bothRed += 1;
      }
      if (dayPnl > bestDay) { bestDay = dayPnl; bestDate = dStr; }
      if (dayPnl < worstDay) { worstDay = dayPnl; worstDate = dStr; }

      const month = dStr.slice(0, 7);
      const searchText = [dStr, wd, month].concat(
        list.map((x) => `${x.idx} ${x.tsym} ${x.side} ${x.reason} ${_shortExitReason(x.reason)} ${x.in_t} ${x.out_t}`)
      ).join(' ').toLowerCase();

      return {
        date: dStr,
        month,
        weekday: wd,
        nf_trades: nfTrades,
        bnf_trades: bnfTrades,
        sx_trades: sxTrades,
        other_trades: otherTrades,
        nf_pnl: nfPnl,
        bnf_pnl: bnfPnl,
        sx_pnl: sxPnl,
        other_pnl: otherPnl,
        day_pnl: dayPnl,
        cum_pnl: cum,
        both_traded: bothTraded,
        search_text: searchText
      };
    });

    const months = Array.from(new Set(days.map((d) => d.month).filter(Boolean))).sort().reverse();
    return {
      days,
      months,
      stats: {
        total_days: days.length,
        green_days: greenDays,
        red_days: redDays,
        both_days: bothDays,
        both_green: bothGreen,
        both_red: bothRed,
        nf_total: nfTotal,
        bnf_total: bnfTotal,
        sx_total: sxTotal,
        has_nf: hasNf,
        has_bnf: hasBnf,
        has_sx: hasSx,
        combined_total: cum,
        best_day: days.length ? bestDay : 0,
        worst_day: days.length ? worstDay : 0,
        best_date: bestDate,
        worst_date: worstDate
      }
    };
  }

  function _formatTradePillsHtml(trList, compact) {
    if (!trList || !trList.length) {
      return '<span class="text-on-surface-variant/60">&mdash;</span>';
    }
    return trList.map((tr) => {
      const sideCls = tr.side === 'CE'
        ? 'bg-primary-container/20 text-profit'
        : (tr.side === 'PE' ? 'bg-secondary-container/20 text-loss' : 'bg-surface-container-high text-on-surface');
      const shortRsn = _shortExitReason(tr.reason);
      const tip = `${tr.tsym || tr.idx} | ₹${tr.in_px.toFixed(2)}→₹${tr.out_px.toFixed(2)} | Qty ${tr.qty} | ${tr.reason} | ${fmtSignedINR(tr.net, 0)}`;
      if (compact) {
        return `<div class="text-[9.5px] leading-tight text-on-surface-variant" title="${escapeHtml(tip)}"><span class="px-1 py-0.2 rounded font-bold ${sideCls}">${escapeHtml(tr.side || '--')}</span> ${escapeHtml(tr.in_t)}${shortRsn ? ` · ${escapeHtml(shortRsn)}` : ''}</div>`;
      }
      return `<div class="inline-flex items-center gap-1 mr-1.5" title="${escapeHtml(tip)}"><span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${sideCls}">${escapeHtml(tr.side || '--')}</span><span class="text-on-surface-variant">${escapeHtml(tr.in_t)}&rarr;${escapeHtml(tr.out_t)}</span>${shortRsn ? `<span class="px-1 py-0.5 rounded bg-surface-container text-[9.5px] text-on-surface-variant font-bold">${escapeHtml(shortRsn)}</span>` : ''}</div>`;
    }).join(compact ? '' : ' ');
  }

  function _getFilteredDayWiseRows(summary, st) {
    const q = String(st.search || '').trim().toLowerCase();
    const rows = summary.days.filter((d) => {
      if (st.month !== 'ALL' && d.month !== st.month) return false;
      if (st.filter === 'GREEN' && !(d.day_pnl > 0)) return false;
      if (st.filter === 'RED' && !(d.day_pnl < 0)) return false;
      if (st.filter === 'BOTH' && !d.both_traded) return false;
      if (q && !d.search_text.includes(q)) return false;
      return true;
    });
    if (st.sort === 'pnl_desc') {
      return rows.slice().sort((a, b) => (b.day_pnl - a.day_pnl) || b.date.localeCompare(a.date));
    }
    if (st.sort === 'pnl_asc') {
      return rows.slice().sort((a, b) => (a.day_pnl - b.day_pnl) || b.date.localeCompare(a.date));
    }
    return st.sort === 'desc' ? rows.slice().reverse() : rows;
  }

  function _updateDayWiseView(el, id) {
    const payload = _dayWisePayload[id];
    const st = _dayWiseState[id];
    if (!payload || !st) return;

    const compact = Boolean(payload.compact);
    const summary = buildDayWiseSummary(payload.trades);
    const hasSx = Boolean(summary.stats.has_sx);

    const titleEl = el.querySelector('[data-dw-title]');
    if (titleEl) {
      titleEl.textContent = hasSx
        ? 'Day-Wise Combined Trades (NF + BNF + SENSEX)'
        : 'Day-Wise Combined Trades (NF + BNF)';
    }

    const monthSel = el.querySelector('[data-dw-month]');
    if (monthSel) {
      if (st.month !== 'ALL' && !summary.months.includes(st.month)) {
        st.month = 'ALL';
      }
      const mOpts = ['<option value="ALL">All Months</option>'].concat(
        summary.months.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`)
      ).join('');
      monthSel.innerHTML = mOpts;
      monthSel.value = st.month;
    }

    el.querySelectorAll('[data-dw-filter]').forEach((btn) => {
      const act = btn.getAttribute('data-dw-filter') === st.filter;
      btn.className = act
        ? 'px-2 py-1 rounded bg-surface-container-high text-primary font-label-caps text-[10px] font-bold cursor-pointer'
        : 'px-2 py-1 rounded text-on-surface-variant font-label-caps text-[10px] cursor-pointer';
    });

    const sortBtn = el.querySelector('[data-dw-sort]');
    if (sortBtn) {
      const sortLbl = {
        desc: 'Newest ↓',
        asc: 'Oldest ↑',
        pnl_desc: 'Max Profit ↓',
        pnl_asc: 'Max Loss ↑'
      };
      sortBtn.textContent = sortLbl[st.sort] || 'Newest ↓';
    }

    const searchInput = el.querySelector('[data-dw-search]');
    if (searchInput && searchInput.value !== st.search) {
      searchInput.value = st.search;
    }

    const rows = _getFilteredDayWiseRows(summary, st);
    const filtNf = rows.reduce((s, d) => s + (d.nf_pnl || 0), 0);
    const filtBnf = rows.reduce((s, d) => s + (d.bnf_pnl || 0), 0);
    const filtSx = rows.reduce((s, d) => s + (d.sx_pnl || 0), 0);
    const filtComb = rows.reduce((s, d) => s + d.day_pnl, 0);
    const filtGreen = rows.filter((d) => d.day_pnl > 0).length;
    const filtRed = rows.filter((d) => d.day_pnl < 0).length;
    const filtBoth = rows.filter((d) => d.both_traded).length;

    const statsEl = el.querySelector('[data-dw-stats]');
    if (statsEl) {
      const s = summary.stats;
      const wrDays = rows.length ? ((filtGreen / rows.length) * 100).toFixed(0) : '0';
      const bothLbl = hasSx ? '2+ Idx' : 'Both NF+BNF';
      statsEl.innerHTML = `<span class="text-on-surface font-bold">${rows.length}</span> trading days (<span class="text-profit font-bold">${filtGreen}G</span> / <span class="text-loss font-bold">${filtRed}R</span> &bull; ${wrDays}%) &bull; ${bothLbl}: <span class="text-on-surface font-bold">${filtBoth}d</span>${s.total_days ? ` &bull; Best: <span class="text-profit font-bold">${fmtSignedINR(s.best_day, 0)}</span> (${escapeHtml(s.best_date)}) &bull; Worst: <span class="text-loss font-bold">${fmtSignedINR(s.worst_day, 0)}</span> (${escapeHtml(s.worst_date)})` : ''}`;
    }

    const headEl = el.querySelector('[data-dw-head]');
    if (headEl) {
      const dateArrow = st.sort === 'desc' ? '<span class="text-primary">↓</span>' : (st.sort === 'asc' ? '<span class="text-primary">↑</span>' : '<span class="opacity-50">↕</span>');
      const pnlArrow = st.sort === 'pnl_desc' ? '<span class="text-profit">↓ Profit</span>' : (st.sort === 'pnl_asc' ? '<span class="text-loss">↑ Loss</span>' : '<span class="opacity-55">↕</span>');
      if (compact) {
        headEl.innerHTML = `<tr class="border-b border-outline-variant/40">
          <th class="py-2 px-2"><button type="button" data-dw-col-sort="date" class="inline-flex items-center gap-1 cursor-pointer hover:text-primary select-none">Date ${dateArrow}</button></th>
          <th class="py-2 px-2 text-right">NF P&amp;L</th>
          <th class="py-2 px-2 text-right">BNF P&amp;L</th>
          ${hasSx ? '<th class="py-2 px-2 text-right">SX P&amp;L</th>' : ''}
          <th class="py-2 px-2 text-right"><button type="button" data-dw-col-sort="pnl" class="inline-flex items-center justify-end gap-1 cursor-pointer hover:text-primary select-none" title="Sort by Highest Profit / Highest Loss">Day Total ${pnlArrow}</button></th>
          <th class="py-2 px-2 text-right">Cum P&amp;L</th>
        </tr>`;
      } else {
        headEl.innerHTML = `<tr class="border-b border-outline-variant/40">
          <th class="py-2 px-3"><button type="button" data-dw-col-sort="date" class="inline-flex items-center gap-1 cursor-pointer hover:text-primary select-none">Date ${dateArrow}</button></th>
          <th class="py-2 px-3">NIFTY Trade</th>
          <th class="py-2 px-3 text-right">NF Net P&amp;L</th>
          <th class="py-2 px-3">BANKNIFTY Trade</th>
          <th class="py-2 px-3 text-right">BNF Net P&amp;L</th>
          ${hasSx ? '<th class="py-2 px-3">SENSEX Trade</th><th class="py-2 px-3 text-right">SX Net P&amp;L</th>' : ''}
          <th class="py-2 px-3 text-right"><button type="button" data-dw-col-sort="pnl" class="inline-flex items-center justify-end gap-1 cursor-pointer hover:text-primary select-none" title="Sort by Highest Profit / Highest Loss">Combined Day P&amp;L ${pnlArrow}</button></th>
          <th class="py-2 px-3 text-right">Cumulative P&amp;L</th>
        </tr>`;
      }
    }

    const bodyEl = el.querySelector('[data-dw-body]');
    const colSpan = compact ? (hasSx ? 6 : 5) : (hasSx ? 9 : 7);
    const fmtIdxCompact = (pnl, trList) => pnl === null
      ? '<span class="text-on-surface-variant/60">&mdash;</span>'
      : `<div class="font-bold ${pnl >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(pnl, 0)}</div>${_formatTradePillsHtml(trList, true)}`;
    const fmtIdxDesk = (pnl) => pnl === null
      ? '<span class="text-on-surface-variant/60">&mdash;</span>'
      : `<span class="font-bold ${pnl >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(pnl, 0)}</span>`;

    if (bodyEl) {
      if (!rows.length) {
        bodyEl.innerHTML = `<tr><td colspan="${colSpan}" class="py-6 text-center text-on-surface-variant">No day-wise trades match the current filter.</td></tr>`;
      } else if (compact) {
        bodyEl.innerHTML = rows.map((d) => {
          const rowTint = d.day_pnl > 0 ? 'hover:bg-primary-container/10' : (d.day_pnl < 0 ? 'hover:bg-secondary-container/10' : 'hover:bg-surface-container/60');
          return `<tr class="border-b border-outline-variant/20 ${rowTint}">
            <td class="py-1.5 px-2 align-top"><span class="font-bold text-on-surface">${escapeHtml(d.date.slice(2))}</span> <span class="text-[10px] text-on-surface-variant">${escapeHtml(d.weekday)}</span></td>
            <td class="py-1.5 px-2 text-right align-top">${fmtIdxCompact(d.nf_pnl, d.nf_trades)}</td>
            <td class="py-1.5 px-2 text-right align-top">${fmtIdxCompact(d.bnf_pnl, d.bnf_trades)}</td>
            ${hasSx ? `<td class="py-1.5 px-2 text-right align-top">${fmtIdxCompact(d.sx_pnl, d.sx_trades)}</td>` : ''}
            <td class="py-1.5 px-2 text-right align-top font-bold ${d.day_pnl >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(d.day_pnl, 0)}</td>
            <td class="py-1.5 px-2 text-right align-top ${d.cum_pnl >= 0 ? 'text-on-surface' : 'text-loss'}">${fmtSignedINR(d.cum_pnl, 0)}</td>
          </tr>`;
        }).join('');
      } else {
        bodyEl.innerHTML = rows.map((d) => {
          const rowTint = d.day_pnl > 0 ? 'hover:bg-primary-container/10' : (d.day_pnl < 0 ? 'hover:bg-secondary-container/10' : 'hover:bg-surface-container/60');
          return `<tr class="border-b border-outline-variant/20 ${rowTint}">
            <td class="py-2 px-3 text-on-surface"><span class="font-bold">${escapeHtml(d.date)}</span> <span class="text-[10.5px] text-on-surface-variant">${escapeHtml(d.weekday)}</span></td>
            <td class="py-2 px-3">${_formatTradePillsHtml(d.nf_trades, false)}</td>
            <td class="py-2 px-3 text-right">${fmtIdxDesk(d.nf_pnl)}</td>
            <td class="py-2 px-3">${_formatTradePillsHtml(d.bnf_trades, false)}</td>
            <td class="py-2 px-3 text-right">${fmtIdxDesk(d.bnf_pnl)}</td>
            ${hasSx ? `<td class="py-2 px-3">${_formatTradePillsHtml(d.sx_trades, false)}</td><td class="py-2 px-3 text-right">${fmtIdxDesk(d.sx_pnl)}</td>` : ''}
            <td class="py-2 px-3 text-right font-bold ${d.day_pnl >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(d.day_pnl, 0)}</td>
            <td class="py-2 px-3 text-right font-semibold ${d.cum_pnl >= 0 ? 'text-on-surface' : 'text-loss'}">${fmtSignedINR(d.cum_pnl, 0)}</td>
          </tr>`;
        }).join('');
      }
    }

    const footEl = el.querySelector('[data-dw-foot]');
    if (footEl) {
      if (!rows.length) {
        footEl.innerHTML = '';
      } else if (compact) {
        footEl.innerHTML = `<tr>
          <td class="py-2 px-2 text-on-surface">TOTAL (${rows.length}d)</td>
          <td class="py-2 px-2 text-right ${filtNf >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtNf, 0)}</td>
          <td class="py-2 px-2 text-right ${filtBnf >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtBnf, 0)}</td>
          ${hasSx ? `<td class="py-2 px-2 text-right ${filtSx >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtSx, 0)}</td>` : ''}
          <td class="py-2 px-2 text-right ${filtComb >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtComb, 0)}</td>
          <td class="py-2 px-2 text-right text-on-surface-variant">${fmtSignedINR(summary.stats.combined_total, 0)}</td>
        </tr>`;
      } else {
        const nfCnt = rows.reduce((s, d) => s + d.nf_trades.length, 0);
        const bnfCnt = rows.reduce((s, d) => s + d.bnf_trades.length, 0);
        const sxCnt = rows.reduce((s, d) => s + d.sx_trades.length, 0);
        footEl.innerHTML = `<tr>
          <td class="py-2 px-3 text-on-surface">FILTERED TOTAL (${rows.length}d)</td>
          <td class="py-2 px-3 text-on-surface-variant font-normal">${nfCnt} NF trades</td>
          <td class="py-2 px-3 text-right ${filtNf >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtNf, 0)}</td>
          <td class="py-2 px-3 text-on-surface-variant font-normal">${bnfCnt} BNF trades</td>
          <td class="py-2 px-3 text-right ${filtBnf >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtBnf, 0)}</td>
          ${hasSx ? `<td class="py-2 px-3 text-on-surface-variant font-normal">${sxCnt} SX trades</td><td class="py-2 px-3 text-right ${filtSx >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtSx, 0)}</td>` : ''}
          <td class="py-2 px-3 text-right ${filtComb >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(filtComb, 0)}</td>
          <td class="py-2 px-3 text-right text-on-surface-variant">${fmtSignedINR(summary.stats.combined_total, 0)}</td>
        </tr>`;
      }
    }
  }

  function renderDayWiseTable(containerOrId, trades, opts = {}) {
    const el = typeof containerOrId === 'string'
      ? (typeof document !== 'undefined' ? document.getElementById(containerOrId) : null)
      : containerOrId;
    if (!el) return null;

    const id = el.id || 'dw-default';
    const compact = Boolean(opts.compact);
    if (!_dayWiseState[id]) {
      _dayWiseState[id] = { month: 'ALL', filter: 'ALL', sort: 'desc', search: '' };
    }
    _dayWisePayload[id] = { trades: Array.isArray(trades) ? trades : [], compact };

    if (!el.querySelector('[data-dw-shell]')) {
      const cardPad = compact ? 'p-3' : 'p-4';
      const titleCls = compact ? 'font-headline-md text-[14px] font-bold text-on-surface' : 'font-headline-md text-on-surface';
      const scrollCls = compact ? 'max-h-[360px]' : 'max-h-[480px]';
      el.innerHTML = `<section data-dw-shell="1" class="bg-surface-container-low glass-panel rounded-xl ${cardPad} space-y-2.5 border border-outline-variant/25 tabular-nums">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 data-dw-title class="${titleCls}">Day-Wise Combined Trades (NF + BNF + SENSEX)</h2>
            <div data-dw-stats class="font-data-mono-sm text-[11px] text-on-surface-variant mt-0.5">--</div>
          </div>
          <div class="flex flex-wrap items-center gap-1.5">
            <select data-dw-month class="h-7 px-2 rounded-lg bg-surface-container-lowest border border-outline-variant/40 font-data-mono-sm text-[11px] text-on-surface cursor-pointer">
              <option value="ALL">All Months</option>
            </select>
            <div class="inline-flex rounded-lg bg-surface-container p-0.5 gap-0.5">
              <button data-dw-filter="ALL" type="button" class="px-2 py-1 rounded bg-surface-container-high text-primary font-label-caps text-[10px] font-bold cursor-pointer">ALL</button>
              <button data-dw-filter="GREEN" type="button" class="px-2 py-1 rounded text-on-surface-variant font-label-caps text-[10px] cursor-pointer">GREEN</button>
              <button data-dw-filter="RED" type="button" class="px-2 py-1 rounded text-on-surface-variant font-label-caps text-[10px] cursor-pointer">RED</button>
              <button data-dw-filter="BOTH" type="button" class="px-2 py-1 rounded text-on-surface-variant font-label-caps text-[10px] cursor-pointer">BOTH</button>
            </div>
            <button data-dw-sort type="button" class="h-7 px-2.5 rounded-lg bg-surface-container text-on-surface font-label-caps text-[10px] font-bold cursor-pointer">Newest ↓</button>
            <button data-dw-csv type="button" class="h-7 px-2.5 rounded-lg bg-primary-container/20 hover:bg-primary-container text-profit hover:text-on-primary-fixed font-label-caps text-[10px] font-bold cursor-pointer" title="Download filtered day-wise combined trades CSV">CSV</button>
          </div>
        </div>
        <div class="flex items-center gap-2">
          <input data-dw-search type="search" placeholder="Filter by date (2026-12), symbol, CE/PE, BE, CAP, ST..." class="w-full ${compact ? 'h-8' : 'sm:w-80 h-8'} px-2.5 rounded-lg bg-surface-container-lowest border border-outline-variant/50 font-data-mono-sm text-[11px] text-on-surface"/>
        </div>
        <div class="${scrollCls} overflow-x-auto overflow-y-auto rounded-lg border border-outline-variant/25 bg-surface-container-lowest/40">
          <table class="w-full text-left border-collapse font-data-mono-sm ${compact ? 'text-[10.5px]' : 'text-[11.5px]'} tabular-nums whitespace-nowrap">
            <thead data-dw-head class="sticky top-0 z-10 bg-surface-container-high text-on-surface-variant font-label-caps text-[10px]"></thead>
            <tbody data-dw-body></tbody>
            <tfoot data-dw-foot class="sticky bottom-0 z-10 bg-surface-container-high/95 border-t border-outline-variant/40 font-bold"></tfoot>
          </table>
        </div>
      </section>`;

      const monthSel = el.querySelector('[data-dw-month]');
      if (monthSel) {
        monthSel.addEventListener('change', () => {
          _dayWiseState[id].month = monthSel.value || 'ALL';
          _updateDayWiseView(el, id);
        });
      }
      el.querySelectorAll('[data-dw-filter]').forEach((btn) => {
        btn.addEventListener('click', () => {
          _dayWiseState[id].filter = btn.getAttribute('data-dw-filter') || 'ALL';
          _updateDayWiseView(el, id);
        });
      });
      const sortBtn = el.querySelector('[data-dw-sort]');
      if (sortBtn) {
        sortBtn.addEventListener('click', () => {
          const cycle = { desc: 'pnl_desc', pnl_desc: 'pnl_asc', pnl_asc: 'asc', asc: 'desc' };
          _dayWiseState[id].sort = cycle[_dayWiseState[id].sort] || 'desc';
          _updateDayWiseView(el, id);
        });
      }
      const headEl = el.querySelector('[data-dw-head]');
      if (headEl) {
        headEl.addEventListener('click', (ev) => {
          const btn = ev.target && ev.target.closest ? ev.target.closest('[data-dw-col-sort]') : null;
          if (!btn) return;
          const col = btn.getAttribute('data-dw-col-sort');
          if (col === 'pnl') {
            const cur = _dayWiseState[id].sort;
            _dayWiseState[id].sort = cur === 'pnl_desc' ? 'pnl_asc' : (cur === 'pnl_asc' ? 'desc' : 'pnl_desc');
          } else if (col === 'date') {
            _dayWiseState[id].sort = _dayWiseState[id].sort === 'desc' ? 'asc' : 'desc';
          }
          _updateDayWiseView(el, id);
        });
      }
      const searchInput = el.querySelector('[data-dw-search]');
      if (searchInput) {
        searchInput.addEventListener('input', () => {
          _dayWiseState[id].search = searchInput.value || '';
          _updateDayWiseView(el, id);
        });
      }
      const csvBtn = el.querySelector('[data-dw-csv]');
      if (csvBtn) {
        csvBtn.addEventListener('click', () => {
          const curPayload = _dayWisePayload[id] || { trades: [] };
          const curSummary = buildDayWiseSummary(curPayload.trades);
          const curHasSx = Boolean(curSummary.stats.has_sx);
          const rows = _getFilteredDayWiseRows(curSummary, _dayWiseState[id]);
          const csvEsc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
          const header = curHasSx
            ? ['Date', 'Weekday', 'NIFTY_Trades', 'NIFTY_Net', 'BANKNIFTY_Trades', 'BANKNIFTY_Net', 'SENSEX_Trades', 'SENSEX_Net', 'Combined_Day_Net', 'Cumulative_Net']
            : ['Date', 'Weekday', 'NIFTY_Trades', 'NIFTY_Net', 'BANKNIFTY_Trades', 'BANKNIFTY_Net', 'Combined_Day_Net', 'Cumulative_Net'];
          const lines = [header.join(',')].concat(rows.map((d) => {
            const nfDesc = d.nf_trades.map((x) => `${x.side} ${x.in_t}-${x.out_t} ${_shortExitReason(x.reason)}`).join(' | ');
            const bnfDesc = d.bnf_trades.map((x) => `${x.side} ${x.in_t}-${x.out_t} ${_shortExitReason(x.reason)}`).join(' | ');
            const cols = [
              csvEsc(d.date),
              csvEsc(d.weekday),
              csvEsc(nfDesc),
              d.nf_pnl === null ? '' : d.nf_pnl.toFixed(2),
              csvEsc(bnfDesc),
              d.bnf_pnl === null ? '' : d.bnf_pnl.toFixed(2),
            ];
            if (curHasSx) {
              const sxDesc = d.sx_trades.map((x) => `${x.side} ${x.in_t}-${x.out_t} ${_shortExitReason(x.reason)}`).join(' | ');
              cols.push(csvEsc(sxDesc), d.sx_pnl === null ? '' : d.sx_pnl.toFixed(2));
            }
            cols.push(d.day_pnl.toFixed(2), d.cum_pnl.toFixed(2));
            return cols.join(',');
          }));
          if (typeof Blob !== 'undefined' && typeof URL !== 'undefined' && typeof document !== 'undefined') {
            const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `daywise_${curHasSx ? 'nf_bnf_sensex' : 'nf_bnf'}_${_dayWiseState[id].month || 'ALL'}.csv`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            setTimeout(() => URL.revokeObjectURL(url), 1000);
          }
        });
      }
    }

    _updateDayWiseView(el, id);
    return buildDayWiseSummary(_dayWisePayload[id].trades);
  }

  // ---------------------------------------------------------------------------
  // Client-Side Per-Index Lot Size Filter & Intraday Required Capital Engine
  // ---------------------------------------------------------------------------
  const INDEX_LOT_SIZES = { NIFTY: 65, BANKNIFTY: 30, SENSEX: 20 };
  const INDEX_SCHED_SHORT = {
    NIFTY: 'Mon·Tue·Fri',
    BANKNIFTY: 'Tue·Fri',
    SENSEX: 'Tue·Thu·Fri'
  };
  const _lotCapState = {};
  const _lotCapPayload = {};

  function _round2(n) {
    return Math.round((Number(n) || 0) * 100) / 100;
  }

  function _ceilTo5k(n) {
    const v = Number(n) || 0;
    return v <= 0 ? 0 : Math.ceil(v / 5000) * 5000;
  }

  function _parseTimeMins(tStr) {
    const parts = String(tStr || '').trim().split(':');
    if (parts.length < 2) return null;
    const h = Number(parts[0]);
    const m = Number(parts[1]);
    if (Number.isNaN(h) || Number.isNaN(m)) return null;
    return h * 60 + m;
  }

  function _defaultLotMap() {
    return { NIFTY: 2, BANKNIFTY: 1, SENSEX: 2 };
  }

  function _normalizeLotMap(raw) {
    const out = _defaultLotMap();
    if (!raw || typeof raw !== 'object') return out;
    ['NIFTY', 'BANKNIFTY', 'SENSEX'].forEach((k) => {
      if (raw[k] !== undefined && raw[k] !== null && raw[k] !== '') {
        const v = Math.round(Number(raw[k]));
        if (!Number.isNaN(v)) out[k] = Math.max(0, Math.min(10, v));
      }
    });
    return out;
  }

  function calculateTransactionCharges(buyTurnover, sellTurnover, ordersCount = 2) {
    const buyT = Math.max(0, Number(buyTurnover) || 0);
    const sellT = Math.max(0, Number(sellTurnover) || 0);
    const tot = buyT + sellT;
    const brokerage = 20.0 * Math.max(1, Number(ordersCount) || 2);
    const stt = sellT * 0.001;
    const txn = tot * 0.0005;
    const gst = (brokerage + txn) * 0.18;
    const sebi = tot * 0.000001;
    const stamp = buyT * 0.00003;
    return _round2(brokerage + stt + txn + gst + sebi + stamp);
  }

  function scaleTradesByIndexLots(trades, lotMap) {
    const lots = _normalizeLotMap(lotMap);
    const out = [];
    (trades || []).forEach((raw) => {
      if (!raw) return;
      const idx = String(raw.idx || raw.index_name || 'OTHER').trim().toUpperCase();
      const targetLots = Object.prototype.hasOwnProperty.call(lots, idx) ? lots[idx] : 1;
      if (targetLots === 0) return;

      const unitLot = INDEX_LOT_SIZES[idx] || 1;
      const baseQty = Number(raw.qty ?? raw.quantity ?? 0);
      const baseLots = Math.max(1, Number(raw.lots) || (baseQty > 0 ? Math.round(baseQty / unitLot) : 1));
      const scale = targetLots / baseLots;
      const newQty = baseQty > 0 ? Math.max(1, Math.round(baseQty * scale)) : targetLots * unitLot;
      const inPx = Number(raw.in_px ?? raw.entry_price ?? 0);
      const outPx = Number(raw.out_px ?? raw.exit_price ?? 0);
      const baseNet = Number(raw.net ?? raw.net_pnl ?? raw.pnl ?? 0);
      const hasRawCharges = raw.charges !== undefined && raw.charges !== null && !Number.isNaN(Number(raw.charges));
      const baseCharges = hasRawCharges
        ? Number(raw.charges)
        : (inPx > 0 && baseQty > 0 ? calculateTransactionCharges(inPx * baseQty, outPx * baseQty, 2) : 0);
      const hasRawGross = (raw.gross !== undefined && raw.gross !== null && !Number.isNaN(Number(raw.gross)))
        || (raw.gross_pnl !== undefined && raw.gross_pnl !== null && !Number.isNaN(Number(raw.gross_pnl)));
      const baseGross = hasRawGross
        ? Number(raw.gross ?? raw.gross_pnl)
        : _round2(baseNet + baseCharges);

      let newGross = _round2(baseGross * scale);
      let newCharges = baseCharges;
      let newNet = baseNet;
      if (Math.abs(scale - 1) < 1e-9 && hasRawGross && hasRawCharges && raw.net !== undefined) {
        newGross = _round2(baseGross);
        newCharges = _round2(baseCharges);
        newNet = _round2(baseNet);
      } else {
        newCharges = (inPx > 0 && newQty > 0)
          ? calculateTransactionCharges(inPx * newQty, outPx * newQty, 2)
          : _round2(baseCharges * scale);
        newNet = _round2(newGross - newCharges);
      }

      out.push(Object.assign({}, raw, {
        lots: targetLots,
        qty: newQty,
        quantity: newQty,
        gross: newGross,
        charges: newCharges,
        net: newNet,
        net_pnl: newNet,
        pnl: newNet
      }));
    });
    return out;
  }

  function computeRequiredCapital(scaledTrades, lotMap) {
    const lots = _normalizeLotMap(lotMap);
    const trades = Array.isArray(scaledTrades) ? scaledTrades : [];
    const byDate = {};
    const idxMargins = { NIFTY: [], BANKNIFTY: [], SENSEX: [] };
    const idxCounts = { NIFTY: 0, BANKNIFTY: 0, SENSEX: 0 };

    let cum = 0;
    let peakEq = 0;
    let maxDd = 0;
    trades.forEach((t) => {
      const p = Number(t.net ?? t.net_pnl ?? t.pnl ?? 0);
      cum += p;
      if (cum > peakEq) peakEq = cum;
      const dd = peakEq - cum;
      if (dd > maxDd) maxDd = dd;

      const idx = String(t.idx || t.index_name || 'OTHER').trim().toUpperCase();
      const qty = Math.max(0, Number(t.qty ?? t.quantity ?? 0));
      const inPx = Math.max(0, Number(t.in_px ?? t.entry_price ?? 0));
      const margin = inPx * qty;
      if (idxMargins[idx]) {
        idxMargins[idx].push(margin);
        idxCounts[idx] += 1;
      }
      const d = String(t.date || '');
      if (d) {
        if (!byDate[d]) byDate[d] = [];
        byDate[d].push({ idx, margin, in_t: t.in_t || t.entry_time, out_t: t.out_t || t.exit_time });
      }
    });

    const dailyPeaks = [];
    let peakMargin = 0;
    let peakMarginDate = '';
    let peakMarginIndices = [];

    Object.keys(byDate).sort().forEach((dStr) => {
      const list = byDate[dStr];
      const events = [];
      list.forEach((tr) => {
        const sM = _parseTimeMins(tr.in_t);
        const eM0 = _parseTimeMins(tr.out_t);
        if (sM === null || eM0 === null) return;
        const eM = eM0 > sM ? eM0 : sM + 1;
        events.push({ t: sM, delta: 1, margin: tr.margin, idx: tr.idx });
        events.push({ t: eM, delta: -1, margin: tr.margin, idx: tr.idx });
      });
      let dayPeak = 0;
      let dayPeakIdxs = [];
      if (events.length) {
        events.sort((a, b) => (a.t !== b.t ? a.t - b.t : a.delta - b.delta));
        let curM = 0;
        const activeIdxs = {};
        events.forEach((ev) => {
          curM += ev.delta * ev.margin;
          activeIdxs[ev.idx] = (activeIdxs[ev.idx] || 0) + ev.delta;
          if (curM > dayPeak) {
            dayPeak = curM;
            dayPeakIdxs = Object.keys(activeIdxs).filter((k) => activeIdxs[k] > 0);
          }
        });
      } else {
        dayPeak = list.reduce((s, tr) => s + tr.margin, 0);
        dayPeakIdxs = list.map((tr) => tr.idx);
      }
      dailyPeaks.push(dayPeak);
      if (dayPeak > peakMargin) {
        peakMargin = dayPeak;
        peakMarginDate = dStr;
        peakMarginIndices = dayPeakIdxs;
      }
    });

    const sortedPeaks = dailyPeaks.slice().sort((a, b) => a - b);
    const p95Idx = sortedPeaks.length ? Math.min(sortedPeaks.length - 1, Math.floor(0.95 * (sortedPeaks.length - 1))) : 0;
    const p95Margin = sortedPeaks.length ? sortedPeaks[p95Idx] : 0;
    const avgDayMargin = dailyPeaks.length ? dailyPeaks.reduce((a, b) => a + b, 0) / dailyPeaks.length : 0;

    const perIndexPeak = {};
    const perIndexAvg = {};
    ['NIFTY', 'BANKNIFTY', 'SENSEX'].forEach((k) => {
      const arr = idxMargins[k] || [];
      perIndexPeak[k] = arr.length ? Math.max(...arr) : 0;
      perIndexAvg[k] = arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0;
    });

    const minCapital = _ceilTo5k(p95Margin + maxDd);
    const recommendedCapital = _ceilTo5k(peakMargin + 1.5 * maxDd);
    const netPnl = _round2(cum);
    const maxDdRound = _round2(maxDd);
    const returnToDd = maxDdRound > 0 ? netPnl / maxDdRound : (netPnl > 0 ? 99.9 : 0);

    return {
      lots,
      peakMargin: Math.round(peakMargin),
      peakMarginDate,
      peakMarginIndices,
      p95Margin: Math.round(p95Margin),
      avgDayMargin: Math.round(avgDayMargin),
      perIndexPeak: {
        NIFTY: Math.round(perIndexPeak.NIFTY),
        BANKNIFTY: Math.round(perIndexPeak.BANKNIFTY),
        SENSEX: Math.round(perIndexPeak.SENSEX)
      },
      perIndexAvg: {
        NIFTY: Math.round(perIndexAvg.NIFTY),
        BANKNIFTY: Math.round(perIndexAvg.BANKNIFTY),
        SENSEX: Math.round(perIndexAvg.SENSEX)
      },
      idxCounts,
      maxDd: Math.round(maxDdRound),
      netPnl,
      returnToDd,
      minCapital,
      recommendedCapital,
      roiMinPct: minCapital > 0 ? (netPnl / minCapital) * 100 : 0,
      roiRecPct: recommendedCapital > 0 ? (netPnl / recommendedCapital) * 100 : 0,
      dailyLossCapInfo: {
        NIFTY: lots.NIFTY * 5000,
        BANKNIFTY: lots.BANKNIFTY * 8000,
        SENSEX: lots.SENSEX * 5000
      }
    };
  }

  function getLotCapitalState(containerOrId) {
    const id = typeof containerOrId === 'string'
      ? containerOrId
      : ((containerOrId && containerOrId.id) || 'lotcap-default');
    return _normalizeLotMap(_lotCapState[id]);
  }

  function setLotCapitalState(containerOrId, nextLots) {
    const id = typeof containerOrId === 'string'
      ? containerOrId
      : ((containerOrId && containerOrId.id) || 'lotcap-default');
    _lotCapState[id] = _normalizeLotMap(nextLots);
    return Object.assign({}, _lotCapState[id]);
  }

  function _updateLotCapitalView(el, id) {
    const payload = _lotCapPayload[id] || { trades: [], compact: false };
    const compact = Boolean(payload.compact);
    const lotMap = getLotCapitalState(id);
    const scaled = scaleTradesByIndexLots(payload.trades, lotMap);
    const cap = computeRequiredCapital(scaled, lotMap);

    const cardHtml = ['NIFTY', 'BANKNIFTY', 'SENSEX'].map((idx) => {
      const lots = lotMap[idx];
      const unitLot = INDEX_LOT_SIZES[idx];
      const qty = lots * unitLot;
      const capRule = idx === 'BANKNIFTY'
        ? (lots > 0 ? `₹${(lots * 8000).toLocaleString('en-IN')} Cap` : 'PAUSED (0L)')
        : (lots > 0 ? `₹${(lots * 5000).toLocaleString('en-IN')} Cap` : 'PAUSED (0L)');
      const pk = cap.perIndexPeak[idx] || 0;
      const trCnt = cap.idxCounts[idx] || 0;
      const activeCls = lots > 0
        ? 'bg-surface-container border-outline-variant/35'
        : 'bg-surface-container-lowest/60 border-outline-variant/20 opacity-65';
      return `<div class="rounded-lg border ${activeCls} ${compact ? 'p-2' : 'p-2.5'} flex flex-col gap-1.5">
        <div class="flex items-center justify-between gap-1">
          <span class="font-headline-md ${compact ? 'text-[12px]' : 'text-[13px]'} font-bold text-on-surface">${idx}</span>
          <span class="font-label-caps text-[9px] px-1.5 py-0.5 rounded bg-surface-container-high text-on-surface-variant">${INDEX_SCHED_SHORT[idx]}</span>
        </div>
        <div class="flex items-center justify-between gap-1.5">
          <button type="button" data-lc-idx="${idx}" data-lc-delta="-1" class="w-7 h-7 rounded-lg bg-surface-container-high hover:bg-surface-bright font-bold text-on-surface cursor-pointer disabled:opacity-35" ${lots <= 0 ? 'disabled' : ''}>&minus;</button>
          <div class="text-center min-w-0 flex-1">
            <span class="font-data-mono-md ${compact ? 'text-[14px]' : 'text-[15px]'} font-bold text-primary block leading-tight">${lots} Lot${lots === 1 ? '' : 's'}</span>
            <span class="font-data-mono-sm text-[10px] text-on-surface-variant block">${qty} qty (${unitLot}/L)</span>
          </div>
          <button type="button" data-lc-idx="${idx}" data-lc-delta="1" class="w-7 h-7 rounded-lg bg-surface-container-high hover:bg-surface-bright font-bold text-on-surface cursor-pointer disabled:opacity-35" ${lots >= 10 ? 'disabled' : ''}>+</button>
        </div>
        <div class="flex items-center justify-between gap-1 pt-1 border-t border-outline-variant/20 font-data-mono-sm text-[10px]">
          <span class="${idx === 'BANKNIFTY' ? 'text-amber-tactical' : 'text-on-surface-variant'} truncate">${capRule}</span>
          <span class="text-on-surface font-semibold shrink-0">${trCnt}tr &bull; Peak ${fmtINR(pk, 0)}</span>
        </div>
      </div>`;
    }).join('');

    const cardsEl = el.querySelector('[data-lc-cards]');
    if (cardsEl) cardsEl.innerHTML = cardHtml;

    const kpiEl = el.querySelector('[data-lc-kpis]');
    if (kpiEl) {
      const kpiCls = compact ? 'p-2 rounded-lg bg-surface-container min-w-0' : 'p-2.5 rounded-lg bg-surface-container min-w-0';
      const valCls = compact ? 'font-data-mono-md text-[13px] font-bold block mt-0.5 whitespace-nowrap' : 'font-data-mono-lg text-[15px] font-bold block mt-0.5 whitespace-nowrap';
      const shortIdx = (name) => name === 'BANKNIFTY' ? 'BNF' : (name === 'NIFTY' ? 'NF' : (name === 'SENSEX' ? 'SX' : name));
      const peakSub = cap.peakMarginDate ? `${cap.peakMarginDate} (${cap.peakMarginIndices.map(shortIdx).join('+') || '--'})` : '--';
      kpiEl.innerHTML = `
        <div class="${kpiCls} border border-primary-container/40">
          <span class="font-label-caps text-[9.5px] text-profit block">RECOMMENDED CAPITAL</span>
          <b class="${valCls} text-profit">${fmtINR(cap.recommendedCapital, 0)}</b>
          <span class="font-data-mono-sm text-[9.5px] text-on-surface-variant block">Peak Margin + 1.5&times;DD (Zero-Rej)</span>
        </div>
        <div class="${kpiCls}">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">MIN SAFE CAPITAL</span>
          <b class="${valCls} text-primary">${fmtINR(cap.minCapital, 0)}</b>
          <span class="font-data-mono-sm text-[9.5px] text-on-surface-variant block">P95 (${fmtINR(cap.p95Margin, 0)}) + 1&times;DD</span>
        </div>
        <div class="${kpiCls}">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">PEAK INTRADAY MARGIN</span>
          <b class="${valCls} text-on-surface">${fmtINR(cap.peakMargin, 0)}</b>
          <span class="font-data-mono-sm text-[9.5px] text-on-surface-variant block truncate" title="${escapeHtml(peakSub)}">${escapeHtml(peakSub)}</span>
        </div>
        <div class="${kpiCls}">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">SCALED MAX DD</span>
          <b class="${valCls} text-loss">-${fmtINR(cap.maxDd, 0)}</b>
          <span class="font-data-mono-sm text-[9.5px] text-on-surface-variant block">R/DD ${cap.returnToDd.toFixed(1)}x &bull; ${scaled.length} tr</span>
        </div>
        <div class="${kpiCls} ${compact ? 'col-span-2 sm:col-span-1' : ''}">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">NET P&amp;L / EST ROI</span>
          <b class="${valCls} ${cap.netPnl >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(cap.netPnl, 0)}</b>
          <span class="font-data-mono-sm text-[9.5px] text-profit block">${cap.roiRecPct.toFixed(0)}% on Rec Cap</span>
        </div>`;
    }
    return cap;
  }

  function renderLotCapitalPanel(containerOrId, rawTrades, opts = {}) {
    const el = typeof containerOrId === 'string'
      ? (typeof document !== 'undefined' ? document.getElementById(containerOrId) : null)
      : containerOrId;
    if (!el) return computeRequiredCapital(rawTrades || [], _defaultLotMap());

    const id = el.id || 'lotcap-default';
    if (!_lotCapState[id]) {
      _lotCapState[id] = _defaultLotMap();
    }
    const compact = Boolean(opts.compact);
    _lotCapPayload[id] = {
      trades: Array.isArray(rawTrades) ? rawTrades : [],
      compact,
      onChange: typeof opts.onChange === 'function' ? opts.onChange : null
    };

    if (!el.querySelector('[data-lc-shell]')) {
      const pad = compact ? 'p-2.5' : 'p-3.5';
      el.innerHTML = `<section data-lc-shell="1" class="bg-surface-container-low glass-panel rounded-xl ${pad} space-y-2.5 border border-outline-variant/25 tabular-nums">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <span class="font-headline-md ${compact ? 'text-[13px]' : 'text-[14px]'} font-bold text-on-surface">Lot Size Filter &amp; Required Capital</span>
            <span class="px-2 py-0.5 rounded bg-primary-container/15 text-profit font-label-caps text-[9.5px] font-bold">INSTANT CLIENT-SIDE &bull; NO RERUN</span>
          </div>
          <div class="flex flex-wrap items-center gap-1 font-label-caps text-[9.5px]">
            <button type="button" data-lc-preset="1,1,1" class="px-2 py-1 rounded bg-surface-container-high hover:bg-primary-container hover:text-on-primary-fixed text-on-surface font-bold cursor-pointer">1L ALL</button>
            <button type="button" data-lc-preset="2,1,2" class="px-2 py-1 rounded bg-surface-container-high hover:bg-primary-container hover:text-on-primary-fixed text-profit font-bold cursor-pointer">2NF+1BNF+2SX</button>
            <button type="button" data-lc-preset="2,2,2" class="px-2 py-1 rounded bg-surface-container-high hover:bg-primary-container hover:text-on-primary-fixed text-on-surface font-bold cursor-pointer">2L ALL</button>
          </div>
        </div>
        <div data-lc-cards class="grid grid-cols-1 ${compact ? 'sm:grid-cols-3' : 'md:grid-cols-3'} gap-2"></div>
        <div data-lc-kpis class="grid grid-cols-2 ${compact ? 'sm:grid-cols-3' : 'lg:grid-cols-5'} gap-2"></div>
      </section>`;

      const shell = el.querySelector('[data-lc-shell]');
      shell.addEventListener('click', (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest('[data-lc-idx], [data-lc-preset]') : null;
        if (!btn) return;
        const cur = getLotCapitalState(id);
        const presetAttr = btn.getAttribute('data-lc-preset');
        if (presetAttr) {
          const parts = presetAttr.split(',').map((x) => Number(x));
          if (parts.length === 3) {
            setLotCapitalState(id, { NIFTY: parts[0], BANKNIFTY: parts[1], SENSEX: parts[2] });
          }
        } else {
          const idx = btn.getAttribute('data-lc-idx');
          const delta = Number(btn.getAttribute('data-lc-delta') || 0);
          if (idx && Object.prototype.hasOwnProperty.call(cur, idx)) {
            cur[idx] = Math.max(0, Math.min(10, cur[idx] + delta));
            setLotCapitalState(id, cur);
          }
        }
        _updateLotCapitalView(el, id);
        const latestPayload = _lotCapPayload[id];
        if (latestPayload && typeof latestPayload.onChange === 'function') {
          latestPayload.onChange(getLotCapitalState(id));
        }
      });
    }

    return _updateLotCapitalView(el, id);
  }

  function formatMaxDailyLossSummary(snap) {
    const s = snap || {};
    const prof = String(s.strategy_profile || (s.strategy_config && s.strategy_config.strategy_profile) || 'NIFTY_04011_ST').toUpperCase();
    const isCustom = Boolean(s.is_custom_max_daily_loss);
    const maxLoss = Number(s.max_daily_loss || 5000);
    const amt = fmtINR(maxLoss, 0);
    if (isCustom) {
      return {
        headline: `-${amt} TOTAL`,
        subline: 'CUSTOM • ALL 3 COMBINED',
        compact: `-${amt} TOTAL (CUSTOM)`
      };
    }
    if (prof === 'NIFTY_04011_ST') {
      return {
        headline: `-${amt} / IDX`,
        subline: 'NF & SX CAP • BNF OPEN',
        compact: `-${amt}/IDX (NF/SX) • BNF OPEN`
      };
    }
    return {
      headline: `-${amt} TOTAL`,
      subline: 'AUTO • PORTFOLIO CAP',
      compact: `-${amt} (AUTO)`
    };
  }

  function formatProfitLockTiers(tiers) {
    let pairs = [];
    if (Array.isArray(tiers)) {
      pairs = tiers
        .filter((it) => Array.isArray(it) && it.length >= 2 && Number(it[0]) > 0)
        .map((it) => [Number(it[0]), Number(it[1])]);
    } else if (typeof tiers === 'string' && tiers.trim()) {
      tiers.split(',').forEach((chunk) => {
        const parts = chunk.trim().split(':');
        if (parts.length >= 2) {
          const t = Number(parts[0].trim());
          const l = Number(parts[1].trim());
          if (Number.isFinite(t) && Number.isFinite(l) && t > 0 && l < t) pairs.push([t, l]);
        }
      });
    }
    if (!pairs.length) return '';
    const fmtK = (v) => {
      const av = Math.abs(v);
      const sign = v < 0 ? '-' : '';
      if (av >= 1000) {
        const k = av / 1000;
        return `${sign}${Number.isInteger(k) ? k : Number(k.toFixed(1))}k`;
      }
      return `${sign}${Math.round(av)}`;
    };
    return pairs.map(([t, l]) => `${fmtK(t)}→${fmtK(l)}`).join(' | ');
  }

  function formatTrailingEngineLabel(snap) {
    const s = snap || {};
    const cfg = s.strategy_config || {};
    const prof = String(s.strategy_profile || cfg.strategy_profile || 'NIFTY_04011_ST').toUpperCase();
    const period = Number(cfg.supertrend_period || 10);
    const mult = Number(cfg.supertrend_multiplier || (prof === 'NIFTY_04011_ST' ? 4 : 3));
    const beTime = String(cfg.nifty_04011_be_after_time || '12:00');
    const sqTime = String(cfg.auto_squareoff_time || '15:20');
    const comb = s.combined_profit_lock || {};
    const combEnabled = comb.enabled !== undefined ? Boolean(comb.enabled) : Boolean(cfg.combined_profit_lock_enabled);
    const combFloor = comb.locked_floor_mtm;
    const combPeak = Number(comb.peak_mtm || 0);
    let combTag = '';
    if (combEnabled) {
      if (combFloor !== null && combFloor !== undefined) {
        combTag = `COMB LOCKED +₹${Math.round(Number(combFloor) / 100) / 10}k (Pk ₹${Math.round(combPeak / 100) / 10}k)`;
      } else {
        const stK = Math.round(Number(comb.start_mtm ?? cfg.combined_profit_lock_start_mtm ?? 8000) / 1000);
        const rPct = Math.round(Number(comb.ratio ?? cfg.combined_profit_lock_ratio ?? 0.5) * 100);
        combTag = `Comb ${stK}k→${Math.round(stK * rPct / 100)}k (${rPct}%)`;
      }
    }
    if (prof === 'NIFTY_04011_ST') {
      const tiersLbl = formatProfitLockTiers(cfg.nifty_04011_profit_lock_tiers);
      const baseSub = tiersLbl ? `${beTime}+ ${tiersLbl} • ${sqTime} EOD` : `${beTime} BE • ${sqTime} EOD`;
      return {
        headline: (combFloor !== null && combFloor !== undefined)
          ? `LOCK +₹${Math.round(Number(combFloor)).toLocaleString('en-IN')}`
          : `ST (${period}, ${mult}) TRAIL`,
        subline: combTag ? `${combTag} • ${baseSub}` : baseSub
      };
    }
    return {
      headline: `ST (${period}, ${mult}) LINE`,
      subline: combTag ? `${combTag} • ${prof.replace(/_/g, ' ')}` : prof.replace(/_/g, ' ')
    };
  }

  function renderSlippageAuditCard(containerOrId, audit, opts = {}) {
    const el = typeof containerOrId === 'string' ? document.getElementById(containerOrId) : containerOrId;
    if (!el) return;
    const compact = Boolean(opts.compact);
    const data = (audit && typeof audit === 'object') ? audit : {};
    const daysLogged = Number(data.days_logged || 0);
    const targetDays = Number(data.target_days || 28);
    const totalTrades = Number(data.total_trades || 0);
    const verdict = String(data.verdict || 'NO_DATA').toUpperCase();
    const avgIn = Number(data.avg_entry_slippage_pts || 0);
    const avgOut = Number(data.avg_exit_slippage_pts || 0);
    const avgRt = Number(data.avg_rt_slippage_pts || 0);
    const totalSlipRs = Number(data.total_slippage_rs || 0);
    const totalNet = Number(data.total_net_pnl || 0);
    const byIndex = data.by_index || {};
    const recent = Array.isArray(data.recent_trades) ? data.recent_trades : [];

    const badgeMeta = {
      GREEN: { cls: 'bg-primary-container/15 text-profit border-primary-container/30', label: 'WITHIN NORMAL LIMIT' },
      AMBER: { cls: 'bg-amber-tactical/15 text-amber-tactical border-amber-tactical/30', label: 'VOLATILE ZONE' },
      RED: { cls: 'bg-error-container/25 text-loss border-loss/30', label: 'EXCEEDS LIMIT' },
      NO_DATA: { cls: 'bg-surface-container text-on-surface-variant border-outline-variant/40', label: 'AWAITING FILLS' }
    };
    const vInfo = badgeMeta[verdict] || badgeMeta.NO_DATA;
    const fmtSlipPts = (v) => {
      const n = Number(v || 0);
      return `${n > 0 ? '+' : ''}${n.toFixed(2)}pt`;
    };
    const csvHref = `${getApiBase()}/api/slippage/csv`;
    const pctDone = Math.min(100, Math.round((daysLogged / Math.max(1, targetDays)) * 100));

    const indicesOrder = ['NIFTY', 'BANKNIFTY', 'SENSEX'];
    const idxCardsHtml = indicesOrder.map((idx) => {
      const row = byIndex[idx] || {};
      const cnt = Number(row.trades || 0);
      const st = String(row.status || 'NO_DATA').toUpperCase();
      const sb = badgeMeta[st] || badgeMeta.NO_DATA;
      const normLim = Number(row.normal_limit_pts || (idx === 'NIFTY' ? 3 : 6));
      const volLim = Number(row.volatile_limit_pts || (idx === 'NIFTY' ? 4 : 10));
      const rt = Number(row.avg_rt_pts || 0);
      const rIn = Number(row.avg_entry_pts || 0);
      const rOut = Number(row.avg_exit_pts || 0);
      const rRs = Number(row.total_slippage_rs || 0);
      const rtColor = st === 'RED' ? 'text-loss' : (st === 'AMBER' ? 'text-amber-tactical' : (cnt ? 'text-profit' : 'text-on-surface-variant'));
      return `<div class="rounded-lg bg-surface-container-lowest/75 border border-outline-variant/30 p-space-sm space-y-1">
        <div class="flex items-center justify-between gap-1">
          <span class="font-headline-md text-[13px] font-bold text-on-surface">${escapeHtml(idx)}</span>
          <span class="px-1.5 py-0.5 rounded border font-label-caps text-[9.5px] font-bold ${sb.cls}">${escapeHtml(st === 'NO_DATA' ? 'NO DATA' : st)}</span>
        </div>
        <div class="flex items-baseline justify-between gap-2 font-data-mono-sm tabular-nums">
          <span class="font-bold text-[14px] ${rtColor}">${cnt ? fmtSlipPts(rt) : '--'}</span>
          <span class="text-on-surface-variant text-[10.5px]">Limit &le;${normLim}pt (Vol ${volLim}pt)</span>
        </div>
        <div class="flex items-center justify-between text-[10.5px] font-data-mono-sm text-on-surface-variant tabular-nums">
          <span>In ${cnt ? fmtSlipPts(rIn) : '--'} / Out ${cnt ? fmtSlipPts(rOut) : '--'}</span>
          <span>${cnt}T &bull; ${fmtINR(rRs, 0)}</span>
        </div>
      </div>`;
    }).join('');

    const shownTrades = recent.slice(0, compact ? 5 : 10);
    const rowsHtml = shownTrades.length
      ? `<div class="overflow-x-auto"><table class="w-full text-left font-data-mono-sm tabular-nums text-[11px]">
          <thead><tr class="border-b border-outline-variant/40 text-on-surface-variant font-label-caps text-[10px]">
            <th class="py-1.5 pr-2">Date</th>
            <th class="py-1.5 pr-2">Mode</th>
            <th class="py-1.5 pr-2">Symbol</th>
            <th class="py-1.5 pr-2">Sig In &rarr; Fill</th>
            <th class="py-1.5 pr-2">Sig Out &rarr; Fill</th>
            <th class="py-1.5 pr-2">RT Slip</th>
            <th class="py-1.5 text-right">Net P&amp;L</th>
          </tr></thead>
          <tbody>${shownTrades.map((t) => {
            const rt = Number(t.total_slippage_pts || 0);
            const rtRs = Number(t.total_slippage_rs || 0);
            const sigIn = Number(t.signal_entry_ltp || t.entry_price || 0);
            const fillIn = Number(t.entry_price || 0);
            const sigOut = Number(t.signal_exit_ltp || t.exit_price || 0);
            const fillOut = Number(t.exit_price || 0);
            const net = Number(t.net_pnl || 0);
            const idxBench = (byIndex[String(t.index_name || '').toUpperCase()] || {}).normal_limit_pts || 6;
            const slipCls = rt > idxBench ? 'text-loss' : (rt > 0 ? 'text-amber-tactical' : 'text-profit');
            return `<tr class="border-b border-outline-variant/20">
              <td class="py-1.5 pr-2 whitespace-nowrap">${escapeHtml(String(t.date || '').slice(5))} ${escapeHtml(String(t.exit_time || '').slice(0, 5))}</td>
              <td class="py-1.5 pr-2"><span class="px-1 py-0.5 rounded bg-surface-container text-[9.5px] font-bold">${escapeHtml(t.mode || 'PAPER')}</span></td>
              <td class="py-1.5 pr-2 font-bold truncate max-w-[140px]">${escapeHtml(t.tradingsymbol || t.index_name || '')}</td>
              <td class="py-1.5 pr-2 whitespace-nowrap">₹${sigIn.toFixed(1)} &rarr; <b>₹${fillIn.toFixed(1)}</b></td>
              <td class="py-1.5 pr-2 whitespace-nowrap">₹${sigOut.toFixed(1)} &rarr; <b>₹${fillOut.toFixed(1)}</b></td>
              <td class="py-1.5 pr-2 whitespace-nowrap font-bold ${slipCls}">${fmtSlipPts(rt)} (${fmtSignedINR(rtRs, 0)})</td>
              <td class="py-1.5 text-right whitespace-nowrap font-bold ${net >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(net, 0)}</td>
            </tr>`;
          }).join('')}</tbody>
        </table></div>`
      : `<div class="rounded-lg bg-surface-container-lowest/60 border border-dashed border-outline-variant/45 p-space-sm text-center text-[11.5px] text-on-surface-variant">
          <span class="font-semibold text-on-surface">4-Week 1-Lot Tracking Ready:</span> Every <span class="text-profit font-semibold">PAPER</span> or <span class="text-profit font-semibold">LIVE</span> trade will automatically log its <span class="text-on-surface">Signal LTP vs Actual Fill Price</span> here across NIFTY (&le;3pt), BANKNIFTY (&le;6pt), and SENSEX (&le;6pt).
        </div>`;

    patchHtml(el, `<div class="bg-surface-container-low glass-panel rounded-xl p-space-md shadow-xl space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant/35 pb-2">
        <div class="flex items-center gap-2 min-w-0">
          <span class="material-symbols-outlined text-profit text-[18px]">fact_check</span>
          <div class="min-w-0">
            <h3 class="font-headline-md text-[14px] font-bold text-on-surface truncate">4-Week Live Slippage Audit (Signal LTP vs Fill)</h3>
            <span class="font-label-caps text-[10px] text-on-surface-variant">${daysLogged} / ${targetDays} DAYS LOGGED (${pctDone}%) &bull; ${totalTrades} TRADES</span>
          </div>
        </div>
        <div class="flex items-center gap-2 flex-wrap">
          <span class="px-2 py-0.5 rounded border font-label-caps text-[10px] font-bold ${vInfo.cls}">${escapeHtml(vInfo.label)}</span>
          <a href="${escapeHtml(csvHref)}" class="px-2.5 py-1 rounded bg-surface-container hover:bg-surface-high text-on-surface font-label-caps text-[10px] font-bold flex items-center gap-1">
            <span class="material-symbols-outlined text-[14px]">download</span>CSV
          </a>
        </div>
      </div>

      <div class="grid ${compact ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-4'} gap-2 font-data-mono-sm tabular-nums">
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">AVG ENTRY SLIP</span>
          <span class="font-bold text-[13px] ${avgIn > 3 ? 'text-amber-tactical' : 'text-on-surface'}">${totalTrades ? fmtSlipPts(avgIn) : '--'}</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">AVG EXIT SLIP</span>
          <span class="font-bold text-[13px] ${avgOut > 3 ? 'text-amber-tactical' : 'text-on-surface'}">${totalTrades ? fmtSlipPts(avgOut) : '--'}</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">AVG ROUND-TRIP</span>
          <span class="font-bold text-[13px] ${verdict === 'RED' ? 'text-loss' : (verdict === 'AMBER' ? 'text-amber-tactical' : 'text-profit')}">${totalTrades ? fmtSlipPts(avgRt) : '--'}</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">SLIP COST / NET P&amp;L</span>
          <span class="font-bold text-[12px] text-on-surface">${fmtINR(totalSlipRs, 0)} / <span class="${totalNet >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(totalNet, 0)}</span></span>
        </div>
      </div>

      <div class="grid ${compact ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-3'} gap-2">
        ${idxCardsHtml}
      </div>

      ${rowsHtml}
    </div>`);
  }

  function renderDailyEodSummaryCard(containerOrId, summary, opts = {}) {
    const el = typeof containerOrId === 'string' ? document.getElementById(containerOrId) : containerOrId;
    if (!el) return;
    const compact = Boolean(opts.compact);
    const s = (summary && typeof summary === 'object') ? summary : {};
    const dt = String(s.date || '--');
    const wd = String(s.weekday || '');
    const mode = String(s.mode || 'LIVE');
    const isLatest = Boolean(s.is_latest_session);
    const total = Number(s.total_trades || 0);
    const wins = Number(s.wins || 0);
    const losses = Number(s.losses || 0);
    const wr = Number(s.win_rate_pct || 0);
    const gross = Number(s.gross_pnl || 0);
    const charges = Number(s.charges_est || 0);
    const net = Number(s.net_pnl || 0);
    const avgSlip = Number(s.avg_rt_slippage_pts || 0);
    const slipRs = Number(s.total_slippage_rs || 0);
    const verdict = String(s.verdict || 'FLAT_DAY').toUpperCase();
    const trades = Array.isArray(s.trades) ? s.trades : [];
    const good = Array.isArray(s.good) ? s.good : [];
    const bad = Array.isArray(s.bad) ? s.bad : [];

    const badgeMap = {
      GREEN_DAY: { cls: 'bg-primary-container/15 text-profit border-primary-container/30', label: 'GREEN DAY' },
      RED_DAY: { cls: 'bg-error-container/25 text-loss border-loss/30', label: 'RED DAY' },
      FLAT_DAY: { cls: 'bg-surface-container text-on-surface-variant border-outline-variant/40', label: 'NO TRADES' }
    };
    const bInfo = badgeMap[verdict] || badgeMap.FLAT_DAY;

    const tradesHtml = trades.length
      ? `<div class="overflow-x-auto"><table class="w-full text-left font-data-mono-sm tabular-nums text-[11px]">
          <thead><tr class="border-b border-outline-variant/40 text-on-surface-variant font-label-caps text-[10px]">
            <th class="py-1.5 pr-2">Symbol</th>
            <th class="py-1.5 pr-2">Time</th>
            <th class="py-1.5 pr-2">Entry &rarr; Exit</th>
            <th class="py-1.5 pr-2">Slip</th>
            <th class="py-1.5 pr-2">Reason</th>
            <th class="py-1.5 text-right">Net P&amp;L</th>
          </tr></thead>
          <tbody>${trades.map((t) => {
            const tNet = Number(t.net_pnl || 0);
            const tSlip = Number(t.total_slippage_pts || 0);
            return `<tr class="border-b border-outline-variant/20">
              <td class="py-1.5 pr-2 font-bold truncate max-w-[140px]">${escapeHtml(t.tradingsymbol || t.index_name || '')}</td>
              <td class="py-1.5 pr-2 whitespace-nowrap text-on-surface-variant">${escapeHtml(String(t.entry_time || '').slice(0, 5))}&rarr;${escapeHtml(String(t.exit_time || '').slice(0, 5))}</td>
              <td class="py-1.5 pr-2 whitespace-nowrap">₹${Number(t.entry_price || 0).toFixed(1)} &rarr; ₹${Number(t.exit_price || 0).toFixed(1)}</td>
              <td class="py-1.5 pr-2 whitespace-nowrap ${tSlip > 0 ? 'text-amber-tactical' : 'text-profit'}">${tSlip >= 0 ? '+' : ''}${tSlip.toFixed(2)}pt</td>
              <td class="py-1.5 pr-2 whitespace-nowrap text-on-surface-variant">${escapeHtml(t.exit_reason || '--')}</td>
              <td class="py-1.5 text-right whitespace-nowrap font-bold ${tNet >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(tNet, 0)}</td>
            </tr>`;
          }).join('')}</tbody>
        </table></div>`
      : `<div class="rounded-lg bg-surface-container-lowest/60 border border-dashed border-outline-variant/40 p-space-sm text-center text-[11.5px] text-on-surface-variant">
          Auto EOD Review fires automatically at <span class="text-on-surface font-semibold">15:35 IST</span> after market close (or click <b>Send Review</b> anytime).
        </div>`;

    const goodHtml = (good.length ? good : ['No trades executed yet for this session.'])
      .map((item) => `<li class="flex items-start gap-1.5"><span class="text-profit font-bold shrink-0">+</span><span>${escapeHtml(item)}</span></li>`)
      .join('');
    const badHtml = (bad.length ? bad : ['No risk or slippage issues flagged.'])
      .map((item) => `<li class="flex items-start gap-1.5"><span class="text-amber-tactical font-bold shrink-0">!</span><span>${escapeHtml(item)}</span></li>`)
      .join('');

    const eodChanged = patchHtml(el, `<div class="bg-surface-container-low glass-panel rounded-xl p-space-md shadow-xl space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant/35 pb-2">
        <div class="flex items-center gap-2 min-w-0">
          <span class="material-symbols-outlined text-profit text-[18px]">summarize</span>
          <div class="min-w-0">
            <h3 class="font-headline-md text-[14px] font-bold text-on-surface truncate">End-of-Day Trade Summary &amp; Review</h3>
            <span class="font-label-caps text-[10px] text-on-surface-variant">${escapeHtml(dt)} ${wd ? '(' + escapeHtml(wd) + ')' : ''} &bull; ${escapeHtml(mode)}${isLatest ? ' &bull; LATEST SESSION' : ''}</span>
          </div>
        </div>
        <div class="flex items-center gap-2 flex-wrap">
          <span class="px-2 py-0.5 rounded border font-label-caps text-[10px] font-bold ${bInfo.cls}">${escapeHtml(bInfo.label)}</span>
          <button type="button" data-eod-send-tg class="px-2.5 py-1 rounded bg-surface-container hover:bg-surface-high text-on-surface font-label-caps text-[10px] font-bold flex items-center gap-1 cursor-pointer">
            <span class="material-symbols-outlined text-[14px]">send</span>TELEGRAM
          </button>
        </div>
      </div>

      <div class="grid ${compact ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-4'} gap-2 font-data-mono-sm tabular-nums">
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">TRADES (W / L)</span>
          <span class="font-bold text-[13px] text-on-surface">${total} (${wins}W / ${losses}L &bull; ${wr.toFixed(0)}%)</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">NET P&amp;L</span>
          <span class="font-bold text-[13px] ${net >= 0 ? 'text-profit' : 'text-loss'}">${fmtSignedINR(net, 2)}</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">GROSS / CHARGES</span>
          <span class="font-bold text-[12px] text-on-surface">${fmtSignedINR(gross, 0)} / ${fmtINR(charges, 0)}</span>
        </div>
        <div class="rounded-lg bg-surface-container-lowest/65 px-2.5 py-1.5">
          <span class="font-label-caps text-[9.5px] text-on-surface-variant block">AVG SLIP / COST</span>
          <span class="font-bold text-[12px] ${avgSlip > 0 ? 'text-amber-tactical' : 'text-profit'}">${total ? (avgSlip >= 0 ? '+' : '') + avgSlip.toFixed(2) + 'pt' : '--'} (${fmtINR(slipRs, 0)})</span>
        </div>
      </div>

      ${tradesHtml}

      <div class="grid ${compact ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-2'} gap-2.5">
        <div class="rounded-lg bg-primary-container/10 border border-primary-container/25 p-space-sm space-y-1.5">
          <div class="flex items-center gap-1.5 font-label-caps text-[10.5px] font-bold text-profit">
            <span class="material-symbols-outlined text-[15px]">thumb_up</span>
            <span>GOOD OF THE DAY</span>
          </div>
          <ul class="space-y-1 text-[11.5px] text-on-surface">${goodHtml}</ul>
        </div>
        <div class="rounded-lg bg-secondary-container/10 border border-loss/25 p-space-sm space-y-1.5">
          <div class="flex items-center gap-1.5 font-label-caps text-[10.5px] font-bold text-loss">
            <span class="material-symbols-outlined text-[15px]">warning</span>
            <span>BAD &amp; WATCH-OUTS</span>
          </div>
          <ul class="space-y-1 text-[11.5px] text-on-surface">${badHtml}</ul>
        </div>
      </div>
    </div>`);

    if (!eodChanged) return;
    const sendBtn = el.querySelector('[data-eod-send-tg]');
    if (sendBtn && global.AutoORB && global.AutoORB.api && global.AutoORB.api.sendEodReviewTelegram) {
      sendBtn.addEventListener('click', async () => {
        try {
          const res = await global.AutoORB.api.sendEodReviewTelegram();
          showToast((res && res.message) || 'EOD review dispatched.', Boolean(res && res.ok));
        } catch (err) {
          showToast((err && err.message) || 'Failed to send EOD review.', false);
        }
      });
    }
  }

  // ---------- Zen Mode (1-Lot Normalized View / Hide ₹ / Kill-Switch Guard) ----------
  const ZEN_STORAGE_KEY = 'autoorb_zen_mode';
  const zen = {
    getMode() {
      try {
        const v = String(localStorage.getItem(ZEN_STORAGE_KEY) || '1LOT').toUpperCase();
        return v === 'HIDE' ? 'HIDE' : '1LOT';
      } catch (_e) {
        return '1LOT';
      }
    },
    setMode(mode) {
      const m = String(mode || '1LOT').toUpperCase();
      const valid = m === 'HIDE' ? 'HIDE' : '1LOT';
      try {
        localStorage.setItem(ZEN_STORAGE_KEY, valid);
      } catch (_e) {}
      return valid;
    },
    cycleMode() {
      const cur = zen.getMode();
      const next = cur === '1LOT' ? 'HIDE' : '1LOT';
      return zen.setMode(next);
    },
    getLotsForIndex(indexName, qty, snap) {
      const idx = String(indexName || '').toUpperCase();
      const unit = INDEX_LOT_SIZES[idx] || 0;
      const q = Number(qty || 0);
      if (unit > 0 && q > 0) {
        return Math.max(1, Math.round(q / unit));
      }
      const cfgLots = Number(snap && snap.indices && snap.indices[idx] && snap.indices[idx].radar && snap.indices[idx].radar.lots);
      return Math.max(1, Number.isFinite(cfgLots) && cfgLots > 0 ? cfgLots : 1);
    },
    getLotsForSymbol(tsym, qty, snap) {
      const s = String(tsym || '').toUpperCase();
      let idx = '';
      if (s.startsWith('BANKNIFTY')) idx = 'BANKNIFTY';
      else if (s.startsWith('SENSEX')) idx = 'SENSEX';
      else if (s.startsWith('NIFTY')) idx = 'NIFTY';
      return zen.getLotsForIndex(idx, qty, snap);
    },
    normalizeSnapMtm(snap) {
      const rawMtm = Number((snap && snap.mtm_pnl) || 0);
      const rawReal = Number((snap && snap.realized_pnl) || 0);
      const rawUnreal = rawMtm - rawReal;
      const mode = zen.getMode();
      if (mode !== '1LOT') {
        return {
          mtm: rawMtm,
          realized: rawReal,
          unrealized: rawUnreal,
          isNormalized: false,
          badge: mode === 'HIDE' ? 'ZEN HIDE' : ''
        };
      }
      const completed = (snap && Array.isArray(snap.completed_trades)) ? snap.completed_trades : [];
      const positions = (snap && Array.isArray(snap.positions)) ? snap.positions : [];
      if (positions.length === 0 && completed.length === 0 && rawMtm !== 0) {
        const enMap = (snap && snap.enabled_indices) || { NIFTY: true, BANKNIFTY: true, SENSEX: true };
        const idxEntries = Object.entries((snap && snap.indices) || {}).filter(([k]) => enMap[k] !== false);
        let lotSum = 0;
        let lotCnt = 0;
        idxEntries.forEach(([k, info]) => {
          const l = Number(info && info.radar && info.radar.lots) || 1;
          lotSum += Math.max(1, l);
          lotCnt += 1;
        });
        const avgLots = lotCnt > 0 ? Math.max(1, lotSum / lotCnt) : 1;
        return {
          mtm: rawMtm / avgLots,
          realized: rawReal / avgLots,
          unrealized: rawUnreal / avgLots,
          isNormalized: true,
          badge: '1-LOT VIEW'
        };
      }
      let real1L = 0;
      let unreal1L = 0;
      completed.forEach((t) => {
        const lots = t.index_name
          ? zen.getLotsForIndex(t.index_name, t.quantity, snap)
          : zen.getLotsForSymbol(t.tradingsymbol, t.quantity, snap);
        real1L += Number(t.net_pnl || 0) / lots;
      });
      positions.forEach((p) => {
        const lots = zen.getLotsForIndex(p.index_name, p.initial_qty || p.remaining_qty, snap);
        real1L += Number(p.realized_pnl || 0) / lots;
        unreal1L += Number(p.unrealized_pnl || 0) / lots;
      });
      return {
        mtm: real1L + unreal1L,
        realized: real1L,
        unrealized: unreal1L,
        isNormalized: true,
        badge: '1-LOT VIEW'
      };
    },
    formatPnl(rawVal, opts = {}) {
      const { decimals = 2, lots = 1, pts = null, maskText = 'ZEN •••' } = opts;
      const mode = zen.getMode();
      if (mode === 'HIDE') {
        if (pts !== null && pts !== undefined && Number.isFinite(Number(pts))) {
          const pv = Number(pts);
          return { text: `${pv >= 0 ? '+' : ''}${pv.toFixed(1)} pts`, cls: pv >= 0 ? 'text-profit' : 'text-loss' };
        }
        return { text: maskText, cls: 'text-on-surface-variant' };
      }
      if (mode === '1LOT') {
        const v = Number(rawVal || 0) / Math.max(1, Number(lots || 1));
        return { text: fmtSignedINR(v, decimals), cls: v >= 0 ? 'text-profit' : 'text-loss' };
      }
      const v = Number(rawVal || 0);
      return { text: fmtSignedINR(v, decimals), cls: v >= 0 ? 'text-profit' : 'text-loss' };
    },
    buildKillGuardSummary(snap) {
      const positions = (snap && Array.isArray(snap.positions)) ? snap.positions : [];
      if (!positions.length) return '';
      let alignedCount = 0;
      positions.forEach((p) => {
        const idx = String(p.index_name || '').toUpperCase();
        const stDir = Number((snap.indices && snap.indices[idx] && (snap.indices[idx].supertrend_dir ?? (snap.indices[idx].radar && snap.indices[idx].radar.supertrend_dir))) || 0);
        const sig = String(p.signal_type || p.tradingsymbol || '').toUpperCase();
        const isCE = sig.includes('CE') || /C\d{4,}$/.test(sig);
        const isPE = sig.includes('PE') || /P\d{4,}$/.test(sig);
        if ((isCE && stDir === 1) || (isPE && stDir === -1)) {
          alignedCount += 1;
        }
      });
      const n = positions.length;
      if (alignedCount === n) {
        const tm = snap && snap.trend_meter;
        if (tm && tm.level === 'HIGH') {
          const tags = Array.isArray(tm.signals) && tm.signals.length ? tm.signals.join(' + ') : 'COILED / SYNCED';
          return `HIGH RALLY DAY (${tags}): All ${n} open position(s) are still inside Supertrend rules. Avoid cutting a big trend winner early — only liquidate in a real emergency.`;
        }
        return `Strategy Guard: All ${n} open position(s) are still inside Supertrend rules. Avoid impulse exits on normal pullbacks — only liquidate in a real emergency.`;
      }
      return `Strategy Guard: ${n} open position(s) active. Confirm you want to override AutoORB and square off at market.`;
    },
    buttonMeta(mode) {
      const m = mode || zen.getMode();
      if (m === 'HIDE') {
        return { label: 'ZEN: HIDE ₹', shortLabel: 'HIDE', title: 'Zen Mode: Rupee P&L Hidden (click for 1-Lot View)', active: true };
      }
      return { label: 'ZEN: 1-LOT', shortLabel: '1L', title: 'Zen Mode: Showing 1-Lot Normalized P&L (click to hide ₹)', active: true };
    }
  };

  function renderTrendMeterStrip(containerOrId, tm, opts = {}) {
    const el = typeof containerOrId === 'string'
      ? (typeof document !== 'undefined' ? document.getElementById(containerOrId) : null)
      : containerOrId;
    if (!el) return;
    const compact = Boolean(opts.compact);
    if (!tm || typeof tm !== 'object') {
      if (el.dataset.tmSig !== '') {
        el.dataset.tmSig = '';
        el.innerHTML = '';
      }
      return;
    }
    const cpr = tm.cpr || {};
    const syn = tm.synced || {};
    const tmSig = JSON.stringify([
      compact,
      tm.level,
      tm.headline,
      tm.advice,
      tm.plan_b_action,
      tm.schedule_tip,
      opts.resetPlanBFn || '',
      Boolean(tm.nr7),
      tm.nr7_days,
      Boolean(tm.tight_prev_day),
      tm.prev_range_pct,
      Boolean(tm.ready),
      Boolean(cpr.inside_cpr),
      cpr.width_pts,
      cpr.type,
      cpr.open_vs_cpr,
      syn.direction,
      syn.count,
    ]);
    if (el.dataset.tmSig === tmSig && el.children.length > 0) {
      return;
    }
    el.dataset.tmSig = tmSig;
    const lvl = String(tm.level || 'WAITING').toUpperCase();
    const isHigh = lvl === 'HIGH';
    const isCaution = lvl === 'CAUTION';
    const cardToneCls = isHigh ? 'trend-radar-3d--high' : (isCaution ? 'trend-radar-3d--caution' : 'trend-radar-3d--normal');
    const beaconCls = isHigh ? 'trend-beacon' : (isCaution ? 'trend-beacon trend-beacon--caution' : 'trend-beacon trend-beacon--normal');
    const segLitCls = isHigh ? 'is-lit-high' : (isCaution ? 'is-lit-caution' : 'is-lit-normal');
    const pillCls = isHigh
      ? 'bg-emerald-500/20 text-profit border border-emerald-400/55'
      : isCaution
        ? 'bg-amber-500/20 text-amber-tactical border border-amber-400/55'
        : 'bg-sky-500/15 text-on-surface border border-sky-400/40';
    const ico = isHigh ? 'rocket_launch' : (isCaution ? 'warning' : 'insights');
    const synDir = String(syn.direction || 'NONE');
    const synCnt = Number(syn.count || 0);
    const synGood = synCnt >= 2 && (synDir === 'CE' || synDir === 'PE');
    const cprGood = Boolean(cpr.inside_cpr || cpr.type === 'NARROW');
    const cprWarn = cpr.open_vs_cpr === 'INSIDE';
    const score = (tm.nr7 ? 1 : 0) + (tm.tight_prev_day ? 1 : 0) + (cprGood ? 1 : 0) + (synGood ? 1 : 0);
    const biasTxt = synGood
      ? `${synDir === 'PE' ? 'BEARISH' : 'BULLISH'} ${synCnt}/3 ${synDir}`
      : (isHigh ? 'COILED TREND' : (isCaution ? 'CHOP RISK' : 'SCANNING'));
    const biasCls = synGood
      ? (synDir === 'PE' ? 'text-loss border-loss/45 bg-secondary-container/20' : 'text-profit border-emerald-400/50 bg-emerald-500/20')
      : (isCaution ? 'text-amber-tactical border-amber-400/50 bg-amber-500/15' : 'text-on-surface-variant border-outline-variant/35 bg-surface-container/60');

    const segsHtml = [0, 1, 2, 3].map(i => `<span class="trend-seg ${i < score ? segLitCls : ''}"></span>`).join('');
    const rngPctTxt = tm.ready ? `${Number(tm.prev_range_pct || 0).toFixed(2)}%` : '--';
    const cprShortVal = tm.ready ? `${Number(cpr.width_pts || 0).toFixed(0)}pt • ${escapeHtml(cpr.type || '')}` : '--';
    const cprSubVal = tm.ready ? `${cpr.inside_cpr ? 'INSIDE • ' : ''}${escapeHtml(cpr.open_vs_cpr || '')}` : 'WAITING';
    const isRevertPlanB = tm.plan_b_action === 'REVERT_PLAN_B';
    const isOverrideCand = tm.plan_b_action === 'OVERRIDE_CANDIDATE';
    const resetPlanBBtn = (isRevertPlanB && opts.resetPlanBFn)
      ? `<button type="button" onclick="${opts.resetPlanBFn}()" class="px-2 py-0.5 rounded-full bg-amber-500/20 hover:bg-amber-500/30 text-amber-tactical border border-amber-400/55 font-label-caps text-[9px] font-bold cursor-pointer whitespace-nowrap shrink-0" title="Restore Plan B weekday defaults">RESET PLAN B</button>`
      : '';

    if (compact) {
      const mAdviceBox = isRevertPlanB
        ? `<div class="bg-amber-500/12 border border-amber-400/40 rounded-xl px-2.5 py-1.5 flex items-center justify-between gap-2">
            <span class="font-body-sm text-[11px] font-semibold text-amber-tactical leading-snug">${escapeHtml(tm.advice || '')}</span>
            ${resetPlanBBtn}
          </div>`
        : isOverrideCand
          ? `<div class="bg-emerald-500/12 border border-emerald-400/40 rounded-xl px-2.5 py-1.5 font-body-sm text-[11px] font-semibold text-profit leading-snug">${escapeHtml(tm.advice || '')}</div>`
          : `<div class="font-body-sm text-[11.5px] font-semibold text-on-surface leading-snug">${escapeHtml(tm.advice || '')}</div>`;
      el.innerHTML = `<div class="trend-radar-3d ${cardToneCls} space-y-2.5">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2 min-w-0">
            <span class="${beaconCls}"></span>
            <span class="inline-flex items-center gap-1 font-headline-md text-[13px] font-bold tracking-tight uppercase truncate ${isHigh ? 'text-profit' : (isCaution ? 'text-amber-tactical' : 'text-on-surface')}">
              <span class="material-symbols-outlined text-[15px]">${ico}</span>
              ${escapeHtml(tm.headline || 'DAY TREND RADAR')}
            </span>
          </div>
          <span class="px-2 py-0.5 rounded-full border font-label-caps text-[9.5px] font-bold whitespace-nowrap shrink-0 ${biasCls}">${escapeHtml(biasTxt)}</span>
        </div>

        <div class="space-y-1">
          <div class="flex items-center justify-between font-label-caps text-[9px]">
            <span class="text-on-surface-variant font-bold tracking-wider">DAY TREND STRENGTH</span>
            <span class="font-bold tabular-nums ${isHigh ? 'text-profit' : (isCaution ? 'text-amber-tactical' : 'text-on-surface')}">${score} / 4 SIGNALS</span>
          </div>
          <div class="trend-meter-segs">${segsHtml}</div>
        </div>

        ${mAdviceBox}

        <div class="trend-grid-2x2 font-data-mono-sm">
          <div class="trend-metric-tile ${tm.nr7 ? 'is-on' : ''}">
            <span class="font-label-caps text-[8.5px] text-on-surface-variant">NR7 COIL</span>
            <b class="text-[11px] whitespace-nowrap ${tm.nr7 ? 'text-profit' : 'text-on-surface'}">${tm.nr7 ? '✓ YES (TIGHT)' : `NO${tm.nr7_days && tm.nr7_days < 7 ? ` (${tm.nr7_days}/7d)` : ''}`}</b>
          </div>
          <div class="trend-metric-tile ${tm.tight_prev_day ? 'is-on' : ''}">
            <span class="font-label-caps text-[8.5px] text-on-surface-variant">PREV DAY RNG</span>
            <b class="text-[11px] tabular-nums whitespace-nowrap ${tm.tight_prev_day ? 'text-profit' : 'text-on-surface'}">${tm.tight_prev_day ? '✓ ' : ''}${rngPctTxt}</b>
          </div>
          <div class="trend-metric-tile ${cprWarn ? 'is-warn' : (cprGood ? 'is-on' : '')}">
            <span class="font-label-caps text-[8.5px] text-on-surface-variant">CPR (${cprSubVal})</span>
            <b class="text-[11px] tabular-nums whitespace-nowrap ${cprWarn ? 'text-amber-tactical' : (cprGood ? 'text-profit' : 'text-on-surface')}">${cprShortVal}</b>
          </div>
          <div class="trend-metric-tile ${synGood ? 'is-on' : ''}">
            <span class="font-label-caps text-[8.5px] text-on-surface-variant">3-INDEX SYNC</span>
            <b class="text-[11px] whitespace-nowrap ${synGood ? 'text-profit' : 'text-on-surface'}">${synGood ? '✓ ' : ''}${synCnt}/3 ${escapeHtml(synDir)}</b>
          </div>
        </div>
      </div>`;
    } else {
      const chipBase = 'inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg font-data-mono-sm text-[10px] font-bold border whitespace-nowrap';
      const chipOn = 'bg-emerald-500/20 text-profit border-emerald-400/50';
      const chipWarn = 'bg-amber-500/20 text-amber-tactical border-amber-400/50';
      const chipOff = 'bg-surface-container/70 text-on-surface-variant border-outline-variant/30';
      const nr7Chip = tm.nr7
        ? `<span class="${chipBase} ${chipOn}">✓ NR7</span>`
        : `<span class="${chipBase} ${chipOff}">NR7: NO${tm.nr7_days && tm.nr7_days < 7 ? ` (${tm.nr7_days}/7d)` : ''}</span>`;
      const rngChip = `<span class="${chipBase} ${tm.tight_prev_day ? chipOn : chipOff}">${tm.tight_prev_day ? '✓ ' : ''}PREV RNG ${rngPctTxt}</span>`;
      const cprLabel = tm.ready
        ? `${cpr.inside_cpr ? 'INSIDE CPR • ' : ''}CPR ${Number(cpr.width_pts || 0).toFixed(0)}pt (${escapeHtml(cpr.type || '')} • ${escapeHtml(cpr.open_vs_cpr || '')})`
        : 'CPR: --';
      const cprChip = `<span class="${chipBase} ${cprWarn ? chipWarn : (cprGood ? chipOn : chipOff)}">${cprLabel}</span>`;
      const synChip = `<span class="${chipBase} ${synGood ? chipOn : chipOff}">${synGood ? '✓ ' : ''}SYNC ${synCnt}/3 ${escapeHtml(synDir)}</span>`;
      const adviceToneCls = isRevertPlanB ? 'text-amber-tactical' : (isOverrideCand ? 'text-profit' : 'text-on-surface');
      el.innerHTML = `<div class="trend-radar-3d ${cardToneCls} flex flex-wrap items-center justify-between gap-2.5">
        <div class="flex items-center gap-2.5 min-w-0 flex-wrap">
          <span class="${beaconCls}"></span>
          <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-label-caps text-[10px] font-bold shrink-0 ${pillCls}"><span class="material-symbols-outlined text-[14px]">${ico}</span>${escapeHtml(tm.headline || 'TREND METER')}</span>
          <span class="px-2 py-0.5 rounded-full border font-label-caps text-[9.5px] font-bold whitespace-nowrap ${biasCls}">${escapeHtml(biasTxt)} &bull; ${score}/4</span>
          <span class="font-data-mono-sm text-[11px] font-semibold leading-snug ${adviceToneCls}">${escapeHtml(tm.advice || '')}</span>
          ${resetPlanBBtn}
        </div>
        <div class="flex items-center gap-1.5 flex-wrap">${nr7Chip}${rngChip}${cprChip}${synChip}</div>
      </div>`;
    }
  }

  function renderIndexTrendTag(idx, tm, opts = {}) {
    const it = tm && tm.per_index && tm.per_index[idx];
    if (!it || typeof it !== 'object') return '';
    if (!it.ready) {
      return `<div class="px-2.5 py-1.5 rounded-xl bg-surface-container-low/65 border border-outline-variant/25 flex items-center justify-between gap-2 font-label-caps text-[9.5px] text-on-surface-variant">
        <span class="inline-flex items-center gap-1 font-bold"><span class="material-symbols-outlined text-[13px]">insights</span>TREND: SYNCING</span>
        <span class="opacity-75">Loading 5m history</span>
      </div>`;
    }
    const lvl = String(it.level || 'NORMAL').toUpperCase();
    const isHigh = lvl === 'HIGH';
    const isCaution = lvl === 'CAUTION';
    const cpr = it.cpr || {};
    const rngTxt = `${Number(it.prev_range_pct || 0).toFixed(2)}%`;
    const openPos = cpr.open_vs_cpr && cpr.open_vs_cpr !== 'PENDING' ? `·${cpr.open_vs_cpr}` : '';
    const cprShort = `${Number(cpr.width_pts || 0).toFixed(0)}pt ${cpr.type || ''}${openPos}`;
    const cueChips = [];
    if (it.nr7) cueChips.push('✓ NR7');
    if (it.tight_prev_day) cueChips.push('✓ TIGHT');
    if (cpr.inside_cpr) cueChips.push('✓ IN-CPR');
    else if (cpr.type === 'NARROW') cueChips.push('✓ NARROW CPR');

    const boxCls = isHigh
      ? 'bg-emerald-500/12 border-emerald-400/45'
      : isCaution
        ? 'bg-amber-500/12 border-amber-400/45'
        : 'bg-surface-container-low/65 border-outline-variant/25';
    const ico = isHigh ? 'rocket_launch' : (isCaution ? 'warning' : 'insights');
    const lblTxt = isHigh ? 'TREND COIL' : (isCaution ? 'OPEN IN-CPR' : 'NORMAL');
    const lblCls = isHigh ? 'text-profit' : (isCaution ? 'text-amber-tactical' : 'text-on-surface-variant');
    const chipCls = isHigh
      ? 'bg-emerald-500/20 text-profit border-emerald-400/45'
      : 'bg-surface-container/75 text-on-surface-variant border-outline-variant/30';

    const validDays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
    const todayWd = String(opts.todayWeekday || '');
    const showOverride = Boolean(opts.isOffToday && isHigh && validDays.includes(todayWd) && opts.overrideFn);
    const overrideBtn = showOverride
      ? `<button type="button" onclick="${opts.overrideFn}('${escapeHtml(idx)}','${escapeHtml(todayWd)}')" class="px-2 py-0.5 rounded-full bg-emerald-500/20 hover:bg-emerald-500/30 text-profit border border-emerald-400/55 font-label-caps text-[9px] font-bold cursor-pointer whitespace-nowrap shrink-0" title="Override Plan B and enable ${escapeHtml(idx)} for ${escapeHtml(todayWd)}">+ ON ${escapeHtml(todayWd)}</button>`
      : '';

    const cuesHtml = cueChips.length
      ? cueChips.map(c => `<span class="px-1.5 py-0.5 rounded border font-label-caps text-[8.5px] font-bold whitespace-nowrap ${chipCls}">${escapeHtml(c)}</span>`).join('')
      : '';
    const padCls = opts.compact ? 'px-2.5 py-1.5' : 'px-2.5 py-1.5';
    return `<div class="${padCls} rounded-xl border ${boxCls} flex items-center justify-between gap-2 flex-wrap">
      <div class="flex items-center gap-1.5 min-w-0 flex-wrap">
        <span class="inline-flex items-center gap-1 font-label-caps text-[9.5px] font-bold whitespace-nowrap ${lblCls}">
          <span class="material-symbols-outlined text-[13px]">${ico}</span>${lblTxt}
        </span>
        ${cuesHtml}
        <span class="font-data-mono-sm text-[9.5px] text-on-surface-variant tabular-nums whitespace-nowrap">R:${escapeHtml(rngTxt)} &bull; CPR:${escapeHtml(cprShort)}</span>
      </div>
      ${overrideBtn}
    </div>`;
  }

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
    ACCENT_THEMES,
    getAccent,
    setAccent,
    FONT_THEMES,
    getFont,
    setFont,
    icon,
    renderThemePalettePicker,
    renderTrendMeterStrip,
    renderIndexTrendTag,
    patchHtml,
    zen,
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
    renderInteractiveEquityCurve,
    renderIntradayMtmChart,
    computeBacktestInsights,
    renderBacktestInsights,
    buildDayWiseSummary,
    renderDayWiseTable,
    INDEX_LOT_SIZES,
    calculateTransactionCharges,
    scaleTradesByIndexLots,
    computeRequiredCapital,
    getLotCapitalState,
    setLotCapitalState,
    renderLotCapitalPanel,
    formatMaxDailyLossSummary,
    formatProfitLockTiers,
    formatTrailingEngineLabel,
    renderSlippageAuditCard,
    renderDailyEodSummaryCard,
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
      runBacktest: (payload = {}) => postJson('/api/backtest/run', payload, { timeoutMs: 60000 }),
      getSlippageSummary: (days = 28, mode = '') => request('/api/slippage/summary?days=' + encodeURIComponent(days) + (mode ? '&mode=' + encodeURIComponent(mode) : ''), { silent: true, timeoutMs: 15000 }),
      getEodSummary: () => request('/api/eod/summary', { silent: true, timeoutMs: 15000 }),
      sendEodReviewTelegram: () => postJson('/api/eod/send-telegram', {}),
      getPublicConfig: () => request('/api/config/public'),
      health: () => request('/health'),
      toggleMode: () => postJson('/api/toggle-mode'),
      killSwitch: () => postJson('/api/kill-switch'),
      oauthLogin: () => postJson('/api/oauth-login'),
      refreshBroker: () => postJson('/api/broker/refresh'),
      getBrokerArchive: (params = {}) => {
        const qs = new URLSearchParams();
        if (params.session_date) qs.set('session_date', params.session_date);
        if (params.start_date) qs.set('start_date', params.start_date);
        if (params.end_date) qs.set('end_date', params.end_date);
        if (params.limit) qs.set('limit', String(params.limit));
        const suffix = qs.toString() ? ('?' + qs.toString()) : '';
        return request('/api/broker/archive' + suffix, { silent: true, timeoutMs: 15000 });
      },
      syncBrokerArchive: () => postJson('/api/broker/archive/sync', {}),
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
      setEnabledIndices: (nifty, banknifty, sensex) => {
        const body = {};
        if (nifty !== undefined) body.nifty = Boolean(nifty);
        if (banknifty !== undefined) body.banknifty = Boolean(banknifty);
        if (sensex !== undefined) body.sensex = Boolean(sensex);
        return postJson('/api/settings/enabled-indices', body);
      },
      setWeekdaySchedule: (enabled, index_weekdays, index_weekday_band_pct) => {
        const body = {};
        if (enabled !== undefined) body.enabled = Boolean(enabled);
        if (index_weekdays !== undefined) body.index_weekdays = index_weekdays;
        if (index_weekday_band_pct !== undefined) body.index_weekday_band_pct = index_weekday_band_pct;
        return postJson('/api/settings/weekday-schedule', body);
      },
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
