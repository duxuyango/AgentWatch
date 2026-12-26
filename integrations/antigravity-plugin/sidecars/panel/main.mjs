/**
 * AgentWatch official Antigravity sidecar panel.
 *
 * Cross-platform (Windows / macOS / Linux), strictly read-only & loopback-only:
 * - Proxies live telemetry & controls to the local AgentWatch engine (http://127.0.0.1:<port>) when running.
 * - Falls back cleanly to `python -m agentwatch.plugin_bridge` read-only snapshot if the desktop app is stopped,
 *   so Antigravity, Codex, and DSH metrics are always visible inside the Antigravity sidebar.
 */

import { execFile, spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Response, SidecarApp } from 'sidecar_sdk';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const IS_WIN = process.platform === 'win32';

function resolveAgentWatchRoot() {
  if (process.env.AGENTWATCH_ROOT) return process.env.AGENTWATCH_ROOT;
  const markerFile = path.join(__dirname, '..', '..', 'agentwatch_root.txt');
  try {
    if (existsSync(markerFile)) {
      const p = readFileSync(markerFile, 'utf8').trim();
      if (p) return p;
    }
  } catch (_) {}
  const bundledRoot = path.resolve(__dirname, '..', '..', '..', '..');
  if (existsSync(path.join(bundledRoot, 'pyproject.toml'))) return bundledRoot;
  return IS_WIN ? 'D:\\AgentWatch' : path.join(os.homedir(), 'AgentWatch');
}

function resolvePythonCandidates(root, preferWindowless = false) {
  if (IS_WIN) {
    const py = path.join(root, '.venv', 'Scripts', 'python.exe');
    const pyw = path.join(root, '.venv', 'Scripts', 'pythonw.exe');
    return preferWindowless ? [pyw, py] : [py, pyw];
  }
  return [
    path.join(root, '.venv', 'bin', 'python'),
    path.join(root, '.venv', 'bin', 'python3'),
  ];
}

function findPythonExe(root, preferWindowless = false) {
  const cands = resolvePythonCandidates(root, preferWindowless);
  for (const c of cands) {
    if (existsSync(c)) return c;
  }
  return cands[0];
}

const AGENTWATCH_ROOT = resolveAgentWatchRoot();
const PYTHON_EXE = findPythonExe(AGENTWATCH_ROOT, false);
const PYTHONW_EXE = findPythonExe(AGENTWATCH_ROOT, true);
const CONFIG_YAML = path.join(AGENTWATCH_ROOT, 'data', 'config.yaml');

const NO_STORE = { 'Cache-Control': 'no-store, no-cache, must-revalidate' };
const app = new SidecarApp();

let fallbackCache = { ts: 0, data: null };
let fallbackInflight = null;

function readConfiguredPort() {
  try {
    if (existsSync(CONFIG_YAML)) {
      const txt = readFileSync(CONFIG_YAML, 'utf8');
      const m = txt.match(/^\s*port\s*:\s*(\d+)/m);
      if (m) {
        const p = Number(m[1]);
        if (p >= 1024 && p <= 65535) return p;
      }
    }
  } catch (_) {}
  return 18765;
}

function isLocalReq(req) {
  const host = String(req?.headers?.host || '').toLowerCase();
  if (!host) return true;
  return host.startsWith('127.0.0.1') || host.startsWith('localhost') || host.startsWith('[::1]');
}

function jsonResp(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    contentType: 'application/json; charset=utf-8',
    headers: NO_STORE,
  });
}

