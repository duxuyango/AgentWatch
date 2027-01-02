(function () {
  'use strict';

  function _esc(s) {
    return window.AWFormat ? window.AWFormat.escHtml(s) : String(s == null ? '' : s);
  }

  async function loadProjectsOnly(rangeOverride) {
    const rng = rangeOverride || (window.state && window.state.projRange) || '30d';
    if (window.state) window.state.projRange = rng;
    try {
      const res = await fetch('/api/v1/projects?range=' + encodeURIComponent(rng));
      const data = await res.json();
      if (window.state && window.state.data) {
        window.state.data.projects = data;
      }
      renderProjectsView();
    } catch (_) {}
  }

  function renderProjectsView() {
    const st = window.state;
    const pdata = st && st.data && st.data.projects;
    const tbody = document.getElementById('projectsTbody');
    const kpiBox = document.getElementById('projectsKpiGrid');
    const hint = document.getElementById('projCountLabel');
    if (!tbody || !kpiBox) return;

    if (!pdata) {
      loadProjectsOnly();
      return;
    }

    const sum = pdata.summary || {};
    const rows = pdata.projects || [];
    if (hint) {
      const aliasInfo = sum.alias_count ? ` · 已合并 ${sum.alias_count} 条路径` : '';
      hint.textContent = `共 ${rows.length} 个项目${aliasInfo}`;
    }

    kpiBox.innerHTML = `
      <div class="stat-tile"><div class="stat-v mono">${sum.project_count || 0}</div><div class="stat-l">活跃项目数</div></div>
      <div class="stat-tile"><div class="stat-v mono">${fmtTok(sum.total_tokens || 0)}</div><div class="stat-l">区间总 Token</div></div>
      <div class="stat-tile"><div class="stat-v mono">${fmtCost(sum.total_cost || 0)}</div><div class="stat-l">等效 API 估算</div></div>
      <div class="stat-tile"><div class="stat-v mono" style="color:var(--mint);">${fmtCost(sum.cache_savings || 0)}</div><div class="stat-l">缓存累计节省</div></div>
    `;

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="7"><div class="empty-note">当前时间窗口暂无项目用量记录</div></td></tr>`;
      return;
    }

    tbody.innerHTML = rows.map((p, idx) => {
      const mergedBadge = p.merged_count > 1
        ? `<span class="alias-chip" title="已合并路径：${_esc((p.raw_names || []).join(' / '))}">合并 ${p.merged_count} 路径</span>`
        : '';
      const provIcons = (p.providers || []).map(pr =>
        `<span title="${_esc(pr.name)}" style="display:inline-flex;align-items:center;">${toolIcon(pr.id, pr.color, 14)}</span>`
      ).join('');
      const hr = Number(p.cache_hit_rate || 0);
      const hrCol = hr >= 80 ? 'var(--mint)' : (hr >= 50 ? 'var(--text)' : 'var(--amber)');
      const share = Math.max(2, Math.min(100, Number(p.share_percent || 0)));
      return `
        <tr>
          <td>
            <div style="display:flex;align-items:center;gap:8px;min-width:0;">
              <span class="mono" style="color:var(--text-muted);width:20px;font-size:11.5px;">#${idx + 1}</span>
              <div style="min-width:0;">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                  <strong style="color:var(--text);font-weight:600;">${_esc(p.project)}</strong>
                  ${mergedBadge}
                </div>
                <div class="proj-share-track"><div class="proj-share-fill" style="width:${share}%;"></div></div>
              </div>
            </div>
          </td>
          <td><div style="display:inline-flex;align-items:center;gap:5px;">${provIcons}</div></td>
          <td class="num mono">
            <div>${fmtTok(p.tokens)}</div>
            <div style="font-size:10.5px;color:var(--text-muted);">${p.share_percent}%</div>
          </td>
          <td class="num mono" style="color:${hrCol};font-weight:600;">${hr.toFixed(1)}%</td>
          <td class="num mono">
            <div>${fmtCost(p.cost_usd)}</div>
            <div style="font-size:10.5px;color:var(--mint);">省 ${fmtCost(p.cache_savings_usd)}</div>
          </td>
          <td class="num mono">${p.sessions}</td>
          <td class="mono" style="font-size:11.5px;color:var(--text-dim);">${_esc(p.top_model || '—')}</td>
        </tr>`;
    }).join('');
  }

  function openProjectMergeSheet() {
    const pdata = window.state && window.state.data && window.state.data.projects;
    const rawNames = (pdata && pdata.raw_projects) || [];
    const aliases = Object.assign({}, (pdata && pdata.aliases) || (window.state?.data?.config?.project_aliases) || {});
    const icon = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--mint)" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`;

    const renderAliasRows = () => {
      const entries = Object.entries(aliases);
      if (!entries.length) {
        return `<div class="empty-note" style="padding:14px;">尚未设置路径合并规则</div>`;
      }
      return entries.map(([src, dst]) => `
        <div class="kv-row" style="padding:6px 9px;border-radius:8px;background:rgba(255,255,255,0.03);border:1px solid var(--border);">
          <span class="mono" style="font-size:12px;">${_esc(src)} → <b style="color:var(--mint);">${_esc(dst)}</b></span>
          <button class="link-btn" type="button" data-del-alias="${_esc(src)}" style="color:var(--danger);">移除</button>
        </div>`).join('');
    };

    openSheet(icon, '项目路径合并（归类同一仓库多分支 / Worktree）', `
      <div class="soft-box">
        <div class="soft-box-title">新增合并规则</div>
        <div class="f-field">
          <label>源项目名 / Worktree 目录名</label>
          <select class="f-select" id="aliasSrcSel">
            <option value="">— 选择已有项目 —</option>
            ${rawNames.map(n => `<option value="${_esc(n)}">${_esc(n)}</option>`).join('')}
          </select>
        </div>
        <div class="f-field">
          <label>合并至目标项目名</label>
          <input class="f-input" type="text" id="aliasDstInput" placeholder="例如：AgentWatch" />
        </div>
        <button class="top-icon-btn" type="button" id="addAliasRuleBtn" style="height:30px;justify-content:center;color:var(--mint);border-color:var(--mint-border);">添加并保存合并规则</button>
      </div>
      <div class="soft-box">
        <div class="soft-box-title">已生效的合并规则</div>
        <div id="aliasRulesList" style="display:flex;flex-direction:column;gap:6px;">${renderAliasRows()}</div>
      </div>
    `);

    const saveAliases = async () => {
      const rng = (window.state && window.state.projRange) || '30d';
      const res = await fetch('/api/v1/projects/aliases?range=' + encodeURIComponent(rng), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ aliases }),
      });
      const updated = await res.json();
      if (window.state && window.state.data) {
        window.state.data.projects = updated;
        if (window.state.data.config) window.state.data.config.project_aliases = updated.aliases || {};
      }
      renderProjectsView();
      const box = document.getElementById('aliasRulesList');
      if (box) {
        box.innerHTML = renderAliasRows();
        bindDel();
      }
    };

    const bindDel = () => {
      document.querySelectorAll('[data-del-alias]').forEach((btn) => {
        btn.addEventListener('click', () => {
          delete aliases[btn.dataset.delAlias];
          saveAliases();
        });
      });
    };
    bindDel();

    document.getElementById('addAliasRuleBtn').addEventListener('click', () => {
      const src = (document.getElementById('aliasSrcSel').value || '').trim();
      const dst = (document.getElementById('aliasDstInput').value || '').trim();
      if (!src || !dst || src === dst) return;
      aliases[src] = dst;
      document.getElementById('aliasDstInput').value = '';
      saveAliases();
    });
  }

  window.loadProjectsOnly = loadProjectsOnly;
  window.renderProjectsView = renderProjectsView;
  window.openProjectMergeSheet = openProjectMergeSheet;
})();
