'use client'
import React, { useEffect, useRef, useState } from 'react';
import ProductCard, { type Product } from './ProductCard';
import Inspector, { type Turn } from './Inspector';
import FormattedText from './FormattedText';

// Leave empty to use the Next.js proxy (same origin) — see next.config.ts.
const API_BASE = process.env.NEXT_PUBLIC_CHAT_API_URL || '';

interface SSEEvent {
  type: string;
  content?: string;
  products?: Product[];
  count?: number;
  tool?: string;
  args?: unknown;
  session_id?: string;
  request_id?: string;
}

type ChatItem =
  | { kind: 'user'; text: string }
  | { kind: 'assistant'; text: string; turnId: number; products?: Product[]; error?: string; searching?: string };

const COPY = {
  en: {
    title: 'Product assistant',
    intro: 'Ask about anything in the store — a style, a size, a budget. Prices and stock come live from Shopify.',
    placeholder: 'What are you looking for?',
    send: 'Send',
    stop: 'Stop',
    newChat: 'New chat',
    inspector: 'Inspector',
    searching: 'Searching',
    suggestions: ['Queen-size mattresses under 500', 'What do you have in red?', 'Show me your newest arrivals'],
    stopped: 'Stopped.',
    unreachable: 'The assistant could not be reached. Check that the backend is running on port 8000, then send again.',
    lang: 'عربي',
  },
  ar: {
    title: 'مساعد المنتجات',
    intro: 'اسأل عن أي منتج في المتجر — نمط أو مقاس أو ميزانية. الأسعار والمخزون مباشرة من Shopify.',
    placeholder: 'عمّ تبحث؟',
    send: 'إرسال',
    stop: 'إيقاف',
    newChat: 'محادثة جديدة',
    inspector: 'الفاحص',
    searching: 'جارٍ البحث',
    suggestions: ['مراتب مقاس كوين بأقل من 500', 'ماذا لديكم باللون الأحمر؟', 'اعرض أحدث المنتجات'],
    stopped: 'تم الإيقاف.',
    unreachable: 'تعذّر الوصول إلى المساعد. تأكد من تشغيل الخادم على المنفذ 8000 ثم أعد الإرسال.',
    lang: 'English',
  },
} as const;

function newSessionId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function describeArgs(args: unknown): { query?: string; filters?: Record<string, string>; limit?: number } {
  let parsed: unknown = args;
  if (typeof args === 'string') {
    try {
      parsed = JSON.parse(args);
    } catch {
      return { query: args };
    }
  }
  if (parsed && typeof parsed === 'object') {
    const a = parsed as { query?: string; filters?: Record<string, string>; limit?: number };
    return { query: a.query, filters: a.filters || undefined, limit: a.limit };
  }
  return {};
}

