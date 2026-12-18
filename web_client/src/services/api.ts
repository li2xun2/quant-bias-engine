import type {
  AiBriefResponse,
  BiasConfigMap,
  CandlesResponse,
  ConnectionSettings,
  HistoryResponse,
  LivePortfolioResponse,
  PairBiasConfig,
  PriceAlertRule,
  RankerResponse,
  Timeframe,
  WavesMap,
} from '@/types';
import { demoStore } from './demoData';

const STORAGE_KEY = 'qbc_web_settings_v1';

export function loadConnectionSettings(): ConnectionSettings {
  const params = new URLSearchParams(window.location.search);
  const queryDemo = params.get('demo');
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? (JSON.parse(raw) as Partial<ConnectionSettings>) : {};
    return {
      apiBase: typeof parsed.apiBase === 'string' ? parsed.apiBase : '',
      token:
        typeof parsed.token === 'string' && parsed.token.length > 0
          ? parsed.token
          : localStorage.getItem('bias_panel_token') || 'ChangeMe123!',
      demoMode: queryDemo === '1' ? true : queryDemo === '0' ? false : Boolean(parsed.demoMode),
    };
  } catch {
    return {
      apiBase: '',
      token: 'ChangeMe123!',
      demoMode: queryDemo === '1',
    };
  }
}

export function saveConnectionSettings(settings: ConnectionSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
    localStorage.setItem('bias_panel_token', settings.token);
  } catch {
    // ignore quota errors
  }
}

function buildUrl(base: string, path: string): string {
  const trimmed = base.trim().replace(/\/+$/, '');
  return trimmed ? `${trimmed}${path}` : path;
}

