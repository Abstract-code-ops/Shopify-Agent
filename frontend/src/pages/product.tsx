import Head from 'next/head';
import { useEffect, useState } from 'react';
import Header, { Credit, useLang } from '@/components/Header';
import ProductCard, { formatPrice, Stock, withoutBrand, type Product } from '@/components/ProductCard';

interface Variant {
  id: string;
  options: Record<string, string>;
  price: string;
  available_for_sale: boolean;
  inventory_quantity: number;
}

interface FullProduct extends Product {
  description: string;
  product_type: string;
  variants: Variant[];
  similar: Product[];
}

const COPY = {
  en: {
    shop: 'Shop',
    size: 'Size',
    from: 'From',
    soldOut: 'Sold out',
    ask: 'Ask the assistant about it',
    details: 'Details',
    type: 'Type',
    brand: 'Brand',
    options: { Color: 'Color', Material: 'Material' } as Record<string, string>,
    similar: 'Looks similar',
    gone: 'The store no longer has this product.',
    failed: 'The product could not be loaded. Try again in a moment.',
    toShop: 'See all products',
  },
  ar: {
    shop: 'المتجر',
    size: 'المقاس',
    from: 'من',
    soldOut: 'نفد المخزون',
    ask: 'اسأل المساعد عنه',
    details: 'التفاصيل',
    type: 'النوع',
    brand: 'العلامة',
    options: { Color: 'اللون', Material: 'الخامة' } as Record<string, string>,
    similar: 'منتجات تشبهه',
    gone: 'لم يعد هذا المنتج متوفرًا في المتجر.',
    failed: 'تعذّر تحميل المنتج. حاول مرة أخرى بعد قليل.',
    toShop: 'كل المنتجات',
  },
} as const;

/** One page for every product: the number is in the address, /products/123. */
export default function ProductPage() {
  const [lang, switchLang] = useLang();
  const t = COPY[lang];
  const [product, setProduct] = useState<FullProduct>();
  const [problem, setProblem] = useState<'gone' | 'failed'>();
  const [picked, setPicked] = useState<string>();

  useEffect(() => {
    fetch(`/api/products/${window.location.pathname.split('/').pop()}`)
      .then(async (r) => (r.ok ? setProduct(await r.json()) : setProblem(r.status === 404 ? 'gone' : 'failed')))
      .catch(() => setProblem('failed'));
  }, []);

  const inStock = product?.variants.filter((v) => v.available_for_sale) ?? [];
  const cheapest = [...inStock].sort((a, b) => Number(a.price) - Number(b.price))[0];
  const variant = product?.variants.find((v) => v.id === picked) ?? cheapest;
  const samePrice = new Set(inStock.map((v) => v.price)).size === 1;
  const { Size: _, ...options } = variant?.options ?? {};

  return (
    <div className="sa-shell is-page" dir={lang === 'ar' ? 'rtl' : 'ltr'} lang={lang}>
      <Head>
        <title>{product?.title ?? 'Product'}</title>
      </Head>
      <Header page="shop" lang={lang} onLang={switchLang} />
      <main className="sa-wide">
        {problem && (
          <p>
            {t[problem]} <a href="/shop">{t.toShop}</a>
          </p>
        )}
        {product && (
          <>
            <nav className="sa-crumbs">
              <a href="/shop">{t.shop}</a>
              <a href={`/shop?product_type=${encodeURIComponent(product.product_type)}`}>{product.product_type}</a>
            </nav>
            <div className="sa-product">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={product.image_url} alt={product.title} />
              <div>
                <p className="sa-dim"><bdi>{product.vendor}</bdi></p>
                <h1>{withoutBrand(product)}</h1>
                {variant ? (
                  <>
                    <p className="sa-product-price">
                      {!picked && !samePrice && `${t.from} `}
                      {formatPrice(variant.price)}
                    </p>
                    <Stock quantity={picked || inStock.length === 1 ? variant.inventory_quantity : undefined} stale={product.price_is_stale} lang={lang} />
                  </>
                ) : (
                  <p className="sa-product-price">{t.soldOut}</p>
                )}
                {product.variants.some((v) => v.options.Size) && (
                  <fieldset className="sa-sizes">
                    <legend>{t.size}</legend>
                    {product.variants.map((v) => (
                      <button key={v.id} type="button" aria-pressed={v.id === picked} disabled={!v.available_for_sale} onClick={() => setPicked(v.id)}>
                        {v.options.Size}
                      </button>
                    ))}
                  </fieldset>
                )}
                <a className="sa-btn-primary" href={`/?about=${encodeURIComponent(product.title)}`}>{t.ask}</a>
                <p dir="auto">{product.description}</p>
                <h2>{t.details}</h2>
                <dl className="sa-details">
                  {Object.entries({ [t.type]: product.product_type, [t.brand]: product.vendor, ...options }).map(([name, value]) => (
                    <div key={name}>
                      <dt>{t.options[name] ?? name}</dt>
                      <dd><bdi>{value}</bdi></dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>
            {product.similar.length > 0 && (
              <>
                <h2>{t.similar}</h2>
                <div className="sa-grid" role="list">
                  {product.similar.map((p) => <ProductCard key={p.product_gid} product={p} lang={lang} />)}
                </div>
              </>
            )}
          </>
        )}
      </main>
      <Credit />
    </div>
  );
}