async function fetchEngineJson(apiPath, method = 'GET', bodyObj = undefined, timeoutMs = 2000) {
  const port = readConfiguredPort();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const opts = {
      method,
      signal: ctrl.signal,
      headers: bodyObj !== undefined ? { 'Content-Type': 'application/json' } : {},
      body: bodyObj !== undefined ? JSON.stringify(bodyObj) : undefined,
    };
    const res = await fetch(`http://127.0.0.1:${port}${apiPath}`, opts);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

function runBridgeSnapshot(force = false) {
  const now = Date.now();
  if (!force && fallbackCache.data && now - fallbackCache.ts < 6000) {
    return Promise.resolve(fallbackCache.data);
  }
  if (fallbackInflight) return fallbackInflight;

  fallbackInflight = new Promise((resolve) => {
    const pyExe = findPythonExe(AGENTWATCH_ROOT, false);
    if (!existsSync(pyExe)) {
      resolve({
        engine_running: false,
        error: `未找到 AgentWatch 环境 (${pyExe})`,
        tools: [],
        shutdown: { enabled: false, state: 'monitor_only', message: '未找到本地环境' },
      });
      return;
    }
    const execOpts = {
      cwd: AGENTWATCH_ROOT,
      timeout: 12000,
      maxBuffer: 2 * 1024 * 1024,
      env: { ...process.env, PYTHONUTF8: '1' },
    };
    if (IS_WIN) execOpts.windowsHide = true;

    execFile(pyExe, ['-m', 'agentwatch.plugin_bridge'], execOpts, (err, stdout) => {
      if (err || !stdout) {
        resolve(
          fallbackCache.data || {
            engine_running: false,
            error: err ? err.message : '快照读取失败',
            tools: [],
            shutdown: { enabled: false, state: 'monitor_only', message: '读取失败' },
          }
        );
        return;
      }
      try {
        const parsed = JSON.parse(stdout.trim());
        fallbackCache = { ts: Date.now(), data: parsed };
        resolve(parsed);
      } catch (parseErr) {
        resolve({
          engine_running: false,
          error: `解析失败: ${parseErr.message}`,
          tools: [],
          shutdown: { enabled: false, state: 'monitor_only', message: '解析失败' },
        });
      }
    });
  }).finally(() => {
    fallbackInflight = null;
  });

  return fallbackInflight;
}

async function getSnapshot(force = false) {
  try {
    return await fetchEngineJson('/api/v1/hud', 'GET', undefined, 1600);
  } catch (_) {
    return await runBridgeSnapshot(force);
  }
}

async function launchDesktopEngine() {
  const exe = existsSync(PYTHONW_EXE) ? PYTHONW_EXE : PYTHON_EXE;
  if (!existsSync(exe)) {
    return { ok: false, error: `未找到 ${exe}` };
  }
  try {
    const spawnOpts = {
      cwd: AGENTWATCH_ROOT,
      detached: true,
      stdio: 'ignore',
      env: { ...process.env, PYTHONUTF8: '1' },
    };
    if (IS_WIN) spawnOpts.windowsHide = true;

    const child = spawn(exe, ['-m', 'agentwatch', '--minimized'], spawnOpts);
    child.unref();
  } catch (err) {
    return { ok: false, error: err.message };
  }

  // Wait up to 4.5s for the local FastAPI engine to become ready
  for (let i = 0; i < 15; i++) {
    await new Promise((r) => setTimeout(r, 300));
    try {
      const snap = await fetchEngineJson('/api/v1/hud', 'GET', undefined, 1000);
      return { ok: true, snapshot: snap };
    } catch (_) {}
  }
  return { ok: true, pending: true };
}

app.page('/', async () => {
  const html = await readFile(path.join(__dirname, 'index.html'), 'utf8');
  return new Response(html, {
    contentType: 'text/html; charset=utf-8',
    headers: NO_STORE,
  });
});

app.api(
  '/api/snapshot',
  async (_data, req) => {
    if (!isLocalReq(req)) return jsonResp({ error: 'Forbidden' }, 403);
    const snap = await getSnapshot(false);
    return jsonResp(snap);
  },
  'GET'
);

app.api(
  '/api/action',
  async (data, req) => {
    if (!isLocalReq(req)) return jsonResp({ error: 'Forbidden' }, 403);
    const payload = typeof data === 'string' ? JSON.parse(data || '{}') : data || {};
    const action = String(payload.action || '');

    try {
      if (action === 'refresh') {
        try {
          await fetchEngineJson('/api/v1/refresh', 'POST', undefined, 8000);
          return jsonResp({ ok: true, snapshot: await getSnapshot(true) });
        } catch (_) {
          return jsonResp({ ok: true, snapshot: await runBridgeSnapshot(true) });
        }
      }
      if (action === 'launch_engine') {
        return jsonResp(await launchDesktopEngine());
      }
      if (action === 'toggle_shutdown') {
        await fetchEngineJson('/api/v1/shutdown/toggle', 'POST', { enabled: !!payload.enabled });
        return jsonResp({ ok: true, snapshot: await getSnapshot(false) });
      }
      if (action === 'cancel_shutdown') {
        await fetchEngineJson('/api/v1/shutdown/cancel', 'POST');
        return jsonResp({ ok: true, snapshot: await getSnapshot(false) });
      }
      if (action === 'snooze_stall') {
        await fetchEngineJson('/api/v1/shutdown/snooze-stall', 'POST');
        return jsonResp({ ok: true, snapshot: await getSnapshot(false) });
      }
      if (action === 'toggle_hud') {
        await fetchEngineJson('/api/v1/config', 'PUT', { mini_hud_enabled: !!payload.enabled });
        return jsonResp({ ok: true, snapshot: await getSnapshot(false) });
      }
      if (action === 'set_language') {
        const lang = String(payload.language || '').toLowerCase().startsWith('en') ? 'en' : 'zh';
        await fetchEngineJson('/api/v1/config', 'PUT', { language: lang });
        return jsonResp({ ok: true, snapshot: await getSnapshot(false) });
      }
      if (action === 'focus_desktop') {
        await fetchEngineJson('/api/v1/window/show', 'POST');
        return jsonResp({ ok: true });
      }
      return jsonResp({ ok: false, error: `Unknown action: ${action}` }, 400);
    } catch (err) {
      return jsonResp({ ok: false, error: err.message, snapshot: await getSnapshot(false) }, 200);
    }
  },
  'POST'
);

app.run();
