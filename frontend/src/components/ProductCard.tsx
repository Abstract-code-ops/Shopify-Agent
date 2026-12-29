import React from 'react';

export interface Product {
  title: string;
  product_gid?: string;
  vendor?: string;
  price?: string;
  compare_at_price?: string;
  inventory_quantity?: number;
  image_url?: string;
  storefront_url?: string;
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

function stockLabel(p: Product): { text: string; tone: 'ok' | 'low' | 'unknown' } {
  if (p.price_is_stale) return { text: 'Stock not confirmed', tone: 'unknown' };
  const q = p.inventory_quantity;
  // Untracked items report 0 but are still for sale — availability decides.
  if (typeof q === 'number' && q > 0 && q <= 5) return { text: `Only ${q} left`, tone: 'low' };
  return { text: 'In stock', tone: 'ok' };
}

export default function ProductCard({
  product: p,
  turnId,
  similar,
  onSimilar,
}: {
  product: Product;
  turnId: number;
  similar: string;
  onSimilar?: () => void;
}) {
  const price = formatPrice(p.price);
  const was = formatPrice(p.compare_at_price);
  const onSale = was !== null && Number(p.compare_at_price) > Number(p.price);
  const { Size: sizes = [], ...others } = p.options || {};
  const variant = Object.values(others).map((values) => values.join(', ')).join(' / ');
  const stock = stockLabel(p);
  const Wrapper = p.storefront_url ? 'a' : 'div';

  return (
    <article className="sa-card" role="listitem" data-product={productId(p)} data-turn={turnId}>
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
          {sizes.length > 0 && (
            <p className="sa-card-variant">
              {sizes.length > 1 ? `${sizes.length} sizes, ${sizes[0]} to ${sizes[sizes.length - 1]}` : sizes[0]}
            </p>
          )}
          <p className={`sa-stock tone-${stock.tone}`}>{stock.text}</p>
        </div>
      </Wrapper>
      {p.image_url && (
        <button type="button" className="sa-similar" onClick={onSimilar} disabled={!onSimilar}>
          {similar}
        </button>
      )}
    </article>
  );
}
