    // ==================== Usage Area / Bar Canvas ====================
    const usageCanvas = document.getElementById('usageCanvas');
    function drawRoundBar(ctx, x, y, w, h, r) {
      if (r <= 0) { ctx.fillRect(x, y, w, h); return; }
      ctx.beginPath();
      ctx.moveTo(x, y + h);
      ctx.lineTo(x, y + r);
      ctx.quadraticCurveTo(x, y, x + r, y);
      ctx.lineTo(x + w - r, y);
      ctx.quadraticCurveTo(x + w, y, x + w, y + r);
      ctx.lineTo(x + w, y + h);
      ctx.closePath();
      ctx.fill();
    }

    function drawUsageChart() {
      if (!usageCanvas) return;
      const rect = usageCanvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const dpr = window.devicePixelRatio || 1;
      usageCanvas.width = rect.width * dpr;
      usageCanvas.height = rect.height * dpr;
      const ctx = usageCanvas.getContext('2d');
      ctx.scale(dpr, dpr);

      const W = rect.width, H = rect.height;
      const padL = 52, padR = 12, padT = 10, padB = 24;
      const pW = W - padL - padR, pH = H - padT - padB;
      const isTps = state.usageMode === 'tps';
      const pts = isTps
        ? (state.data?.tps_history || []).map(h => ({ label: h.label, val: Number(h.total || 0), by_provider: h.by_provider || {} }))
        : (state.data?.overview?.usage_chart?.points || []).map(p => ({ label: p.label, val: Number(p.tokens || 0), cost: p.cost }));

      let maxV = Math.max(...pts.map(p => p.val || 0), 0);
      if (maxV <= 0) maxV = isTps ? 20 : 1000;

      ctx.clearRect(0, 0, W, H);
      ctx.font = '12px Consolas, monospace';

      for (let i = 0; i <= 2; i++) {
        const val = (maxV / 2) * i;
        const y = padT + pH - (i / 2) * pH;
        ctx.strokeStyle = i === 0 ? 'rgba(255,255,255,0.09)' : 'rgba(255,255,255,0.045)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(W - padR, y);
        ctx.stroke();
        ctx.fillStyle = '#5b606e';
        ctx.textAlign = 'right';
        ctx.fillText(i === 0 ? '0' : (isTps ? val.toFixed(0) + '/s' : fmtTok(val)), padL - 8, y + 4);
      }
      if (!pts.length) {
        ctx.fillStyle = '#5b606e';
        ctx.textAlign = 'center';
        ctx.fillText(
          isTps
            ? (state.language === 'en' ? 'Sampling live TPS (updates every 15s)...' : '正在采集实时 TPS（每 15 秒更新一次）...')
            : (state.language === 'en' ? 'No data yet' : '暂无数据'),
          padL + pW / 2,
          padT + pH / 2
        );
        return;
      }

      const stepW = pW / Math.max(1, pts.length);
      const th = getActiveTheme();
      if (state.usageMode === 'bar') {
        const bw = Math.max(4, Math.min(26, stepW * 0.6));
        if (state.usageHoverIdx >= 0 && state.usageHoverIdx < pts.length) {
          ctx.fillStyle = `rgba(${th.rgb}, 0.08)`;
          ctx.fillRect(padL + state.usageHoverIdx * stepW, padT, stepW, pH);
        }
        pts.forEach((pt, idx) => {
          if (!pt.val) return;
          const cx = padL + idx * stepW + stepW / 2;
          const h = Math.max(3, (pt.val / maxV) * pH);
          ctx.fillStyle = idx === state.usageHoverIdx ? th.primary : `rgba(${th.rgb}, 0.72)`;
          drawRoundBar(ctx, cx - bw / 2, padT + pH - h, bw, h, Math.min(4, bw / 2, h));
        });
      } else {
        const coords = pts.map((pt, i) => ({
          x: pts.length === 1 ? padL + pW / 2 : padL + (i / (pts.length - 1)) * pW,
          y: padT + pH - ((pt.val || 0) / maxV) * pH,
        }));
        ctx.beginPath();
        ctx.moveTo(coords[0].x, coords[0].y);
        for (let i = 0; i < coords.length - 1; i++) {
          const mx = (coords[i].x + coords[i + 1].x) / 2;
          const my = (coords[i].y + coords[i + 1].y) / 2;
          ctx.quadraticCurveTo(coords[i].x, coords[i].y, mx, my);
        }
        ctx.lineTo(coords[coords.length - 1].x, coords[coords.length - 1].y);
        ctx.strokeStyle = isTps ? '#7aa2ff' : th.primary;
        ctx.lineWidth = 2;
        ctx.stroke();

        const g = ctx.createLinearGradient(0, padT, 0, padT + pH);
        g.addColorStop(0, isTps ? 'rgba(122, 162, 255, 0.28)' : `rgba(${th.rgb}, 0.24)`);
        g.addColorStop(1, isTps ? 'rgba(122, 162, 255, 0.0)' : `rgba(${th.rgb}, 0.0)`);
        ctx.lineTo(coords[coords.length - 1].x, padT + pH);
        ctx.lineTo(coords[0].x, padT + pH);
        ctx.closePath();
        ctx.fillStyle = g;
        ctx.fill();

        if (state.usageHoverIdx >= 0 && state.usageHoverIdx < coords.length) {
          const hc = coords[state.usageHoverIdx];
          ctx.save();
          ctx.strokeStyle = 'rgba(255,255,255,0.22)';
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(hc.x, padT);
          ctx.lineTo(hc.x, padT + pH);
          ctx.stroke();
          ctx.restore();
          ctx.beginPath();
          ctx.arc(hc.x, hc.y, 4.5, 0, Math.PI * 2);
          ctx.fillStyle = isTps ? '#7aa2ff' : th.primary;
          ctx.fill();
          ctx.strokeStyle = '#0f1013';
          ctx.lineWidth = 2;
          ctx.stroke();
        }
      }

      const lStep = Math.max(1, Math.ceil(pts.length / 8));
      ctx.fillStyle = '#5b606e';
      ctx.textAlign = 'center';
      pts.forEach((pt, i) => {
        if (i % lStep === 0 || i === pts.length - 1) {
          const cx = state.usageMode === 'bar'
            ? padL + i * stepW + stepW / 2
            : (pts.length === 1 ? padL + pW / 2 : padL + (i / (pts.length - 1)) * pW);
          ctx.fillText(pt.label, cx, H - 4);
        }
      });
    }

    usageCanvas.addEventListener('mousemove', (e) => {
      const isTps = state.usageMode === 'tps';
      const pts = isTps ? (state.data?.tps_history || []) : (state.data?.overview?.usage_chart?.points || []);
      if (!pts.length) return;
      const rect = usageCanvas.getBoundingClientRect();
      const padL = 52, padR = 12, pW = rect.width - padL - padR;
      const rx = e.clientX - rect.left - padL;
      if (rx < 0 || rx > pW) { state.usageHoverIdx = -1; hideTip(); drawUsageChart(); return; }
      const idx = state.usageMode === 'bar'
        ? Math.min(pts.length - 1, Math.max(0, Math.floor((rx / pW) * pts.length)))
        : Math.min(pts.length - 1, Math.max(0, Math.round((rx / pW) * (pts.length - 1))));
      state.usageHoverIdx = idx;
      const pt = pts[idx];
      if (isTps) {
        const bp = Object.entries(pt.by_provider || {})
          .filter(([, v]) => v > 0)
          .map(([k, v]) => `<div class="mono" style="color:var(--text-dim);margin-top:2px;">${k}: ${Number(v).toFixed(1)} tok/s</div>`)
          .join('');
        showTip(e, `<div style="font-weight:600;">${pt.label}</div><div class="mono" style="color:var(--mint);margin-top:2px;">总速率 ${Number(pt.total || 0).toFixed(1)} tok/s</div>${bp}`);
      } else {
        showTip(e, pt.tokens > 0
          ? `<div style="font-weight:600;">${pt.label}</div><div class="mono" style="color:var(--mint);margin-top:2px;">${fmtTok(pt.tokens)} · ${fmtCost(pt.cost)}</div>`
          : `<span style="color:var(--text-dim);">${pt.label} · 无记录</span>`);
      }
      drawUsageChart();
    });
    usageCanvas.addEventListener('mouseleave', () => { state.usageHoverIdx = -1; hideTip(); drawUsageChart(); });

    // ==================== 6. Original Mint->Teal Year Heatmap ====================
    const MINT_SCALE = ['#1f2228', '#163a38', '#1d615b', '#2ea89c', '#5eead4'];

    function renderHeatmap() {
      const hm = state.data?.heatmap;
      const grid = document.getElementById('hmCells');
      const mTop = document.getElementById('hmMonthsTop');
      if (!hm || !hm.cells || !grid) return;

      document.getElementById('hmTotalHint').textContent =
        `${hm.year} 年累计 ${fmtTok(hm.total_tokens)} · 点击任意方块在右侧抽屉查看当日明细`;

      const totalCols = hm.total_cols || 52;
      grid.style.gridTemplateColumns = `repeat(${totalCols}, minmax(0, 1fr))`;
      grid.innerHTML = '';

      const wkMap = {};
      (hm.weeks || []).forEach(w => { wkMap[w.col] = w; });
      const maxCum = Math.max(1, hm.total_tokens || 1);

      hm.cells.forEach(c => {
        const el = document.createElement('div');
        el.className = 'hm-cell' + (c.in_range ? '' : ' empty-pad') + (state.selectedDay === c.date ? ' selected' : '');
        el.dataset.col = String(c.col);
        if (c.in_range) {
          let lvl = c.level;
          if (state.hmMode === 'weekly') lvl = (wkMap[c.col] && wkMap[c.col].level) || 0;
          else if (state.hmMode === 'cumulative') {
            if (c.cumulative_tokens <= 0) lvl = 0;
            else {
              const r = c.cumulative_tokens / maxCum;
              lvl = r < 0.25 ? 1 : (r < 0.5 ? 2 : (r < 0.8 ? 3 : 4));
            }
          }
          const hmPalette = getActiveTheme().heatmap;
          el.style.background = hmPalette[lvl] || hmPalette[0];

          el.addEventListener('mouseenter', (e) => {
            if (state.hmMode === 'weekly') {
              grid.querySelectorAll(`.hm-cell[data-col="${c.col}"]:not(.empty-pad)`).forEach(x => x.classList.add('wk-hi'));
              const w = wkMap[c.col] || { start_date: c.date, end_date: c.date, tokens: 0 };
              showTip(e, `<div style="font-weight:600;">${w.start_date.slice(5)} ~ ${w.end_date.slice(5)}</div><div class="mono" style="color:var(--mint);margin-top:2px;">周合计 ${fmtTokCN(w.tokens)}</div>`);
            } else if (state.hmMode === 'cumulative') {
              showTip(e, `<div style="font-weight:600;">截至 ${c.label}</div><div class="mono" style="color:var(--mint);margin-top:2px;">累计 ${fmtTokCN(c.cumulative_tokens)}</div>`);
            } else {
              showTip(e, `<div style="font-weight:600;">${c.label}</div><div class="mono" style="color:${c.tokens ? 'var(--mint)' : 'var(--text-dim)'};margin-top:2px;">${c.tokens ? fmtTokCN(c.tokens) + ' · ' + fmtCost(c.cost) : '无记录'}</div>`);
            }
          });
          el.addEventListener('mousemove', moveTip);
          el.addEventListener('mouseleave', () => {
            if (state.hmMode === 'weekly') grid.querySelectorAll('.hm-cell.wk-hi').forEach(x => x.classList.remove('wk-hi'));
            hideTip();
          });
          el.addEventListener('click', () => {
            state.selectedDay = c.date;
            renderHeatmap();
            openDayDetailSheet(c.date);
          });
        }
        grid.appendChild(el);
      });

      mTop.innerHTML = (hm.months || []).map(m =>
        `<span class="hm-month-lbl" style="left:${(m.col / totalCols * 100).toFixed(2)}%;">${m.label}</span>`
      ).join('');
    }

    // ==================== 7. 用量归因 ====================
    function renderAttribution() {
      const attr = state.data?.overview?.attribution;
      if (!attr) return;
      const items = state.attrMode === 'model'
        ? (attr.by_model || []).map(x => ({ id: x.model, name: x.model, color: x.color, tokens: x.tokens, pct: x.percent }))
        : state.attrMode === 'project'
        ? (attr.by_project || []).map(x => ({ id: x.provider_id, name: x.project, color: x.color, tokens: x.tokens, pct: x.percent }))
        : (attr.by_tool || []).map(x => ({ id: x.id, name: x.name, color: x.color, tokens: x.tokens, pct: x.percent }));

      const barEl = document.getElementById('attrStackedBar');
      const listEl = document.getElementById('attrRankedList');
      if (!items.length) {
        barEl.innerHTML = '';
        listEl.innerHTML = `<div class="empty-note">当前周期暂无用量记录</div>`;
        return;
      }
      barEl.innerHTML = items.map(it =>
        `<div class="attr-stacked-seg" style="width:${Math.max(1, it.pct)}%;background:${it.color};" title="${it.name} ${it.pct}%"></div>`
      ).join('');
      listEl.innerHTML = items.map(it => `
        <div class="attr-item">
          <div class="attr-name">${toolIcon(it.id, it.color, 14)}<span title="${it.name}">${it.name}</span></div>
          <div class="thin-track" style="height:6px;"><div class="thin-fill" style="width:${Math.max(2, it.pct)}%;background:${it.color};"></div></div>
          <div class="mono" style="text-align:right;font-weight:500;">${fmtTok(it.tokens)}</div>
          <div class="mono" style="text-align:right;color:var(--text-dim);">${it.pct.toFixed(1)}%</div>
        </div>`).join('');
    }

    // ==================== 8. 省钱与效率体检 ====================
    function renderInsights() {
      const ins = state.data?.insights;
      const grid = document.getElementById('insightsGrid');
      if (!grid) return;
      if (!ins) {
        grid.innerHTML = `<div class="empty-note" style="grid-column:1/-1;">正在生成本地效率体检...</div>`;
        return;
      }
      const topSess = ins.top_expensive_sessions || [];
      const ch = ins.cache_health || {};
      const hc = ins.heavy_context_sessions || [];
      const ms = ins.model_switch || {};
      const suggs = ms.suggestions || [];

      const topHtml = topSess.length
        ? topSess.map((s, idx) => `
            <div class="insight-row clickable" data-ins-sid="${s.session_id}" data-ins-pid="${s.provider_id}" title="点击查看单会话完整成本与调用明细">
              <div style="display:flex;align-items:center;gap:7px;min-width:0;">
                <span class="mono" style="color:var(--text-muted);font-size:11px;">#${idx + 1}</span>
                ${toolIcon(s.provider_id, s.color, 13)}
                <div style="min-width:0;">
                  <div style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:500;">${s.project}</div>
                  <div style="font-size:11px;color:var(--text-dim);">${s.model} · 缓存 ${s.cache_hit_rate}%</div>
                </div>
              </div>
              <div class="mono" style="text-align:right;flex-shrink:0;">
                <div style="color:var(--text);font-weight:600;">${fmtCost(s.cost)}</div>
                <div style="font-size:10.5px;color:var(--text-dim);">${fmtTok(s.tokens)}</div>
              </div>
            </div>`).join('')
        : `<div style="color:var(--text-muted);font-size:12px;">该周期暂无会话花费记录</div>`;

      const deltaHtml = ch.delta_pct != null
        ? `<span class="delta-pill mono ${ch.delta_pct >= 0 ? 'up' : 'down'}">${ch.delta_pct >= 0 ? '▲' : '▼'} ${Math.abs(ch.delta_pct).toFixed(1)}% 环比</span>`
        : `<span class="delta-pill">${ch.grade || '—'}</span>`;

      const heavyHtml = hc.length
        ? hc.slice(0, 2).map(s => `
            <div class="insight-row clickable" data-ins-sid="${s.session_id}" data-ins-pid="${s.provider_id}">
              <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${s.project}</span>
              <span class="mono" style="color:${s.peak_context_percent >= 88 ? 'var(--danger)' : 'var(--amber)'};flex-shrink:0;">峰值 ${Math.round(s.peak_context_percent)}%</span>
            </div>`).join('')
        : `<div style="font-size:11.5px;color:var(--text-dim);">无 ≥70% 超长上下文会话，上下文控制健康</div>`;

      const swHtml = suggs.length
        ? suggs.slice(0, 2).map(sg => `
            <div class="insight-row">
              <span class="mono" style="font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${sg.from_model} → ${sg.to_model}</span>
              <span class="mono" style="color:var(--mint);flex-shrink:0;">约省 ${fmtCost(sg.potential_savings)}</span>
            </div>`).join('')
        : `<div style="font-size:11.5px;color:var(--text-dim);">当前模型搭配已很经济，暂无显著降本替换项</div>`;

      grid.innerHTML = `
        <div class="insight-box">
          <div class="insight-title">
            <span>高开销会话 Top 3</span>
            <span class="mono">${fmtCost(ins.total_cost)} / ${ins.window_days}d</span>
          </div>
          ${topHtml}
        </div>
        <div class="insight-box">
          <div class="insight-title">
            <span>缓存健康 & 长上下文</span>
            ${deltaHtml}
          </div>
          <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
            <span class="insight-big mono">${Number(ch.rate || 0).toFixed(1)}%</span>
            <span class="mono" style="font-size:12px;color:var(--text-dim);">缓存省 ${fmtCost(ch.savings_usd)}</span>
          </div>
          <div style="font-size:11.5px;color:var(--text-muted);margin-top:2px;">长上下文会话（≥70%）：${ins.heavy_context_count || 0} 个</div>
          ${heavyHtml}
        </div>
        <div class="insight-box">
          <div class="insight-title">
            <span>轻量模型替换空间</span>
            <span style="font-size:11px;color:var(--text-muted);">按 50% 常规轮次估算</span>
          </div>
          <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
            <span class="insight-big mono">${fmtCost(ms.potential_savings_usd)}</span>
            <span class="mono" style="font-size:11.5px;color:var(--text-dim);">旗舰花费 ${fmtCost(ms.flagship_spend_usd)}</span>
          </div>
          ${swHtml}
        </div>`;

      grid.querySelectorAll('[data-ins-sid]').forEach(el => {
        el.addEventListener('click', () => openSessionDetailSheet(el.dataset.insSid, el.dataset.insPid));
      });
    }

    async function loadInsightsOnly(days) {
      state.insightsDays = days;
      const res = await fetch('/api/v1/insights?days=' + encodeURIComponent(days));
      if (state.data) {
        state.data.insights = await res.json();
        renderInsights();
      }
    }

    // ==================== 护航战报抽屉 ====================
    async function openReportsSheet() {
      const icon = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--mint)" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h5"/></svg>`;
      openSheet(icon, '护航战报与晨报摘要', `<div class="empty-note">正在读取历史战报...</div>`);
      try {
        const res = await fetch('/api/v1/reports?limit=12');
        const data = await res.json();
        const list = data.reports || [];
        const latest = list[0] || null;
        if (state.data && latest) state.data.latest_report = latest;

        const latestHtml = latest ? `
          <div class="sheet-kpi-2x2">
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtTok(latest.total_tokens)}</div><div class="stat-tile-lbl">本轮消耗 · ${latest.duration_text}</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtCost(latest.total_cost)}</div><div class="stat-tile-lbl">预估花费 · 省 ${fmtCost(latest.cache_savings)}</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono" style="color:var(--mint);">${latest.cache_hit_rate}%</div><div class="stat-tile-lbl">缓存命中 · ${latest.top_model}</div></div>
            <div class="stat-tile"><div class="stat-tile-val" style="font-size:12.5px;">${latest.reason_label}</div><div class="stat-tile-lbl">${latest.time_label}</div></div>
          </div>
          <div class="soft-box">
            <div class="soft-box-title">最新战报摘要（可直接推送手机）</div>
            <div class="report-pre mono">${latest.summary_text}</div>
          </div>` : `<div class="soft-box"><div style="color:var(--text-dim);">尚未生成过自动护航战报。开启自动关机并在任务结束时将自动归档，也可点击下方按钮立即生成近 24 小时战报。</div></div>`;

        const histHtml = list.length > 1 ? `
          <div class="soft-box">
            <div class="soft-box-title">历史战报（近 ${list.length} 条）</div>
            ${list.slice(1).map(r => `
              <div class="kv-row" style="padding-top:6px;border-top:1px solid rgba(255,255,255,0.045);">
                <div style="min-width:0;">
                  <div style="color:var(--text);">${r.reason_label} · ${r.top_project}</div>
                  <div style="color:var(--text-dim);font-size:11px;">${r.time_label} · 耗时 ${r.duration_text} · 命中 ${r.cache_hit_rate}%</div>
                </div>
                <div class="mono" style="text-align:right;flex-shrink:0;">
                  <div>${fmtTok(r.total_tokens)}</div>
                  <div style="color:var(--text-dim);font-size:11px;">${fmtCost(r.total_cost)}</div>
                </div>
              </div>`).join('')}
          </div>` : '';

        openSheet(icon, '护航战报与晨报摘要', `
          ${latestHtml}
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
            <button class="btn-ghost" id="genReport24hBtn">生成近 24h 战报</button>
            <button class="btn-mint" id="pushReportPhoneBtn" style="padding:7px 10px;font-size:12px;">生成并推送到手机</button>
          </div>
          <div class="test-notify-res hidden" id="reportPushRes"></div>
          ${histHtml}
        `);

        const runGen = async (push) => {
          const box = document.getElementById('reportPushRes');
          box.className = 'test-notify-res';
          box.textContent = push ? '正在生成战报并推送...' : '正在汇总近 24h 战报...';
          try {
            const r = await fetch('/api/v1/reports/generate', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ hours: 24, push }),
            });
            const out = await r.json();
            if (out.ok) {
              await openReportsSheet();
              const b2 = document.getElementById('reportPushRes');
              if (b2) {
                b2.className = 'test-notify-res ' + (!push || out.pushed ? 'ok' : 'err');
                b2.textContent = push ? (out.push_message || (out.pushed ? '战报已推送' : '推送失败')) : '已生成最新近 24h 战报';
              }
            }
          } catch (e) {
            box.className = 'test-notify-res err';
            box.textContent = '生成失败: ' + e;
          }
        };
        document.getElementById('genReport24hBtn').addEventListener('click', () => runGen(false));
        document.getElementById('pushReportPhoneBtn').addEventListener('click', () => runGen(true));
      } catch (err) {
        document.getElementById('sheetBody').innerHTML = `<div class="empty-note">读取战报失败: ${err}</div>`;
      }
    }

    // ==================== Ctrl+K Command Palette ====================
    const cmdMask = document.getElementById('cmdPaletteMask');
    const cmdInput = document.getElementById('cmdInput');
    const cmdList = document.getElementById('cmdList');

    function buildCmdCatalog() {
      const items = [
        { title: '立即刷新全部数据', sub: '重新扫描运行态、用量与配额', tag: '动作', run: () => triggerRefresh() },
        { title: '打开偏好设置', sub: '自动关机、Webhook 推送、主题、备份与快捷键', tag: '设置', run: () => openSettingsSheet() },
        { title: '查看护航战报与晨报', sub: '查看最近一次挂机汇总或一键推送到手机', tag: '战报', run: () => openReportsSheet() },
        { title: '生成 AI 编程战绩分享卡 (PNG)', sub: '纯本地导出石墨黑高颜值战绩海报图片', tag: '分享', run: () => openShareCardModal() },
        { title: '刷新上游官方服务故障雷达', sub: '立即检测 Google AI / OpenAI / DeepSeek / Anthropic 状态', tag: '状态', run: () => refreshStatusRadar() },
        { title: '切换「跑完自动关机」总开关', sub: state.data?.shutdown?.enabled ? '当前：已开启护航' : '当前：纯监控模式', tag: '护航', run: () => toggleShutdown(!(state.data?.shutdown?.enabled)) },
        { title: '显示 / 隐藏顶栏超薄胶囊', sub: '在屏幕顶部置顶显示三工具实时胶囊', tag: 'HUD', run: () => document.getElementById('hudToggleBtn').click() },
        { title: '检测本地 AI 工具', sub: '扫描本机安装的 Agent 并自定义监控泳道', tag: '工具', run: () => runLocalDiscovery(true) },
        { title: '切换到：总览视图', sub: '实时泳道、速率、用量与效率体检', tag: '导航', run: () => document.querySelector('.rail-btn[data-view="overview"]').click() },
        { title: '切换到：趋势与明细', sub: '柱状图、K 线与每日明细导出', tag: '导航', run: () => document.querySelector('.rail-btn[data-view="trends"]').click() },
        { title: '切换到：会话记录', sub: '搜索、下钻或配置单会话盯防/排除', tag: '导航', run: () => document.querySelector('.rail-btn[data-view="sessions"]').click() },
        { title: '切换到：项目维度分析', sub: '按仓库统计 Token、缓存命中率与等效成本并支持合并路径', tag: '导航', run: () => document.querySelector('.rail-btn[data-view="projects"]').click() },
        { title: '切换界面语言（中文 / English）', sub: '即时同步至主界面、顶栏悬浮胶囊与侧边栏插件', tag: '语言', run: () => setLanguage(state.language === 'en' ? 'zh' : 'en') },
        { title: '导出账单报表 (CSV)', sub: 'Excel 可直接打开的 UTF-8 账单明细', tag: '导出', run: () => downloadExport('csv') },
        { title: '导出脱敏诊断包 (.zip)', sub: '自动脱敏本地路径与密钥，安全用于排查问题或提交 Issue', tag: '诊断', run: () => { const a = document.createElement('a'); a.href = '/api/v1/diagnostics/export'; a.download = ''; document.body.appendChild(a); a.click(); a.remove(); } },
      ];
      Object.values(ACCENT_THEMES).forEach(t => {
        items.push({
          title: `切换信号主题色：${t.label}`,
          sub: '同步应用至主界面、顶栏胶囊、侧边栏与托盘图标',
          tag: '主题',
          run: async () => {
            applyAccentTheme(t.id);
            await fetch('/api/v1/config', {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ accent_theme: t.id }),
            });
            if (state.data?.config) state.data.config.accent_theme = t.id;
          },
        });
      });
      (state.data?.providers || []).forEach(p => {
        items.push({
          title: `查看工具详情：${p.display_name}`,
          sub: '活跃任务、上下文健康、配额与模型明细',
          tag: '工具',
          run: () => openToolDetailSheet(p.id),
        });
      });
      (state.data?.sessions || []).slice(0, 12).forEach(s => {
        items.push({
          title: `会话：${s.project}`,
          sub: `${s.provider_name} · ${s.model} · ${fmtTok(s.tokens)} · ${fmtCost(s.cost)}`,
          tag: '会话',
          run: () => openSessionDetailSheet(s.session_id, s.provider_id),
        });
      });
      return items;
    }

    function renderCmdPalette() {
      const q = (cmdInput.value || '').trim().toLowerCase();
      const all = buildCmdCatalog();
      state.cmdItems = q
        ? all.filter(it => {
            const tr = window.AWI18N ? window.AWI18N.translateEn : (s => s);
            const hay = `${it.title} ${it.sub} ${it.tag} ${tr(it.title)} ${tr(it.sub)} ${tr(it.tag)}`.toLowerCase();
            return hay.includes(q);
          })
        : all.slice(0, 12);
      if (state.cmdIdx >= state.cmdItems.length) state.cmdIdx = 0;
      if (!state.cmdItems.length) {
        cmdList.innerHTML = `<div class="empty-note">无匹配命令或会话</div>`;
        return;
      }
      cmdList.innerHTML = state.cmdItems.map((it, idx) => `
        <div class="cmd-item ${idx === state.cmdIdx ? 'active' : ''}" data-cmd-idx="${idx}">
          <div style="min-width:0;">
            <div style="font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${it.title}</div>
            <div class="cmd-item-sub" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${it.sub}</div>
          </div>
          <span class="kbd-hint">${it.tag}</span>
        </div>`).join('');
      cmdList.querySelectorAll('[data-cmd-idx]').forEach(el => {
        el.addEventListener('click', () => executeCmdItem(Number(el.dataset.cmdIdx)));
      });
    }

    function executeCmdItem(idx) {
      const it = state.cmdItems[idx];
      closeCmdPalette();
      if (it && typeof it.run === 'function') it.run();
    }
    function openCmdPalette() {
      state.cmdOpen = true;
      state.cmdIdx = 0;
      cmdInput.value = '';
      renderCmdPalette();
      cmdMask.classList.add('open');
      setTimeout(() => cmdInput.focus(), 20);
    }
    function closeCmdPalette() {
      state.cmdOpen = false;
      cmdMask.classList.remove('open');
    }
    cmdMask.addEventListener('click', (e) => { if (e.target === cmdMask) closeCmdPalette(); });
    cmdInput.addEventListener('input', () => { state.cmdIdx = 0; renderCmdPalette(); });
    cmdInput.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        state.cmdIdx = (state.cmdIdx + 1) % Math.max(1, state.cmdItems.length);
        renderCmdPalette();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        state.cmdIdx = (state.cmdIdx - 1 + Math.max(1, state.cmdItems.length)) % Math.max(1, state.cmdItems.length);
        renderCmdPalette();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        executeCmdItem(state.cmdIdx);
      }
    });
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (state.cmdOpen) closeCmdPalette();
        else openCmdPalette();
      } else if (e.key === 'Escape') {
        if (state.cmdOpen) closeCmdPalette();
        else if (document.getElementById('shareCardModal').classList.contains('open')) closeShareCardModal();
        else if (sideSheet.classList.contains('open')) closeSheet();
        else if (detectModal.classList.contains('open')) closeDetectModal();
      }
    });

    async function refreshStatusRadar() {
      try {
        const res = await fetch('/api/v1/status-radar?refresh=true');
        const out = await res.json();
        if (state.data) {
          state.data.service_statuses = out.service_statuses || {};
          state.data.provider_service_status = out.provider_service_status || {};
          state.data.degraded_services = out.degraded_services || [];
          renderLanes();
          renderQuotaAlerts();
        }
      } catch (_) {}
    }

    // ==================== AI Coding Wrapped PNG Share Card ====================
    let shareRange = 'today';
    let shareOverviewCache = null;

    function openShareCardModal() {
      document.getElementById('shareCardModal').classList.add('open');
      document.getElementById('shareStatusHint').textContent = '';
      loadAndDrawSharePoster(shareRange);
    }
    function closeShareCardModal() {
      document.getElementById('shareCardModal').classList.remove('open');
    }
    document.getElementById('closeShareModalBtn').addEventListener('click', closeShareCardModal);
    document.getElementById('shareCardModal').addEventListener('click', (e) => {
      if (e.target.id === 'shareCardModal') closeShareCardModal();
    });
    document.querySelectorAll('#shareRangeBar .seg-btn').forEach(b => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#shareRangeBar .seg-btn').forEach(x => x.classList.toggle('active', x === b));
        shareRange = b.dataset.srange || 'today';
        loadAndDrawSharePoster(shareRange);
      });
    });
    document.getElementById('shareHideCostChk').addEventListener('change', () => renderSharePoster(shareOverviewCache));

    async function loadAndDrawSharePoster(rng) {
      try {
        const res = await fetch('/api/v1/overview?range=' + encodeURIComponent(rng));
        shareOverviewCache = await res.json();
        renderSharePoster(shareOverviewCache);
      } catch (_) {
        renderSharePoster(state.data?.overview);
      }
    }

    function renderSharePoster(ov) {
      const canvas = document.getElementById('sharePosterCanvas');
      if (!canvas || !ov) return;
      const ctx = canvas.getContext('2d');
      const W = 1200, H = 680;
      const th = getActiveTheme();
      const hideCost = !!document.getElementById('shareHideCostChk').checked;
      const k = ov.kpi || {};
      const sp = ov.speed || state.data?.speed || {};
      const hm = state.data?.heatmap || {};
      const byTool = (ov.attribution && ov.attribution.by_tool) || [];

      const roundRect = (x, y, w, h, r) => {
        ctx.beginPath();
        ctx.roundRect(x, y, w, h, r);
      };

      // Background machined graphite gradient + top-left subtle signal halo
      const bg = ctx.createLinearGradient(0, 0, W, H);
      bg.addColorStop(0, '#13151b');
      bg.addColorStop(1, '#0b0c10');
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, W, H);

      const halo = ctx.createRadialGradient(220, 60, 10, 220, 60, 480);
      halo.addColorStop(0, `rgba(${th.rgb}, 0.16)`);
      halo.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, W, H);

      // Outer border
      roundRect(14, 14, W - 28, H - 28, 24);
      ctx.strokeStyle = 'rgba(255,255,255,0.09)';
      ctx.lineWidth = 2;
      ctx.stroke();

      // Brand tile + 03 Interlock blades
      roundRect(54, 48, 46, 46, 12);
      ctx.fillStyle = '#1b1e26';
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.14)';
      ctx.lineWidth = 1.5;
      ctx.stroke();

      const bx = 54, by = 48, bs = 46 / 48;
      ctx.fillStyle = '#f2f5f9';
      ctx.beginPath();
      ctx.moveTo(bx + 8.5 * bs, by + 35.5 * bs);
      ctx.lineTo(bx + 20.0 * bs, by + 8.8 * bs);
      ctx.lineTo(bx + 26.6 * bs, by + 8.8 * bs);
      ctx.lineTo(bx + 18.6 * bs, by + 28.4 * bs);
      ctx.lineTo(bx + 22.6 * bs, by + 28.4 * bs);
      ctx.lineTo(bx + 19.8 * bs, by + 35.5 * bs);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = th.primary;
      ctx.beginPath();
      ctx.moveTo(bx + 39.5 * bs, by + 12.5 * bs);
      ctx.lineTo(bx + 28.0 * bs, by + 39.2 * bs);
      ctx.lineTo(bx + 21.4 * bs, by + 39.2 * bs);
      ctx.lineTo(bx + 29.4 * bs, by + 19.6 * bs);
      ctx.lineTo(bx + 25.4 * bs, by + 19.6 * bs);
      ctx.lineTo(bx + 28.2 * bs, by + 12.5 * bs);
      ctx.closePath();
      ctx.fill();

      ctx.font = '800 28px "Segoe UI", system-ui, sans-serif';
      ctx.fillStyle = '#ffffff';
      ctx.fillText('Agent', 114, 81);
      const awW = ctx.measureText('Agent').width;
      ctx.fillStyle = th.primary;
      ctx.fillText('Watch', 114 + awW, 81);

      const rangeTitle = shareRange === 'today' ? 'TODAY SUMMARY' : (shareRange === '7d' ? 'LAST 7 DAYS' : `${hm.year || new Date().getFullYear()} WRAPPED`);
      const dateStr = new Date().toISOString().slice(0, 10);
      roundRect(W - 310, 52, 256, 36, 18);
      ctx.fillStyle = `rgba(${th.rgb}, 0.13)`;
      ctx.fill();
      ctx.strokeStyle = `rgba(${th.rgb}, 0.35)`;
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.font = '600 14px Consolas, monospace';
      ctx.fillStyle = th.primary;
      ctx.textAlign = 'center';
      ctx.fillText(`${rangeTitle} · ${dateStr}`, W - 182, 75);
      ctx.textAlign = 'left';

      // Hero Total Tokens
      ctx.font = '600 15px "Segoe UI", sans-serif';
      ctx.fillStyle = '#8a8f9c';
      ctx.fillText('TOTAL TOKENS PROCESSED', 56, 144);
      ctx.font = '700 72px Consolas, "Segoe UI", monospace';
      ctx.fillStyle = '#f5f7fb';
      ctx.fillText(Math.round(Number(k.total_tokens || 0)).toLocaleString('en-US'), 54, 218);

      const isEnPoster = state.language === 'en';
      ctx.font = '500 20px "Segoe UI", sans-serif';
      ctx.fillStyle = '#9aa0ae';
      const subParts = isEnPoster
        ? [
            `${k.streak_days || 0}d streak`,
            `Active ${fmtMins(k.active_minutes || 0)}`,
            `${k.message_count || 0} msgs`,
          ]
        : [
            `连续活跃 ${k.streak_days || 0} 天`,
            `活跃时长 ${fmtMins(k.active_minutes || 0)}`,
            `${k.message_count || 0} 条消息`,
          ];
      if (!hideCost) subParts.push(isEnPoster ? `Est. ${fmtCost(k.total_cost)}` : `预估花费 ${fmtCost(k.total_cost)}`);
      ctx.fillText(subParts.join('   ·   '), 56, 258);

      // 4 Glass KPI Cards
      const ttftTxt = fmtTtft(sp.latest_ttft_ms) || '—';
      const cards = isEnPoster
        ? [
            { k: 'CACHE HIT RATE', v: `${Number(k.cache_hit_rate || 0).toFixed(1)}%`, s: hideCost ? 'Fast context reuse' : `Cache saved ${fmtCost(k.cache_savings)}`, accent: true },
            { k: 'TOP MODEL', v: (k.top_model || '—').slice(0, 18), s: `Peak day ${fmtTok(k.peak_day_tokens)}`, accent: false },
            { k: 'PEAK SPEED', v: `${Number(sp.peak_tps || sp.display_tps || 0).toFixed(1)} tok/s`, s: `TTFT ${ttftTxt}`, accent: false },
            { k: 'ACTIVE AGENTS', v: `${byTool.length || (state.data?.providers || []).length}`, s: byTool.slice(0, 2).map(t => `${t.name} ${t.percent}%`).join(' · ') || 'Multi-agent monitor', accent: false },
          ]
        : [
            { k: '缓存命中率', v: `${Number(k.cache_hit_rate || 0).toFixed(1)}%`, s: hideCost ? '极速上下文复用' : `缓存节省 ${fmtCost(k.cache_savings)}`, accent: true },
            { k: '主力模型', v: (k.top_model || '—').slice(0, 18), s: `峰值单日 ${fmtTok(k.peak_day_tokens)}`, accent: false },
            { k: '峰值输出速率', v: `${Number(sp.peak_tps || sp.display_tps || 0).toFixed(1)} tok/s`, s: `首字延迟 TTFT ${ttftTxt}`, accent: false },
            { k: '活跃工具', v: `${byTool.length || (state.data?.providers || []).length} 个`, s: byTool.slice(0, 2).map(t => `${t.name} ${t.percent}%`).join(' · ') || '多端协同监控', accent: false },
          ];
      const cw = 260, ch = 122, gap = 17, startY = 294;
      cards.forEach((c, i) => {
        const cx = 54 + i * (cw + gap);
        roundRect(cx, startY, cw, ch, 16);
        ctx.fillStyle = '#171920';
        ctx.fill();
        ctx.strokeStyle = c.accent ? `rgba(${th.rgb}, 0.35)` : 'rgba(255,255,255,0.08)';
        ctx.lineWidth = 1.5;
        ctx.stroke();

        ctx.font = '600 14px "Segoe UI", sans-serif';
        ctx.fillStyle = '#8a8f9c';
        ctx.fillText(c.k, cx + 20, startY + 32);

        ctx.font = '700 28px Consolas, "Segoe UI", monospace';
        ctx.fillStyle = c.accent ? th.primary : '#f2f5f9';
        ctx.fillText(c.v, cx + 20, startY + 74);

        ctx.font = '500 13px "Segoe UI", sans-serif';
        ctx.fillStyle = '#7e8494';
        ctx.fillText(c.s.slice(0, 26), cx + 20, startY + 104);
      });

      // Miniature Year Heatmap Strip
      roundRect(54, 444, W - 108, 162, 16);
      ctx.fillStyle = '#14161c';
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.07)';
      ctx.lineWidth = 1.2;
      ctx.stroke();

      ctx.font = '600 13px "Segoe UI", sans-serif';
      ctx.fillStyle = '#8a8f9c';
      ctx.fillText(isEnPoster ? `${hm.year || new Date().getFullYear()} ACTIVITY HEATMAP` : `${hm.year || new Date().getFullYear()} 年活跃热力图`, 76, 472);
      ctx.textAlign = 'right';
      ctx.font = '600 13px Consolas, monospace';
      ctx.fillStyle = th.primary;
      ctx.fillText(isEnPoster ? `YEAR TOTAL ${fmtTok(hm.total_tokens || k.total_tokens)} tokens` : `全年累计 ${fmtTok(hm.total_tokens || k.total_tokens)} tokens`, W - 76, 472);
      ctx.textAlign = 'left';

      const cells = (hm.cells || []).filter(c => c.in_range);
      const cols = Math.max(1, hm.total_cols || 53);
      const gridW = W - 152, gridH = 98;
      const cellPitchX = gridW / cols;
      const cellSize = Math.max(5, Math.min(11, Math.min(cellPitchX - 3, gridH / 7 - 3)));
      const ox = 76, oy = 490;
      cells.forEach(c => {
        const x = ox + c.col * cellPitchX;
        const y = oy + c.row * (cellSize + 3.5);
        roundRect(x, y, cellSize, cellSize, 2.5);
        ctx.fillStyle = th.heatmap[c.level] || th.heatmap[0];
        ctx.fill();
      });

      // Footer
      ctx.font = '500 13px Consolas, "Segoe UI", monospace';
      ctx.fillStyle = '#5b606e';
      ctx.fillText('AgentWatch · Local-First AI Agent Monitor & Shutdown Guard', 56, H - 36);
      ctx.textAlign = 'right';
      ctx.fillText('Antigravity · Codex · DSH', W - 56, H - 36);
      ctx.textAlign = 'left';
    }

    document.getElementById('saveSharePngBtn').addEventListener('click', () => {
      const canvas = document.getElementById('sharePosterCanvas');
      const a = document.createElement('a');
      a.href = canvas.toDataURL('image/png');
      a.download = `agentwatch-${shareRange}-${new Date().toISOString().slice(0, 10)}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      document.getElementById('shareStatusHint').textContent = '已保存 PNG 海报';
    });

    document.getElementById('copySharePngBtn').addEventListener('click', () => {
      const canvas = document.getElementById('sharePosterCanvas');
      const hint = document.getElementById('shareStatusHint');
      if (!navigator.clipboard || !window.ClipboardItem) {
        hint.textContent = '当前环境不支持直接复制，请点右侧保存 PNG';
        return;
      }
      canvas.toBlob(async (blob) => {
        try {
          await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
          hint.textContent = '已复制到剪贴板，可直接粘贴发送';
        } catch (_) {
          hint.textContent = '复制受限，请点右侧保存 PNG';
        }
      }, 'image/png');
    });

    // ==================== 10. Trends View ====================
    function renderTrendsView() {
      const tr = state.data?.trends;
      if (!tr) return;
      const isCost = state.trMetric === 'cost';

      document.getElementById('trendLegend').innerHTML = (tr.legend || []).map(l => `
        <span class="leg-pill">
          <span class="leg-sq" style="background:${l.color};"></span>
          <span style="color:var(--text-dim);">${l.name || l.label}</span>
          <span class="mono" style="font-weight:600;">${isCost ? fmtCost(l.cost) : fmtTok(l.tokens)}</span>
          <span class="mono" style="color:var(--text-dim);">${(isCost ? l.cost_percent : l.percent).toFixed(1)}%</span>
        </span>`).join('');

      const rows = tr.daily_breakdown || [];
      document.getElementById('dailyDaysCount').textContent = `${rows.length}d`;
      const tbody = document.getElementById('dailyTbody');
      if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="empty-note">当前区间暂无每日记录</td></tr>`;
      } else {
        tbody.innerHTML = rows.map(r => {
          const wowHtml = r.wow_percent === null || r.wow_percent === undefined
            ? '<span style="color:var(--text-muted);">—</span>'
            : `<span class="${r.wow_percent >= 0 ? 'wow-up' : 'wow-down'}">${r.wow_percent >= 0 ? '+' : ''}${r.wow_percent}%</span>`;
          return `
            <tr data-day-row="${r.date}" style="cursor:pointer;" title="点击查看当日 24 小时明细">
              <td>${r.label}</td>
              <td style="font-family:var(--sans);"><span style="display:inline-flex;align-items:center;gap:8px;"><span class="leg-sq" style="background:${r.primary_tool_color};"></span>${r.primary_tool_name}</span></td>
              <td class="num">${fmtTok(r.tokens)}</td>
              <td class="num">${fmtCost(r.cost)}</td>
              <td class="num">${wowHtml}</td>
            </tr>`;
        }).join('');
        tbody.querySelectorAll('[data-day-row]').forEach(trEl => {
          trEl.addEventListener('click', () => openDayDetailSheet(trEl.dataset.dayRow));
        });
      }
      requestAnimationFrame(drawTrendCanvas);
    }

    const trendCanvas = document.getElementById('trendCanvas');
    function drawTrendCanvas() {
      const tr = state.data?.trends;
      if (!tr || !trendCanvas) return;
      const rect = trendCanvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const dpr = window.devicePixelRatio || 1;
      trendCanvas.width = rect.width * dpr;
      trendCanvas.height = rect.height * dpr;
      const ctx = trendCanvas.getContext('2d');
      ctx.scale(dpr, dpr);

      const W = rect.width, H = rect.height;
      const padL = 52, padR = 14, padT = 12, padB = 26;
      const pW = W - padL - padR, pH = H - padT - padB;
      const series = tr.series || [];
      const legend = tr.legend || [];
      const colorMap = {};
      legend.forEach(l => { colorMap[l.key] = l.color; });
      const isCost = state.trMetric === 'cost';

      let maxV = 0;
      series.forEach(s => {
        if (state.trType === 'kline') {
          const k = isCost ? s.kline_cost : s.kline_tokens;
          maxV = Math.max(maxV, k.high || 0);
        } else {
          maxV = Math.max(maxV, isCost ? s.cost : s.tokens);
        }
      });
      if (maxV <= 0) maxV = isCost ? 1 : 1000;

      ctx.clearRect(0, 0, W, H);
      ctx.font = '12px Consolas, monospace';

      for (let i = 0; i <= 4; i++) {
        const v = (maxV / 4) * i;
        const y = padT + pH - (i / 4) * pH;
        ctx.strokeStyle = i === 0 ? 'rgba(255,255,255,0.1)' : 'rgba(255,255,255,0.045)';
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(W - padR, y);
        ctx.stroke();
        ctx.fillStyle = '#5b606e';
        ctx.textAlign = 'right';
        ctx.fillText(i === 0 ? '0' : (isCost ? '$' + v.toFixed(v >= 10 ? 1 : 2) : fmtTok(v)), padL - 10, y + 4);
      }
      if (!series.length) return;

      const stepW = pW / series.length;
      const bw = Math.max(4, Math.min(26, stepW * 0.64));

      if (state.trHoverIdx >= 0 && state.trHoverIdx < series.length) {
        ctx.fillStyle = 'rgba(255, 255, 255, 0.055)';
        ctx.fillRect(padL + state.trHoverIdx * stepW, padT, stepW, pH);
      }

      series.forEach((s, idx) => {
        const cx = padL + idx * stepW + stepW / 2;
        if (state.trType === 'bar') {
          const segs = isCost ? s.segments_cost : s.segments_tokens;
          const keys = legend.map(l => l.key).filter(k => (segs[k] || 0) > 0);
          let yBot = padT + pH;
          keys.forEach((k, ki) => {
            const h = Math.max(2, (segs[k] / maxV) * pH);
            const yTop = yBot - h;
            ctx.fillStyle = colorMap[k] || '#7aa2ff';
            drawRoundBar(ctx, cx - bw / 2, yTop, bw, h, ki === keys.length - 1 ? Math.min(4, bw / 2, h) : 0);
            yBot = yTop;
          });
        } else {
          const k = isCost ? s.kline_cost : s.kline_tokens;
          if ((k.high || 0) <= 0 && (k.close || 0) <= 0) return;
          const up = k.close >= k.open;
          const col = up ? '#5eead4' : '#f87171';
          ctx.strokeStyle = col;
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(cx, padT + pH - (k.high / maxV) * pH);
          ctx.lineTo(cx, padT + pH - (k.low / maxV) * pH);
          ctx.stroke();
          ctx.fillStyle = col;
          const yO = padT + pH - (k.open / maxV) * pH;
          const yC = padT + pH - (k.close / maxV) * pH;
          const cw = Math.max(4, bw * 0.7);
          ctx.fillRect(cx - cw / 2, Math.min(yO, yC), cw, Math.max(3, Math.abs(yC - yO)));
        }
      });

      const lStep = Math.max(1, Math.ceil(series.length / 8));
      ctx.fillStyle = '#5b606e';
      ctx.textAlign = 'center';
      series.forEach((s, idx) => {
        if (idx % lStep === 0 || idx === series.length - 1) {
          ctx.fillText(s.label, padL + idx * stepW + stepW / 2, H - 5);
        }
      });
    }

    trendCanvas.addEventListener('mousemove', (e) => {
      const tr = state.data?.trends;
      if (!tr || !tr.series || !tr.series.length) return;
      const rect = trendCanvas.getBoundingClientRect();
      const padL = 52, padR = 14, pW = rect.width - padL - padR;
      const rx = e.clientX - rect.left - padL;
      if (rx < 0 || rx > pW) { state.trHoverIdx = -1; hideTip(); drawTrendCanvas(); return; }
      const idx = Math.min(tr.series.length - 1, Math.max(0, Math.floor((rx / pW) * tr.series.length)));
      state.trHoverIdx = idx;
      const s = tr.series[idx];
      const isCost = state.trMetric === 'cost';
      if (s.tokens <= 0) {
        showTip(e, `<span style="color:var(--text-dim);">${s.label} · 无记录</span>`);
      } else {
        const segs = isCost ? s.segments_cost : s.segments_tokens;
        const cMap = {};
        (tr.legend || []).forEach(l => cMap[l.key] = l.color);
        const lines = Object.entries(segs)
          .filter(([, v]) => v > 0)
          .sort((a, b) => b[1] - a[1])
          .map(([k, v]) => `<div class="mono" style="display:flex;justify-content:space-between;gap:14px;margin-top:2px;"><span style="color:${cMap[k] || '#7aa2ff'};">${k}</span><span>${isCost ? fmtCost(v) : fmtTok(v)}</span></div>`)
          .join('');
        showTip(e, `<div style="font-weight:600;margin-bottom:2px;">${s.label} · ${isCost ? fmtCost(s.cost) : fmtTok(s.tokens)}</div>${lines}`);
      }
      drawTrendCanvas();
    });
    trendCanvas.addEventListener('mouseleave', () => { state.trHoverIdx = -1; hideTip(); drawTrendCanvas(); });

