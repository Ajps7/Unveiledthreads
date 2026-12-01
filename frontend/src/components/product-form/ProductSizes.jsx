const ALL_SIZES = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL', 'One Size'];

/**
 * Size chip + per-size quantity toggler for AddProduct / EditListingDialog.
 *
 * Props:
 *   - sizes: string[] — currently selected sizes (brand's choice)
 *   - stockBySize: { [size: string]: number } — qty per selected size
 *   - onToggle(size): called when a chip is clicked
 *   - onQtyChange(size, qty): called when a size's qty input changes
 *   - hint: optional helper text under the heading
 */
export function ProductSizes({ sizes = [], stockBySize = {}, onToggle, onQtyChange, hint }) {
  return (
    <div className="border border-white/10 bg-[#0A0A0A] p-6 mb-6">
      <h2
        className="text-lg font-bold text-white uppercase mb-2"
        style={{ fontFamily: 'Clash Display, sans-serif' }}
      >
        Available Sizes *
      </h2>
      <p className="text-xs text-[#9CA3AF] mb-4">
        {hint || 'Select the sizes you have, then set a quantity for each.'}
      </p>

      <div className="flex flex-wrap gap-2 mb-4" data-testid="size-selector">
        {ALL_SIZES.map((size) => {
          const selected = sizes.includes(size);
          return (
            <button
              key={size}
              type="button"
              onClick={() => onToggle(size)}
              className={`px-5 py-2.5 border text-sm font-medium transition-all ${
                selected
                  ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]'
                  : 'border-white/20 text-[#9CA3AF] hover:border-white/40 hover:text-white'
              }`}
              data-testid={`size-toggle-${size}`}
            >
              {size}
            </button>
          );
        })}
      </div>

      {sizes.length > 0 && (
        <div className="border-t border-white/10 pt-4">
          <p className="text-xs uppercase tracking-wider text-[#C0C0C0] mb-3">Quantity per size</p>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2" data-testid="size-qty-grid">
            {sizes.map((size) => (
              <label key={size} className="flex items-center gap-2 border border-white/10 bg-[#0F0F0F] px-3 py-2">
                <span className="text-xs text-[#C0C0C0] w-10 flex-shrink-0">{size}</span>
                <input
                  type="number"
                  min={0}
                  max={100000}
                  value={stockBySize[size] ?? ''}
                  onChange={(e) => {
                    const raw = e.target.value;
                    const n = raw === '' ? 0 : Math.max(0, parseInt(raw, 10) || 0);
                    onQtyChange && onQtyChange(size, n);
                  }}
                  placeholder="0"
                  className="flex-1 min-w-0 bg-transparent border border-white/10 px-2 py-1 text-sm text-white focus:border-[#39FF14] focus:outline-none"
                  data-testid={`size-qty-${size}`}
                />
              </label>
            ))}
          </div>
          <p className="text-[10px] text-[#6B7280] mt-2">
            Sizes with a quantity of 0 will show as "sold out" to buyers.
          </p>
        </div>
      )}
    </div>
  );
}