async function requestJson<T>(
  settings: ConnectionSettings,
  path: string,
  options?: { method?: 'GET' | 'POST'; body?: unknown; timeoutMs?: number },
): Promise<{ data: T; latencyMs: number }> {
  const t0 = performance.now();
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), options?.timeoutMs ?? 12000);
  try {
    const res = await fetch(buildUrl(settings.apiBase, path), {
      method: options?.method ?? 'GET',
      headers: {
        'X-Token': settings.token,
        ...(options?.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: options?.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });
    const latencyMs = Math.max(1, Math.round(performance.now() - t0));
    if (res.status === 401) {
      throw new Error('AUTH_401');
    }
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const errObj = (await res.json()) as { error?: string };
        if (errObj.error) msg = errObj.error;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    const data = (await res.json()) as T;
    return { data, latencyMs };
  } finally {
    window.clearTimeout(timer);
  }
}

export async function fetchPortfolio(
  settings: ConnectionSettings,
): Promise<{ data: LivePortfolioResponse; latencyMs: number }> {
  if (settings.demoMode) {
    return { data: demoStore.getPortfolio(), latencyMs: 12 };
  }
  return requestJson<LivePortfolioResponse>(settings, '/api/live_portfolio');
}

export async function fetchBias(settings: ConnectionSettings): Promise<BiasConfigMap> {
  if (settings.demoMode) {
    return { ...demoStore.bias };
  }
  const { data } = await requestJson<BiasConfigMap>(settings, '/api/bias');
  return data;
}

export async function saveGlobalCap(
  settings: ConnectionSettings,
  maxTotalLayers: number,
): Promise<BiasConfigMap> {
  if (settings.demoMode) {
    return demoStore.updateGlobalCap(maxTotalLayers);
  }
  const { data } = await requestJson<{ ok: boolean; data: BiasConfigMap }>(settings, '/api/bias', {
    method: 'POST',
    body: { _global: true, max_total_layers: maxTotalLayers },
  });
  return data.data;
}

export async function savePairBias(
  settings: ConnectionSettings,
  pair: string,
  config: PairBiasConfig,
): Promise<BiasConfigMap> {
  if (settings.demoMode) {
    return demoStore.updatePairBias(pair, config);
  }
  const { data } = await requestJson<{ ok: boolean; data: BiasConfigMap }>(settings, '/api/bias', {
    method: 'POST',
    body: {
      pair,
      bias: config.bias,
      mode: config.mode,
      initial_layers: config.initial_layers,
      add_layers: config.add_layers,
      max_layers: config.max_layers,
      manual_sl: config.manual_sl ?? '',
      note: config.note ?? '',
    },
  });
  return data.data;
}

export async function fetchWaves(settings: ConnectionSettings, force = false): Promise<WavesMap> {
  if (settings.demoMode) {
    return { ...demoStore.waves };
  }
  const { data } = await requestJson<WavesMap>(settings, `/api/waves${force ? '?force=1' : ''}`, {
    timeoutMs: 20000,
  });
  return data;
}

export async function fetchCandles(
  settings: ConnectionSettings,
  pair: string,
  timeframe: Timeframe,
  limit = 200,
): Promise<CandlesResponse> {
  if (settings.demoMode) {
    return demoStore.getCandles(pair, timeframe, Math.min(limit, 180));
  }
  const q = new URLSearchParams({ pair, timeframe, limit: String(limit) });
  const { data } = await requestJson<CandlesResponse>(settings, `/api/candles?${q.toString()}`, {
    timeoutMs: 15000,
  });
  return data;
}

export async function fetchHistory(settings: ConnectionSettings): Promise<HistoryResponse> {
  if (settings.demoMode) {
    return demoStore.getHistory();
  }
  const { data } = await requestJson<HistoryResponse>(settings, '/api/history');
  return data;
}

export async function fetchAiBrief(
  settings: ConnectionSettings,
  force = false,
): Promise<AiBriefResponse> {
  if (settings.demoMode) {
    return demoStore.getAiBrief();
  }
  const { data } = await requestJson<AiBriefResponse>(
    settings,
    `/api/ai_brief${force ? '?force=1' : ''}`,
    { timeoutMs: 45000 },
  );
  return data;
}

export async function fetchAlerts(settings: ConnectionSettings): Promise<PriceAlertRule[]> {
  if (settings.demoMode) {
    return [...demoStore.alerts];
  }
  const { data } = await requestJson<PriceAlertRule[]>(settings, '/api/alerts');
  return Array.isArray(data) ? data : [];
}

export async function saveAlerts(
  settings: ConnectionSettings,
  rules: PriceAlertRule[],
): Promise<PriceAlertRule[]> {
  if (settings.demoMode) {
    return demoStore.saveAlerts(rules);
  }
  const { data } = await requestJson<{ ok: boolean; rules: PriceAlertRule[] }>(
    settings,
    '/api/alerts',
    {
      method: 'POST',
      body: rules,
    },
  );
  return data.rules ?? rules;
}

export async function sendTestAlertEmail(
  settings: ConnectionSettings,
): Promise<{ ok: boolean; error?: string }> {
  if (settings.demoMode) {
    return { ok: true };
  }
  const { data } = await requestJson<{ ok: boolean; error?: string }>(
    settings,
    '/api/alerts/test',
    { method: 'POST', body: {}, timeoutMs: 20000 },
  );
  return data;
}

export async function forceExitTrade(
  settings: ConnectionSettings,
  tradeId: number,
): Promise<{ ok: boolean; error?: string }> {
  if (settings.demoMode) {
    return demoStore.forceExit(tradeId);
  }
  const { data } = await requestJson<{ ok: boolean; error?: string }>(settings, '/api/forceexit', {
    method: 'POST',
    body: { tradeid: tradeId },
    timeoutMs: 20000,
  });
  return data;
}


export async function fetchRanker(
  settings: ConnectionSettings,
  force = false,
): Promise<RankerResponse> {
  if (settings.demoMode) {
    return { ok: true, items: [] };
  }
  const suffix = force ? '?force=1' : '';
  const { data } = await requestJson<RankerResponse>(settings, `/api/ranker${suffix}`, {
    timeoutMs: 20000,
  });
  return data;
}
