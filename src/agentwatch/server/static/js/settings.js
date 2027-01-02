    // ==================== 11. Sessions View (Search + Filter + Click Detail) ====================
    function renderSessionsView() {
      const acts = state.data?.activities || {};
      const activeIds = new Map();
      Object.entries(acts).forEach(([pid, a]) => {
        (a.active_tasks || []).forEach(t => activeIds.set(t.session_id, { ...t, provider_id: pid, provider: a.display_name, color: a.color, is_stalled: a.is_stalled }));
      });
      const allList = (state.data?.sessions || []).map(s => {
        const live = activeIds.get(s.session_id);
        return { ...s, isRun: !!live, isStalled: !!(live && live.is_stalled), tps: live ? (live.tps || 0) : 0 };
      });
      activeIds.forEach((t, sid) => {
        if (!allList.some(s => s.session_id === sid)) {
          allList.unshift({
            session_id: sid, provider_id: t.provider_id || '', provider_name: t.provider, color: t.color,
            project: t.title || t.project_name, model: t.model || '—',
            cache_hit_rate: 0, tokens: 0, cost: 0, last_ts: t.last_active_at,
            isRun: true, isStalled: !!t.is_stalled, tps: t.tps || 0,
          });
        }
      });
      allList.sort((a, b) => (Number(b.isRun) - Number(a.isRun)) || ((b.last_ts || 0) - (a.last_ts || 0)));

      // Populate tool filter dropdown cleanly while preserving selection
      const sel = document.getElementById('sessToolFilter');
      if (sel) {
        const seen = new Map();
        (state.data?.providers || []).forEach(p => seen.set(p.id, p.display_name));
        allList.forEach(s => { if (s.provider_id) seen.set(s.provider_id, s.provider_name); });
        const curVal = state.sessFilterTool || 'all';
        sel.innerHTML = `<option value="all">全部工具</option>` +
          Array.from(seen.entries()).map(([id, name]) => `<option value="${id}" ${id === curVal ? 'selected' : ''}>${name}</option>`).join('');
      }

      const q = (state.sessQuery || '').trim().toLowerCase();
      const list = allList.filter(s => {
        if (state.sessFilterTool && state.sessFilterTool !== 'all' && s.provider_id !== state.sessFilterTool) return false;
        if (q) {
          const hay = `${s.project || ''} ${s.model || ''} ${s.provider_name || ''} ${s.session_id || ''}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      document.getElementById('sessCountLabel').textContent =
        list.length === allList.length ? `共 ${list.length} 条记录 · 点击行查看单会话详情` : `匹配 ${list.length} / ${allList.length} 条`;
      const tbody = document.getElementById('sessionsTbody');
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="9" class="empty-note">暂无匹配的会话记录</td></tr>`;
        return;
      }
      const sdRule = state.data?.shutdown || state.data?.config?.shutdown || {};
      const pinnedSid = sdRule.pinned_session_id || '';
      const ignoredSet = new Set(sdRule.ignored_sessions || []);

      tbody.innerHTML = list.map(s => {
        const isPinned = !!pinnedSid && pinnedSid === s.session_id;
        const isIgnored = ignoredSet.has(s.session_id);
        return `
        <tr data-sess-id="${s.session_id}" data-sess-pid="${s.provider_id || ''}" style="cursor:pointer;" title="点击查看单会话 Token 构成与调用时间线">
          <td><span class="status-tag ${s.isStalled ? 'stalled' : (s.isRun ? 'running' : '')}">${s.isStalled ? '疑似停滞' : (s.isRun ? '运行中' : '空闲')}</span></td>
          <td><span style="display:inline-flex;align-items:center;gap:7px;">${toolIcon(s.provider_id || s.provider_name, s.color, 14)}${s.provider_name}</span></td>
          <td style="font-weight:500;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${s.project}</span>
              <span style="display:inline-flex;align-items:center;gap:4px;flex-shrink:0;">
                <button class="sess-rule-btn ${isPinned ? 'pin-on' : ''}" data-rule-act="${isPinned ? 'unpin' : 'pin'}" data-rule-sid="${s.session_id}" title="${isPinned ? '点击取消单会话盯防' : '自动关机仅盯防此会话'}">${isPinned ? '盯防中' : '盯防'}</button>
                <button class="sess-rule-btn ${isIgnored ? 'ign-on' : ''}" data-rule-act="${isIgnored ? 'unignore' : 'ignore'}" data-rule-sid="${s.session_id}" title="${isIgnored ? '点击恢复纳入关机判定' : '排除此会话（不阻塞自动关机）'}">${isIgnored ? '已排除' : '排除'}</button>
              </span>
            </div>
          </td>
          <td class="mono" style="color:var(--text-dim);">${s.model || '—'}</td>
          <td class="num mono" style="color:${(s.cache_hit_rate || 0) >= 80 ? 'var(--mint)' : 'var(--text-dim)'};">${s.tokens > 0 ? (s.cache_hit_rate || 0) + '%' : '—'}</td>
          <td class="num mono" style="color:${s.tps > 0 ? 'var(--mint)' : 'var(--text-muted)'};">${s.tps > 0 ? s.tps.toFixed(1) + ' /s' : '—'}</td>
          <td class="num mono">${fmtTok(s.tokens)}</td>
          <td class="num mono">${fmtCost(s.cost)}</td>
          <td class="num" style="color:var(--text-dim);">${fmtAgo(s.last_ts)}</td>
        </tr>`;
      }).join('');
      tbody.querySelectorAll('[data-rule-act]').forEach(btn => {
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          await applySessionRule(btn.dataset.ruleAct, btn.dataset.ruleSid);
        });
      });
      tbody.querySelectorAll('[data-sess-id]').forEach(trEl => {
        trEl.addEventListener('click', () => openSessionDetailSheet(trEl.dataset.sessId, trEl.dataset.sessPid));
      });
    }

    async function applySessionRule(action, sessionId = '') {
      const res = await fetch('/api/v1/shutdown/session-rule', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, session_id: sessionId }),
      });
      const out = await res.json();
      if (out && out.ok && state.data) {
        state.data.config = out.config;
        state.data.shutdown = out.shutdown;
        if (out.guard_events) state.data.guard_events = out.guard_events;
        renderShutdownState(out.shutdown);
        if (state.view === 'sessions') renderSessionsView();
      }
      return out;
    }

    async function openSessionDetailSheet(sessionId, providerId = '') {
      openSheet(toolIcon(providerId || 'session', '#5eead4', 17), '单会话详情', `<div class="empty-note">正在读取会话明细...</div>`);
      try {
        const qs = providerId ? ('?provider_id=' + encodeURIComponent(providerId)) : '';
        const res = await fetch(`/api/v1/sessions/${encodeURIComponent(sessionId)}/detail${qs}`);
        const d = await res.json();
        const k = d.kpi || {};
        const tb = d.token_breakdown || {};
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
        const compHtml = sum > 0
          ? `<div class="comp-bar">${segs.filter(s => s.val > 0).map(s => `<div class="comp-seg" style="width:${(s.val / sum * 100).toFixed(2)}%;background:${s.col};"></div>`).join('')}</div>` +
            `<div class="comp-legend" style="gap:10px;">${segs.map(s => `<span class="comp-leg-item"><span class="comp-dot" style="background:${s.col};"></span><span>${s.lbl}</span><span class="comp-val mono">${fmtTok(s.val)}</span></span>`).join('')}</div>`
          : `<div style="color:var(--text-muted);">暂无 Token 构成数据</div>`;

        const modelsHtml = (d.by_model || []).length
          ? d.by_model.map(m => `<div class="kv-row"><span>${m.model} <span style="color:var(--text-muted);">(${m.calls}次)</span></span><span class="mono">${fmtTok(m.tokens)} · ${fmtCost(m.cost)}</span></div>`).join('')
          : `<div style="color:var(--text-muted);">暂无模型数据</div>`;

        const turnsHtml = (d.turns || []).length
          ? d.turns.map(t => `
              <div class="kv-row" style="padding-top:6px;border-top:1px solid rgba(255,255,255,0.04);">
                <div style="min-width:0;">
                  <div class="mono" style="color:var(--text);">${t.time_label} · ${t.model}</div>
                  <div style="color:var(--text-dim);">输出 ${fmtTok(t.output_tokens)} · 缓存命中 ${t.cache_hit_rate}%</div>
                </div>
                <div class="mono" style="text-align:right;flex-shrink:0;">
                  <div>${fmtTok(t.tokens)}</div>
                  <div style="color:var(--text-dim);">${fmtCost(t.cost)}</div>
                </div>
              </div>`).join('')
          : `<div style="color:var(--text-muted);">暂无逐轮记录</div>`;

        const sdCur = state.data?.shutdown || state.data?.config?.shutdown || {};
        const isPinned = !!sdCur.pinned_session_id && sdCur.pinned_session_id === sessionId;
        const isIgnored = (sdCur.ignored_sessions || []).includes(sessionId);

        openSheet(toolIcon(d.provider_id, d.color, 18), `${d.project} · 会话详情`, `
          <div class="sheet-kpi-2x2">
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtTok(k.total_tokens)}</div><div class="stat-tile-lbl">${d.provider_name} 总 Token</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtCost(k.total_cost)}</div><div class="stat-tile-lbl">花费 · 省 ${fmtCost(k.cache_savings)}</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono" style="color:var(--mint);">${k.cache_hit_rate || 0}%</div><div class="stat-tile-lbl">缓存命中率</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${k.message_count || 0} · ${fmtMins(k.duration_minutes)}</div><div class="stat-tile-lbl">消息 · 跨度${k.avg_tps ? ' · ' + k.avg_tps + '/s' : ''}</div></div>
          </div>
          <div class="soft-box">
            <div class="kv-row">
              <span class="soft-box-title">关机护航单会话规则</span>
              <span style="display:inline-flex;gap:6px;">
                <button class="sess-rule-btn ${isPinned ? 'pin-on' : ''}" id="sdPinSessBtn">${isPinned ? '取消盯防' : '仅盯防此会话'}</button>
                <button class="sess-rule-btn ${isIgnored ? 'ign-on' : ''}" id="sdIgnSessBtn">${isIgnored ? '恢复纳入' : '排除关机'}</button>
              </span>
            </div>
            <div style="font-size:11.5px;color:var(--text-muted);">
              ${isPinned ? '当前已开启单会话盯防：自动关机只等待本会话结束，忽略其他后台任务。' : (isIgnored ? '当前会话已排除：即使仍在运行，也不会阻塞其他任务完成后的自动关机。' : '可将本会话设为「仅盯防」或「排除」（避免挂着的空会话阻碍夜间关机）。')}
            </div>
          </div>
          <div class="soft-box"><div class="soft-box-title">Token 构成</div>${compHtml}</div>
          <div class="soft-box"><div class="soft-box-title">模型分布</div>${modelsHtml}</div>
          <div class="soft-box"><div class="soft-box-title">最近调用记录（最多 30 条）</div>${turnsHtml}</div>
        `);
        document.getElementById('sdPinSessBtn').addEventListener('click', async () => {
          await applySessionRule(isPinned ? 'unpin' : 'pin', sessionId);
          openSessionDetailSheet(sessionId, providerId);
        });
        document.getElementById('sdIgnSessBtn').addEventListener('click', async () => {
          await applySessionRule(isIgnored ? 'unignore' : 'ignore', sessionId);
          openSessionDetailSheet(sessionId, providerId);
        });
      } catch (err) {
        document.getElementById('sheetBody').innerHTML = `<div class="empty-note">读取会话失败: ${err}</div>`;
      }
    }

    // ==================== 8. Unified Right Side Sheet ====================
    const sheetBackdrop = document.getElementById('sheetBackdrop');
    const sideSheet = document.getElementById('sideSheet');

    function openSheet(iconHtml, title, bodyHtml) {
      document.getElementById('sheetIcon').innerHTML = iconHtml || '';
      document.getElementById('sheetTitle').textContent = title;
      document.getElementById('sheetBody').innerHTML = bodyHtml;
      sheetBackdrop.classList.add('open');
      sideSheet.classList.add('open');
    }
    function closeSheet() {
      sheetBackdrop.classList.remove('open');
      sideSheet.classList.remove('open');
      if (state.selectedDay) {
        state.selectedDay = null;
        renderHeatmap();
      }
    }
    document.getElementById('closeSheetBtn').addEventListener('click', closeSheet);
    sheetBackdrop.addEventListener('click', closeSheet);

    async function openToolDetailSheet(providerId) {
      openSheet(toolIcon(providerId, '#5eead4', 17), `${providerId} 详情`, `<div class="empty-note">正在加载本地详情...</div>`);
      try {
        const res = await fetch(`/api/v1/providers/${encodeURIComponent(providerId)}/detail?range=${encodeURIComponent(state.range)}`);
        const d = await res.json();
        const act = d.activity || { status: 'idle', active_tasks: [], live_tps: 0, source: 'local' };
        const q = d.quota || { source_label: '未配置', buckets: [] };
        const isRun = act.status === 'running';

        const sdRule = state.data?.shutdown || state.data?.config?.shutdown || {};
        const pinnedSid = sdRule.pinned_session_id || '';
        const ignoredSet = new Set(sdRule.ignored_sessions || []);

        const activeHtml = (act.active_tasks || []).length
          ? act.active_tasks.map(t => {
              const sid = t.session_id || '';
              const isPin = !!sid && pinnedSid === sid;
              const isIgn = !!sid && ignoredSet.has(sid);
              const ruleBtns = sid
                ? `<button class="sess-rule-btn ${isPin ? 'pin-on' : ''}" data-td-rule="${isPin ? 'unpin' : 'pin'}" data-td-rsid="${sid}">${isPin ? '盯防中' : '盯防'}</button>` +
                  `<button class="sess-rule-btn ${isIgn ? 'ign-on' : ''}" data-td-rule="${isIgn ? 'unignore' : 'ignore'}" data-td-rsid="${sid}">${isIgn ? '已排除' : '排除'}</button>`
                : '';
              return `<div class="kv-row">
                <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${t.project_name}${t.title && t.title !== t.project_name ? ' · ' + t.title : ''}</span>
                <span style="display:inline-flex;align-items:center;gap:5px;flex-shrink:0;">
                  <span class="mono" style="color:var(--mint);">${t.tps > 0 ? t.tps.toFixed(1) + ' /s' : '运行中'}</span>
                  ${ruleBtns}
                </span>
              </div>`;
            }).join('')
          : `<div style="color:var(--text-muted);">当前空闲（数据源: ${act.source || 'local'}）</div>`;

        const hasCtx = act.context_percent != null && Number(act.context_tokens || 0) > 0;
        const ctxPct = hasCtx ? Math.min(100, Math.round(act.context_percent)) : 0;
        const ctxCol = ctxPct >= 90 ? 'var(--danger)' : (ctxPct >= 75 ? 'var(--amber)' : 'var(--mint)');
        const ctxBoxHtml = (hasCtx || act.cache_drop_warning)
          ? `<div class="soft-box">
               <div class="kv-row">
                 <span class="soft-box-title">上下文窗口与缓存健康</span>
                 ${hasCtx ? `<span class="mono" style="color:${ctxCol};font-weight:600;">${ctxPct}% · ${fmtTok(act.context_tokens)} / ${fmtTok(act.context_limit)}</span>` : ''}
               </div>
               ${hasCtx ? `<div class="thin-track"><div class="thin-fill" style="width:${ctxPct}%;background:${ctxCol};"></div></div>` : ''}
               ${act.cache_drop_warning ? `<div style="color:var(--amber);font-size:11.5px;">⚠ ${act.cache_drop_warning}（建议适时新建或压缩会话）</div>` : ''}
             </div>`
          : '';

        const quotasHtml = (q.buckets || []).length
          ? q.buckets.map(b => {
              const marker = (b.remaining_percent != null && b.time_remaining_percent != null)
                ? `<div class="pace-marker" style="left:${Math.max(2, Math.min(98, b.time_remaining_percent))}%;" title="时间节奏刻度：窗口时间已过 ${b.elapsed_percent}%"></div>`
                : '';
              const pTag = b.pace_status === 'fast'
                ? `<span class="pace-tag fast">偏快 +${Math.round(b.pace_delta_percent || 0)}%</span>`
                : (b.pace_status === 'ahead' ? `<span class="pace-tag ahead">节奏充裕</span>` : '');
              return `
              <div class="alert-item">
                <div class="alert-top"><span>${b.label} ${pTag}${b.burn_forecast ? ' · ' + b.burn_forecast : (b.forecast_text ? ' · ' + b.forecast_text : '')}</span><span class="mono" style="font-weight:600;color:${b.is_warning || b.will_exhaust_before_reset ? 'var(--amber)' : 'var(--text)'};">${b.balance_text || (b.remaining_percent != null ? '剩 ' + b.remaining_percent + '%' : '—')}</span></div>
                ${b.remaining_percent != null ? `<div class="thin-track"><div class="thin-fill" style="width:${b.remaining_percent}%;background:${b.is_warning || b.will_exhaust_before_reset ? 'var(--amber)' : d.color};"></div>${marker}</div>` : ''}
              </div>`;
            }).join('')
          : `<div class="kv-row"><span style="color:var(--text-muted);">${q.error || q.source_label || '尚未配置额度源'}</span><button class="top-icon-btn" id="tdOpenSetBtn" style="height:26px;">去设置</button></div>`;

        const modelsHtml = (d.by_model || []).length
          ? d.by_model.map(m => `<div class="kv-row"><span>${m.model}</span><span class="mono">${fmtTok(m.tokens)} <span style="color:var(--text-dim);">(${m.percent}%)</span></span></div>`).join('')
          : `<div style="color:var(--text-muted);">当前周期暂无模型记录</div>`;

        const projsHtml = (d.by_project || []).length
          ? d.by_project.map(p => `<div class="kv-row"><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${p.project}</span><span class="mono">${fmtTok(p.tokens)} <span style="color:var(--text-dim);">(${p.percent}%)</span></span></div>`).join('')
          : `<div style="color:var(--text-muted);">当前周期暂无项目记录</div>`;

        const sessHtml = (d.recent_sessions || []).length
          ? d.recent_sessions.map(s => `
              <div class="kv-row" data-td-sess="${s.session_id}" style="padding-top:6px;border-top:1px solid rgba(255,255,255,0.04);cursor:pointer;" title="点击查看单会话详情">
                <div style="min-width:0;"><div style="color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${s.project}</div><div style="color:var(--text-dim);">${s.model} · ${s.messages} 消息 · ${fmtAgo(s.last_ts)}</div></div>
                <div class="mono" style="text-align:right;flex-shrink:0;">${fmtTok(s.tokens)}</div>
              </div>`).join('')
          : `<div style="color:var(--text-muted);">暂无历史会话</div>`;

        openSheet(toolIcon(providerId, d.color, 18), `${d.display_name} 详情`, `
          <div class="sheet-kpi-2x2">
            <div class="stat-tile"><div class="stat-tile-val mono" style="color:${act.is_stalled ? 'var(--amber)' : (isRun ? 'var(--mint)' : 'var(--text)')};">${act.is_stalled ? '疑似停滞' : (isRun ? '运行中' : '空闲')}</div><div class="stat-tile-lbl">${act.is_stalled ? (act.stall_reason || '长时间无产出') : (isRun && act.live_tps > 0 ? act.live_tps.toFixed(1) + ' tok/s' : '当前状态')}</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtTok(d.kpi.total_tokens)}</div><div class="stat-tile-lbl">${RANGE_LABELS[state.range] || ''} Token</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtCost(d.kpi.total_cost)}</div><div class="stat-tile-lbl">估算花费</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${d.kpi.cache_hit_rate}%</div><div class="stat-tile-lbl">缓存命中 · ${d.kpi.message_count} 消息</div></div>
          </div>
          <div class="soft-box"><div class="soft-box-title">活跃任务</div>${activeHtml}</div>
          ${ctxBoxHtml}
          <div class="soft-box"><div class="soft-box-title">配额与余额（${q.source_label || '本地'}）</div>${quotasHtml}</div>
          <div class="soft-box"><div class="soft-box-title">按模型（${RANGE_LABELS[state.range] || ''}）</div>${modelsHtml}</div>
          <div class="soft-box"><div class="soft-box-title">按项目（${RANGE_LABELS[state.range] || ''}）</div>${projsHtml}</div>
          <div class="soft-box"><div class="soft-box-title">近期会话（点击下钻）</div>${sessHtml}</div>
        `);

        const sb = document.getElementById('tdOpenSetBtn');
        if (sb) sb.addEventListener('click', openSettingsSheet);
        document.querySelectorAll('[data-td-rule]').forEach(btn => {
          btn.addEventListener('click', async (e) => {
            e.stopPropagation();
            await applySessionRule(btn.dataset.tdRule, btn.dataset.tdRsid);
            openToolDetailSheet(providerId);
          });
        });
        document.querySelectorAll('[data-td-sess]').forEach(el => {
          el.addEventListener('click', () => openSessionDetailSheet(el.dataset.tdSess, providerId));
        });
      } catch (err) {
        document.getElementById('sheetBody').innerHTML = `<div class="empty-note">读取详情失败: ${err}</div>`;
      }
    }

    async function openDayDetailSheet(dayStr) {
      const calIcon = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#5eead4" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="3"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`;
      openSheet(calIcon, `${dayStr} 日详情`, `<div class="empty-note">正在读取当日明细...</div>`);
      try {
        const res = await fetch('/api/v1/day/' + encodeURIComponent(dayStr));
        const d = await res.json();
        const maxH = Math.max(...(d.hourly || []).map(h => h.tokens || 0), 1);
        const bars = (d.hourly || []).map(h =>
          `<div class="day-24h-bar ${h.tokens ? '' : 'zero'}" style="height:${h.tokens ? Math.max(10, Math.round(h.tokens / maxH * 100)) : 5}%;" title="${h.label} · ${fmtTokCN(h.tokens)}"></div>`
        ).join('');

        const toolsHtml = (d.by_tool || []).length
          ? d.by_tool.map(t => `<div class="kv-row"><span style="display:inline-flex;align-items:center;gap:6px;"><span class="leg-sq" style="background:${t.color};"></span>${t.name}</span><span class="mono">${fmtTok(t.tokens)} (${t.percent}%)</span></div>`).join('')
          : `<div style="color:var(--text-muted);">当日无记录</div>`;

        const modelsHtml = (d.by_model || []).length
          ? d.by_model.slice(0, 6).map(m => `<div class="kv-row"><span>${m.model}</span><span class="mono">${fmtTok(m.tokens)} (${m.percent}%)</span></div>`).join('')
          : `<div style="color:var(--text-muted);">当日无记录</div>`;

        const sessHtml = (d.sessions || []).length
          ? d.sessions.slice(0, 6).map(s => `<div class="kv-row"><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${s.project}</span><span class="mono">${fmtTok(s.tokens)}</span></div>`).join('')
          : `<div style="color:var(--text-muted);">当日无会话</div>`;

        openSheet(calIcon, `${d.label} · 日详情`, `
          <div class="sheet-kpi-2x2">
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtTok(d.total_tokens)}</div><div class="stat-tile-lbl">当日总 Token</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${fmtCost(d.total_cost)}</div><div class="stat-tile-lbl">当日估算花费</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${d.cache_hit_rate}%</div><div class="stat-tile-lbl">缓存命中率</div></div>
            <div class="stat-tile"><div class="stat-tile-val mono">${d.message_count} · ${fmtMins(d.active_minutes)}</div><div class="stat-tile-lbl">消息 · 活跃时间</div></div>
          </div>
          <div class="soft-box">
            <div class="kv-row"><span class="soft-box-title">24 小时分布（悬停查看）</span><span style="color:var(--text-muted);">00:00 — 23:00</span></div>
            <div class="day-24h">${bars}</div>
          </div>
          <div class="soft-box"><div class="soft-box-title">按工具</div>${toolsHtml}</div>
          <div class="soft-box"><div class="soft-box-title">按模型</div>${modelsHtml}</div>
          <div class="soft-box"><div class="soft-box-title">当日项目 / 会话</div>${sessHtml}</div>
        `);
      } catch (err) {
        document.getElementById('sheetBody').innerHTML = `<div class="empty-note">读取失败: ${err}</div>`;
      }
    }

    function openSettingsSheet() {
      const cfg = state.data?.config || {};
      const sd = cfg.shutdown || {};
      const bud = cfg.budget || {};
      const nt = cfg.notifications || {};
      const hk = cfg.hotkeys || { enabled: true, toggle_window: 'Ctrl+Shift+A', toggle_hud: 'Ctrl+Shift+H', toggle_shutdown: 'Ctrl+Shift+P' };
      const scStatus = state.data?.shortcut_status || {};
      const curTheme = cfg.accent_theme || state.accentTheme || 'mint';
      const watchProcs = sd.watch_processes || [];
      const PRESET_PROCS = ['python.exe', 'node.exe', 'cargo.exe', 'ollama.exe', 'ffmpeg.exe'];
      const ntEvents = new Set(nt.events || ['shutdown_countdown', 'stall_detected', 'quota_warning', 'budget_alert']);
      const dq = cfg.dsh_quota || {};
      const aq = cfg.antigravity_quota || {};
      const enabledProviders = state.data?.providers || [];
      const wp = sd.watched_providers || [];
      const ext = state.data?.loaded_external_plugins || [];
      const gEvents = state.data?.guard_events || [];

      const CHANNEL_PLACEHOLDERS = {
        bark: '只需填 Bark Key，如 aBcDeFg12345（也兼容完整地址）',
        feishu: '只需填 hook/ 后面的 Key（也兼容完整链接）',
        dingtalk: '只需填 access_token 的值（也兼容完整链接）',
        wecom: '只需填 key= 后面的值（也兼容完整链接）',
        serverchan: '只需填 SendKey，如 SCT123456T...（也兼容完整链接）',
        telegram: '填入 Bot Token，如 123456789:AAH...',
        generic: 'https://your-server/webhook',
      };
      const CHANNEL_KEY_LABELS = {
        bark: 'Bark Key（只需填 Key，自建可填完整地址）',
        feishu: '飞书机器人 Key（只需填末尾 Key）',
        dingtalk: '钉钉机器人 Token（只需填 access_token）',
        wecom: '企业微信机器人 Key（只需填 Key）',
        serverchan: 'Server酱 SendKey（只需填 Key）',
        telegram: 'Telegram Bot Token',
        generic: '自定义 Webhook URL',
      };
      const CHANNEL_GUIDES = {
        serverchan: `
          <div><b>1.</b> 浏览器打开 <code>sct.ftqq.com</code>，使用微信扫码登录。</div>
          <div><b>2.</b> 在网页「SendKey」页面复制你的 <code>SCT...</code>（或 Server酱³ 的 <code>sctp...</code>）粘贴到上方输入框，<b>无需手写网址前缀</b>。</div>
          <div><b>3.</b> 打开上方「启用告警自动推送」，点下方「发送测试通知」，微信秒收消息后再点「保存并应用」。</div>`,
        bark: `
          <div><b>1.</b> iPhone / iPad 在 App Store 安装免费应用 <b>Bark</b>。</div>
          <div><b>2.</b> 打开 Bark 首页复制你的设备 Key（如网址 <code>https://api.day.app/<b>你的Key</b>/</code> 里中间那段），直接填入上方即可。</div>
          <div><b>3.</b> 如使用自建 Bark 服务器，也可以直接粘贴完整 <code>https://...</code> 地址。</div>`,
        feishu: `
          <div><b>1.</b> 在飞书新建一个只有自己的群 → 群设置 → 群机器人 → 添加「自定义机器人」。</div>
          <div><b>2.</b> 复制 Webhook 链接 <code>.../hook/<b>这一段Key</b></code> 末尾的 Key（或整条链接）填入上方。</div>
          <div><b>3.</b> 若开启安全关键词验证，添加关键词 <code>AgentWatch</code> 即可。</div>`,
        dingtalk: `
          <div><b>1.</b> 在钉钉新建个人群 → 群设置 → 智能群助手 → 添加「自定义机器人」。</div>
          <div><b>2.</b> 安全设置勾选<b>「自定义关键词」</b>并填入 <code>AgentWatch</code>。</div>
          <div><b>3.</b> 复制链接中 <code>access_token=<b>这一段Token</b></code>（或整条链接）填入上方。</div>`,
        wecom: `
          <div><b>1.</b> 在企业微信建一个群 → 右上角群设置 → 添加「群机器人」。</div>
          <div><b>2.</b> 复制链接中 <code>key=<b>这一段Key</b></code>（或整条链接）粘贴到上方即可。</div>
          <div><b>3.</b> 点下方「发送测试通知」验证通过后点「保存并应用」。</div>`,
        telegram: `
          <div><b>1.</b> 在 Telegram 私聊 <code>@BotFather</code> 发送 <code>/newbot</code> 获取 <code>Bot Token</code>，粘贴到上方。</div>
          <div><b>2.</b> 私聊 <code>@userinfobot</code> 获取你的纯数字 <code>Chat ID</code>，填入下方 Chat ID 框。</div>
          <div><b>3.</b> 给你的 Bot 发送一次 <code>/start</code>，然后点「发送测试通知」验证。</div>`,
        generic: `
          <div><b>1.</b> 填写任意接收 HTTP(S) POST JSON 的服务端地址（如 n8n / Home Assistant / 自建接口）。</div>
          <div><b>2.</b> 推送体格式：<code>{"source":"AgentWatch","event":"...","title":"...","message":"...","level":"..."}</code>。</div>`,
      };
      const curCh = nt.channel || 'generic';
      const hasSessRule = !!(sd.pinned_session_id || (sd.ignored_sessions && sd.ignored_sessions.length));
      const sessRuleDesc = sd.pinned_session_id
        ? `当前仅盯防会话 ${sd.pinned_session_id.slice(0, 12)}`
        : (sd.ignored_sessions && sd.ignored_sessions.length ? `当前已排除 ${sd.ignored_sessions.length} 个会话` : '');

      const renderGuardLogItems = (items) => {
        if (!items || !items.length) {
          return `<div style="color:var(--text-muted);">暂无护航事件记录（开启自动关机或发送测试通知后记录在此）</div>`;
        }
        return items.map(ev => `
          <div class="guard-log-row">
            <span class="guard-log-dot ${ev.level || 'info'}"></span>
            <div style="flex:1;min-width:0;">
              <div style="display:flex;justify-content:space-between;gap:8px;">
                <span style="color:var(--text);font-weight:500;">${ev.title}</span>
                <span class="mono" style="color:var(--text-muted);flex-shrink:0;">${ev.time_label || ''}</span>
              </div>
              ${ev.detail ? `<div style="color:var(--text-dim);margin-top:2px;word-break:break-word;">${ev.detail}</div>` : ''}
            </div>
          </div>`).join('');
      };

      const isMac = (state.data?.platform || '') === 'darwin';
      const gearIcon = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#5eead4" stroke-width="1.9"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1L7 17M17 7l2.1-2.1"/></svg>`;
      openSheet(gearIcon, '偏好设置', `
        <div class="soft-box">
          <div class="soft-box-title">跑完自动关机 & 卡死保护</div>
          <div class="kv-row">
            <span>纳入监测工具</span>
            <div style="display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end;">
              ${enabledProviders.length
                ? enabledProviders.map(p => `<label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;"><input type="checkbox" class="sd-chk" value="${p.id}" ${wp.includes(p.id) ? 'checked' : ''} style="accent-color:#5eead4;"/> ${p.display_name}</label>`).join('')
                : `<span style="color:var(--text-muted);">请先启用工具</span>`}
            </div>
          </div>
          ${hasSessRule ? `
            <div class="kv-row" style="padding:6px 8px;border-radius:8px;background:var(--mint-dim);border:1px solid var(--mint-border);">
              <span style="color:var(--mint);font-size:11.5px;">${sessRuleDesc}</span>
              <button class="sess-rule-btn" id="clearSessRuleBtn" type="button" style="color:var(--text);">清除规则</button>
            </div>` : ''}
          <div class="kv-row">
            <span>全部空闲等待时长</span>
            <select class="f-select" id="setDebounce">
              ${[1, 3, 5, 10, 15].map(m => `<option value="${m}" ${(sd.idle_debounce_minutes || 5) === m ? 'selected' : ''}>${m} 分钟</option>`).join('')}
            </select>
          </div>
          <div class="kv-row">
            <span>结束后执行动作</span>
            <select class="f-select" id="setActionMode">
              <option value="shutdown" ${sd.action_mode === 'shutdown' ? 'selected' : ''}>自动关机</option>
              <option value="hibernate" ${sd.action_mode === 'hibernate' ? 'selected' : ''}>自动休眠</option>
              <option value="notify" ${sd.action_mode === 'notify' ? 'selected' : ''}>仅提示（不关机）</option>
            </select>
          </div>
          <div class="alert-divider"></div>
          <div class="kv-row">
            <span>卡死 / 停滞检测（弹窗自动关机）</span>
            <button class="switch" id="setStallSw" data-on="${sd.stall_enabled !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>无新产出判定时长</span>
            <select class="f-select" id="setStallMin">
              ${[3, 5, 10, 15, 30].map(m => `<option value="${m}" ${(sd.stall_threshold_minutes || 10) === m ? 'selected' : ''}>${m} 分钟</option>`).join('')}
            </select>
          </div>
          <div class="kv-row">
            <span>卡死弹窗倒计时 (秒)</span>
            <div style="display:flex;align-items:center;gap:6px;">
              <input class="f-input mono" type="number" id="setStallCd" min="15" max="600" style="width:74px;text-align:right;" value="${sd.stall_countdown_seconds || 200}" />
              <button class="top-icon-btn" id="previewStallBtn" type="button" style="height:28px;">预览弹窗</button>
            </div>
          </div>
          <div class="alert-divider"></div>
          <div class="kv-row">
            <span>最晚兜底时间保护</span>
            <button class="switch" id="setDeadlineSw" data-on="${sd.deadline_enabled ? 'true' : 'false'}"></button>
          </div>
          <div id="deadlineFields" class="${sd.deadline_enabled ? '' : 'hidden'}" style="display:flex;flex-direction:column;gap:8px;">
            <div class="kv-row">
              <span>最晚时间 (24h)</span>
              <input class="f-input mono" type="time" id="setDeadlineTime" value="${sd.deadline_time || '03:30'}" />
            </div>
            <div class="kv-row">
              <span>到点执行动作</span>
              <select class="f-select" id="setDeadlineAction">
                <option value="hibernate" ${(sd.deadline_action_mode || 'hibernate') === 'hibernate' ? 'selected' : ''}>强制休眠</option>
                <option value="shutdown" ${sd.deadline_action_mode === 'shutdown' ? 'selected' : ''}>强制关机</option>
                <option value="notify" ${sd.deadline_action_mode === 'notify' ? 'selected' : ''}>仅弹窗提醒</option>
              </select>
            </div>
          </div>
          <div class="f-field">
            <label>结束前自定义命令（可选，进入倒计时时先执行）</label>
            <input class="f-input mono" type="text" id="setPostCmd" value="${sd.post_run_command || ''}" placeholder="如：git status > last_run.txt" />
          </div>
          <div class="alert-divider"></div>
          <div class="f-field">
            <label>后台进程防误关机（这些进程运行期间暂缓关机）</label>
            <div class="proc-chips" id="procPresetChips">
              ${PRESET_PROCS.map(pr => `<button type="button" class="proc-chip ${watchProcs.map(x => x.toLowerCase()).includes(pr) ? 'on' : ''}" data-proc="${pr}">${pr}</button>`).join('')}
            </div>
            <input class="f-input mono" type="text" id="setWatchProcs" value="${watchProcs.join(', ')}" placeholder="逗号分隔进程名或脚本关键词，如 train.py, python.exe" />
          </div>
          <div class="kv-row">
            <span>高 CPU 负载暂缓关机</span>
            <button class="switch" id="setCpuGuardSw" data-on="${sd.cpu_guard_enabled ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row ${sd.cpu_guard_enabled ? '' : 'hidden'}" id="cpuThreshRow">
            <span>CPU 忙碌判定阈值 (%)</span>
            <input class="f-input mono" type="number" id="setCpuThreshold" min="5" max="95" style="width:74px;text-align:right;" value="${sd.cpu_guard_threshold || 30}" />
          </div>
          <div class="kv-row">
            <span>结束时自动汇总并推送护航战报</span>
            <button class="switch" id="setSendReportSw" data-on="${sd.send_run_report !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>演练模式（测试不真关机）</span>
            <button class="switch" id="setDryRunSw" data-on="${sd.dry_run ? 'true' : 'false'}"></button>
          </div>
          <div style="font-size:11.5px;color:var(--text-muted);">说明：开启左下角自动关机总开关后生效；纯监控模式下仅提示不关机。</div>
        </div>

        <div class="soft-box">
          <div class="soft-box-title">${isMac ? '手机端推送与 macOS 通知' : '手机端推送与 Windows 通知'}</div>
          <div class="kv-row">
            <span>启用告警自动推送</span>
            <button class="switch" id="setNotifySw" data-on="${nt.enabled ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>${isMac ? 'macOS 原生通知中心' : 'Windows 原生桌面通知'}</span>
            <button class="switch" id="setToastSw" data-on="${nt.windows_toast !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="f-field">
            <label>手机 / IM Webhook 通道</label>
            <select class="f-select" id="setNotifyChannel">
              <option value="bark" ${curCh === 'bark' ? 'selected' : ''}>Bark (iOS 推送)</option>
              <option value="feishu" ${curCh === 'feishu' ? 'selected' : ''}>飞书自定义机器人</option>
              <option value="dingtalk" ${curCh === 'dingtalk' ? 'selected' : ''}>钉钉自定义机器人</option>
              <option value="wecom" ${curCh === 'wecom' ? 'selected' : ''}>企业微信群机器人</option>
              <option value="serverchan" ${curCh === 'serverchan' ? 'selected' : ''}>Server酱 (微信推送)</option>
              <option value="telegram" ${curCh === 'telegram' ? 'selected' : ''}>Telegram Bot</option>
              <option value="generic" ${curCh === 'generic' ? 'selected' : ''}>通用 JSON Webhook</option>
            </select>
          </div>
          <div class="f-field">
            <label style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span id="setNotifyUrlLabel">${CHANNEL_KEY_LABELS[curCh] || '推送 Key / Token'}</span>
              <span class="sec-badge">${state.data?.secret_backend === 'windows_dpapi' ? 'DPAPI 加密' : (state.data?.secret_backend === 'macos_keychain' ? 'Keychain 加密' : '本地存储')}</span>
            </label>
            <input class="f-input" type="password" id="setNotifyUrl" value="${nt.webhook_url || ''}" placeholder="${CHANNEL_PLACEHOLDERS[curCh] || ''}" />
            <details class="notify-guide" id="notifyGuideDetails">
              <summary><span>📖 如何获取 Key？查看配置教程</span><span>▾</span></summary>
              <div class="notify-guide-body" id="notifyGuideBody">${CHANNEL_GUIDES[curCh] || CHANNEL_GUIDES.generic}</div>
            </details>
          </div>
          <div class="f-field ${curCh === 'telegram' ? '' : 'hidden'}" id="notifyTgWrap">
            <label>Telegram Chat ID</label>
            <input class="f-input mono" type="text" id="setNotifyTgChat" value="${nt.telegram_chat_id || ''}" placeholder="如：123456789" />
          </div>
          <div class="f-field">
            <label>触发推送的事件</label>
            <div class="notify-events-grid">
              <label><input type="checkbox" class="nt-evt-chk" value="shutdown_countdown" ${ntEvents.has('shutdown_countdown') ? 'checked' : ''} style="accent-color:#5eead4;"/> 关机/兜底倒计时</label>
              <label><input type="checkbox" class="nt-evt-chk" value="stall_detected" ${ntEvents.has('stall_detected') ? 'checked' : ''} style="accent-color:#5eead4;"/> 卡死 200s 预警</label>
              <label><input type="checkbox" class="nt-evt-chk" value="waiting_input" ${ntEvents.has('waiting_input') ? 'checked' : ''} style="accent-color:#5eead4;"/> 等待用户确认提醒</label>
              <label><input type="checkbox" class="nt-evt-chk" value="quota_warning" ${ntEvents.has('quota_warning') ? 'checked' : ''} style="accent-color:#5eead4;"/> 剩余额度预警</label>
              <label><input type="checkbox" class="nt-evt-chk" value="budget_alert" ${ntEvents.has('budget_alert') ? 'checked' : ''} style="accent-color:#5eead4;"/> 预算超线提醒</label>
            </div>
          </div>
          <div class="kv-row">
            <span>同类告警冷却去重 (分钟)</span>
            <input class="f-input mono" type="number" id="setNotifyCooldown" min="1" max="240" style="width:74px;text-align:right;" value="${nt.cooldown_minutes || 15}" />
          </div>
          <div class="kv-row">
            <span style="color:var(--text-muted);font-size:11.5px;">无需先保存即可验证连通性</span>
            <button class="top-icon-btn" id="testNotifyBtn" type="button" style="height:28px;color:var(--mint);border-color:var(--mint-border);">发送测试通知</button>
          </div>
          <div class="test-notify-res hidden" id="testNotifyRes"></div>
        </div>

        <div class="soft-box">
          <div class="soft-box-title">花费预算预警线</div>
          <div class="kv-row">
            <span>每日预算上限 (USD，0=不限)</span>
            <input class="f-input mono" type="number" step="0.5" min="0" id="setBudgetDaily" style="width:92px;text-align:right;" value="${bud.daily_usd || 0}" />
          </div>
          <div class="kv-row">
            <span>每月预算上限 (USD，0=不限)</span>
            <input class="f-input mono" type="number" step="1" min="0" id="setBudgetMonthly" style="width:92px;text-align:right;" value="${bud.monthly_usd || 0}" />
          </div>
          <div class="kv-row">
            <span>预警触发比例 (%)</span>
            <input class="f-input mono" type="number" min="10" max="100" id="setBudgetWarn" style="width:74px;text-align:right;" value="${bud.warn_percent || 80}" />
          </div>
        </div>

        <div class="soft-box">
          <div class="soft-box-title">DSH 额度来源（用户自选）</div>
          <div class="f-field">
            <label>数据源类型</label>
            <select class="f-select" id="setDshMode">
              <option value="none" ${dq.mode === 'none' ? 'selected' : ''}>仅监控运行态（不查额度）</option>
              <option value="deepseek_api" ${dq.mode === 'deepseek_api' ? 'selected' : ''}>DeepSeek 官方余额 (/user/balance)</option>
              <option value="dsh_quota_monitor" ${dq.mode === 'dsh_quota_monitor' ? 'selected' : ''}>本机 dsh-quota-monitor 插件</option>
              <option value="custom_http" ${dq.mode === 'custom_http' ? 'selected' : ''}>自定义中转站 HTTP</option>
              <option value="custom_command" ${dq.mode === 'custom_command' ? 'selected' : ''}>自定义本地脚本 (JSON)</option>
            </select>
          </div>

          <div id="dshF-api" class="${dq.mode === 'deepseek_api' ? '' : 'hidden'}" style="display:flex;flex-direction:column;gap:8px;">
            <div class="f-field"><label>API Key（留空自动读 DEEPSEEK_API_KEY）</label><input class="f-input" type="password" id="setDshKey" value="${dq.api_key || ''}" placeholder="sk-..." /></div>
            <div class="f-field"><label>API Base URL</label><input class="f-input" type="text" id="setDshBase" value="${dq.api_base_url || 'https://api.deepseek.com'}" /></div>
          </div>

          <div id="dshF-plugin" class="${dq.mode === 'dsh_quota_monitor' ? '' : 'hidden'} f-field">
            <label>插件本地接口 URL</label><input class="f-input" type="text" id="setDshPlugin" value="${dq.plugin_endpoint || 'http://127.0.0.1:3080/api/quota'}" />
          </div>

          <div id="dshF-http" class="${dq.mode === 'custom_http' ? '' : 'hidden'}" style="display:flex;flex-direction:column;gap:8px;">
            <div class="f-field"><label>余额接口 URL</label><input class="f-input" type="text" id="setDshHttpUrl" value="${dq.custom_http_url || ''}" placeholder="https://your-relay/api/balance" /></div>
            <div class="f-field"><label>Authorization Header</label><input class="f-input" type="password" id="setDshHttpAuth" value="${dq.custom_http_header_value || ''}" placeholder="Bearer ..." /></div>
            <div class="kv-row">
              <div class="f-field" style="flex:1;"><label>JSON 路径</label><input class="f-input" type="text" id="setDshHttpPath" value="${dq.custom_http_json_path || 'balance'}" /></div>
              <div class="f-field" style="width:66px;"><label>货币</label><input class="f-input" type="text" id="setDshHttpCur" value="${dq.custom_http_currency || '$'}" /></div>
            </div>
          </div>

          <div id="dshF-cmd" class="${dq.mode === 'custom_command' ? '' : 'hidden'} f-field">
            <label>返回标准 JSON 的本地命令</label><input class="f-input" type="text" id="setDshCmd" value="${dq.custom_command || ''}" placeholder="python my_dsh_quota.py" />
          </div>
        </div>

        <div class="soft-box">
          <div class="soft-box-title">桌面体验、信号配色与全局热键</div>
          <div class="kv-row">
            <span>界面语言</span>
            <select class="f-select" id="setLangSel" data-no-i18n="1">
              <option value="zh" ${(cfg.language || state.language || 'zh') !== 'en' ? 'selected' : ''}>简体中文</option>
              <option value="en" ${(cfg.language || state.language || 'zh') === 'en' ? 'selected' : ''}>English</option>
            </select>
          </div>
          <div class="f-field">
            <label>信号强调色（主窗、顶栏胶囊、侧边栏与托盘同步）</label>
            <div class="theme-swatches" id="themeSwatches">
              ${Object.values(ACCENT_THEMES).map(t => `
                <button type="button" class="theme-swatch ${curTheme === t.id ? 'active' : ''}" data-theme-pick="${t.id}">
                  <span class="theme-dot" style="background:${t.primary};box-shadow:0 0 8px ${t.dim};"></span>
                  <span>${t.label}</span>
                </button>`).join('')}
            </div>
          </div>
          <div class="alert-divider"></div>
          <div class="kv-row">
            <span>显示顶栏超薄置顶胶囊（悬停展开速览卡）</span>
            <button class="switch" id="setHudSw" data-on="${cfg.mini_hud_enabled ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>顶栏胶囊贴顶自动隐藏（鼠标碰顶滑出）</span>
            <button class="switch" id="setHudDockSw" data-on="${cfg.hud_auto_dock ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>顶栏胶囊显示形态</span>
            <select class="f-select" id="setHudModeSel">
              <option value="minimal" ${(cfg.hud?.mode || 'standard') === 'minimal' ? 'selected' : ''}>极简模式（单行速览）</option>
              <option value="standard" ${(cfg.hud?.mode || 'standard') === 'standard' ? 'selected' : ''}>标准模式（速率 + 额度）</option>
              <option value="multi" ${(cfg.hud?.mode || 'standard') === 'multi' ? 'selected' : ''}>多工具模式（宽屏四槽）</option>
            </select>
          </div>
          <div class="kv-row ${isMac ? 'hidden' : ''}">
            <span>悬浮胶囊鼠标穿透（按住 Alt 临时解锁拖动）</span>
            <button class="switch" id="setHudPassSw" data-on="${cfg.hud?.click_through ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row ${isMac ? 'hidden' : ''}">
            <span>游戏 / 全屏视频时自动隐藏悬浮胶囊</span>
            <button class="switch" id="setHudFsSw" data-on="${cfg.hud?.hide_on_fullscreen !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row ${isMac ? 'hidden' : ''}">
            <span>托盘图标样式</span>
            <select class="f-select" id="setTrayStyle">
              <option value="brand" ${(cfg.tray_icon_style || 'brand') === 'brand' ? 'selected' : ''}>03 双契品牌图标</option>
              <option value="gauge" ${cfg.tray_icon_style === 'gauge' ? 'selected' : ''}>剩余配额环形油表数字</option>
            </select>
          </div>
          <div class="kv-row">
            <span>上游官方服务故障雷达（5 分钟检测）</span>
            <button class="switch" id="setRadarSw" data-on="${cfg.status_radar_enabled !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>${isMac ? '随 macOS 开机自启（LaunchAgent，免管理员）' : '随 Windows 开机自启（无需管理员）'}</span>
            <button class="switch" id="setStartupSw" data-on="${cfg.launch_at_startup ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row">
            <span>${isMac ? '开机自启时静默后台启动' : '开机自启时静默驻留系统托盘'}</span>
            <button class="switch" id="setStartMinSw" data-on="${cfg.start_minimized_to_tray !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="kv-row ${isMac ? 'hidden' : ''}">
            <span>关闭窗口时缩回系统托盘</span>
            <button class="switch" id="setMinTraySw" data-on="${cfg.minimize_to_tray !== false ? 'true' : 'false'}"></button>
          </div>
          <div class="alert-divider"></div>
          <div class="f-field">
            <label>${isMac ? '定制 03 双契原生应用图标 (.app，免找 start.sh)' : '定制 03 双契图标快捷方式（免找 start.bat）'}</label>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:7px;">
              <button class="top-icon-btn" type="button" data-shortcut="desktop" style="height:28px;justify-content:center;">${isMac ? (scStatus.desktop_exists ? '更新桌面 .app' : '创建桌面 .app') : (scStatus.desktop_exists ? '更新桌面快捷方式' : '创建桌面快捷方式')}</button>
              <button class="top-icon-btn" type="button" data-shortcut="start_menu" style="height:28px;justify-content:center;">${isMac ? (scStatus.start_menu_exists ? '更新应用程序图标' : '安装到应用程序') : (scStatus.start_menu_exists ? '更新开始菜单图标' : '固定到开始菜单')}</button>
            </div>
            <div class="test-notify-res hidden" id="shortcutRes"></div>
          </div>
          <div class="alert-divider"></div>
          ${isMac ? `<div style="font-size:11.5px;color:var(--text-muted);">macOS 可通过顶栏悬浮胶囊与 Antigravity 侧边栏快速切换；系统级全局热键目前仅支持 Windows。</div>` : ''}
          <div class="kv-row ${isMac ? 'hidden' : ''}">
            <span>启用 Windows 全局快捷键</span>
            <button class="switch" id="setHkSw" data-on="${hk.enabled !== false ? 'true' : 'false'}"></button>
          </div>
          <div id="hkFields" class="${!isMac && hk.enabled !== false ? '' : 'hidden'}" style="display:flex;flex-direction:column;gap:7px;">
            <div class="kv-row"><span>呼出 / 隐藏主窗口</span><input class="f-input mono" type="text" id="setHkWin" style="width:132px;text-align:center;" value="${hk.toggle_window || 'Ctrl+Shift+A'}" /></div>
            <div class="kv-row"><span>开关顶栏悬浮胶囊</span><input class="f-input mono" type="text" id="setHkHud" style="width:132px;text-align:center;" value="${hk.toggle_hud || 'Ctrl+Shift+H'}" /></div>
            <div class="kv-row"><span>开关跑完自动关机</span><input class="f-input mono" type="text" id="setHkSd" style="width:132px;text-align:center;" value="${hk.toggle_shutdown || 'Ctrl+Shift+P'}" /></div>
          </div>
        </div>

        <details class="adv-acc">
          <summary><span>数据备份与换机迁移 (.zip)</span><span style="color:var(--text-muted);">▾</span></summary>
          <div class="adv-content">
            <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;color:var(--text);">
              <input type="checkbox" id="backupSanitizeChk" checked style="accent-color:var(--mint);" />
              <span>导出时自动脱敏（清除 API Key 与 Webhook Token）</span>
            </label>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
              <button class="top-icon-btn" type="button" id="backupExportBtn" style="height:30px;justify-content:center;color:var(--mint);border-color:var(--mint-border);">导出完整备份</button>
              <button class="top-icon-btn" type="button" id="backupRestoreBtn" style="height:30px;justify-content:center;">从备份还原</button>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
              <button class="top-icon-btn" type="button" id="rebuildLedgerBtn" style="height:28px;justify-content:center;">重建本地统计库</button>
              <button class="top-icon-btn" type="button" id="exportDiagBtn" style="height:28px;justify-content:center;">导出脱敏诊断包 (.zip)</button>
            </div>
            <input type="file" id="backupFileInput" accept=".zip" class="hidden" />
            <div class="test-notify-res hidden" id="backupRes"></div>
          </div>
        </details>

        <details class="adv-acc">
          <summary><span>护航事件日志（近 ${gEvents.length} 条）</span><span style="color:var(--text-muted);">▾</span></summary>
          <div class="adv-content">
            <div class="kv-row">
              <span style="color:var(--text-muted);font-size:11.5px;">记录自动关机、卡死、恢复、兜底与通知推送</span>
              <button class="link-btn" id="refreshGuardLogBtn" type="button">刷新日志</button>
            </div>
            <div class="guard-log-list" id="guardLogList">${renderGuardLogItems(gEvents)}</div>
          </div>
        </details>

        <details class="adv-acc">
          <summary><span>高级与扩展选项</span><span style="color:var(--text-muted);">▾</span></summary>
          <div class="adv-content">
            <div class="kv-row"><span>运行态 & TPS 轮询 (秒)</span><input class="f-input mono" type="number" id="setActPoll" min="3" max="300" style="width:74px;text-align:right;" value="${cfg.activity_poll_seconds || 15}" /></div>
            <div class="kv-row"><span>剩余额度轮询 (秒)</span><input class="f-input mono" type="number" id="setQuotaPoll" min="15" max="1800" style="width:74px;text-align:right;" value="${cfg.quota_poll_seconds || 100}" /></div>
            <div class="kv-row"><span>历史日志全量扫描周期 (秒)</span><input class="f-input mono" type="number" id="setHistPoll" min="30" max="3600" style="width:74px;text-align:right;" value="${cfg.history_scan_seconds || 300}" /></div>
            <div class="f-field"><label>Antigravity 外部额度命令（可选，默认自动查 usage CLI）</label><input class="f-input" type="text" id="setAgyCmd" value="${aq.custom_command || ''}" placeholder="usage status --json" /></div>
            <div class="kv-row"><span style="color:var(--text-dim);">外部插件目录</span><span class="mono" style="color:var(--mint);">${ext.length ? ext.length + ' 个已加载' : './plugins'}</span></div>
            <div class="quick-open-grid">
              <button class="top-icon-btn" type="button" data-open-path="plugins">打开插件目录</button>
              <button class="top-icon-btn" type="button" data-open-path="data">打开数据目录</button>
              <button class="top-icon-btn" type="button" data-open-path="pricing">编辑价格表</button>
            </div>
          </div>
        </details>

        <button class="btn-mint" id="saveSettingsBtn">保存并应用</button>
      `);

      const bindSw = (id, onChange) => {
        const el = document.getElementById(id);
        el.addEventListener('click', () => {
          el.dataset.on = el.dataset.on === 'true' ? 'false' : 'true';
          if (onChange) onChange(el.dataset.on === 'true');
        });
        return el;
      };
      const drySw = bindSw('setDryRunSw');
      const stallSw = bindSw('setStallSw');
      const dlSw = bindSw('setDeadlineSw', (on) => {
        document.getElementById('deadlineFields').classList.toggle('hidden', !on);
      });
      const cpuSw = bindSw('setCpuGuardSw', (on) => {
        document.getElementById('cpuThreshRow').classList.toggle('hidden', !on);
      });
      const sendRepSw = bindSw('setSendReportSw');
      const notifySw = bindSw('setNotifySw');
      const toastSw = bindSw('setToastSw');
      const hudSw = bindSw('setHudSw');
      const hudDockSw = bindSw('setHudDockSw');
      const hudPassSw = bindSw('setHudPassSw');
      const hudFsSw = bindSw('setHudFsSw');
      const radarSw = bindSw('setRadarSw');
      const startSw = bindSw('setStartupSw');
      const startMinSw = bindSw('setStartMinSw');
      const traySw = bindSw('setMinTraySw');
      const hkSw = bindSw('setHkSw', (on) => {
        document.getElementById('hkFields').classList.toggle('hidden', !on);
      });

      let pickedTheme = curTheme;
      document.querySelectorAll('[data-theme-pick]').forEach(btn => {
        btn.addEventListener('click', () => {
          pickedTheme = btn.dataset.themePick;
          document.querySelectorAll('[data-theme-pick]').forEach(x => x.classList.toggle('active', x === btn));
          applyAccentTheme(pickedTheme);
        });
      });

      document.querySelectorAll('[data-proc]').forEach(btn => {
        btn.addEventListener('click', () => {
          const pr = btn.dataset.proc;
          const inp = document.getElementById('setWatchProcs');
          const list = inp.value.split(',').map(s => s.trim()).filter(Boolean);
          const idx = list.findIndex(x => x.toLowerCase() === pr.toLowerCase());
          if (idx >= 0) { list.splice(idx, 1); btn.classList.remove('on'); }
          else { list.push(pr); btn.classList.add('on'); }
          inp.value = list.join(', ');
        });
      });

      document.querySelectorAll('[data-shortcut]').forEach(btn => {
        btn.addEventListener('click', async () => {
          const box = document.getElementById('shortcutRes');
          box.className = 'test-notify-res';
          box.textContent = '正在生成图标并创建快捷方式...';
          try {
            const r = await fetch('/api/v1/system/shortcut', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ location: btn.dataset.shortcut }),
            });
            const out = await r.json();
            if (out.shortcut_status && state.data) state.data.shortcut_status = out.shortcut_status;
            box.className = 'test-notify-res ' + (out.ok ? 'ok' : 'err');
            box.textContent = out.message || (out.ok ? '创建成功' : '创建失败');
          } catch (e) {
            box.className = 'test-notify-res err';
            box.textContent = '创建异常: ' + e;
          }
        });
      });

      document.getElementById('backupExportBtn').addEventListener('click', () => {
        const san = document.getElementById('backupSanitizeChk').checked ? 'true' : 'false';
        const a = document.createElement('a');
        a.href = `/api/v1/backup/export?sanitize=${san}`;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
        const box = document.getElementById('backupRes');
        box.className = 'test-notify-res ok';
        box.textContent = san === 'true' ? '已导出脱敏备份压缩包 (.zip)' : '已导出完整备份压缩包 (.zip)';
      });
      const bkFileInp = document.getElementById('backupFileInput');
      document.getElementById('backupRestoreBtn').addEventListener('click', () => bkFileInp.click());
      document.getElementById('rebuildLedgerBtn')?.addEventListener('click', async () => {
        const box = document.getElementById('backupRes');
        box.className = 'test-notify-res';
        box.textContent = '正在清空缓存并重新解析本地会话日志...';
        try {
          const res = await fetch('/api/v1/ledger/rebuild', { method: 'POST' });
          const out = await res.json();
          box.className = 'test-notify-res ' + (out.ok ? 'ok' : 'err');
          box.textContent = out.message || (out.ok ? '重建完成' : '重建失败');
          if (out.ok && out.bootstrap) {
            state.data = out.bootstrap;
            renderAll();
          }
        } catch (err) {
          box.className = 'test-notify-res err';
          box.textContent = `重建异常: ${err}`;
        }
      });
      document.getElementById('exportDiagBtn')?.addEventListener('click', () => {
        const a = document.createElement('a');
        a.href = '/api/v1/diagnostics/export';
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
        const box = document.getElementById('backupRes');
        box.className = 'test-notify-res ok';
        box.textContent = '已导出脱敏诊断包 (.zip)，已自动清除用户名与密钥';
      });
      bkFileInp.addEventListener('change', async () => {
        const f = bkFileInp.files && bkFileInp.files[0];
        if (!f) return;
        const box = document.getElementById('backupRes');
        box.className = 'test-notify-res';
        box.textContent = '正在校验并恢复备份...';
        try {
          const r = await fetch('/api/v1/backup/restore', {
            method: 'POST',
            headers: { 'Content-Type': 'application/zip' },
            body: f,
          });
          const out = await r.json();
          if (out.ok && out.bootstrap) {
            state.data = out.bootstrap;
            if (state.data?.config?.language) {
        applyLanguage(state.data.config.language, false);
      } else {
        updateLangButton();
      }
      renderAll();
            box.className = 'test-notify-res ok';
            box.textContent = (out.message || '恢复成功') + '（已实时加载）';
          } else {
            box.className = 'test-notify-res err';
            box.textContent = out.error || '恢复失败';
          }
        } catch (e) {
          box.className = 'test-notify-res err';
          box.textContent = '恢复异常: ' + e;
        } finally {
          bkFileInp.value = '';
        }
      });

      const clrBtn = document.getElementById('clearSessRuleBtn');
      if (clrBtn) {
        clrBtn.addEventListener('click', async () => {
          await applySessionRule('clear');
          openSettingsSheet();
        });
      }

      document.getElementById('setNotifyChannel').addEventListener('change', (e) => {
        const ch = e.target.value;
        document.getElementById('notifyTgWrap').classList.toggle('hidden', ch !== 'telegram');
        document.getElementById('setNotifyUrl').placeholder = CHANNEL_PLACEHOLDERS[ch] || '';
        const lbl = document.getElementById('setNotifyUrlLabel');
        if (lbl) lbl.textContent = CHANNEL_KEY_LABELS[ch] || '推送 Key / Token';
        const gb = document.getElementById('notifyGuideBody');
        if (gb) gb.innerHTML = CHANNEL_GUIDES[ch] || CHANNEL_GUIDES.generic;
      });

      document.getElementById('testNotifyBtn').addEventListener('click', async () => {
        const btn = document.getElementById('testNotifyBtn');
        const box = document.getElementById('testNotifyRes');
        btn.textContent = '发送中...';
        box.className = 'test-notify-res';
        box.textContent = '正在测试通知通道...';
        try {
          const payload = {
            enabled: true,
            windows_toast: toastSw.dataset.on === 'true',
            channel: document.getElementById('setNotifyChannel').value,
            webhook_url: document.getElementById('setNotifyUrl').value.trim(),
            telegram_chat_id: document.getElementById('setNotifyTgChat').value.trim(),
            cooldown_minutes: Math.max(1, Number(document.getElementById('setNotifyCooldown').value) || 15),
          };
          const res = await fetch('/api/v1/notifications/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const out = await res.json();
          box.className = 'test-notify-res ' + (out.ok ? 'ok' : 'err');
          box.textContent = out.message || (out.ok ? '发送成功' : '发送失败');
          if (out.guard_events && state.data) {
            state.data.guard_events = out.guard_events;
            const logEl = document.getElementById('guardLogList');
            if (logEl) logEl.innerHTML = renderGuardLogItems(out.guard_events);
          }
        } catch (err) {
          box.className = 'test-notify-res err';
          box.textContent = '请求异常: ' + err;
        } finally {
          btn.textContent = '发送测试通知';
        }
      });

      document.getElementById('refreshGuardLogBtn').addEventListener('click', async () => {
        try {
          const res = await fetch('/api/v1/guard/events?limit=30');
          const out = await res.json();
          if (state.data) state.data.guard_events = out.events || [];
          const logEl = document.getElementById('guardLogList');
          if (logEl) logEl.innerHTML = renderGuardLogItems(out.events || []);
        } catch (_) {}
      });

      document.querySelectorAll('[data-open-path]').forEach(btn => {
        btn.addEventListener('click', async () => {
          await fetch('/api/v1/system/open-path', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ target: btn.dataset.openPath }),
          }).catch(() => {});
        });
      });

      document.getElementById('previewStallBtn').addEventListener('click', () => {
        const sec = Math.max(15, Number(document.getElementById('setStallCd').value) || 200);
        closeSheet();
        startStallPreview(sec);
      });

      document.getElementById('setDshMode').addEventListener('change', (e) => {
        const m = e.target.value;
        document.getElementById('dshF-api').classList.toggle('hidden', m !== 'deepseek_api');
        document.getElementById('dshF-plugin').classList.toggle('hidden', m !== 'dsh_quota_monitor');
        document.getElementById('dshF-http').classList.toggle('hidden', m !== 'custom_http');
        document.getElementById('dshF-cmd').classList.toggle('hidden', m !== 'custom_command');
      });

      document.getElementById('saveSettingsBtn').addEventListener('click', async () => {
        const watched = Array.from(document.querySelectorAll('.sd-chk:checked')).map(x => x.value);
        const ntEvts = Array.from(document.querySelectorAll('.nt-evt-chk:checked')).map(x => x.value);
        const agyCmd = document.getElementById('setAgyCmd').value.trim();
        const watchProcsList = document.getElementById('setWatchProcs').value.split(',').map(s => s.trim()).filter(Boolean);
        const patch = {
          activity_poll_seconds: Math.max(3, Number(document.getElementById('setActPoll').value) || 15),
          quota_poll_seconds: Math.max(15, Number(document.getElementById('setQuotaPoll').value) || 100),
          history_scan_seconds: Math.max(30, Number(document.getElementById('setHistPoll')?.value) || 300),
          minimize_to_tray: traySw.dataset.on === 'true',
          launch_at_startup: startSw.dataset.on === 'true',
          start_minimized_to_tray: startMinSw.dataset.on === 'true',
          mini_hud_enabled: hudSw.dataset.on === 'true',
          hud_auto_dock: hudDockSw.dataset.on === 'true',
          hud: {
            mode: document.getElementById('setHudModeSel')?.value || 'standard',
            click_through: hudPassSw.dataset.on === 'true',
            hide_on_fullscreen: hudFsSw.dataset.on === 'true',
          },
          tray_icon_style: document.getElementById('setTrayStyle').value || 'brand',
          status_radar_enabled: radarSw.dataset.on === 'true',
          accent_theme: pickedTheme,
          language: document.getElementById('setLangSel')?.value || state.language || 'zh',
          hotkeys: {
            enabled: hkSw.dataset.on === 'true',
            toggle_window: document.getElementById('setHkWin').value.trim() || 'Ctrl+Shift+A',
            toggle_hud: document.getElementById('setHkHud').value.trim() || 'Ctrl+Shift+H',
            toggle_shutdown: document.getElementById('setHkSd').value.trim() || 'Ctrl+Shift+P',
          },
          shutdown: {
            watched_providers: watched,
            idle_debounce_minutes: Number(document.getElementById('setDebounce').value) || 5,
            action_mode: document.getElementById('setActionMode').value,
            dry_run: drySw.dataset.on === 'true',
            stall_enabled: stallSw.dataset.on === 'true',
            stall_threshold_minutes: Number(document.getElementById('setStallMin').value) || 10,
            stall_countdown_seconds: Math.max(15, Math.min(600, Number(document.getElementById('setStallCd').value) || 200)),
            deadline_enabled: dlSw.dataset.on === 'true',
            deadline_time: document.getElementById('setDeadlineTime').value || '03:30',
            deadline_action_mode: document.getElementById('setDeadlineAction').value || 'hibernate',
            post_run_command: document.getElementById('setPostCmd').value.trim(),
            watch_processes: watchProcsList,
            cpu_guard_enabled: cpuSw.dataset.on === 'true',
            cpu_guard_threshold: Math.max(5, Math.min(95, Number(document.getElementById('setCpuThreshold').value) || 30)),
            send_run_report: sendRepSw.dataset.on === 'true',
          },
          notifications: {
            enabled: notifySw.dataset.on === 'true',
            windows_toast: toastSw.dataset.on === 'true',
            channel: document.getElementById('setNotifyChannel').value,
            webhook_url: document.getElementById('setNotifyUrl').value.trim(),
            telegram_chat_id: document.getElementById('setNotifyTgChat').value.trim(),
            events: ntEvts,
            cooldown_minutes: Math.max(1, Math.min(240, Number(document.getElementById('setNotifyCooldown').value) || 15)),
          },
          budget: {
            daily_usd: Math.max(0, Number(document.getElementById('setBudgetDaily').value) || 0),
            monthly_usd: Math.max(0, Number(document.getElementById('setBudgetMonthly').value) || 0),
            warn_percent: Math.max(10, Math.min(100, Number(document.getElementById('setBudgetWarn').value) || 80)),
          },
          dsh_quota: {
            mode: document.getElementById('setDshMode').value,
            api_key: document.getElementById('setDshKey').value.trim(),
            api_base_url: document.getElementById('setDshBase').value.trim() || 'https://api.deepseek.com',
            plugin_endpoint: document.getElementById('setDshPlugin').value.trim(),
            custom_http_url: document.getElementById('setDshHttpUrl').value.trim(),
            custom_http_header_value: document.getElementById('setDshHttpAuth').value.trim(),
            custom_http_json_path: document.getElementById('setDshHttpPath').value.trim() || 'balance',
            custom_http_currency: document.getElementById('setDshHttpCur').value.trim() || '$',
            custom_command: document.getElementById('setDshCmd').value.trim(),
          },
          antigravity_quota: {
            mode: agyCmd ? 'custom_command' : 'auto',
            custom_command: agyCmd,
          },
        };
        const res = await fetch('/api/v1/config', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(patch),
        });
        const out = await res.json();
        state.data.config = out.config;
        state.data.shutdown = out.shutdown;
        state.data.quotas = out.quotas;
        if (out.budget) state.data.budget = out.budget;
        if (out.config?.language && out.config.language !== state.language) {
          applyLanguage(out.config.language, true);
        } else {
          renderTopSentence();
          renderShutdownState(out.shutdown);
          renderLanes();
          renderUsageAndRightStack();
        }
        closeSheet();
      });
    }

    // ==================== 9. Detect / Customize Modal ====================
    const detectModal = document.getElementById('detectModal');
    function openDetectModal(msg) {
      if (msg) document.getElementById('modalScanHint').textContent = msg;
      renderDetectModalBody();
      detectModal.classList.add('open');
    }
    function closeDetectModal() { detectModal.classList.remove('open'); }
    document.getElementById('closeModalBtn').addEventListener('click', closeDetectModal);
    detectModal.addEventListener('click', (e) => { if (e.target === detectModal) closeDetectModal(); });

    function renderDetectModalBody() {
      const catalog = state.data?.tool_catalog || [];
      const enabledSet = new Set((state.data?.config?.enabled_providers) || []);
      const detected = catalog.filter(t => t.detected);
      const others = catalog.filter(t => !t.detected);
      document.getElementById('modalEnabledStat').textContent = `已放 ${enabledSet.size} / ${catalog.length}`;

      const row = (t, dim) => {
        const isOn = enabledSet.has(t.id);
        return `
          <div class="detect-row ${dim && !isOn ? 'dim' : ''}">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              <div class="lane-badge" style="width:30px;height:30px;">${toolIcon(t.id, t.color, 15)}</div>
              <div style="min-width:0;">
                <div style="display:flex;align-items:center;gap:7px;font-weight:600;font-size:13px;">
                  <span>${t.display_name}</span>
                  ${t.detected ? '<span class="tag-detected">已检测</span>' : ''}
                </div>
                <div style="font-size:12px;color:var(--text-dim);margin-top:2px;">${t.detect_detail || '未检测到'}${t.last_seen_at ? ' · ' + fmtAgo(t.last_seen_at) : ''}</div>
              </div>
            </div>
            <button class="switch" data-pick="${t.id}" data-on="${isOn ? 'true' : 'false'}"></button>
          </div>`;
      };

      document.getElementById('detectModalBody').innerHTML = `
        <div style="display:flex;flex-direction:column;gap:8px;">
          <div class="kicker">本机已检测到 (${detected.length})</div>
          ${detected.length ? detected.map(t => row(t, false)).join('') : '<div class="empty-note">暂未检测到已知本地工具</div>'}
        </div>
        ${others.length ? `
          <div style="display:flex;flex-direction:column;gap:8px;">
            <div class="kicker">未检测到（可手动开启）</div>
            ${others.map(t => row(t, true)).join('')}
          </div>` : ''}`;

      document.querySelectorAll('[data-pick]').forEach(sw => {
        sw.addEventListener('click', async () => {
          const tid = sw.dataset.pick;
          const cur = [...((state.data?.config?.enabled_providers) || [])];
          const next = cur.includes(tid) ? cur.filter(x => x !== tid) : [...cur, tid];
          sw.dataset.on = next.includes(tid) ? 'true' : 'false';
          const qs = new URLSearchParams({ range: state.range, trend_window: state.trWindow, trend_group: state.trGroup });
          const res = await fetch('/api/v1/providers/enabled?' + qs.toString(), {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled_providers: next }),
          });
          state.data = await res.json();
          if (state.data?.config?.language) {
        applyLanguage(state.data.config.language, false);
      } else {
        updateLangButton();
      }
      renderAll();
          renderDetectModalBody();
        });
      });
    }

    async function runLocalDiscovery(openAfter = true) {
      const b1 = document.getElementById('detectBtn');
      const b2 = document.getElementById('modalScanBtn');
      b1.classList.add('spin');
      b2.classList.add('spin');
      try {
        const res = await fetch('/api/v1/providers/discover', { method: 'POST' });
        const out = await res.json();
        if (state.data) state.data.tool_catalog = out.tool_catalog;
        renderLanes();
        const extra = (out.newly_detected && out.newly_detected.length) ? `（新发现: ${out.newly_detected.join(', ')}）` : '';
        if (openAfter || detectModal.classList.contains('open')) {
          openDetectModal(`检测完成 · 本机共发现 ${out.detected_count} 个工具${extra}`);
        }
      } finally {
        setTimeout(() => { b1.classList.remove('spin'); b2.classList.remove('spin'); }, 350);
      }
    }

    // ==================== Controls & Navigation Wiring ====================
    document.querySelectorAll('.rail-btn[data-view]').forEach(btn => {
      btn.addEventListener('click', () => {
        const v = btn.dataset.view;
        state.view = v;
        document.querySelectorAll('.rail-btn[data-view]').forEach(b => b.classList.toggle('active', b === btn));
        ['overview', 'trends', 'sessions', 'projects'].forEach(id => {
          document.getElementById('view-' + id)?.classList.toggle('hidden', id !== v);
        });
        if (v === 'overview') requestAnimationFrame(drawUsageChart);
        if (v === 'trends') renderTrendsView();
        if (v === 'sessions') renderSessionsView();
        if (v === 'projects' && window.loadProjectsOnly) window.loadProjectsOnly();
      });
    });
    document.querySelectorAll('#projRangeBar .seg-btn').forEach(b => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#projRangeBar .seg-btn').forEach(x => x.classList.toggle('active', x === b));
        if (window.loadProjectsOnly) window.loadProjectsOnly(b.dataset.prange);
      });
    });
    document.getElementById('projMergeBtn')?.addEventListener('click', () => {
      if (window.openProjectMergeSheet) window.openProjectMergeSheet();
    });

    document.getElementById('railSettingsBtn').addEventListener('click', openSettingsSheet);
    document.getElementById('ribbonSettingBtn').addEventListener('click', openSettingsSheet);
    document.getElementById('budgetTopPill').addEventListener('click', openSettingsSheet);
    document.getElementById('openBudgetSetBtn').addEventListener('click', openSettingsSheet);
    document.getElementById('langToggleBtn').addEventListener('click', () => {
      setLanguage(state.language === 'en' ? 'zh' : 'en');
    });
    document.getElementById('cmdPaletteBtn').addEventListener('click', openCmdPalette);
    document.getElementById('reportsBtn').addEventListener('click', openReportsSheet);
    document.getElementById('shareCardBtn').addEventListener('click', openShareCardModal);
    document.querySelectorAll('#insightsWinBar .seg-btn').forEach(b => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#insightsWinBar .seg-btn').forEach(x => x.classList.toggle('active', x === b));
        loadInsightsOnly(Number(b.dataset.idays) || 7);
      });
    });
    document.getElementById('detectBtn').addEventListener('click', () => runLocalDiscovery(true));
    document.getElementById('modalScanBtn').addEventListener('click', () => runLocalDiscovery(true));
    document.getElementById('customBtn').addEventListener('click', () => openDetectModal());
    document.getElementById('refreshBtn').addEventListener('click', triggerRefresh);
    document.getElementById('minBtn').addEventListener('click', () => fetch('/api/v1/window/minimize', { method: 'POST' }));
    document.getElementById('closeBtn').addEventListener('click', () => fetch('/api/v1/window/close', { method: 'POST' }));

    document.getElementById('hudToggleBtn').addEventListener('click', async () => {
      const next = !(state.data?.config?.mini_hud_enabled);
      const res = await fetch('/api/v1/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mini_hud_enabled: next }),
      });
      const out = await res.json();
      if (state.data) state.data.config = out.config;
      renderTopSentence();
    });

    async function toggleShutdown(target) {
      const res = await fetch('/api/v1/shutdown/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: target }),
      });
      const sd = await res.json();
      if (state.data) state.data.shutdown = sd;
      renderShutdownState(sd);
    }
    document.getElementById('powerToggleBtn').addEventListener('click', () => toggleShutdown(!(state.data?.shutdown?.enabled)));
    document.getElementById('ribbonArmBtn').addEventListener('click', () => toggleShutdown(true));

    async function abortShutdown() {
      if (state.previewStallTimer) { stopStallPreview(); return; }
      const res = await fetch('/api/v1/shutdown/cancel', { method: 'POST' });
      const sd = await res.json();
      if (state.data) state.data.shutdown = sd;
      renderShutdownState(sd);
    }
    async function snoozeStall() {
      if (state.previewStallTimer) { stopStallPreview(); return; }
      const res = await fetch('/api/v1/shutdown/snooze-stall', { method: 'POST' });
      const sd = await res.json();
      if (state.data) state.data.shutdown = sd;
      renderShutdownState(sd);
    }
    document.getElementById('cancelCdBtn').addEventListener('click', abortShutdown);
    document.getElementById('ribbonCancelBtn').addEventListener('click', abortShutdown);
    document.getElementById('stallCancelBtn').addEventListener('click', abortShutdown);
    document.getElementById('stallSnoozeBtn').addEventListener('click', snoozeStall);

    function downloadExport(fmt) {
      const url = `/api/v1/export?window=${encodeURIComponent(state.trWindow)}&format=${encodeURIComponent(fmt)}`;
      const a = document.createElement('a');
      a.href = url;
      a.download = '';
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    document.getElementById('exportCsvBtn').addEventListener('click', () => downloadExport('csv'));
    document.getElementById('exportJsonBtn').addEventListener('click', () => downloadExport('json'));

    document.getElementById('sessToolFilter').addEventListener('change', (e) => {
      state.sessFilterTool = e.target.value;
      renderSessionsView();
    });
    document.getElementById('sessSearchInput').addEventListener('input', (e) => {
      state.sessQuery = e.target.value;
      renderSessionsView();
    });

    // Range switcher + 更多 dropdown
    const morePop = document.getElementById('moreRangePop');
    const moreBtn = document.getElementById('moreRangeBtn');
    moreBtn.addEventListener('click', (e) => { e.stopPropagation(); morePop.classList.toggle('open'); });
    document.addEventListener('click', () => {
      morePop.classList.remove('open');
      if (state.dshMenuOpen) {
        state.dshMenuOpen = false;
        const p = document.getElementById('dshSourcePop');
        if (p) p.classList.remove('open');
      }
    });

    function selectRange(r) {
      state.range = r;
      document.querySelectorAll('#rangeSegBar .seg-btn[data-range]').forEach(b => b.classList.toggle('active', b.dataset.range === r));
      document.querySelectorAll('#moreRangePop .drop-item').forEach(b => b.classList.toggle('active', b.dataset.range === r));
      const inMore = ['yesterday', 'week', 'month'].includes(r);
      moreBtn.classList.toggle('active', inMore);
      moreBtn.textContent = inMore ? `${RANGE_LABELS[r]} ▾` : '更多 ▾';
      morePop.classList.remove('open');
      loadOverviewOnly();
    }
    document.querySelectorAll('#rangeSegBar [data-range]').forEach(b => b.addEventListener('click', () => selectRange(b.dataset.range)));

    function setUsageChartMode(mode) {
      state.usageMode = mode;
      state.usageHoverIdx = -1;
      document.querySelectorAll('#usageChartToggle .seg-btn').forEach(x => x.classList.toggle('active', x.dataset.umode === mode));
      renderTopSentence();
      drawUsageChart();
    }
    document.querySelectorAll('#usageChartToggle .seg-btn').forEach(b => {
      b.addEventListener('click', () => setUsageChartMode(b.dataset.umode));
    });
    document.getElementById('speedCard').addEventListener('click', () => {
      setUsageChartMode(state.usageMode === 'tps' ? 'area' : 'tps');
    });

    document.querySelectorAll('#hmModeBar .seg-btn').forEach(b => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#hmModeBar .seg-btn').forEach(x => x.classList.toggle('active', x === b));
        state.hmMode = b.dataset.hm;
        renderHeatmap();
      });
    });

    document.querySelectorAll('#attrSegBar .seg-btn').forEach(b => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#attrSegBar .seg-btn').forEach(x => x.classList.toggle('active', x === b));
        state.attrMode = b.dataset.attr;
        renderAttribution();
      });
    });

    document.getElementById('trTypeSel').addEventListener('change', e => { state.trType = e.target.value; drawTrendCanvas(); });
    document.getElementById('trMetricSel').addEventListener('change', e => { state.trMetric = e.target.value; renderTrendsView(); });
    document.getElementById('trGroupSel').addEventListener('change', e => { state.trGroup = e.target.value; loadTrendsOnly(); });
    document.getElementById('trWindowSel').addEventListener('change', e => { state.trWindow = e.target.value; loadTrendsOnly(); });

    // ==================== SSE Live Updates ====================
    function connectSSE() {
      const es = new EventSource('/api/v1/events');
      es.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (!state.data) return;
          if (msg.type === 'activity_updated') {
            state.data.activities = msg.data.activities;
            state.data.total_tps = msg.data.total_tps;
            state.data.shutdown = msg.data.shutdown;
            if (msg.data.sparklines_60m) state.data.sparklines_60m = msg.data.sparklines_60m;
            if (msg.data.tps_history) state.data.tps_history = msg.data.tps_history;
            if (msg.data.speed) state.data.speed = msg.data.speed;
            if (msg.data.budget) state.data.budget = msg.data.budget;
            if (msg.data.guard_events) state.data.guard_events = msg.data.guard_events;
            if (msg.data.system_guard) state.data.system_guard = msg.data.system_guard;
            renderTopSentence();
            renderSpeedCard();
            renderShutdownState(msg.data.shutdown);
            if (!state.dshMenuOpen) renderLanes();
            if (state.view === 'overview' && state.usageMode === 'tps') drawUsageChart();
            loadOverviewOnly();
            if (state.view === 'trends') loadTrendsOnly();
            if (state.view === 'sessions') {
              fetch('/api/v1/sessions').then(r => r.json()).then(out => {
                if (state.data && out.sessions) state.data.sessions = out.sessions;
                renderSessionsView();
              }).catch(() => renderSessionsView());
            }
          } else if (msg.type === 'quota_updated') {
            state.data.quotas = msg.data.quotas;
            if (!state.dshMenuOpen) renderLanes();
            renderQuotaAlerts();
          } else if (msg.type === 'shutdown_tick') {
            state.data.shutdown = msg.data;
            renderShutdownState(msg.data);
          } else if (msg.type === 'report_created') {
            state.data.latest_report = msg.data;
          } else if (msg.type === 'status_updated') {
            state.data.service_statuses = msg.data.service_statuses || {};
            state.data.provider_service_status = msg.data.provider_service_status || {};
            state.data.degraded_services = msg.data.degraded_services || [];
            renderLanes();
            renderQuotaAlerts();
          } else if (msg.type === 'config_updated') {
            if (msg.data?.accent_theme) applyAccentTheme(msg.data.accent_theme);
            if (msg.data?.language && msg.data.language !== state.language) {
              if (state.data?.config) state.data.config.language = msg.data.language;
              applyLanguage(msg.data.language, true);
            }
          }
        } catch (_) {}
      };
      es.onerror = () => { es.close(); setTimeout(connectSSE, 3000); };
    }

    window.addEventListener('resize', () => {
      if (state.view === 'overview') drawUsageChart();
      if (state.view === 'trends') drawTrendCanvas();
    });

    loadBootstrap().then(connectSSE);
