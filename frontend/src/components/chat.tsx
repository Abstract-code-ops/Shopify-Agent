'use client'
import React, { useEffect, useRef, useState } from 'react';
import ProductCard, { productId, type Product } from './ProductCard';
import Inspector, { type Turn } from './Inspector';
import FormattedText, { inline, plain, productLink } from './FormattedText';
import { readPhoto } from './photo';

interface SSEEvent {
  type: string;
  content?: string;
  products?: Product[];
  id?: string;
  ms?: number;
  calls?: number;
  input?: number;
  output?: number;
  cost?: number;
  model?: string;
  tool?: string;
  args?: { query?: string; photo_shows?: string; filters?: Record<string, string | null>; limit?: number };
  message?: string;
}

type ChatItem =
  | { kind: 'user'; text: string; photo?: string }
  | { kind: 'assistant'; text: string; turnId: number; products?: Product[]; error?: string; searching?: string };

const EXAMPLES = ['boots', 'loafers', 'necklace'] as const;

const COPY = {
  en: {
    title: 'Product assistant',
    intro: 'Find shoes and jewelry from a photo',
    placeholder: 'What are you looking for?',
    send: 'Send',
    stop: 'Stop',
    newChat: 'New chat',
    inspector: 'Inspector',
    searching: 'Searching',
    addPhoto: 'Add a photo',
    photoTip: 'Best photo: one item, whole and close up. Show a shoe from the side, and jewelry from the front.',
    tryExample: 'No photo ready? Pick one of these.',
    examples: { boots: 'Brown lace-up boots', loafers: 'Woven loafers', necklace: 'Silver necklace' },
    describe: 'Or say what you want',
    removePhoto: 'Remove the photo',
    yourPhoto: 'Your photo',
    findLikeThis: 'Find products like this',
    enlarge: 'Enlarge the photo',
    close: 'Close',
    similar: 'Find similar',
    similarTo: 'Find products similar to',
    badPhoto: 'That file could not be read as a photo. Try a JPEG or PNG.',
    suggestions: ['A thin gold necklace', 'Black running shoes', 'A silver bracelet as a gift'],
    stopped: 'Stopped.',
    unreachable: 'The assistant could not be reached. Please try again in a moment.',
    tooMany: 'Too many messages. Wait a minute, then send again.',
    theme: 'Switch between light and dark',
    lang: 'عربي',
  },
  ar: {
    title: 'مساعد المنتجات',
    intro: 'اعثر على الأحذية والمجوهرات من صورة',
    placeholder: 'عمّ تبحث؟',
    send: 'إرسال',
    stop: 'إيقاف',
    newChat: 'محادثة جديدة',
    inspector: 'الفاحص',
    searching: 'جارٍ البحث',
    addPhoto: 'أضف صورة',
    photoTip: 'أفضل صورة: قطعة واحدة كاملة وعن قرب. صوّر الحذاء من الجانب والمجوهرات من الأمام.',
    tryExample: 'لا توجد لديك صورة؟ اختر واحدة من هذه.',
    examples: { boots: 'حذاء بني برباط', loafers: 'حذاء منسوج', necklace: 'عقد فضي' },
    describe: 'أو صف ما تريده',
    removePhoto: 'أزل الصورة',
    yourPhoto: 'صورتك',
    findLikeThis: 'ابحث عن منتجات تشبه هذه',
    enlarge: 'تكبير الصورة',
    close: 'إغلاق',
    similar: 'منتجات مشابهة',
    similarTo: 'ابحث عن منتجات تشبه',
    badPhoto: 'تعذّرت قراءة الملف كصورة. جرّب JPEG أو PNG.',
    suggestions: ['عقد ذهبي رفيع', 'حذاء جري أسود', 'سوار فضي كهدية'],
    stopped: 'تم الإيقاف.',
    unreachable: 'تعذّر الوصول إلى المساعد. حاول مرة أخرى بعد قليل.',
    tooMany: 'رسائل كثيرة. انتظر دقيقة ثم أعد الإرسال.',
    theme: 'التبديل بين الفاتح والداكن',
    lang: 'English',
  },
} as const;

function newSessionId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/** Light or dark. _document.tsx applies the saved choice before the page is drawn. */
function switchTheme() {
  const { dataset } = document.documentElement;
  const now = dataset.theme || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  dataset.theme = now === 'dark' ? 'light' : 'dark';
  try {
    localStorage.setItem('theme', dataset.theme);
  } catch {} // storage is off: the choice lasts until the page is closed
}

function Camera({ size }: { size: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true">
      <path d="M3.5 8h4l1.6-2.5h5.8L16.5 8h4v11h-17z" />
      <circle cx="12" cy="13" r="3.4" />
    </svg>
  );
}

