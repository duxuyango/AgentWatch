    // ==================== Global State ====================
    const state = {
      view: 'overview',
      range: 'today',
      usageMode: 'area',
      usageHoverIdx: -1,
      hmMode: 'daily',
      selectedDay: null,
      attrMode: 'tool',
      trType: 'bar',
      trMetric: 'tokens',
      trGroup: 'tool',
      trWindow: '30d',
      trHoverIdx: -1,
      dshMenuOpen: false,
      sessFilterTool: 'all',
      sessQuery: '',
      insightsDays: 7,
      accentTheme: 'mint',
      language: 'zh',
      cmdOpen: false,
      cmdIdx: 0,
      cmdItems: [],
      previewStallTimer: null,
      previewStallLeft: 0,
      previewStallTotal: 200,
      data: null,
    };

    const ACCENT_THEMES = {
      mint: {
        id: 'mint', label: '薄荷青', primary: '#5eead4',
        dim: 'rgba(94, 234, 212, 0.14)', border: 'rgba(94, 234, 212, 0.34)', rgb: '94, 234, 212',
        heatmap: ['#1f2228', '#163a38', '#1d615b', '#2ea89c', '#5eead4'],
      },
      glacier: {
        id: 'glacier', label: '冰川蓝', primary: '#60a5fa',
        dim: 'rgba(96, 165, 250, 0.14)', border: 'rgba(96, 165, 250, 0.36)', rgb: '96, 165, 250',
        heatmap: ['#1f2228', '#182c4a', '#1e457d', '#3472c2', '#60a5fa'],
      },
      titanium: {
        id: 'titanium', label: '钛银白', primary: '#e2e8f0',
        dim: 'rgba(226, 232, 240, 0.12)', border: 'rgba(226, 232, 240, 0.32)', rgb: '226, 232, 240',
        heatmap: ['#1f2228', '#2d323b', '#505866', '#94a0b2', '#e2e8f0'],
      },
      amber: {
        id: 'amber', label: '琥珀金', primary: '#f5b14c',
        dim: 'rgba(245, 177, 76, 0.15)', border: 'rgba(245, 177, 76, 0.38)', rgb: '245, 177, 76',
        heatmap: ['#1f2228', '#3d2c15', '#6e4c1d', '#b57d2b', '#f5b14c'],
      },
    };

    function getActiveTheme() {
      return ACCENT_THEMES[state.accentTheme] || ACCENT_THEMES.mint;
    }

    function applyAccentTheme(id, redraw = true) {
      const t = ACCENT_THEMES[id] || ACCENT_THEMES.mint;
      state.accentTheme = t.id;
      const root = document.documentElement;
      root.style.setProperty('--mint', t.primary);
      root.style.setProperty('--mint-dim', t.dim);
      root.style.setProperty('--mint-border', t.border);
      const blade = document.getElementById('brandAccentBlade');
      if (blade) blade.setAttribute('fill', t.primary);
      const pRing = document.getElementById('powerRingCircle');
      if (pRing) pRing.setAttribute('stroke', t.primary);
      const gArc = document.getElementById('gaugeArc');
      if (gArc) gArc.setAttribute('stroke', t.primary);
      const dArc = document.getElementById('debounceArc');
      if (dArc) dArc.setAttribute('stroke', t.primary);
      document.querySelectorAll('.hm-scale .hm-swatch').forEach((sw, idx) => {
        if (t.heatmap[idx]) sw.style.background = t.heatmap[idx];
      });
      if (redraw && state.data) {
        renderSpeedCard();
        renderHeatmap();
        drawUsageChart();
      }
    }

    const RANGE_LABELS = {
      today: '今日', yesterday: '昨日', week: '本周',
      '7d': '7 天', '30d': '30 天', month: '本月', all: '全部',
    };

    function updateLangButton() {
      const btn = document.getElementById('langToggleBtn');
      if (!btn) return;
      const en = state.language === 'en';
      btn.textContent = en ? '中文' : 'EN';
      btn.title = en ? '切换为简体中文' : 'Switch to English';
      document.title = en ? 'AgentWatch — AI Agent Monitor' : 'AgentWatch — AI 编程监控台';
    }

    function applyLanguage(lang, redraw = true) {
      const next = String(lang || '').toLowerCase().startsWith('en') ? 'en' : 'zh';
      state.language = next;
      if (window.AWI18N) window.AWI18N.applyLang(next);
      updateLangButton();
      if (redraw && state.data) {
        renderAll();
        if (document.getElementById('shareCardModal')?.classList.contains('open')) {
          renderSharePoster(shareOverviewCache || state.data.overview);
        }
      }
    }

    async function setLanguage(lang) {
      const next = String(lang || '').toLowerCase().startsWith('en') ? 'en' : 'zh';
      if (state.data?.config) state.data.config.language = next;
      applyLanguage(next, true);
      try {
        await fetch('/api/v1/config', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ language: next }),
        });
      } catch (_) {}
    }

    // ==================== Formatting & Icons ====================
    function fmtTok(n) {
      const v = Number(n || 0);
      if (v >= 1e9) return (v / 1e9).toFixed(2).replace(/\.00$/, '') + 'B';
      if (v >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
      if (v >= 1e3) return (v / 1e3).toFixed(1).replace(/\.0$/, '') + 'K';
      return String(Math.round(v));
    }
    function fmtTokCN(n) {
      if (window.AWI18N) return window.AWI18N.fmtTokVerbose(n);
      const v = Number(n || 0);
      if (v <= 0) return '0 个 Token';
      if (v >= 1e8) return (v / 1e8).toFixed(2).replace(/\.00$/, '') + '亿 个 Token';
      if (v >= 1e4) return (v / 1e4).toFixed(1).replace(/\.0$/, '') + '万 个 Token';
      return Math.round(v).toLocaleString('en-US') + ' 个 Token';
    }
    function fmtCost(c) {
      const v = Number(c || 0);
      if (v === 0) return '$0.0000';
      return v >= 10 ? '$' + v.toFixed(2) : '$' + v.toFixed(4);
    }
    function fmtMins(m) {
      const mins = Math.max(0, Math.round(Number(m || 0)));
      if (mins < 60) return mins + 'm';
      const h = Math.floor(mins / 60), r = mins % 60;
      return r ? `${h}h ${r}m` : `${h}h`;
    }
    function fmtAgo(ts) {
      if (window.AWI18N) return window.AWI18N.fmtAgo(ts, false);
      if (!ts) return '暂无记录';
      const d = Math.max(0, Math.floor(Date.now() / 1000 - ts));
      if (d < 60) return '刚刚';
      if (d < 3600) return `${Math.floor(d / 60)} 分钟前`;
      if (d < 86400) return `${Math.floor(d / 3600)} 小时前`;
      return `${Math.floor(d / 86400)} 天前`;
    }
    function fmtTtft(ms) {
      const v = Number(ms || 0);
      if (v <= 0) return '';
      return v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${Math.round(v)}ms`;
    }
    function toolIcon(id, color = '#9ca3af', size = 15) {
      const k = (id || '').toLowerCase();
      if (k.includes('antigravity') || k.includes('agy')) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${color}" style="flex-shrink:0;"><path d="M12 3L4 21h3.2l2.1-5h5.4l2.1 5H20L12 3zm-1.5 10L12 9.2 13.5 13h-3z"/></svg>`;
      }
      if (k.includes('codex') || k.includes('gpt') || k.includes('o3')) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.8" style="flex-shrink:0;"><circle cx="12" cy="12" r="4"/><path d="M12 2a5 5 0 0 1 4.3 2.5A5 5 0 0 1 21 9.5a5 5 0 0 1-1.4 4.8A5 5 0 0 1 17 21a5 5 0 0 1-5-1.4A5 5 0 0 1 6.7 21 5 5 0 0 1 3 14.5a5 5 0 0 1 1.4-4.8A5 5 0 0 1 7 3a5 5 0 0 1 5 1.4"/></svg>`;
      }
      if (k.includes('dsh') || k.includes('deepseek')) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.9" style="flex-shrink:0;"><polygon points="12 2 22 12 12 22 2 12 12 2"/></svg>`;
      }
      if (k.includes('claude')) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.9" style="flex-shrink:0;"><path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6L5.6 18.4"/></svg>`;
      }
      if (k.includes('copilot')) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.8" style="flex-shrink:0;"><rect x="3" y="7" width="18" height="10" rx="5"/><circle cx="9" cy="12" r="1.5" fill="${color}"/><circle cx="15" cy="12" r="1.5" fill="${color}"/></svg>`;
      }
      if (k.includes('gemini')) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${color}" style="flex-shrink:0;"><path d="M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10z"/></svg>`;
      }
      return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.8" style="flex-shrink:0;"><circle cx="12" cy="12" r="8"/></svg>`;
    }

    const floatTip = document.getElementById('floatTip');
    function showTip(e, html) { floatTip.innerHTML = html; floatTip.style.display = 'block'; moveTip(e); }
    function moveTip(e) {
      const w = floatTip.offsetWidth || 140, h = floatTip.offsetHeight || 44;
      floatTip.style.left = Math.min(window.innerWidth - w - 12, Math.max(12, e.clientX + 14)) + 'px';
      floatTip.style.top = Math.max(12, e.clientY - h - 10) + 'px';
    }
    function hideTip() { floatTip.style.display = 'none'; }

    // ==================== API Loaders ====================
    async function loadBootstrap() {
      const qs = new URLSearchParams({
        range: state.range,
        trend_window: state.trWindow,
        trend_group: state.trGroup,
      });
      const res = await fetch('/api/v1/bootstrap?' + qs.toString());
      state.data = await res.json();
      if (state.data?.platform === 'darwin') {
        const cb = document.getElementById('closeBtn');
        if (cb) cb.title = '关闭窗口';
        const kb = document.getElementById('cmdPaletteBtn');
        if (kb) kb.title = '快捷命令面板 (⌘K)';
      }
      if (state.data?.config?.language) {
        applyLanguage(state.data.config.language, false);
      } else {
        updateLangButton();
      }
      renderAll();
    }

    async function loadOverviewOnly() {
      const res = await fetch('/api/v1/overview?range=' + encodeURIComponent(state.range));
      if (state.data) {
        const ov = await res.json();
        state.data.overview = ov;
        if (ov.budget) state.data.budget = ov.budget;
        if (ov.speed) state.data.speed = ov.speed;
        renderTopSentence();
        renderSpeedCard();
        renderUsageAndRightStack();
        renderAttribution();
      }
    }

    async function loadTrendsOnly() {
      const qs = new URLSearchParams({ window: state.trWindow, group_by: state.trGroup });
      const res = await fetch('/api/v1/trends?' + qs.toString());
      if (state.data) {
        state.data.trends = await res.json();
        renderTrendsView();
      }
    }

    async function triggerRefresh() {
      const btn = document.getElementById('refreshBtn');
      btn.classList.add('spin');
      try {
        const qs = new URLSearchParams({
          range: state.range,
          trend_window: state.trWindow,
          trend_group: state.trGroup,
        });
        const res = await fetch('/api/v1/refresh?' + qs.toString(), { method: 'POST' });
        state.data = await res.json();
        if (state.data?.config?.language) {
        applyLanguage(state.data.config.language, false);
      } else {
        updateLangButton();
      }
      renderAll();
      } finally {
        setTimeout(() => btn.classList.remove('spin'), 350);
      }
    }

    // ==================== Render All ====================
    function renderAll() {
      if (!state.data) return;
      if (state.data.config?.accent_theme) applyAccentTheme(state.data.config.accent_theme, false);
      if (state.data.config?.language && state.data.config.language !== state.language) {
        applyLanguage(state.data.config.language, false);
      }
      renderTopSentence();
      renderSpeedCard();
      renderShutdownState(state.data.shutdown);
      renderLanes();
      renderUsageAndRightStack();
      renderHeatmap();
      renderAttribution();
      renderInsights();
      if (state.view === 'trends') renderTrendsView();
      if (state.view === 'sessions') renderSessionsView();
      if (state.view === 'projects' && window.renderProjectsView) window.renderProjectsView();
    }

    function renderSpeedCard() {
      const sp = state.data?.speed;
      if (!sp) return;
      const isRun = !!sp.is_running;
      const tps = Number(sp.display_tps || sp.live_tps || 0);
      const tpm = Number(sp.tpm || 0);
      const card = document.getElementById('speedCard');
      const wrap = document.getElementById('speedStatusWrap');
      const dot = document.getElementById('speedCardDot');
      const stEl = document.getElementById('speedCardStatus');
      const valEl = document.getElementById('speedCardVal');
      const tpmEl = document.getElementById('speedCardTpm');
      const sparkBox = document.getElementById('speedSparkBox');
      const modEl = document.getElementById('speedModelList');

      if (!card) return;
      card.classList.toggle('live', isRun);
      wrap.classList.toggle('live', isRun);
      dot.classList.toggle('idle', !isRun);
      stEl.textContent = isRun ? '运行中' : '空闲';

      valEl.classList.toggle('live', isRun && tps > 0);
      const dispTps = tps >= 10 ? Math.round(tps).toString() : tps.toFixed(1).replace(/\.0$/, '');
      valEl.innerHTML = `${dispTps}<small>tok/s</small>`;
      const ttftTxt = fmtTtft(sp.latest_ttft_ms);
      const subCnt = Number(sp.active_subagents || 0);
      tpmEl.innerHTML = `≈ ${fmtTok(tpm)} TPM` +
        (ttftTxt ? ` <span style="color:var(--text-muted);">·</span> <span title="最近一次首字响应延迟 (TTFT)">TTFT ${ttftTxt}</span>` : '') +
        (subCnt > 0 ? ` <span class="pace-tag ahead" style="margin-left:4px;">${subCnt} 子代理</span>` : '');

      // Smooth gradient sparkline with glowing endpoint dot
      const raw = Array.isArray(sp.series) && sp.series.length ? sp.series.map(Number) : [0, 0];
      const pts = raw.length === 1 ? [raw[0], raw[0]] : raw;
      const W = 152, H = 54, padX = 8, padT = 8, padB = 6;
      const maxV = Math.max(...pts, 1);
      const coords = pts.map((v, i) => ({
        x: padX + (i / (pts.length - 1)) * (W - padX * 2),
        y: padT + (1 - Math.max(0, v) / maxV) * (H - padT - padB),
      }));
      const lineD = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ');
      const areaD = `${lineD} L ${coords[coords.length - 1].x.toFixed(1)} ${(H - padB).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(H - padB).toFixed(1)} Z`;
      const last = coords[coords.length - 1];
      const th = getActiveTheme();
      const strokeCol = isRun ? th.primary : '#9aa1b0';
      const fillTop = isRun ? `rgba(${th.rgb}, 0.24)` : 'rgba(154, 161, 176, 0.18)';
      const haloCol = isRun ? `rgba(${th.rgb}, 0.28)` : 'rgba(154, 161, 176, 0.24)';

      sparkBox.innerHTML = `
        <svg width="100%" height="100%" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
          <defs>
            <linearGradient id="speedFillGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${fillTop}"/>
              <stop offset="100%" stop-color="rgba(0,0,0,0)"/>
            </linearGradient>
          </defs>
          <line x1="${padX}" y1="${H - padB}" x2="${W - padX}" y2="${H - padB}" stroke="rgba(255,255,255,0.07)" stroke-width="1"/>
          <path d="${areaD}" fill="url(#speedFillGrad)"/>
          <path d="${lineD}" fill="none" stroke="${strokeCol}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="6.5" fill="${haloCol}"/>
          <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="3.1" fill="${strokeCol}"/>
        </svg>`;

      const models = sp.by_model || [];
      if (!models.length) {
        modEl.innerHTML = `<div style="font-size:12px;color:var(--text-muted);">暂无模型速率记录</div>`;
      } else {
        modEl.innerHTML = models.map(m => {
          const mTps = m.tps >= 10 ? Math.round(m.tps) : Number(m.tps || 0).toFixed(1);
          return `
            <div class="speed-model-row">
              <div class="speed-model-name">${toolIcon(m.provider_id || m.model, m.is_live ? '#5eead4' : '#8a8f9c', 14)}<span title="${m.model}">${m.model}</span></div>
              <span class="mono" style="color:${m.is_live ? 'var(--mint)' : 'var(--text-dim)'};flex-shrink:0;">${mTps} tok/s</span>
            </div>`;
        }).join('');
      }
    }

    function renderTopSentence() {
      const providers = state.data.providers || [];
      const acts = Object.values(state.data.activities || {});
      const running = acts.filter(a => a.status === 'running');
      const waiting = acts.filter(a => a.status === 'waiting');
      const stalled = running.filter(a => a.is_stalled);
      const totalTps = Number(state.data.total_tps || 0);
      const dot = document.getElementById('topDot');
      const el = document.getElementById('topSentence');

      dot.classList.toggle('idle', running.length === 0 && waiting.length === 0);
      if (running.length > 0 || waiting.length > 0) {
        const parts = [`${providers.length} 个工具`];
        if (running.length > 0) parts.push(`<span class="signal">${running.length} 个运行中</span>`);
        if (waiting.length > 0) parts.push(`<span style="color:#facc15;font-weight:600;">${waiting.length} 个等待确认</span>`);
        if (stalled.length > 0) parts.push(`<span class="warn">${stalled.length} 个疑似停滞</span>`);
        parts.push(`<span class="mono ${totalTps > 0 ? 'signal' : 'dim'}">${totalTps.toFixed(1)} tok/s</span>`);
        el.innerHTML = parts.join(' <span class="dim">·</span> ');
      } else {
        el.innerHTML = `${providers.length} 个工具 <span class="dim">· 全部空闲 ·</span> <span class="mono dim">0.0 tok/s</span>`;
      }

      const hudBtn = document.getElementById('hudToggleBtn');
      if (hudBtn) hudBtn.classList.toggle('active', !!state.data?.config?.mini_hud_enabled);

      // Topbar budget warning/exceeded pill
      const bPill = document.getElementById('budgetTopPill');
      const bud = state.data?.budget;
      if (bPill && bud) {
        const d = bud.daily || {};
        const m = bud.monthly || {};
        const pick = (d.status === 'exceeded') ? { lbl: '今日超支', cap: d }
          : (m.status === 'exceeded') ? { lbl: '本月超支', cap: m }
          : (d.status === 'warning') ? { lbl: '今日预算', cap: d }
          : (m.status === 'warning') ? { lbl: '本月预算', cap: m }
          : null;
        if (pick) {
          bPill.textContent = `${pick.lbl} ${pick.cap.percent}%`;
          bPill.classList.remove('hidden');
          bPill.classList.toggle('exceeded', pick.cap.status === 'exceeded');
        } else {
          bPill.classList.add('hidden');
        }
      }
    }

    function stopStallPreview() {
      if (state.previewStallTimer) {
        clearInterval(state.previewStallTimer);
        state.previewStallTimer = null;
      }
      state.previewStallLeft = 0;
      document.getElementById('stallShutdownModal').classList.remove('open');
    }

    function startStallPreview(totalSec) {
      stopStallPreview();
      state.previewStallTotal = Math.max(15, Number(totalSec) || 200);
      state.previewStallLeft = state.previewStallTotal;
      const update = () => {
        const modal = document.getElementById('stallShutdownModal');
        const arc = document.getElementById('stallRingArc');
        const pct = Math.max(0, Math.min(1, state.previewStallLeft / state.previewStallTotal));
        arc.setAttribute('stroke-dashoffset', (314.2 * (1 - pct)).toFixed(1));
        document.getElementById('stallCdNum').textContent = String(state.previewStallLeft);
        document.getElementById('stallModalTitle').textContent = '检测到任务疑似卡死（演练预览）';
        document.getElementById('stallModalDesc').textContent = `模拟：Antigravity 已持续无新 Token 产出，将在 ${state.previewStallLeft} 秒后执行关机（仅弹窗演练，不会真关机）。`;
        document.getElementById('stallModalNote').textContent = '演练预览模式 · 真实场景下，任务若恢复产出将自动中止关机';
        document.getElementById('stallSnoozeBtn').textContent = '关闭预览';
        document.getElementById('stallSnoozeBtn').classList.remove('hidden');
        modal.classList.add('open');
      };
      update();
      state.previewStallTimer = setInterval(() => {
        state.previewStallLeft -= 1;
        if (state.previewStallLeft <= 0) {
          stopStallPreview();
          return;
        }
        update();
      }, 1000);
    }

    function renderShutdownState(sd) {
      if (!sd) return;
      const pBtn = document.getElementById('powerToggleBtn');
      const pTip = document.getElementById('powerTooltip');
      const ribbon = document.getElementById('armedRibbon');
      const rText = document.getElementById('ribbonText');
      const rCancel = document.getElementById('ribbonCancelBtn');
      const rArm = document.getElementById('ribbonArmBtn');
      const arc = document.getElementById('debounceArc');
      const toast = document.getElementById('countdownToast');
      const stallModal = document.getElementById('stallShutdownModal');

      const monitorStallWarn = !sd.enabled && (sd.stalled_providers || []).length > 0 && sd.stall_enabled;
      pBtn.classList.toggle('armed', !!sd.enabled && sd.state !== 'countdown');
      pBtn.classList.toggle('warn', sd.state === 'countdown' || monitorStallWarn);
      pTip.textContent = sd.enabled ? `跑完自动关机：${sd.message}` : '跑完自动关机：关（纯监控）';

      ribbon.classList.toggle('show', !!sd.enabled || monitorStallWarn);
      ribbon.classList.toggle('blocked', sd.state === 'blocked');
      ribbon.classList.toggle('countdown', sd.state === 'countdown' || monitorStallWarn);
      rText.textContent = monitorStallWarn
        ? `检测到 ${(sd.stalled_providers || []).join('、')} 疑似停滞 · 当前为纯监控模式不会关机`
        : (sd.message || '') + (sd.post_run_status ? ` · 结束脚本: ${sd.post_run_status}` : '');
      rCancel.classList.toggle('hidden', sd.state !== 'countdown');
      rArm.classList.toggle('hidden', !monitorStallWarn);

      // Update circular debounce progress ring
      const circ = 56.5;
      if (sd.state === 'debouncing' && sd.idle_debounce_minutes > 0) {
        const totalSec = sd.idle_debounce_minutes * 60;
        const pct = Math.min(1, Math.max(0.05, sd.debounce_elapsed_seconds / totalSec));
        arc.setAttribute('stroke-dashoffset', (circ * (1 - pct)).toFixed(1));
      } else if (sd.state === 'countdown') {
        arc.setAttribute('stroke-dashoffset', '0');
      } else {
        arc.setAttribute('stroke-dashoffset', '44');
      }

      const actLabel = sd.action_mode === 'hibernate' ? '休眠' : (sd.action_mode === 'notify' ? '提醒' : '关机');
      const isModalCd = sd.state === 'countdown' && (sd.trigger_reason === 'stall' || sd.trigger_reason === 'deadline');

      if (isModalCd) {
        if (state.previewStallTimer) stopStallPreview();
        toast.classList.remove('show');
        stallModal.classList.add('open');
        const totalCd = Math.max(1, Number(sd.countdown_seconds || sd.stall_countdown_seconds || 200));
        const remCd = Math.max(0, Number(sd.countdown_remaining_seconds || 0));
        document.getElementById('stallRingArc').setAttribute('stroke-dashoffset', (314.2 * (1 - remCd / totalCd)).toFixed(1));
        document.getElementById('stallCdNum').textContent = String(remCd);
        const unitEl = stallModal.querySelector('.stall-ring-unit');
        if (unitEl) unitEl.textContent = `秒后${actLabel}`;

        if (sd.trigger_reason === 'deadline') {
          document.getElementById('stallModalTitle').textContent = `已达最晚兜底时间（${sd.deadline_time}）`;
          document.getElementById('stallModalDesc').textContent =
            `系统将于 ${remCd} 秒后执行兜底${actLabel}${sd.dry_run ? '（演练模式，不会真关机）' : ''}。`;
          document.getElementById('stallModalNote').textContent =
            sd.post_run_status ? `结束前脚本状态：${sd.post_run_status}` : '兜底模式不会因任务仍在运行而自动中止，请点击「取消关机」接管';
          document.getElementById('stallSnoozeBtn').classList.add('hidden');
        } else {
          const names = (sd.stalled_providers || []).join('、') || '监控任务';
          document.getElementById('stallModalTitle').textContent = '检测到任务疑似卡死';
          document.getElementById('stallModalDesc').textContent =
            `${names} 已持续超过 ${sd.stall_threshold_minutes || 10} 分钟无新 Token 产出，将于 ${remCd} 秒后直接${actLabel}${sd.dry_run ? '（演练模式）' : ''}。`;
          const degList = state.data?.degraded_services || [];
          const outageWarn = degList.length
            ? `⚠ 检测到上游官方服务异常（${degList.map(x => x.name + ': ' + (x.incident_title || x.label)).join('；')}），可能是官方接口波动，建议观察或取消关机`
            : '';
          document.getElementById('stallModalNote').textContent = outageWarn || (
            sd.post_run_status
              ? `结束前脚本：${sd.post_run_status} · 若任务恢复产出将自动中止关机`
              : '若任务在倒计时内恢复产出，将自动中止关机并继续护航'
          );
          document.getElementById('stallModalNote').style.color = outageWarn ? 'var(--danger)' : '';
          const snz = document.getElementById('stallSnoozeBtn');
          snz.textContent = `继续等待 ${sd.stall_threshold_minutes || 10} 分钟`;
          snz.classList.remove('hidden');
        }
      } else {
        if (!state.previewStallTimer) stallModal.classList.remove('open');
        if (sd.state === 'countdown') {
          toast.classList.add('show');
          document.getElementById('cdSeconds').textContent = String(sd.countdown_remaining_seconds);
          document.getElementById('cdTitleText').textContent = `全部任务已结束，即将${actLabel}`;
          document.getElementById('cdSubText').textContent = sd.dry_run
            ? '演练模式 · 不会真关机'
            : (sd.post_run_status ? `结束前脚本: ${sd.post_run_status}` : '点击右侧按钮可立即中止');
        } else {
          toast.classList.remove('show');
        }
      }
    }

    // ==================== 4. Live Lanes ====================
    function renderLanes() {
      const list = document.getElementById('lanesList');
      const providers = state.data.providers || [];
      const catalog = state.data.tool_catalog || [];
      const detectedCnt = catalog.filter(t => t.detected).length;
      document.getElementById('lanesHint').textContent = `已放 ${providers.length} 个 · 本机检测到 ${detectedCnt} 个 · 点击任意泳道查看详情`;

      if (!providers.length) {
        list.innerHTML = `<div class="empty-note">尚未放置任何工具泳道，点击右上角「检测本地工具」添加</div>`;
        return;
      }

      const acts = state.data.activities || {};
      const quotas = state.data.quotas || {};
      const sparks = state.data.sparklines_60m || {};
      const provSvcMap = state.data.provider_service_status || {};

      list.innerHTML = providers.map(p => {
        const a = acts[p.id] || { status: 'idle', active_tasks: [], recent_tasks: [], live_tps: 0 };
        const q = quotas[p.id] || { source_id: 'none', source_label: '未配置', buckets: [], available_sources: [] };
        const isRun = a.status === 'running';
        const isWait = a.status === 'waiting';
        const isStalled = isRun && !!a.is_stalled;
        const isErr = a.status === 'error';
        const lead = (a.active_tasks && a.active_tasks[0]) || (a.recent_tasks && a.recent_tasks[0]);
        const sub = isWait
          ? `${a.waiting_reason || '等待用户确认或输入'}${lead?.project_name ? ' · ' + lead.project_name : ''}`
          : isStalled
            ? (a.stall_reason || '运行中但长时间无新 Token 产出')
            : isRun
              ? `${lead?.project_name || p.display_name}${lead?.title && lead.title !== lead.project_name ? ' · ' + lead.title : ''}`
              : (lead ? `${lead.project_name || p.display_name} · ${fmtAgo(a.last_active_at)}` : '暂无近期任务');

        const arr = sparks[p.id] || Array(60).fill(0);
        const barsHtml = arr.map((v, idx) => {
          const val = (isRun && idx === 59 && v < 40) ? 65 : v;
          const h = val > 0 ? Math.max(20, Math.min(100, val)) : 12;
          const cls = val >= 55 ? (isRun && idx > 44 ? 'active' : 'warm') : (val > 0 ? 'warm' : '');
          return `<div class="sparkbar ${cls}" style="height:${h}%;"></div>`;
        }).join('');

        let rightHtml = '';
        if (p.id === 'dsh') {
          const b0 = (q.buckets && q.buckets[0]) || null;
          const valText = b0 ? (b0.balance_text || (b0.remaining_percent != null ? `剩 ${b0.remaining_percent}%` : '—')) : (q.error ? '待配置' : '—');
          const opts = q.available_sources || [];
          rightHtml = `
            <button class="source-chip" data-dsh-chip="1">
              <span style="color:var(--text-dim);">额度源:</span>
              <span>${q.source_label || '仅监控'}</span>
              <span class="mono" style="color:${b0 && b0.is_warning ? 'var(--amber)' : 'var(--mint)'};">${valText}</span>
              <span>▾</span>
            </button>
            <div class="dropdown-pop ${state.dshMenuOpen ? 'open' : ''}" id="dshSourcePop" style="min-width:190px;top:calc(100% + 4px);right:0;">
              ${opts.map(o => `<button class="drop-item ${o.id === q.source_id ? 'active' : ''}" data-dsh-opt="${o.id}"><span>${o.label}</span>${o.id === q.source_id ? '<span>✓</span>' : ''}</button>`).join('')}
            </div>`;
        } else if (q.buckets && q.buckets.length) {
          rightHtml = q.buckets.slice(0, 2).map(b => {
            const shortLbl = b.window_minutes ? (b.window_minutes >= 1440 ? `${Math.round(b.window_minutes / 1440)}d` : `${Math.round(b.window_minutes / 60)}h`) : b.label.slice(0, 3);
            const obsTs = b.observed_at || q.observed_at || 0;
            const obsTxt = obsTs ? ` · 最后观测 ${fmtAgo(obsTs)}` : '';
            const rem = b.remaining_percent != null ? b.remaining_percent : null;
            if (b.is_stale || rem === null) {
              const staleTip = `${p.display_name} ${b.label} · ${b.stale_reason || b.balance_text || '等待更新'}${obsTxt}`;
              return `<span class="source-chip" style="cursor:default;color:var(--text-muted);" data-qtip="${staleTip}">${shortLbl} ${b.balance_text || '等待更新'}</span>`;
            }
            const r = 11, circ = 2 * Math.PI * r, off = circ * (1 - rem / 100);
            const warn = b.is_warning || b.will_exhaust_before_reset || rem <= 20;
            const stroke = warn ? '#f5b14c' : p.color;
            const fc = b.burn_forecast || b.forecast_text || '';
            const tipText = `${p.display_name} ${b.label} · 剩 ${rem}%${fc ? ' · ' + fc : ''}${obsTxt} · 来源: 本地快照`;
            return `
              <div class="donut-wrap" data-qtip="${tipText}">
                <svg class="donut-svg" viewBox="0 0 28 28">
                  <circle cx="14" cy="14" r="${r}" fill="none" stroke="rgba(255,255,255,0.09)" stroke-width="3"/>
                  <circle cx="14" cy="14" r="${r}" fill="none" stroke="${stroke}" stroke-width="3"
                          stroke-linecap="round" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}"/>
                </svg>
                <div class="donut-label">
                  <span class="donut-pct mono ${warn ? 'warn' : ''}">${Math.round(rem)}%</span>
                  <span class="donut-win">${shortLbl}</span>
                </div>
              </div>`;
          }).join('');
        } else {
          rightHtml = `<span style="font-size:12px;color:var(--text-muted);">${q.source_label || '仅监控运行态'}</span>`;
        }

        const hasCtx = a.context_percent != null && Number(a.context_tokens || 0) > 0;
        const ctxPct = hasCtx ? Math.round(a.context_percent) : 0;
        const ctxCls = ctxPct >= 90 ? 'danger' : (ctxPct >= 75 ? 'warn' : '');
        const ctxPill = hasCtx
          ? `<span class="ctx-pill mono ${ctxCls}" title="当前上下文窗口：${fmtTok(a.context_tokens)} / ${fmtTok(a.context_limit)}">CTX ${ctxPct}%</span>`
          : '';
        const cachePill = a.cache_drop_warning
          ? `<span class="cache-warn-pill" title="${a.cache_drop_warning}">缓存骤降</span>`
          : '';
        const upSvc = provSvcMap[p.id];
        const outagePill = (upSvc && upSvc.is_degraded)
          ? `<span class="outage-pill" title="${upSvc.name}：${upSvc.incident_title || upSvc.description || upSvc.label}">官方${upSvc.label}</span>`
          : '';
        const subPill = Number(a.subagent_count || 0) > 0
          ? `<span class="pace-tag ahead" title="当前活跃子代理数量">${a.subagent_count} 子代理</span>`
          : '';
        const ttftTxt = fmtTtft(a.ttft_ms);
        const ttftPill = ttftTxt && isRun
          ? `<span class="ctx-pill mono" title="最近首字响应延迟 (TTFT)">TTFT ${ttftTxt}</span>`
          : '';

        return `
          <div class="lane-row" data-lane="${p.id}">
            <div class="lane-id">
              <div class="lane-badge">${toolIcon(p.id, p.color, 16)}</div>
              <div class="lane-meta">
                <div class="lane-name-line" style="flex-wrap:wrap;">
                  <span>${p.display_name}</span>
                  <span class="status-tag ${isWait ? 'waiting' : (isStalled ? 'stalled' : (isRun ? 'running' : (isErr ? 'error' : '')))}">${isWait ? '等待确认' : (isStalled ? '疑似停滞' : (isRun ? '运行中' : (isErr ? '异常' : '空闲')))}</span>
                  ${ctxPill}${cachePill}${outagePill}${subPill}${ttftPill}
                </div>
                <div class="lane-proj" style="${isWait ? 'color:#facc15;' : (isStalled ? 'color:var(--amber);' : '')}" title="${sub}">${sub}</div>
              </div>
            </div>
            <div class="lane-spark-col">
              <div class="sparkbar-strip">${barsHtml}</div>
              <div class="sparkbar-axis"><span>-60m</span><span>-30m</span><span>现在</span></div>
            </div>
            <div class="lane-tps mono ${isRun && a.live_tps > 0 ? 'live' : ''}" title="当前工具实时输出速度 (Tokens/秒)">${isWait ? '等待确认' : (a.live_tps > 0 ? a.live_tps.toFixed(1) + ' tok/s' : (isRun ? (isStalled ? '停滞' : '思考中…') : '0.0 tok/s'))}</div>
            <div class="lane-quotas">${rightHtml}</div>
          </div>`;
      }).join('');

      list.querySelectorAll('[data-lane]').forEach(row => {
        row.addEventListener('click', (e) => {
          if (e.target.closest('[data-dsh-chip]') || e.target.closest('#dshSourcePop')) return;
          openToolDetailSheet(row.dataset.lane);
        });
      });
      list.querySelectorAll('[data-qtip]').forEach(el => {
        el.addEventListener('mouseenter', e => showTip(e, el.dataset.qtip));
        el.addEventListener('mousemove', moveTip);
        el.addEventListener('mouseleave', hideTip);
      });

      const chip = list.querySelector('[data-dsh-chip]');
      if (chip) {
        chip.addEventListener('click', (e) => {
          e.stopPropagation();
          state.dshMenuOpen = !state.dshMenuOpen;
          const pop = document.getElementById('dshSourcePop');
          if (pop) pop.classList.toggle('open', state.dshMenuOpen);
        });
      }
      list.querySelectorAll('[data-dsh-opt]').forEach(btn => {
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const mode = btn.dataset.dshOpt;
          state.dshMenuOpen = false;
          const res = await fetch('/api/v1/config', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dsh_quota: { mode } }),
          });
          const out = await res.json();
          state.data.config = out.config;
          state.data.quotas = out.quotas;
          renderLanes();
          renderQuotaAlerts();
          if (mode !== 'none' && out.quotas.dsh && out.quotas.dsh.error) {
            openSettingsSheet();
          }
        });
      });
    }

    // ==================== 5. Bento Token Usage + Right Stack ====================
    function renderUsageAndRightStack() {
      const ov = state.data.overview;
      if (!ov) return;
      const k = ov.kpi;
      const tb = ov.token_breakdown || {};
      const exact = Math.round(Number(k.total_tokens || 0));

      document.getElementById('usageKicker').textContent = `TOKEN 用量 · ${RANGE_LABELS[state.range] || state.range}`;
      document.getElementById('heroExact').textContent = exact.toLocaleString('en-US');
      document.getElementById('heroApprox').textContent = exact >= 1000 ? `≈ ${fmtTok(exact)} tokens` : `${exact} tokens`;
      document.getElementById('heroCost').textContent = fmtCost(k.total_cost);
      const bud = state.data?.budget;
      const hb = document.getElementById('heroBudgetNote');
      if (hb && bud) {
        const cap = state.range === 'today' ? bud.daily : (state.range === 'month' ? bud.monthly : null);
        if (cap && cap.enabled) {
          hb.textContent = `/ $${cap.limit_usd.toFixed(2)} 预算 (${cap.percent}%)`;
          hb.style.color = cap.status === 'exceeded' ? 'var(--danger)' : (cap.status === 'warning' ? 'var(--amber)' : 'var(--text-dim)');
          hb.classList.remove('hidden');
        } else {
          hb.classList.add('hidden');
        }
      }

      const cacheHit = Number(tb.cache_read || 0);
      const cacheMiss = Number(tb.input || 0) + Number(tb.cache_write || 0);
      const reasoning = Number(tb.reasoning || 0);
      const pureOut = Math.max(0, Number(tb.output || 0) - reasoning);
      const sum = cacheHit + cacheMiss + pureOut + reasoning;

      const segs = [
        { lbl: '缓存命中', val: cacheHit, col: '#5eead4' },
        { lbl: '未命中输入', val: cacheMiss, col: '#7aa2ff' },
        { lbl: '输出', val: pureOut, col: '#e2e8f0' },
        { lbl: '思考', val: reasoning, col: '#a78bfa' },
      ];
      document.getElementById('compBar').innerHTML = sum > 0
        ? segs.filter(s => s.val > 0).map(s => `<div class="comp-seg" style="width:${(s.val / sum * 100).toFixed(2)}%;background:${s.col};"></div>`).join('')
        : '';
      document.getElementById('compLegend').innerHTML = segs.map(s =>
        `<span class="comp-leg-item"><span class="comp-dot" style="background:${s.col};"></span><span>${s.lbl}</span><span class="comp-val mono">${fmtTok(s.val)}</span></span>`
      ).join('');

      // (a) Semicircle Cache Efficiency Gauge
      const rate = Number(k.cache_hit_rate || 0);
      document.getElementById('gaugeArc').setAttribute('stroke-dashoffset', (157.1 * (1 - rate / 100)).toFixed(1));
      document.getElementById('gaugePct').textContent = `${rate.toFixed(1)}%`;
      document.getElementById('cacheSavedText').textContent = `省 ${fmtCost(k.cache_savings || 0)}`;
      document.getElementById('gaugeHitTok').textContent = fmtTok(cacheHit);
      document.getElementById('gaugeMissTok').textContent = fmtTok(cacheMiss);
      document.getElementById('gaugeGrade').textContent = rate >= 80 ? '极佳' : (rate >= 50 ? '良好' : (rate > 0 ? '一般' : '—'));

      // (c) 2x3 Compact Stats
      const stats = [
        { v: String(k.active_days), l: '活跃天数' },
        { v: `${k.streak_days}天`, l: '连续天数' },
        { v: fmtMins(k.active_minutes), l: '活跃时间' },
        { v: fmtTok(k.peak_day_tokens), l: '峰值单日' },
        { v: k.top_model || '—', l: '常用模型' },
        { v: String(k.message_count), l: '消息数' },
      ];
      document.getElementById('stats2x3').innerHTML = stats.map(s =>
        `<div class="stat-tile"><div class="stat-tile-val mono" title="${s.v}">${s.v}</div><div class="stat-tile-lbl">${s.l}</div></div>`
      ).join('');

      renderQuotaAlerts();
      requestAnimationFrame(drawUsageChart);
    }

    function renderQuotaAlerts() {
      const providers = state.data.providers || [];
      const quotas = state.data.quotas || {};
      const bud = state.data.budget || {};
      const budgetHtmlList = [];

      [['今日预算', bud.daily], ['本月预算', bud.monthly]].forEach(([label, cap]) => {
        if (!cap || !cap.enabled) return;
        const pctClamped = Math.min(100, Math.max(0, Number(cap.percent || 0)));
        const col = cap.status === 'exceeded' ? 'var(--danger)' : (cap.status === 'warning' ? 'var(--amber)' : 'var(--mint)');
        const badge = cap.status === 'exceeded'
          ? '<span class="alert-badge danger">已超支</span>'
          : (cap.status === 'warning' ? '<span class="alert-badge">达预警线</span>' : '');
        budgetHtmlList.push(`
          <div class="alert-item">
            <div class="alert-top">
              <span class="alert-name"><span class="comp-dot" style="background:${col};"></span>${label} ${badge}</span>
              <span class="mono" style="color:${col};font-weight:600;">$${Number(cap.spent_usd || 0).toFixed(2)} / $${Number(cap.limit_usd || 0).toFixed(0)}</span>
            </div>
            <div class="thin-track"><div class="thin-fill" style="width:${pctClamped}%;background:${col};"></div></div>
            <div class="alert-forecast">${cap.eta_text || `${cap.percent}%`}</div>
          </div>`);
      });

      const items = [];
      providers.forEach(p => {
        const q = quotas[p.id];
        if (!q || !q.buckets) return;
        q.buckets.forEach(b => {
          const warn = b.is_warning || b.will_exhaust_before_reset || (b.remaining_percent != null && b.remaining_percent <= 20);
          items.push({
            tool: p.display_name,
            color: p.color,
            label: b.label,
            rem: b.remaining_percent,
            bal: b.balance_text,
            warn,
            early: !!b.will_exhaust_before_reset,
            timeRem: b.time_remaining_percent,
            elapsedPct: b.elapsed_percent,
            usedPct: b.used_percent,
            paceDelta: b.pace_delta_percent,
            paceStatus: b.pace_status,
            forecast: b.burn_forecast || b.forecast_text || (b.balance_text ? `当前余额 ${b.balance_text}` : '正常'),
          });
        });
      });
      items.sort((a, b) => (Number(b.early) - Number(a.early)) || ((a.rem ?? 999) - (b.rem ?? 999)));

      const quotaHtmlList = items.slice(0, budgetHtmlList.length ? 3 : 4).map(b => {
        const right = b.bal || (b.rem != null ? `${b.rem}%` : '—');
        const barCol = b.warn ? 'var(--amber)' : b.color;
        const paceBadge = b.paceStatus === 'fast'
          ? `<span class="pace-tag fast" title="窗口时间已过 ${b.elapsedPct}%，额度已用 ${b.usedPct}%">偏快 +${Math.round(b.paceDelta || 0)}%</span>`
          : (b.paceStatus === 'ahead' ? `<span class="pace-tag ahead" title="窗口时间已过 ${b.elapsedPct}%，额度已用 ${b.usedPct}%">节奏充裕</span>` : '');
        const markerHtml = (b.rem != null && b.timeRem != null)
          ? `<div class="pace-marker" style="left:${Math.max(2, Math.min(98, b.timeRem))}%;" title="时间节奏刻度：窗口时间剩余 ${b.timeRem}%（已过 ${b.elapsedPct}%）"></div>`
          : '';
        return `
          <div class="alert-item">
            <div class="alert-top">
              <span class="alert-name"><span class="comp-dot" style="background:${b.color};"></span>${b.tool} · ${b.label}${b.early ? ' <span class="alert-badge">早于重置</span>' : ''} ${paceBadge}</span>
              <span class="mono" style="color:${b.warn ? 'var(--amber)' : 'var(--text)'};font-weight:600;">${right}</span>
            </div>
            ${b.rem != null ? `<div class="thin-track"><div class="thin-fill" style="width:${b.rem}%;background:${barCol};"></div>${markerHtml}</div>` : ''}
            <div class="alert-forecast" style="${b.early ? 'color:var(--amber);' : ''}">${b.forecast}</div>
          </div>`;
      });

      const svcs = Object.values(state.data?.service_statuses || {});
      const radarHtml = svcs.length ? `
        <div class="radar-strip" title="上游官方服务实时状态雷达（每 5 分钟自动检测）">
          ${svcs.map(s => {
            const dotCls = s.indicator === 'none' ? 'ok' : (s.indicator === 'minor' ? 'minor' : (s.is_degraded ? 'major' : ''));
            const shortName = s.service_id === 'google_ai' ? 'Google AI' : (s.service_id === 'openai' ? 'OpenAI' : (s.service_id === 'deepseek' ? 'DeepSeek' : 'Anthropic'));
            return `<span class="radar-chip ${s.is_degraded ? 'degraded' : ''}" title="${s.name}：${s.incident_title || s.description || s.label}"><span class="radar-dot ${dotCls}"></span>${shortName}${s.is_degraded ? ' ' + s.label : ''}</span>`;
          }).join('')}
        </div>` : '';

      const el = document.getElementById('quotaAlertList');
      if (!budgetHtmlList.length && !quotaHtmlList.length && !radarHtml) {
        el.innerHTML = `<div style="font-size:12px;color:var(--text-muted);">暂未配置预算上限或配额源 · 点击右上角「设预算」开启预警</div>`;
        return;
      }
      el.innerHTML = (budgetHtmlList.length || quotaHtmlList.length
        ? budgetHtmlList.join('') + (budgetHtmlList.length && quotaHtmlList.length ? '<div class="alert-divider"></div>' : '') + quotaHtmlList.join('')
        : `<div style="font-size:12px;color:var(--text-muted);">暂无配额预警 · 点击「设预算」开启上限提醒</div>`) + radarHtml;
    }

window.state = state;
