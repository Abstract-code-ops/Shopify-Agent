'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';

interface HistoryItem {
  request_id: string;
  ts?: number;
  message?: string;
  session_id?: string;
  search_query?: string | null;
  filters?: Record<string, string> | null;
  limit?: number;
  product_count?: number;
  titles?: string[];
  scores?: number[];
  filters_dropped?: boolean;
  kept?: number;
  dropped_out_of_stock?: number;
  live_fetch_success?: boolean;
  input_tokens?: number;
  output_tokens?: number;
  requests?: number;
  answer?: string;
  latency_ms?: number;
}

interface HistoryResponse {
  count: number;
  total: number;
  items: HistoryItem[];
}

interface RawRecord {
  ts: number;
  stage: string;
  [key: string]: unknown;
}

function fmtTime(ts?: number): string {
  if (!ts) return '—';
  return new Date(ts * 1000).toLocaleString();
}

function Chip({ label, value }: { label: string; value: unknown }) {
  const text = value === undefined || value === null ? '—' : String(value);
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-gray-700/60 px-2 py-0.5 text-[11px] text-gray-300">
      <span className="text-gray-500">{label}</span>
      <span className="font-medium text-gray-100">{text}</span>
    </span>
  );
}

function StageRow({ rec }: { rec: RawRecord }) {
  const extras = Object.entries(rec).filter(
    ([k]) => !['ts', 'request_id', 'stage'].includes(k)
  );
  return (
    <div className="border-b border-gray-800 py-1.5 text-xs">
      <span className="font-mono text-blue-300">{rec.stage}</span>
      {extras.map(([k, v]) => (
        <span key={k} className="ml-2 text-gray-400">
          <span className="text-gray-500">{k}=</span>
          <span className="text-gray-300">{JSON.stringify(v)}</span>
        </span>
      ))}
    </div>
  );
}

// The backend protects /history with ADMIN_TOKEN when it is set. The token is
// asked for once and kept in this browser's localStorage, never in the bundle.
function adminHeaders(): Record<string, string> {
  if (typeof window === 'undefined') return {};
  let token = '';
  try {
    token = window.localStorage.getItem('adminToken') || '';
    if (!token) {
      token = window.prompt('Admin token (leave empty if the backend has none):') || '';
      if (token) window.localStorage.setItem('adminToken', token);
    }
  } catch {
    /* storage unavailable — send no token */
  }
  return token ? { 'X-Admin-Token': token } : {};
}

export default function Dashboard() {
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [raw, setRaw] = useState<RawRecord[] | null>(null);
  const [rawLoading, setRawLoading] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);

  const load = useCallback(async () => {
    try {
      setLoading(true);
      const res = await fetch('/history?limit=50', { headers: adminHeaders() });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: HistoryResponse = await res.json();
      setItems(data.items);
      setTotal(data.total);
      setError(null);
    } catch (e: any) {
      setError(`Failed to load history: ${e.message}. Is the backend running?`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = setInterval(load, 10000);
    return () => clearInterval(id);
  }, [autoRefresh, load]);

  const toggle = async (requestId: string) => {
    if (expanded === requestId) {
      setExpanded(null);
      setRaw(null);
      return;
    }
    setExpanded(requestId);
    setRawLoading(true);
    setRaw(null);
    try {
      const res = await fetch(`/history/${requestId}`, { headers: adminHeaders() });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setRaw(data.records as RawRecord[]);
    } catch (e: any) {
      setRaw(null);
    } finally {
      setRawLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 p-6">
      <div className="max-w-4xl mx-auto">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold">Agent History</h1>
            <p className="text-sm text-gray-400">
              What the LLM searched, what the vector store returned, and what the model answered.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-gray-400 cursor-pointer">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
                className="accent-blue-500"
              />
              auto-refresh
            </label>
            <button
              onClick={load}
              className="rounded-lg bg-blue-600 hover:bg-blue-500 px-3 py-1.5 text-sm font-medium"
            >
              Refresh
            </button>
            <Link
              href="/"
              className="rounded-lg bg-gray-800 hover:bg-gray-700 px-3 py-1.5 text-sm font-medium"
            >
              ← Chat
            </Link>
          </div>
        </div>

        {error && (
          <div className="mb-4 rounded-lg border border-red-800 bg-red-900/30 px-4 py-2 text-sm text-red-300">
            {error}
          </div>
        )}

        {loading && <p className="text-gray-500 text-sm">Loading…</p>}

        {!loading && items.length === 0 && (
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-8 text-center text-gray-400 text-sm">
            No chat history yet — ask something on the chat page, then come back here.
          </div>
        )}

        <div className="flex flex-col gap-3">
          {items.map((item) => (
            <div
              key={item.request_id}
              className="rounded-lg border border-gray-800 bg-gray-900 overflow-hidden"
            >
              <button
                onClick={() => toggle(item.request_id)}
                className="w-full text-left px-4 py-3 hover:bg-gray-800/60 transition-colors"
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-medium text-sm truncate">
                      {item.message || '(no message)'}
                    </div>
                    <div className="text-[11px] text-gray-500 font-mono mt-0.5">
                      {fmtTime(item.ts)} · {item.request_id}
                    </div>
                  </div>
                  <div className="text-xs text-gray-400 shrink-0">
                    {expanded === item.request_id ? '▾' : '▸'}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5 mt-2">
                  <Chip label="search" value={item.search_query ?? '—'} />
                  <Chip label="filters" value={item.filters ? JSON.stringify(item.filters) : '—'} />
                  <Chip label="products" value={item.product_count ?? '—'} />
                  <Chip label="OOS dropped" value={item.dropped_out_of_stock ?? '—'} />
                  <Chip label="latency" value={item.latency_ms != null ? `${item.latency_ms}ms` : '—'} />
                  <Chip label="tokens" value={item.input_tokens != null ? `${item.input_tokens}→${item.output_tokens}` : '—'} />
                </div>
              </button>

              {expanded === item.request_id && (
                <div className="border-t border-gray-800 px-4 py-3 space-y-3">
                  {item.answer && (
                    <div>
                      <div className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">LLM answer</div>
                      <p className="text-sm text-gray-200 whitespace-pre-wrap">{item.answer}</p>
                    </div>
                  )}

                  {item.titles && item.titles.length > 0 && (
                    <div>
                      <div className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">
                        Products returned ({item.product_count})
                      </div>
                      <ul className="text-xs space-y-0.5">
                        {item.titles.map((t, i) => (
                          <li key={i} className="text-gray-300">
                            <span className="text-gray-500 mr-1.5">
                              {item.scores?.[i] != null ? `${Math.round(item.scores[i] * 100)}%` : '—'}
                            </span>
                            {t}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div>
                    <div className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">
                      Raw trace
                    </div>
                    {rawLoading ? (
                      <p className="text-xs text-gray-500">Loading…</p>
                    ) : raw ? (
                      <div className="max-h-64 overflow-auto rounded bg-gray-950/60 border border-gray-800 px-2">
                        {raw.map((rec, i) => (
                          <StageRow key={i} rec={rec} />
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-gray-500">No raw trace available.</p>
                    )}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>

        {!loading && items.length > 0 && (
          <p className="text-center text-xs text-gray-600 mt-4">
            Showing {items.length} of {total} total requests
          </p>
        )}
      </div>
    </div>
  );
}
