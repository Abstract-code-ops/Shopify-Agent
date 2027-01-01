import React from 'react';
import type { Lang } from './Header';

export interface Product {
  title: string;
  product_gid?: string;
  vendor?: string;
  price?: string;
  compare_at_price?: string;
  inventory_quantity?: number;
  image_url?: string;
  score?: number;
  options?: Record<string, string[]>;
  price_is_stale?: boolean;
  filters_dropped?: boolean;
  repeat?: boolean;
}

/** The number at the end of gid://shopify/Product/123, used in links. */
export function productId(p: Product): string {
  return (p.product_gid || '').split('/').pop() || '';
}

// The store's currency.
const PRICE = new Intl.NumberFormat('en', { style: 'currency', currency: 'AED' });

export function formatPrice(value?: string | null): string | null {
  return value ? PRICE.format(Number(value)) : null;
}

const COPY = {
  en: {
    inStock: 'In stock',
    left: (n: number) => `Only ${n} left`,
    unsure: 'Price and stock not confirmed',
    sizes: (n: number, first: string, last: string) => `${n} sizes, ${first} to ${last}`,
  },
  ar: {
    inStock: 'متوفر',
    left: (n: number) => `بقي ${n} فقط`,
    unsure: 'السعر والمخزون غير مؤكدين',
    sizes: (n: number, first: string, last: string) => `${n} مقاسات، من ${first} إلى ${last}`,
  },
} as const;

/** Untracked items report 0 but are still for sale: only products in stock get here. */
export function Stock({ quantity, stale, lang }: { quantity?: number; stale?: boolean; lang: Lang }) {
  const t = COPY[lang];
  if (stale) return <p className="sa-stock tone-unknown">{t.unsure}</p>;
  if (quantity && quantity > 0 && quantity <= 5) return <p className="sa-stock tone-low">{t.left(quantity)}</p>;
  return <p className="sa-stock tone-ok">{t.inStock}</p>;
}

/** Many titles begin with the brand, which has its own line. */
export function withoutBrand({ title, vendor }: Pick<Product, 'title' | 'vendor'>): string {
  return vendor && title.toLowerCase().startsWith(`${vendor.toLowerCase()} `) ? title.slice(vendor.length + 1) : title;
}

export default function ProductCard({
  product: p,
  lang,
  turnId,
  children,
}: {
  product: Product;
  lang: Lang;
  turnId?: number; // in the chat, where a link opens a new tab so that the chat stays open
  children?: React.ReactNode;
}) {
  const price = formatPrice(p.price);
  const was = formatPrice(p.compare_at_price);
  const onSale = was !== null && Number(p.compare_at_price) > Number(p.price);
  const { Size: sizes = [], ...others } = p.options || {};
  const variant = Object.values(others).map((values) => values.join(', ')).join(' / ');

  return (
    <article className="sa-card" role="listitem" data-product={productId(p)} data-turn={turnId}>
      <a className="sa-card-link" href={`/products/${productId(p)}`} target={turnId ? '_blank' : undefined}>
        <div className="sa-card-img">
          {p.image_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={p.image_url} alt={p.title} loading="lazy" />
          ) : (
            <span className="sa-card-noimg" aria-hidden="true">{p.title.slice(0, 1)}</span>
          )}
        </div>
        <div className="sa-card-body">
          {p.vendor && <p className="sa-card-vendor"><bdi>{p.vendor}</bdi></p>}
          <h3 className="sa-card-title">{withoutBrand(p)}</h3>
          {variant && <p className="sa-card-variant">{variant}</p>}
          {sizes.length > 0 && (
            <p className="sa-card-variant">
              {sizes.length > 1 ? COPY[lang].sizes(sizes.length, sizes[0], sizes[sizes.length - 1]) : sizes[0]}
            </p>
          )}
          {price && (
            <p className={`sa-price ${onSale ? 'is-sale' : ''}`}>
              {price} {onSale && <s>{was}</s>}
            </p>
          )}
          <Stock quantity={p.inventory_quantity} stale={p.price_is_stale} lang={lang} />
        </div>
      </a>
      {children}
    </article>
  );
}
