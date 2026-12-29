import React, { useEffect, useState } from 'react';
import type { Product } from './ProductCard';
import { formatPrice, productId } from './ProductCard';

export interface Search {
  id?: string;
  at: number; // ms since the message was sent
  ms?: number;
  found?: number;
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
  photo?: string;
  searches: Search[];
  products?: Product[];
  status: 'running' | 'done' | 'stopped' | 'error';
  photoMs?: number;
  calls?: number;
  inputTokens?: number;
  outputTokens?: number;
  cost?: number;
  model?: string;
  firstTokenMs?: number;
  totalMs?: number;
  error?: string;
}

// From docs/setup/03-evals.md: 713 photos of catalog products that the app had not seen.
const PHOTO_TEST = [
  { model: 'Fashion SigLIP, in use', first: 75 },
  { model: 'SigLIP 2', first: 67 },
  { model: 'CLIP', first: 34 },
];

/** What was searched with: words, the shopper's photo, or one of the products shown. */
function searchedWith(s: Search, turns: Turn[]) {
  if (s.tool === 'search_by_photo') return `Compared the photo, showing ${s.photo_shows}`;
  if (s.tool !== 'search_similar') return s.query ? `Searched “${s.query}”` : 'Searched the catalog';
  const id = (s.product_id || '').replace('#', '');
  const product = turns.flatMap((t) => t.products || []).find((p) => productId(p) === id);
  return `Compared the photo of ${product?.title ?? `product ${id}`}`;
}

