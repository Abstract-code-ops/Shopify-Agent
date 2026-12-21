import React from 'react';

export interface Product {
  title: string;
  handle?: string;
  description?: string;
  price?: string;
  compare_at_price?: string;
  inventory_quantity?: number;
  available_for_sale?: boolean;
  sku?: string;
  image_url?: string;
  storefront_url?: string;
  product_type?: string;
  vendor?: string;
  tags?: string[];
  score?: number;
  gid?: string;
  variant_gid?: string;
  product_gid?: string;
  options?: { name: string; values: string[] }[];
  selected_options?: { name: string; value: string }[];
  price_is_stale?: boolean;
  inventory_is_stale?: boolean;
  filters_dropped?: boolean;
}

// Optional store currency for display, e.g. NEXT_PUBLIC_CURRENCY=AED.
const CURRENCY = process.env.NEXT_PUBLIC_CURRENCY || '';

export function formatPrice(value?: string): string | null {
  if (value === undefined || value === null || value === '') return null;
  const n = Number(value);
  if (!Number.isFinite(n)) return value;
  if (CURRENCY) {
    try {
      return new Intl.NumberFormat(undefined, { style: 'currency', currency: CURRENCY }).format(n);
    } catch {
      /* unknown currency code — fall through */
    }
  }
  return n.toFixed(2);
}

function stockLabel(p: Product): { text: string; tone: 'ok' | 'low' | 'out' | 'unknown' } {
  if (p.available_for_sale === false) return { text: 'Sold out', tone: 'out' };
  if (p.inventory_is_stale) return { text: 'Stock not confirmed', tone: 'unknown' };
  const q = p.inventory_quantity;
  // Untracked items report 0 but are still for sale — availability decides.
  if (typeof q === 'number' && q > 0 && q <= 5) return { text: `Only ${q} left`, tone: 'low' };
  return { text: 'In stock', tone: 'ok' };
}

export default function ProductCard({ product: p }: { product: Product }) {
  const price = formatPrice(p.price);
  const was = formatPrice(p.compare_at_price);
  const onSale = was !== null && Number(p.compare_at_price) > Number(p.price);
  const variant = p.selected_options
    ?.filter((o) => o.value && o.value !== 'Default Title')
    .map((o) => o.value)
    .join(' / ');
  const stock = stockLabel(p);
  const Wrapper = p.storefront_url ? 'a' : 'div';

  return (
    <article className="sa-card" role="listitem">
      <Wrapper
        className="sa-card-link"
        {...(p.storefront_url ? { href: p.storefront_url, target: '_blank', rel: 'noopener noreferrer' } : {})}
      >
        <div className="sa-card-img">
          {p.image_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={p.image_url} alt={p.title} loading="lazy" />
          ) : (
            <span className="sa-card-noimg" aria-hidden="true">{p.title.slice(0, 1)}</span>
          )}
          {price && (
            <span className={`sa-tag ${onSale ? 'is-sale' : ''}`} title={p.price_is_stale ? 'Price from last sync — live price unavailable' : undefined}>
              <span className="sa-tag-hole" aria-hidden="true" />
              <span className="sa-tag-price">{price}</span>
              {onSale && <s className="sa-tag-was">{was}</s>}
              {p.price_is_stale && <span className="sa-tag-stale">last sync</span>}
            </span>
          )}
        </div>
        <div className="sa-card-body">
          {p.vendor && <p className="sa-card-vendor">{p.vendor}</p>}
          <h3 className="sa-card-title">{p.title}</h3>
          {variant && <p className="sa-card-variant">{variant}</p>}
          <p className={`sa-stock tone-${stock.tone}`}>{stock.text}</p>
        </div>
      </Wrapper>
    </article>
  );
}
