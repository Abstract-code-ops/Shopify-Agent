import React from 'react';
import Link from 'next/link';
import type { Product } from './ProductCard';
import { formatPrice } from './ProductCard';

export interface Search {
  tool: string;
  query?: string;
  filters?: Record<string, string>;
  limit?: number;
}

export interface Turn {
  id: number;
  prompt: string;
  searches: Search[];
  products?: Product[];
  status: 'running' | 'done' | 'stopped' | 'error';
  firstTokenMs?: number;
  totalMs?: number;
  requestId?: string;
  error?: string;
}

function ms(v?: number) {
  return v === undefined ? '—' : v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(1)} s`;
}

export default function Inspector({
  turns,
  sessionId,
  onClose,
}: {
  turns: Turn[];
  sessionId: string;
  onClose: () => void;
}) {
  return (
    <aside className="sa-inspector" aria-label="Inspector" dir="ltr">
      <div className="sa-insp-head">
        <h2>Inspector</h2>
        <button type="button" className="sa-btn-quiet" onClick={onClose} aria-label="Close inspector">
          Close
        </button>
      </div>
      <p className="sa-insp-session">
        Session <code>{sessionId.slice(0, 8)}</code>
        <Link href="/dashboard">All traces</Link>
      </p>

      {turns.length === 0 && (
        <p className="sa-insp-empty">Send a message to see what the agent searched for, which filters it applied and how each result scored.</p>
      )}

      <ol className="sa-insp-turns" reversed>
        {[...turns].reverse().map((turn) => (
          <li key={turn.id} className={`sa-insp-turn status-${turn.status}`}>
            <p className="sa-insp-prompt">{turn.prompt}</p>

            <dl className="sa-insp-timing">
              <div><dt>First word</dt><dd>{ms(turn.firstTokenMs)}</dd></div>
              <div><dt>Total</dt><dd>{turn.status === 'running' ? 'running' : ms(turn.totalMs)}</dd></div>
              {turn.requestId && <div><dt>Request</dt><dd><code>{turn.requestId}</code></dd></div>}
            </dl>

            {turn.error && <p className="sa-error">{turn.error}</p>}

            {turn.searches.length === 0 && turn.status !== 'running' && (
              <p className="sa-insp-note">Answered without searching the catalog.</p>
            )}

            {turn.searches.map((s, i) => (
              <div key={i} className="sa-insp-search">
                <p>
                  <span className="sa-insp-k">Query</span> {s.query ? `“${s.query}”` : '—'}
                </p>
                <p>
                  <span className="sa-insp-k">Filters</span>{' '}
                  {s.filters && Object.keys(s.filters).length ? (
                    Object.entries(s.filters).map(([k, v]) => (
                      <code key={k} className="sa-insp-filter">{k} = {v}</code>
                    ))
                  ) : (
                    'none'
                  )}
                </p>
              </div>
            ))}

            {turn.products && (
              <>
                {turn.products.some((p) => p.filters_dropped) && (
                  <p className="sa-insp-warn">Filters matched nothing — these are unfiltered, similar results.</p>
                )}
                <table className="sa-insp-table">
                  <thead>
                    <tr><th>Product</th><th>Match</th><th>Price</th><th>Data</th></tr>
                  </thead>
                  <tbody>
                    {turn.products.map((p, i) => (
                      <tr key={p.variant_gid || p.gid || i}>
                        <td>{p.title}</td>
                        <td className="num">{p.score !== undefined ? p.score.toFixed(3) : '—'}</td>
                        <td className="num">{formatPrice(p.price) ?? '—'}</td>
                        <td className={p.price_is_stale ? 'stale' : 'live'}>{p.price_is_stale ? 'stale' : 'live'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </li>
        ))}
      </ol>
    </aside>
  );
}