function ms(v?: number) {
  return v === undefined ? '—' : v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(1)} s`;
}

const count = (n: number) => n.toLocaleString('en');
const sum = (turns: Turn[], key: 'inputTokens' | 'outputTokens' | 'cost') => turns.reduce((n, t) => n + (t[key] ?? 0), 0);

function Panel({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="sa-panel">
      <header>
        <h3>{title}</h3>
        {aside && <span>{aside}</span>}
      </header>
      {children}
    </section>
  );
}

function Meter({ value }: { value: number }) {
  return <span className="sa-meter" aria-hidden="true"><span style={{ width: `${Math.min(100, Math.max(0, value))}%` }} /></span>;
}

/** Before the first message: what the agent works with. */
function Catalog() {
  const [products, setProducts] = useState<number>();
  useEffect(() => {
    fetch('/health').then((r) => r.json()).then((h) => setProducts(h.products)).catch(() => {});
  }, []);
  return (
    <>
      <Panel title="Catalog">
        <p className="sa-figure">{products === undefined ? '—' : count(products)}</p>
        <p className="sa-dim">products to search by words or photo. Price and stock are read from Shopify for each search.</p>
      </Panel>
      <Panel title="Photo search test">
        <p className="sa-dim">How often the exact product came first, on 713 photos the app had not seen.</p>
        <dl className="sa-test">
          {PHOTO_TEST.map(({ model, first }) => (
            <div key={model}>
              <dt>{model}</dt>
              <dd>{first}%</dd>
              <Meter value={first} />
            </div>
          ))}
        </dl>
      </Panel>
      <Panel title="Trace">
        <p className="sa-dim">Send a message to follow what the agent does: each search, its filters, how well the results match, the time and the cost.</p>
      </Panel>
    </>
  );
}

/** One bar per message. Clicking a bar shows that message's trace. */
function Usage({ turns, turn, onPick }: { turns: Turn[]; turn: Turn; onPick: (id: number) => void }) {
  const recent = turns.slice(-12);
  const slowest = Math.max(1, ...recent.map((t) => t.totalMs ?? 0));
  const cost = sum(turns, 'cost');
  return (
    <Panel title="Usage" aside="response time by message">
      <div className="sa-bars" role="group" aria-label="Response time of each message">
        {recent.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={t === turn}
            aria-label={`${t.prompt}, ${ms(t.totalMs)}`}
            title={t.prompt}
            className={`status-${t.status}`}
            onClick={() => onPick(t.id)}
          >
            <span>{t.totalMs === undefined ? '' : ms(t.totalMs)}</span>
            <i style={{ height: `${t.totalMs === undefined ? 40 : Math.max(6, (t.totalMs / slowest) * 100)}%` }} />
          </button>
        ))}
      </div>
      <dl className="sa-stats">
        <div><dt>Tokens in</dt><dd>{count(sum(turns, 'inputTokens'))}</dd></div>
        <div><dt>Tokens out</dt><dd>{count(sum(turns, 'outputTokens'))}</dd></div>
        <div><dt>Cost</dt><dd>{cost ? `$${cost.toFixed(4)}` : '—'}</dd></div>
      </dl>
    </Panel>
  );
}

function Step({ at, tone, title, children }: { at?: number; tone?: string; title: React.ReactNode; children?: React.ReactNode }) {
  return (
    <li className={tone}>
      <time>{at === undefined ? '' : `${(at / 1000).toFixed(1)} s`}</time>
      <div>
        <p>{title}</p>
        {children}
      </div>
    </li>
  );
}

function Trace({ turn, turns }: { turn: Turn; turns: Turn[] }) {
  const steps = [
    ...turn.searches.map((s) => ({ at: s.at, search: s })),
    ...(turn.firstTokenMs === undefined ? [] : [{ at: turn.firstTokenMs, search: undefined }]),
  ].sort((a, b) => a.at - b.at);
  const products = turn.products ?? [];
  const repeats = products.filter((p) => p.repeat).length;
  return (
    <Panel title="Trace" aside={turn.model}>
      <ol className="sa-trace">
        <Step at={0} title={turn.prompt} tone="is-start" />
        {turn.photoMs !== undefined && (
          <Step title="Read the photo"><p className="sa-dim">Fashion SigLIP, {ms(turn.photoMs)}</p></Step>
        )}
        {steps.map(({ at, search: s }, i) =>
          s ? (
            <Step key={i} at={at} title={searchedWith(s, turns)}>
              {Object.entries(s.filters ?? {}).filter(([, v]) => v).map(([k, v]) => (
                <span key={k} className="sa-filter">{k}: {v}</span>
              ))}
              {s.found !== undefined && (
                <p className="sa-dim">{s.found} {s.found === 1 ? 'product' : 'products'} in {ms(s.ms)}</p>
              )}
              {s === turn.searches[turn.searches.length - 1] && (
                <>
                  {products.some((p) => p.filters_dropped) && (
                    <p className="stale">Some filters matched nothing, so these are the closest products.</p>
                  )}
                  {repeats > 0 && (
                    <p className="sa-dim">{repeats} of {products.length} already read in this chat, so only price and stock were sent.</p>
                  )}
                </>
              )}
            </Step>
          ) : (
            <Step key={i} at={at} title="Began the answer" />
          ),
        )}
        {turn.status === 'running' && <Step tone="is-running" title="Working" />}
        {turn.status === 'done' && (
          <Step at={turn.totalMs} title={turn.searches.length ? 'Finished' : 'Finished without searching the catalog'}>
            {turn.calls !== undefined && (
              <p className="sa-dim">
                {turn.calls} Gemini {turn.calls === 1 ? 'call' : 'calls'}, {count(turn.inputTokens ?? 0)} tokens in, {count(turn.outputTokens ?? 0)} out
                {turn.cost ? `, $${turn.cost.toFixed(4)}` : ''}
              </p>
            )}
          </Step>
        )}
        {turn.status === 'stopped' && <Step at={turn.totalMs} tone="is-warning" title="Stopped by you" />}
        {turn.status === 'error' && <Step at={turn.totalMs} tone="is-error" title={turn.error ?? 'Failed'} />}
      </ol>
    </Panel>
  );
}

function Matches({ products }: { products: Product[] }) {
  return (
    <Panel title="Matches" aside="score, 0 to 1">
      <ol className="sa-matches">
        {products.map((p, i) => (
          <li key={p.product_gid || i}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {p.image_url ? <img src={p.image_url} alt="" loading="lazy" /> : <span />}
            <div>
              <p>{p.title}</p>
              <Meter value={(p.score ?? 0) * 100} />
              <p className="sa-dim">
                {formatPrice(p.price) ?? 'No price'}, <span className={p.price_is_stale ? 'stale' : 'live'}>{p.price_is_stale ? 'from the last sync' : 'live'}</span>
              </p>
            </div>
            <strong>{p.score?.toFixed(2) ?? '—'}</strong>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

/** The photo and products that this chat has covered so far. */
function Memory({ turns }: { turns: Turn[] }) {
  const photo = turns.findLast((t) => t.photo)?.photo;
  const seen = new Map(turns.flatMap((t) => t.products ?? []).map((p) => [productId(p), p]));
  if (!photo && !seen.size) return null;
  return (
    <Panel title="This chat so far" aside={`${seen.size} ${seen.size === 1 ? 'product' : 'products'}`}>
      <div className="sa-memory">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {photo && <img src={photo} alt="Your latest photo" title="Your latest photo" className="is-photo" />}
        {[...seen.values()].map((p) => (
          // eslint-disable-next-line @next/next/no-img-element
          p.image_url && <img key={productId(p)} src={p.image_url} alt={p.title} title={p.title} loading="lazy" />
        ))}
      </div>
    </Panel>
  );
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
  const [picked, setPicked] = useState<number>();
  const turn = turns.find((t) => t.id === picked) ?? turns[turns.length - 1];
  return (
    <aside className="sa-inspector" aria-label="Inspector" dir="ltr">
      <div className="sa-insp-head">
        <h2>Inspector</h2>
        <span>Session {sessionId.slice(0, 8)}</span>
        <button type="button" className="sa-btn-quiet" onClick={onClose} aria-label="Close inspector">
          Close
        </button>
      </div>
      {turn ? (
        <>
          <Usage turns={turns} turn={turn} onPick={setPicked} />
          <Trace turn={turn} turns={turns} />
          {turn.products && <Matches products={turn.products} />}
          <Memory turns={turns} />
        </>
      ) : (
        <Catalog />
      )}
    </aside>
  );
}