export default function Chat() {
  const [lang, setLang] = useState<'en' | 'ar'>('en');
  const t = COPY[lang];
  const [items, setItems] = useState<ChatItem[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState('');
  const [photo, setPhoto] = useState('');
  const [photoError, setPhotoError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [showInspector, setShowInspector] = useState(false);
  const sessionIdRef = useRef<string>('');
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stickToBottom = useRef(true);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const spotlightRef = useRef<HTMLDialogElement | null>(null);
  const [spotlight, setSpotlight] = useState('');

  useEffect(() => {
    sessionIdRef.current = newSessionId();
    setShowInspector(window.matchMedia('(min-width: 1024px)').matches);
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el && stickToBottom.current) el.scrollTop = items.length ? el.scrollHeight : 0;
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
    setPhoto('');
    setPhotoError(false);
    sessionIdRef.current = newSessionId();
    inputRef.current?.focus();
  }

  function enlarge(src: string) {
    setSpotlight(src);
    spotlightRef.current?.showModal();
  }

  /** For a product's id or full name: a function that scrolls to its card. */
  function cardLink(nameOrId: string, turnId?: number) {
    const shown = items.flatMap((m) => (m.kind === 'assistant' && m.products) || []);
    const name = nameOrId.toLowerCase();
    const product = shown.find((p) => productId(p) === nameOrId || p.title.toLowerCase() === name);
    if (!product) return undefined;
    return () => {
      const cards = [...document.querySelectorAll<HTMLElement>(`[data-product="${productId(product)}"]`)];
      // The card in the same answer, or else the latest one.
      const card = cards.find((c) => c.dataset.turn === String(turnId)) ?? cards[cards.length - 1];
      const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      card.scrollIntoView({ block: 'center', inline: 'center', behavior: still ? 'auto' : 'smooth' });
      card.querySelector<HTMLElement>('a')?.focus({ preventScroll: true });
      const ring = '0 0 0 4px var(--focus)';
      card.animate([{ boxShadow: ring }, { boxShadow: ring, offset: 0.7 }, { boxShadow: '0 0 0 4px transparent' }], 2200);
    };
  }

  async function addPhoto(files?: FileList | null) {
    if (!files?.length) return;
    try {
      setPhoto(await readPhoto(files[0]));
      setPhotoError(false);
      inputRef.current?.focus();
    } catch {
      setPhotoError(true);
    }
  }

  async function tryExample(name: string) {
    const response = await fetch(`/examples/${name}.jpg`);
    send('', await readPhoto(await response.blob()));
  }

  async function send(prompt: string, picture = photo) {
    const text = prompt.trim() || (picture && t.findLikeThis);
    if (!text || busy) return;

    const turnId = Date.now();
    const started = performance.now();
    stickToBottom.current = true;
    setItems((prev) => [...prev, { kind: 'user', text, photo: picture }, { kind: 'assistant', text: '', turnId }]);
    setTurns((prev) => [...prev, { id: turnId, prompt: plain(text), photo: picture, searches: [], status: 'running' }]);
    setInput('');
    setPhoto('');
    setPhotoError(false);
    setBusy(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: text,
          session_id: sessionIdRef.current,
          photo: picture.split(',')[1],
        }),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        throw new Error(res.status === 429 ? t.tooMany : `HTTP ${res.status}`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let firstToken = true;
      let failure: string | undefined;
      const products: Product[] = [];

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
            case 'photo':
              updateTurn(turnId, { photoMs: ev.ms });
              break;
            case 'usage':
              updateTurn(turnId, { calls: ev.calls, inputTokens: ev.input, outputTokens: ev.output, cost: ev.cost, model: ev.model });
              break;
            case 'tool_call': {
              const search = { id: ev.id, tool: ev.tool || 'tool', at: Math.round(performance.now() - started), ...ev.args };
              setTurns((prev) =>
                prev.map((x) => (x.id === turnId ? { ...x, searches: [...x.searches, search] } : x)),
              );
              break;
            }
            case 'products':
              setTurns((prev) =>
                prev.map((x) =>
                  x.id === turnId
                    ? { ...x, searches: x.searches.map((s) => (s.id === ev.id ? { ...s, ms: ev.ms, found: ev.products?.length ?? 0 } : s)) }
                    : x,
                ),
              );
              if (!ev.products?.length) break;
              // A turn can hold several searches: add to what is already shown.
              for (const p of ev.products) {
                if (!products.some((x) => x.product_gid === p.product_gid)) products.push(p);
              }
              updateAssistant(turnId, () => ({ products: [...products] }));
              updateTurn(turnId, { products: [...products] });
              break;
            case 'error':
              failure = ev.message;
              updateAssistant(turnId, () => ({ error: ev.message }));
              break;
            case 'done':
              updateTurn(turnId, {
                status: failure ? 'error' : 'done',
                error: failure,
                totalMs: Math.round(performance.now() - started),
              });
              break;
          }
        }
      }
    } catch (err) {
      const aborted = (err as Error).name === 'AbortError';
      updateAssistant(turnId, (m) => ({
        error: aborted ? undefined : (err as Error).message === t.tooMany ? t.tooMany : t.unreachable,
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
    <div
      dir={dir}
      lang={lang}
      className={`sa-shell ${busy ? 'is-working' : ''}`}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        addPhoto(e.dataTransfer.files);
      }}
    >
      <header className="sa-topbar">
        <h1 className="sa-brand">
          <span className="sa-orb" aria-hidden="true" />
          {t.title}
        </h1>
        <div className="sa-actions">
          <button type="button" className="sa-btn-quiet" aria-label={t.theme} title={t.theme} onClick={switchTheme}>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <circle cx="12" cy="12" r="8.5" />
              <path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" />
            </svg>
          </button>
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
                  <h2 className="sa-intro">{t.intro}</h2>
                  <p className="sa-tip">{t.photoTip}</p>
                  <div className="sa-start">
                    <button type="button" className="sa-add" onClick={() => fileRef.current?.click()}>
                      <Camera size={30} />
                      {t.addPhoto}
                    </button>
                    {EXAMPLES.map((name) => (
                      <button key={name} type="button" className="sa-example" onClick={() => tryExample(name)}>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img src={`/examples/${name}.jpg`} alt={t.examples[name]} />
                      </button>
                    ))}
                  </div>
                  <p className="sa-tip">{t.tryExample}</p>
                  <p className="sa-or">{t.describe}</p>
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
                      {m.photo && (
                        <button type="button" className="sa-thumb" aria-label={t.enlarge} onClick={() => enlarge(m.photo!)}>
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={m.photo} alt={t.yourPhoto} />
                        </button>
                      )}
                      <p dir="auto">{inline(m.text, cardLink)}</p>
                    </div>
                  ) : (
                    <div key={i} className="sa-assistant">
                      {m.text ? (
                        <FormattedText text={m.text} cardLink={(x) => cardLink(x, m.turnId)} />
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
                            <ProductCard
                              key={p.product_gid || idx}
                              product={p}
                              turnId={m.turnId}
                              similar={t.similar}
                              onSimilar={busy ? undefined : () => send(`${t.similarTo} ${productLink(p.title, productId(p))}`, '')}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  ),
                )
              )}
            </div>
          </div>

          {photoError && <p className="sa-error sa-photo-error" role="alert">{t.badPhoto}</p>}
          {photo && (
            <div className="sa-photo">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <button type="button" className="sa-thumb" aria-label={t.enlarge} onClick={() => enlarge(photo)}>
                <img src={photo} alt={t.yourPhoto} />
              </button>
              <button type="button" className="sa-btn-quiet" onClick={() => setPhoto('')}>
                {t.removePhoto}
              </button>
            </div>
          )}
          <form
            className="sa-composer"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              hidden
              onChange={(e) => {
                addPhoto(e.target.files);
                e.target.value = ''; // so the same photo can be picked again
              }}
            />
            <button
              type="button"
              className="sa-btn-photo"
              aria-label={t.addPhoto}
              title={t.addPhoto}
              onClick={() => fileRef.current?.click()}
            >
              <Camera size={22} />
            </button>
            <textarea
              ref={inputRef}
              aria-label={t.placeholder}
              value={input}
              rows={1}
              maxLength={2000}
              placeholder={photo ? t.findLikeThis : t.placeholder}
              onPaste={(e) => addPhoto(e.clipboardData.files)}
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
              <button type="submit" className="sa-btn-primary" disabled={!input.trim() && !photo}>
                {t.send}
              </button>
            )}
          </form>
          <p className="sa-credit" dir="ltr">
            Demo store. Product data and images: Amazon Berkeley Objects (CC BY 4.0). Prices and stock are made up.{' '}
            <a href="https://github.com/Abstract-code-ops/Shopify-Agent#photo-credits">Example photo credits</a>
          </p>
        </main>

        {/* The browser closes it on Escape; a click anywhere does too. */}
        <dialog ref={spotlightRef} className="sa-spotlight" aria-label={t.yourPhoto} onClick={() => spotlightRef.current?.close()}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {spotlight && <img src={spotlight} alt={t.yourPhoto} />}
          <button type="button" className="sa-btn-quiet">{t.close}</button>
        </dialog>

        {/* A new message starts on its own trace. */}
        {showInspector && <Inspector key={turns.length} turns={turns} sessionId={sessionIdRef.current} onClose={() => setShowInspector(false)} />}
      </div>
    </div>
  );
}
