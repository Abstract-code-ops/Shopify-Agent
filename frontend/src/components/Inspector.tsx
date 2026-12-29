import React from 'react';
import type { Product } from './ProductCard';
import { formatPrice, productId } from './ProductCard';

export interface Search {
  id?: string;
  ms?: number;
  product_id?: string;
  photo_shows?: string;
  tool: string;
  query?: string;
  filters?: Record<string, string | null>;
  limit?: number;
}

export interface Turn {
  id: number;
  prompt: string;
  searches: Search[];
  products?: Product[];
  status: 'running' | 'done' | 'stopped' | 'error';
  photoMs?: number;
  calls?: number;
  inputTokens?: number;
  outputTokens?: number;
  firstTokenMs?: number;
  totalMs?: number;
  error?: string;
}

/** What was searched with: words, the shopper's photo, or one of the products shown. */
function searchedWith(s: Search, turns: Turn[]) {
  if (s.tool === 'search_by_photo') return `the photo, showing ${s.photo_shows}`;
  if (s.tool !== 'search_similar') return s.query ? `“${s.query}”` : '—';
  const id = (s.product_id || '').replace('#', '');
  const product = turns.flatMap((t) => t.products || []).find((p) => productId(p) === id);
  return `the photo of ${product?.title ?? `product ${id}`}`;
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
      </p>

      {turns.length === 0 && (
        <p className="sa-insp-empty">Send a message to see what the agent searched for, which filters it applied and how each result scored.</p>
      )}

      <ol className="sa-insp-turns" reversed>
        {[...turns].reverse().map((turn) => (
          <li key={turn.id} className={`sa-insp-turn status-${turn.status}`}>
            <p className="sa-insp-prompt">{turn.prompt}</p>

            <dl className="sa-insp-timing">
              {turn.photoMs !== undefined && <div><dt>Read photo</dt><dd>{ms(turn.photoMs)}</dd></div>}
              <div><dt>First word</dt><dd>{ms(turn.firstTokenMs)}</dd></div>
              <div><dt>Total</dt><dd>{turn.status === 'running' ? 'running' : ms(turn.totalMs)}</dd></div>
              {turn.calls !== undefined && (
                <div>
                  <dt>Gemini</dt>
                  <dd>
                    {turn.calls} {turn.calls === 1 ? 'call' : 'calls'}, {turn.inputTokens?.toLocaleString('en')} tokens in, {turn.outputTokens?.toLocaleString('en')} out
                  </dd>
                </div>
              )}
            </dl>

            {turn.error && <p className="sa-error">{turn.error}</p>}

            {turn.searches.length === 0 && turn.status !== 'running' && (
              <p className="sa-insp-note">Answered without searching the catalog.</p>
            )}

            {turn.searches.map((s, i) => (
              <div key={i} className="sa-insp-search">
                <p>
                  <span className="sa-insp-k">Query</span>{' '}
                  {searchedWith(s, turns)}
                </p>
                <p>
                  <span className="sa-insp-k">Filters</span>{' '}
                  {s.filters && Object.values(s.filters).some(Boolean) ? (
                    Object.entries(s.filters).filter(([, v]) => v).map(([k, v]) => (
                      <code key={k} className="sa-insp-filter">{k} = {v}</code>
                    ))
                  ) : (
                    'none'
                  )}
                </p>
                <p>
                  <span className="sa-insp-k">Took</span> {ms(s.ms)}
                </p>
              </div>
            ))}

            {turn.products && (
              <>
                {turn.products.some((p) => p.filters_dropped) && (
                  <p className="sa-insp-warn">Some filters could not be applied — these are the closest results.</p>
                )}
                {turn.products.some((p) => p.repeat) && (
                  <p className="sa-insp-note">
                    {turn.products.filter((p) => p.repeat).length} of {turn.products.length} already explained in this chat, so not sent to Gemini in full again.
                  </p>
                )}
                <table className="sa-insp-table">
                  <thead>
                    <tr><th>Product</th><th>Match</th><th>Price</th><th>Data</th></tr>
                  </thead>
                  <tbody>
                    {turn.products.map((p, i) => (
                      <tr key={p.product_gid || i}>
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
