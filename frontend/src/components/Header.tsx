import React, { useEffect, useState } from 'react';

export type Lang = 'en' | 'ar';

const COPY = {
  en: { assistant: 'Assistant', shop: 'Shop', theme: 'Switch between light and dark', other: 'عربي' },
  ar: { assistant: 'المساعد', shop: 'المتجر', theme: 'التبديل بين الفاتح والداكن', other: 'English' },
} as const;

/** The shopper's language, the same on every page and on the next visit. */
export function useLang(): [Lang, () => void] {
  const [lang, setLang] = useState<Lang>('en');
  useEffect(() => {
    if (saved('lang') === 'ar') setLang('ar');
  }, []);
  function switchLang() {
    const next = lang === 'en' ? 'ar' : 'en';
    save('lang', next);
    setLang(next);
  }
  return [lang, switchLang];
}

// Storage can be switched off in the browser: then a choice lasts until the page is closed.
function saved(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function save(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

/** Light or dark. _document.tsx applies the saved choice before the page is drawn. */
function switchTheme() {
  const { dataset } = document.documentElement;
  const now = dataset.theme || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  dataset.theme = now === 'dark' ? 'light' : 'dark';
  save('theme', dataset.theme);
}

export default function Header({
  page,
  lang,
  onLang,
  children,
}: {
  page: 'assistant' | 'shop';
  lang: Lang;
  onLang: () => void;
  children?: React.ReactNode;
}) {
  const t = COPY[lang];
  return (
    <header className="sa-topbar">
      <nav className="sa-nav">
        <span className="sa-orb" aria-hidden="true" />
        <a href="/" aria-current={page === 'assistant' ? 'page' : undefined}>{t.assistant}</a>
        <a href="/shop" aria-current={page === 'shop' ? 'page' : undefined}>{t.shop}</a>
      </nav>
      <div className="sa-actions">
        <button type="button" className="sa-btn-quiet" aria-label={t.theme} title={t.theme} onClick={switchTheme}>
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <circle cx="12" cy="12" r="8.5" />
            <path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" />
          </svg>
        </button>
        <button type="button" className="sa-btn-quiet" onClick={onLang}>{t.other}</button>
        {children}
      </div>
    </header>
  );
}

export function Credit() {
  return (
    <p className="sa-credit" dir="ltr">
      Demo store, nothing is sold. Product data and images: Amazon Berkeley Objects (CC BY 4.0) and Livostyle (MIT). Prices and stock are made up.{' '}
      <a href="https://github.com/Abstract-code-ops/Shopify-Agent#photo-credits">Example photo credits</a>
    </p>
  );
}
