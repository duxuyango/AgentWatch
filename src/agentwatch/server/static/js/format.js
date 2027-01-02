(function () {
  'use strict';

  const ACCENTS = {
    mint: { primary: '#5eead4', dim: 'rgba(94, 234, 212, 0.14)', border: 'rgba(94, 234, 212, 0.34)', rgb: '94,234,212' },
    glacier: { primary: '#60a5fa', dim: 'rgba(96, 165, 250, 0.15)', border: 'rgba(96, 165, 250, 0.36)', rgb: '96,165,250' },
    titanium: { primary: '#e2e8f0', dim: 'rgba(226, 232, 240, 0.12)', border: 'rgba(226, 232, 240, 0.32)', rgb: '226,232,240' },
    amber: { primary: '#f5b14c', dim: 'rgba(245, 177, 76, 0.15)', border: 'rgba(245, 177, 76, 0.38)', rgb: '245,177,76' },
  };

  function fmtTok(n) {
    const v = Number(n || 0);
    if (v >= 1e9) return (v / 1e9).toFixed(2).replace(/\.00$/, '') + 'B';
    if (v >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
    if (v >= 1e3) return (v / 1e3).toFixed(1).replace(/\.0$/, '') + 'K';
    return String(Math.round(v));
  }

  function fmtCost(c, decimals) {
    const v = Number(c || 0);
    if (v === 0) return '$0.00';
    if (typeof decimals === 'number') return '$' + v.toFixed(decimals);
    return v >= 10 ? '$' + v.toFixed(2) : '$' + v.toFixed(3);
  }

  function fmtAgo(ts, compact) {
    if (window.AWI18N && typeof window.AWI18N.fmtAgo === 'function') {
      return window.AWI18N.fmtAgo(ts, !!compact);
    }
    if (!ts) return '暂无记录';
    const d = Math.max(0, Math.floor(Date.now() / 1000 - ts));
    if (d < 60) return '刚刚';
    if (d < 3600) return compact ? `${Math.floor(d / 60)}m 前` : `${Math.floor(d / 60)} 分钟前`;
    if (d < 86400) return compact ? `${Math.floor(d / 3600)}h 前` : `${Math.floor(d / 3600)} 小时前`;
    return compact ? `${Math.floor(d / 86400)}d 前` : `${Math.floor(d / 86400)} 天前`;
  }

  function escHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function toolIcon(id, color, size) {
    const sz = size || 14;
    const k = String(id || '').toLowerCase();
    const col = color || '#8b91a0';
    if (k.includes('antigravity')) {
      return `<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="${col}" style="flex-shrink:0;"><path d="M12 3L4 21h3.2l2.1-5h5.4l2.1 5H20L12 3zm-1.5 10L12 9.2 13.5 13h-3z"/></svg>`;
    }
    if (k.includes('codex')) {
      return `<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="${col}" stroke-width="1.9" style="flex-shrink:0;"><circle cx="12" cy="12" r="4"/><path d="M12 2a5 5 0 0 1 4.3 2.5A5 5 0 0 1 21 9.5a5 5 0 0 1-1.4 4.8A5 5 0 0 1 17 21a5 5 0 0 1-5-1.4A5 5 0 0 1 6.7 21 5 5 0 0 1 3 14.5a5 5 0 0 1 1.4-4.8A5 5 0 0 1 7 3a5 5 0 0 1 5 1.4"/></svg>`;
    }
    if (k.includes('dsh')) {
      return `<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="${col}" stroke-width="2" style="flex-shrink:0;"><polygon points="12 2 22 12 12 22 2 12 12 2"/></svg>`;
    }
    return `<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="${col}" stroke-width="1.9" style="flex-shrink:0;"><circle cx="12" cy="12" r="8"/></svg>`;
  }

  window.AWFormat = {
    ACCENTS,
    fmtTok,
    fmtCost,
    fmtAgo,
    escHtml,
    toolIcon,
  };
})();