export default function Chat() {
  const [lang, setLang] = useState<'en' | 'ar'>('en');
  const t = COPY[lang];
  const [items, setItems] = useState<ChatItem[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [showInspector, setShowInspector] = useState(true);
  const sessionIdRef = useRef<string>('');
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stickToBottom = useRef(true);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    sessionIdRef.current = newSessionId();
    if (window.matchMedia('(max-width: 1023px)').matches) setShowInspector(false);
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [items]);

  function updateAssistant(turnId: number, patch: (m: Extract<ChatItem, { kind: 'assistant' }>) => Partial<Extract<ChatItem, { kind: 'assistant' }>>) {
    setItems((prev) =>
      prev.map((m) => (m.kind === 'assistant' && m.turnId === turnId ? { ...m, ...patch(m) } : m)),
    );
  }

  function updateTurn(turnId: number, patch: Partial<Turn>) {
    setTurns((prev) => prev.map((x) => (x.id === turnId ? { ...x, ...patch } : x)));
  }

  function resetChat() {
    abortRef.current?.abort();
    setItems([]);
    setTurns([]);
    sessionIdRef.current = newSessionId();
    inputRef.current?.focus();
  }

  async function send(prompt: string) {
    const text = prompt.trim();
    if (!text || busy) return;

    const turnId = Date.now();
    const started = performance.now();
    stickToBottom.current = true;
    setItems((prev) => [...prev, { kind: 'user', text }, { kind: 'assistant', text: '', turnId }]);
    setTurns((prev) => [...prev, { id: turnId, prompt: text, searches: [], status: 'running' }]);
    setInput('');
    setBusy(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const res = await fetch(`${API_BASE}/chat/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, session_id: sessionIdRef.current }),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        let detail = `HTTP ${res.status}`;
        try {
          detail = (await res.json()).error || detail;
        } catch {
          /* not JSON */
        }
        throw new Error(detail);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let firstToken = true;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split('\n\n');
        buffer = chunks.pop() || '';

        for (const chunk of chunks) {
          if (!chunk.startsWith('data: ')) continue;
          let ev: SSEEvent;
          try {
            ev = JSON.parse(chunk.slice(6));
          } catch {
            continue;
          }
          switch (ev.type) {
            case 'text':
              if (firstToken) {
                firstToken = false;
                updateTurn(turnId, { firstTokenMs: Math.round(performance.now() - started) });
              }
              updateAssistant(turnId, (m) => ({ text: m.text + (ev.content || ''), searching: undefined }));
              break;
            case 'tool_call': {
              const a = describeArgs(ev.args);
              setTurns((prev) =>
                prev.map((x) => (x.id === turnId ? { ...x, searches: [...x.searches, { tool: ev.tool || 'tool', ...a }] } : x)),
              );
              break;
            }
            case 'products':
              if (ev.products?.length) {
                const products = ev.products;
                updateAssistant(turnId, () => ({ products }));
                updateTurn(turnId, { products });
              }
              break;
            case 'done':
              updateTurn(turnId, {
                status: 'done',
                totalMs: Math.round(performance.now() - started),
                requestId: ev.request_id,
              });
              break;
          }
        }
      }
      updateTurn(turnId, { status: 'done' });
    } catch (err) {
      const aborted = (err as Error).name === 'AbortError';
      updateAssistant(turnId, (m) => ({
        error: aborted ? undefined : t.unreachable,
        text: aborted && !m.text ? t.stopped : m.text,
      }));
      updateTurn(turnId, {
        status: aborted ? 'stopped' : 'error',
        error: aborted ? undefined : (err as Error).message,
        totalMs: Math.round(performance.now() - started),
      });
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  const dir = lang === 'ar' ? 'rtl' : 'ltr';

  return (
    <div dir={dir} lang={lang} className="sa-shell">
      <header className="sa-topbar">
        <h1 className="sa-brand">{t.title}</h1>
        <div className="sa-actions">
          <button type="button" className="sa-btn-quiet" onClick={() => setLang(lang === 'en' ? 'ar' : 'en')}>
            {t.lang}
          </button>
          <button type="button" className="sa-btn-quiet" onClick={resetChat} disabled={items.length === 0}>
            {t.newChat}
          </button>
          <button
            type="button"
            className="sa-btn-quiet"
            aria-pressed={showInspector}
            onClick={() => setShowInspector((v) => !v)}
          >
            {t.inspector}
          </button>
        </div>
      </header>

      <div className={`sa-body ${showInspector ? 'with-inspector' : ''}`}>
        <main className="sa-main">
          <div
            ref={scrollRef}
            className="sa-scroll"
            onScroll={(e) => {
              const el = e.currentTarget;
              stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
            }}
          >
            <div className="sa-column">
              {items.length === 0 ? (
                <section className="sa-empty">
                  <p className="sa-intro">{t.intro}</p>
                  <div className="sa-suggestions">
                    {t.suggestions.map((s) => (
                      <button key={s} type="button" className="sa-chip" onClick={() => send(s)}>
                        {s}
                      </button>
                    ))}
                  </div>
                </section>
              ) : (
                items.map((m, i) =>
                  m.kind === 'user' ? (
                    <div key={i} className="sa-user">
                      <p dir="auto">{m.text}</p>
                    </div>
                  ) : (
                    <div key={i} className="sa-assistant">
                      {m.text ? (
                        <FormattedText text={m.text} />
                      ) : !m.error && busy && i === items.length - 1 ? (
                        <p className="sa-pending" aria-live="polite">
                          <span className="sa-dot" />
                          {turns.find((x) => x.id === m.turnId)?.searches.length ? t.searching : '…'}
                        </p>
                      ) : null}
                      {m.error && <p className="sa-error" role="alert">{m.error}</p>}
                      {m.products && (
                        <div className="sa-shelf" role="list">
                          {m.products.map((p, idx) => (
                            <ProductCard key={p.variant_gid || p.gid || idx} product={p} />
                          ))}
                        </div>
                      )}
                    </div>
                  ),
                )
              )}
            </div>
          </div>

          <form
            className="sa-composer"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            <textarea
              ref={inputRef}
              aria-label={t.placeholder}
              value={input}
              rows={1}
              maxLength={2000}
              placeholder={t.placeholder}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  send(input);
                }
              }}
            />
            {busy ? (
              <button type="button" className="sa-btn-primary" onClick={() => abortRef.current?.abort()}>
                {t.stop}
              </button>
            ) : (
              <button type="submit" className="sa-btn-primary" disabled={!input.trim()}>
                {t.send}
              </button>
            )}
          </form>
        </main>

        {showInspector && <Inspector turns={turns} sessionId={sessionIdRef.current} onClose={() => setShowInspector(false)} />}
      </div>
    </div>
  );
}
