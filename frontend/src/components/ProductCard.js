import { useState, useRef, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Heart, ShoppingCart, Check } from 'lucide-react';
import axios from 'axios';
import { useCart } from '../context/CartContext';

const API = process.env.REACT_APP_BACKEND_URL;

/**
 * Title-case a lowercase slug ("t-shirts" → "T-Shirts", "hoodies" → "Hoodies").
 * Hyphen-separated tokens are each capitalised.
 */
function titleCaseCategory(raw) {
  if (!raw) return '';
  return String(raw)
    .split('-')
    .map((t) => (t ? t[0].toUpperCase() + t.slice(1) : t))
    .join('-');
}

export default function ProductCard({ product, isWishlisted = false, onWishlistToggle, showWishlist = false }) {
  const { addItem, replaceWith } = useCart();
  const navigate = useNavigate();
  const [sizePickerOpen, setSizePickerOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [addedFlash, setAddedFlash] = useState(false);
  const cardRef = useRef(null);

  // Close size picker if focus leaves the card
  useEffect(() => {
    if (!sizePickerOpen) return;
    const onDocClick = (ev) => {
      if (cardRef.current && !cardRef.current.contains(ev.target)) {
        setSizePickerOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [sizePickerOpen]);

  const handleWishlistClick = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!onWishlistToggle) return;
    try {
      if (isWishlisted) {
        await axios.delete(`${API}/api/wishlist/${product.id}`, { withCredentials: true });
      } else {
        await axios.post(`${API}/api/wishlist/${product.id}`, {}, { withCredentials: true });
      }
      onWishlistToggle(product.id, !isWishlisted);
    } catch (err) {
      if (err.response?.status !== 401) console.error(err);
    }
  };

  const imgSrc = product.images && product.images.length > 0
    ? (product.images[0].startsWith('/api/') ? `${API}${product.images[0]}` : product.images[0])
    : null;

  // --- Size + stock helpers (mirror ProductDetail logic) -----------------
  const isSet = product?.listing_type === 'set';
  const isSplitSet = isSet && product?.sizing_mode === 'split';
  const sizeStock = product?.stock_by_size || null;
  const isSizeAvailable = (size) => {
    if (product?.is_preorder) return true;
    if (!sizeStock) return true; // legacy pooled
    return (sizeStock[size] || 0) > 0;
  };
  const availableSizes = (product.sizes || []).filter(isSizeAvailable);
  const outOfStock = !product?.is_preorder && (
    sizeStock
      ? (product.sizes || []).every((s) => !isSizeAvailable(s))
      : (product?.stock ?? 0) <= 0
  );

  // --- Add to cart ------------------------------------------------------
  const buildCartLine = (chosenSize) => ({
    product_id: product.id,
    product_name: product.name,
    brand_id: product.brand_id || product.brand?.id,
    brand_name: product.brand_name || product.brand?.brand_name,
    image: product.images?.[0] || null,
    unit_price: product.price,
    shipping_cost: product.shipping_cost || 0,
    is_preorder: !!product.is_preorder,
    preorder_ship_date: product.preorder_ship_date || null,
    listing_type: product.listing_type || 'single',
    sizing_mode: product.sizing_mode || null,
    size: chosenSize,
    top_size: null,
    bottom_size: null,
    quantity: 1,
  });

  const flashAdded = () => {
    setAddedFlash(true);
    window.setTimeout(() => setAddedFlash(false), 1200);
  };

  const doAdd = (chosenSize) => {
    if (adding) return;
    setAdding(true);
    try {
      const line = buildCartLine(chosenSize);
      const result = addItem(line);
      if (result.ok) {
        flashAdded();
      } else if (result.reason === 'different_brand') {
        const msg = `Your cart has items from ${result.currentBrandName}. Replace them with items from ${result.incomingBrandName}?`;
        if (window.confirm(msg)) {
          replaceWith(line);
          flashAdded();
        }
      }
    } finally {
      setAdding(false);
      setSizePickerOpen(false);
    }
  };

  const handleQuickAdd = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (outOfStock) return;

    // Split sets need both top and bottom; sending them to the PDP is
    // the right UX — there's no tappable combo picker that fits a tile.
    if (isSplitSet) {
      navigate(`/products/${product.id}`);
      return;
    }

    const sizes = availableSizes;
    if (sizes.length === 1) {
      doAdd(sizes[0]);
      return;
    }
    if (sizes.length === 0) {
      // No stock in any size — fall through to PDP so the buyer sees why
      navigate(`/products/${product.id}`);
      return;
    }
    // Multiple sizes: reveal the inline chip row
    setSizePickerOpen((v) => !v);
  };

  const handleSizePick = (e, size) => {
    e.preventDefault();
    e.stopPropagation();
    doAdd(size);
  };

  const ctaLabel = outOfStock ? 'Sold out' : (product.is_preorder ? 'Pre-order' : 'Add to cart');

  // Subtle outlined CTA (updated 2026-12): reads photo-first at rest and
  // fills on interaction. The visual height is ~40px; the tap target is
  // extended to ≥44px with `py-2.5` (10px top+bottom + ~20px content).
  // `whitespace-nowrap` keeps the label on one line at 2-col mobile widths
  // alongside shrink-0 icon + tight `gap-1.5`, so "Add to cart" (longest
  // non-disabled label) never wraps.
  const ctaBase =
    'w-full py-2.5 min-h-[44px] flex items-center justify-center gap-1.5 font-bold uppercase whitespace-nowrap ' +
    'text-xs tracking-wide sm:text-sm sm:tracking-wider select-none transition-all duration-200';
  const ctaOutlined = addedFlash
    ? 'bg-[#39FF14] text-black border border-[#39FF14]'  // brief fill confirmation
    : outOfStock
      ? 'bg-transparent text-[#6B7280] border border-white/15 cursor-not-allowed'
      : 'bg-transparent text-[#39FF14] border border-[#39FF14] hover:bg-[#39FF14] hover:text-black active:bg-[#39FF14] active:text-black';

  return (
    <Link
      ref={cardRef}
      to={`/products/${product.id}`}
      className="card-product group relative flex flex-col h-full focus:outline-none focus-visible:ring-2 focus-visible:ring-[#39FF14]"
      data-testid={`product-card-${product.id}`}
    >
      {/* Image */}
      <div className="aspect-[3/4] overflow-hidden bg-[#0F0F0F] relative">
        {imgSrc ? (
          <img
            src={imgSrc}
            alt={product.name}
            loading="lazy"
            className="w-full h-full object-cover group-hover:scale-[1.04] transition-transform duration-500"
          />
        ) : (
          <div className="w-full h-full flex items-center justify-center text-[#9CA3AF]">No Image</div>
        )}

        {/* Legibility scrim so badges / CTAs stay readable on any photo */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-20 bg-gradient-to-t from-black/70 to-transparent" />

        {/* Badge row */}
        <div className="absolute top-3 left-3 z-10 flex flex-col items-start gap-1.5">
          {product.is_preorder && (
            <span
              className="bg-[#39FF14] text-black text-[10px] font-bold px-2 py-1 uppercase tracking-wider"
              data-testid={`preorder-badge-${product.id}`}
            >
              Pre-order
            </span>
          )}
          {product.is_preorder && product.preorder_ship_date && (
            <span
              className="bg-black/70 backdrop-blur-sm text-[#39FF14] text-[10px] font-medium px-2 py-1 uppercase tracking-wider border border-[#39FF14]/30"
              data-testid={`preorder-ship-by-${product.id}`}
            >
              Ships {product.preorder_ship_date}
            </span>
          )}
          {outOfStock && !product.is_preorder && (
            <span className="bg-black/70 backdrop-blur-sm text-white text-[10px] font-bold px-2 py-1 uppercase tracking-wider border border-white/20">
              Sold out
            </span>
          )}
        </div>

        {showWishlist && (
          <button
            onClick={handleWishlistClick}
            aria-label={isWishlisted ? 'Remove from wishlist' : 'Add to wishlist'}
            className="absolute top-3 right-3 z-10 p-2 bg-black/50 backdrop-blur-sm border border-white/10 hover:border-[#39FF14]/50 transition-all min-w-[36px] min-h-[36px] flex items-center justify-center"
            data-testid={`wishlist-toggle-${product.id}`}
          >
            <Heart
              className={`w-4 h-4 transition-colors ${isWishlisted ? 'fill-[#39FF14] text-[#39FF14]' : 'text-white/80 hover:text-white'}`}
            />
          </button>
        )}
      </div>

      {/* Info — grows so the price/CTA row is pinned to the bottom of every card */}
      <div className="flex flex-col flex-1 p-4 border-t border-white/10 gap-2 min-w-0">
        {/* Brand · Category meta line. Brand name truncates with an
            ellipsis while the category stays in view (shrink-0), so on
            narrow mobile tiles a long brand like "Analytics Test Brand"
            becomes "Analytics Test…" and the category "· Hoodies" still
            shows — the user never loses the category to truncation. The
            outer flex has `min-w-0` so the inner truncate works. */}
        <p
          className="flex items-center gap-1 text-[10px] uppercase tracking-wider font-medium min-w-0"
          data-testid={`product-meta-${product.id}`}
        >
          <span className="text-[#39FF14] truncate min-w-0">{product.brand_name}</span>
          {product.category && (
            <>
              <span className="text-[#9CA3AF] shrink-0">·</span>
              <span
                className="text-[#9CA3AF] shrink-0"
                data-testid={`product-category-${product.id}`}
              >
                {titleCaseCategory(product.category)}
              </span>
            </>
          )}
        </p>

        <h3
          className="text-white font-medium text-sm leading-snug line-clamp-2 min-h-[2.6em] min-w-0 group-hover:text-[#39FF14] transition-colors"
        >
          {product.name}
        </h3>

        {/* Pinned to the bottom — price only, nothing crowding it. */}
        <div className="mt-auto pt-1 min-w-0">
          <span className="text-white font-bold text-base truncate block" data-testid={`product-price-${product.id}`}>
            £{product.price.toFixed(2)}
          </span>
        </div>

        {/* Size picker row — appears when quick-add on a multi-size item */}
        {sizePickerOpen && availableSizes.length > 0 && !isSplitSet && (
          <div
            className="pt-2 border-t border-white/5"
            onClick={(e) => { e.preventDefault(); e.stopPropagation(); }}
            data-testid={`quick-size-picker-${product.id}`}
          >
            <p className="text-[10px] text-[#9CA3AF] uppercase tracking-wider mb-2">Pick a size</p>
            <div className="flex flex-wrap gap-1.5">
              {(product.sizes || []).map((size) => {
                const available = isSizeAvailable(size);
                return (
                  <button
                    key={size}
                    onClick={(e) => available && handleSizePick(e, size)}
                    disabled={!available}
                    aria-disabled={!available}
                    className={`min-h-[36px] min-w-[44px] px-3 text-xs font-medium border transition-all ${
                      !available
                        ? 'border-white/10 text-[#4B5563] bg-[#0A0A0A] cursor-not-allowed line-through'
                        : 'border-white/20 text-white hover:border-[#39FF14] hover:text-[#39FF14]'
                    }`}
                    data-testid={`quick-size-${product.id}-${size}`}
                  >
                    {size}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Primary CTA — outlined by default, fills on hover/active. One
            line only: `whitespace-nowrap` on the button + `shrink-0` on the
            icon + tight gap so "Add to cart" fits a 170px-wide mobile tile. */}
        <button
          type="button"
          onClick={handleQuickAdd}
          disabled={outOfStock || adding}
          className={`${ctaBase} ${ctaOutlined} mt-2`}
          data-testid={`quick-add-${product.id}`}
          aria-label={addedFlash ? 'Added to cart' : (outOfStock ? 'Sold out' : (product.is_preorder ? 'Pre-order' : 'Add to cart'))}
        >
          {addedFlash ? (
            <><Check className="w-4 h-4 shrink-0" /><span>Added</span></>
          ) : (
            <><ShoppingCart className="w-4 h-4 shrink-0" /><span>{ctaLabel}</span></>
          )}
        </button>
      </div>
    </Link>
  );
}

export function ProductCardSkeleton() {
  return (
    <div className="card-product flex flex-col h-full">
      <div className="aspect-[3/4] bg-[#0F0F0F] animate-pulse" />
      <div className="flex flex-col flex-1 p-4 border-t border-white/10 gap-2">
        <div className="h-2.5 w-20 bg-[#0F0F0F] animate-pulse" />
        <div className="h-4 w-3/4 bg-[#0F0F0F] animate-pulse" />
        <div className="h-4 w-1/2 bg-[#0F0F0F] animate-pulse" />
        <div className="mt-auto h-4 w-1/3 bg-[#0F0F0F] animate-pulse" />
        <div className="h-10 w-full bg-[#0F0F0F] animate-pulse mt-2" />
      </div>
    </div>
  );
}
