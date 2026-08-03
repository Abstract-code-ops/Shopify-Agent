'use client'
import React from 'react';

interface Product {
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
  price_is_stale?: boolean;
  inventory_is_stale?: boolean;
  options?: { name: string; values: string[] }[];
  selected_options?: { name: string; value: string }[];
}

interface ProductCardProps {
  product: Product;
}

export default function ProductCard({ product }: ProductCardProps) {
  const {
    title,
    description,
    price,
    compare_at_price,
    available_for_sale,
    inventory_quantity,
    image_url,
    storefront_url,
    vendor,
    product_type,
    tags,
    score,
    price_is_stale,
    inventory_is_stale,
    handle,
  } = product;

  // Determine price display
  const hasSale = compare_at_price && parseFloat(compare_at_price) > 0;
  const discountPercent =
    hasSale && price
      ? Math.round(
          (1 - parseFloat(price || '0') / parseFloat(compare_at_price || '1')) *
            100
        )
      : 0;

  const isAvailable = available_for_sale !== false;
  const inStock = (inventory_quantity ?? 0) > 0;

  return (
    <div className="bg-gray-800 rounded-lg overflow-hidden border border-gray-700 hover:border-gray-500 transition-colors flex flex-col">
      {/* Image */}
      <div className="relative aspect-square bg-gray-700 overflow-hidden">
        {image_url ? (
          <img
            src={image_url}
            alt={title || 'Product image'}
            className="w-full h-full object-cover"
            loading="lazy"
          />
        ) : (
          <div className="w-full h-full flex items-center justify-center text-gray-500">
            <svg
              xmlns="http://www.w3.org/2000/svg"
              className="h-12 w-12"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1}
                d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"
              />
            </svg>
          </div>
        )}

        {/* Availability badge */}
        <div className="absolute top-2 right-2">
          {isAvailable && inStock ? (
            <span className="bg-green-500 text-white text-xs px-2 py-0.5 rounded-full">
              In Stock
            </span>
          ) : (
            <span className="bg-red-500 text-white text-xs px-2 py-0.5 rounded-full">
              {isAvailable ? 'Low Stock' : 'Out of Stock'}
            </span>
          )}
        </div>

        {/* Similarity score */}
        {score !== undefined && (
          <div className="absolute bottom-2 left-2 bg-black/70 text-white text-xs px-2 py-0.5 rounded">
            {Math.round(score * 100)}% match
          </div>
        )}
      </div>

      {/* Content */}
      <div className="p-3 flex flex-col gap-1.5 flex-1">
        {/* Title */}
        <h3 className="font-semibold text-sm text-white line-clamp-2 leading-tight">
          {title || 'Unknown Product'}
        </h3>

        {/* Short description snippet (kept brief — not detailed) */}
        {description && (
          <p className="text-xs text-gray-300 line-clamp-2 leading-snug">
            {description}
          </p>
        )}

        {/* Vendor + Type */}
        <div className="text-xs text-gray-400">
          {vendor && <span>{vendor}</span>}
          {vendor && product_type && <span> · </span>}
          {product_type && <span>{product_type}</span>}
        </div>

        {/* Price */}
        <div className="flex items-center gap-2 mt-1">
          <span className="text-lg font-bold text-white">
            {price ? `$${parseFloat(price).toFixed(2)}` : 'N/A'}
          </span>
          {hasSale && (
            <>
              <span className="text-sm text-gray-400 line-through">
                ${parseFloat(compare_at_price!).toFixed(2)}
              </span>
              <span className="text-xs text-red-400 font-semibold">
                -{discountPercent}%
              </span>
            </>
          )}
        </div>

        {/* Stale data warning */}
        {(price_is_stale || inventory_is_stale) && (
          <div className="text-xs text-yellow-400 bg-yellow-400/10 px-2 py-1 rounded">
            ⚠️ Price/availability may be outdated
          </div>
        )}

        {/* Tags */}
        {tags && tags.length > 0 && (
          <div className="flex flex-wrap gap-1 mt-1">
            {tags.slice(0, 4).map((tag, idx) => (
              <span
                key={idx}
                className="text-xs bg-gray-700 text-gray-300 px-1.5 py-0.5 rounded"
              >
                {tag}
              </span>
            ))}
            {tags.length > 4 && (
              <span className="text-xs text-gray-500">+{tags.length - 4}</span>
            )}
          </div>
        )}

        {/* Handle (for URL) */}
        {handle && (
          <div className="text-xs text-gray-500 truncate mt-1">
            /products/{handle}
          </div>
        )}

        {/* Storefront link */}
        {storefront_url && (
          <a
            href={storefront_url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-auto pt-2 text-xs text-blue-400 hover:text-blue-300 hover:underline inline-flex items-center gap-1"
          >
            <svg
              xmlns="http://www.w3.org/2000/svg"
              className="h-3 w-3"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"
              />
            </svg>
            View on store
          </a>
        )}
      </div>
    </div>
  );
}
