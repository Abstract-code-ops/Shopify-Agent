import Head from 'next/head';
import { useRouter } from 'next/router';
import { useEffect, useState } from 'react';
import Header, { Credit, useLang } from '@/components/Header';
import ProductCard, { type Product } from '@/components/ProductCard';

interface Listing {
  products: Product[];
  after: string | null;
  total: number;
  filters: Record<string, { value: string; count: number }[]>;
}

const COPY = {
  en: {
    title: 'Shop',
    all: 'All',
    fields: { product_type: 'Type', color: 'Color', size: 'Size', vendor: 'Brand' },
    any: 'Any',
    count: (n: number) => (n === 1 ? '1 product' : `${n.toLocaleString('en')} products`),
    clear: 'Clear filters',
    more: 'Show more',
    none: 'Nothing in stock matches all of these.',
    failed: 'The products could not be loaded. Try again in a moment.',
  },
  ar: {
    title: 'المتجر',
    all: 'الكل',
    fields: { product_type: 'النوع', color: 'اللون', size: 'المقاس', vendor: 'العلامة' },
    any: 'أي',
    count: (n: number) => `${n.toLocaleString('en')} منتج`,
    clear: 'إزالة التصفية',
    more: 'عرض المزيد',
    none: 'لا يتوفر حاليًا ما يطابق كل هذه الخيارات.',
    failed: 'تعذّر تحميل المنتجات. حاول مرة أخرى بعد قليل.',
  },
} as const;

/** The filters are in the address, so a selection can be shared and "back" works. */
export default function Shop() {
  const [lang, switchLang] = useLang();
  const t = COPY[lang];
  const router = useRouter();
  const chosen = router.query as Record<string, string>;
  const query = new URLSearchParams(chosen).toString();
  const [listing, setListing] = useState<Listing>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!router.isReady) return;
    let current = true; // a slow answer to an earlier choice must not replace a newer one
    load(query)
      .then((page) => current && setListing(page))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [router.isReady, query]);

  function load(params: string): Promise<Listing> {
    setFailed(false);
    return fetch(`/api/products?${params}`).then((r) => (r.ok ? r.json() : Promise.reject()));
  }

  function choose(field: string, value: string) {
    const { [field]: _, ...others } = chosen;
    router.push({ pathname: '/shop', query: value ? { ...others, [field]: value } : others }, undefined, { scroll: false });
  }

  async function more() {
    const page = await load(`${query}&after=${listing!.after}`).catch(() => setFailed(true));
    if (page) setListing({ ...page, products: [...listing!.products, ...page.products] });
  }

  // Every product with the chosen size can be sold out, which only the live stock tells.
  const empty = listing && !listing.products.length && !listing.after;

  return (
    <div className="sa-shell is-page" dir={lang === 'ar' ? 'rtl' : 'ltr'} lang={lang}>
      <Head>
        <title>Shop</title>
      </Head>
      <Header page="shop" lang={lang} onLang={switchLang} />
      <main className="sa-wide">
        <h1 className="sa-intro">{t.title}</h1>
        <div className="sa-suggestions">
          {['', ...(listing?.filters.tags ?? []).map((tag) => tag.value)].map((tag) => (
            <button key={tag} type="button" className="sa-chip" aria-pressed={(chosen.tags ?? '') === tag} onClick={() => choose('tags', tag)}>
              {tag || t.all}
            </button>
          ))}
        </div>
        <div className="sa-filters">
          {Object.entries(t.fields).map(([field, name]) => (
            <label key={field}>
              {name}
              <select value={chosen[field] ?? ''} onChange={(e) => choose(field, e.target.value)}>
                <option value="">{t.any}</option>
                {[...(listing?.filters[field] ?? [])]
                  .sort((a, b) => a.value.localeCompare(b.value, 'en', { numeric: true }))
                  .map(({ value, count }) => (
                    <option key={value} value={value}>{`${value} (${count})`}</option>
                  ))}
              </select>
            </label>
          ))}
        </div>
        <p className="sa-dim" role="status">
          {listing && (empty ? t.none : t.count(listing.total))}
          {query && (
            <button type="button" className="sa-btn-quiet" onClick={() => router.push('/shop', undefined, { scroll: false })}>
              {t.clear}
            </button>
          )}
        </p>
        {failed && <p className="sa-error" role="alert">{t.failed}</p>}
        <div className="sa-grid" role="list">
          {listing?.products.map((p) => <ProductCard key={p.product_gid} product={p} lang={lang} />)}
        </div>
        {listing?.after && (
          <button type="button" className="sa-more" onClick={more}>{t.more}</button>
        )}
      </main>
      <Credit />
    </div>
  );
}
