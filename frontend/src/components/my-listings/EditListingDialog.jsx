import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../ui/dialog';
import { Input } from '../ui/input';
import { Textarea } from '../ui/textarea';
import { Button } from '../ui/button';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../ui/select';
import ImageUpload from '../ImageUpload';
import { ProductImageReorder } from '../product/ProductImageReorder';
import { Plus, X } from 'lucide-react';

const API = process.env.REACT_APP_BACKEND_URL;

const CATEGORIES = [
  { id: 'hoodies', name: 'Hoodies' },
  { id: 't-shirts', name: 'T-Shirts' },
  { id: 'jackets', name: 'Jackets & Coats' },
  { id: 'trousers', name: 'Trousers & Cargos' },
  { id: 'shorts', name: 'Shorts' },
  { id: 'accessories', name: 'Accessories' },
  { id: 'footwear', name: 'Footwear' },
  { id: 'caps', name: 'Caps & Hats' },
  { id: 'Tracksuits & Sets', name: 'Tracksuits & Sets' },
];

const ALL_SIZES = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL', 'One Size'];
const ROLES = [
  { id: 'top', label: 'Top' },
  { id: 'bottom', label: 'Bottom' },
  { id: 'accessory', label: 'Accessory' },
];

/**
 * Edit-listing modal for MyListings.
 * Parent owns `editForm` state via `setEditForm`; opens when `editProduct` truthy.
 */
export function EditListingDialog({ editProduct, editForm, setEditForm, saving, onSave, onClose }) {
  return (
    <Dialog open={!!editProduct} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="bg-[#0F0F0F] border-white/10 rounded-none max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-white uppercase" style={{ fontFamily: 'Clash Display, sans-serif' }}>
            Edit Listing
          </DialogTitle>
        </DialogHeader>
        <div className="space-y-4 mt-4">
          <div>
            <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-1">Name</label>
            <Input value={editForm.name || ''} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} className="input-brutalist" />
          </div>
          <div>
            <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-1">Description</label>
            <Textarea value={editForm.description || ''} onChange={(e) => setEditForm({ ...editForm, description: e.target.value })} className="input-brutalist min-h-[80px] resize-none" />
          </div>
          <div className="grid grid-cols-3 sm:grid-cols-3 gap-2 sm:gap-3">
            <div>
              <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-1">Price (£)</label>
              <Input type="number" step="0.01" value={editForm.price || ''} onChange={(e) => setEditForm({ ...editForm, price: e.target.value })} className="input-brutalist" />
            </div>
            <div>
              <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-1">Ship (£)</label>
              <Input type="number" step="0.01" value={editForm.shipping_cost || ''} onChange={(e) => setEditForm({ ...editForm, shipping_cost: e.target.value })} className="input-brutalist" />
            </div>
            <div>
              <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-1">Stock</label>
              <Input type="number" value={editForm.stock || ''} onChange={(e) => setEditForm({ ...editForm, stock: e.target.value })} className="input-brutalist" />
            </div>
          </div>
          <div>
            <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-1">Category</label>
            <Select value={editForm.category || ''} onValueChange={(v) => setEditForm({ ...editForm, category: v })}>
              <SelectTrigger className="w-full bg-transparent border-white/20 rounded-none text-white"><SelectValue /></SelectTrigger>
              <SelectContent className="bg-[#0F0F0F] border-white/10 rounded-none">
                {CATEGORIES.map((c) => <SelectItem key={c.id} value={c.id} className="text-white hover:bg-white/10 rounded-none">{c.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>

          {/* Fulfilment — toggles between in-stock and pre-order. Flipping back
              to in-stock clears the pre-order fields after a confirm so brands
              don't accidentally lose a hard-won ship date. */}
          <div className="border border-white/10 p-3" data-testid="edit-fulfilment-block">
            <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">Fulfilment</label>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                data-testid="edit-fulfilment-in-stock"
                onClick={() => {
                  if (!editForm.is_preorder) return;
                  const ok = window.confirm("Switch this listing back to In stock? We'll clear the ships-by date, limit and note.");
                  if (!ok) return;
                  setEditForm({
                    ...editForm,
                    is_preorder: false,
                    preorder_ship_date: '',
                    preorder_limit: '',
                    preorder_note: '',
                  });
                }}
                className={`px-3 py-2 border text-xs ${!editForm.is_preorder ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}
              >In stock</button>
              <button
                type="button"
                data-testid="edit-fulfilment-pre-order"
                onClick={() => setEditForm({ ...editForm, is_preorder: true })}
                className={`px-3 py-2 border text-xs ${editForm.is_preorder ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}
              >Pre-order</button>
            </div>

            {editForm.is_preorder && (
              <div className="mt-3 space-y-3" data-testid="edit-preorder-fields">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] text-[#C0C0C0] uppercase tracking-wider mb-1">Ships by <span className="text-red-400">*</span></label>
                    <Input
                      type="date"
                      value={editForm.preorder_ship_date || ''}
                      onChange={(e) => setEditForm({ ...editForm, preorder_ship_date: e.target.value })}
                      className="input-brutalist"
                      data-testid="edit-preorder-ship-date"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-[#C0C0C0] uppercase tracking-wider mb-1">Limit <span className="text-[#6B7280]">(blank = unlimited)</span></label>
                    <Input
                      type="number"
                      min="1"
                      value={editForm.preorder_limit || ''}
                      onChange={(e) => setEditForm({ ...editForm, preorder_limit: e.target.value })}
                      placeholder="unlimited"
                      className="input-brutalist"
                      data-testid="edit-preorder-limit"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-[11px] text-[#C0C0C0] uppercase tracking-wider mb-1">Note <span className="text-[#6B7280]">(optional, shown on the product page)</span></label>
                  <Input
                    type="text"
                    maxLength={200}
                    value={editForm.preorder_note || ''}
                    onChange={(e) => setEditForm({ ...editForm, preorder_note: e.target.value })}
                    placeholder="Hand-made to order, ships in batches"
                    className="input-brutalist"
                    data-testid="edit-preorder-note"
                  />
                </div>
                <p className="text-[11px] text-[#9CA3AF]">
                  Buyers are charged in full at checkout, exactly like a normal order.
                  You commit to dispatching by the date above.
                </p>
              </div>
            )}
          </div>

          {/* Listing type convert — safe round-trip (shared fields preserved) */}
          <div className="border border-white/10 p-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-[#C0C0C0]">Listing type</p>
                <p className="text-sm text-white">
                  {editForm.listing_type === 'set' ? 'Full set / Tracksuit' : 'Single item'}
                </p>
              </div>
              <Button
                type="button"
                className="btn-secondary text-xs"
                data-testid="edit-convert-type"
                onClick={() => {
                  const toSet = editForm.listing_type !== 'set';
                  const msg = toSet
                    ? 'Convert this to a Full Set? We\'ll keep your title, price, description, and photos, and reset the sizing section.'
                    : 'Convert this back to a Single item? We\'ll keep your title, price, description, and photos, and reset the set sizing.';
                  if (!window.confirm(msg)) return;
                  if (toSet) {
                    setEditForm({
                      ...editForm,
                      listing_type: 'set',
                      sizing_mode: editForm.sizing_mode || 'split',
                      set_components: (editForm.set_components && editForm.set_components.length)
                        ? editForm.set_components
                        : [{ label: 'Top', role: 'top' }, { label: 'Bottom', role: 'bottom' }],
                      top_sizes: editForm.top_sizes || [],
                      bottom_sizes: editForm.bottom_sizes || [],
                      sizes: [],
                    });
                  } else {
                    setEditForm({ ...editForm, listing_type: 'single', sizes: [] });
                  }
                }}
              >
                Convert to {editForm.listing_type === 'set' ? 'Single' : 'Set'}
              </Button>
            </div>
          </div>

          {/* Set components — only when editing a set */}
          {editForm.listing_type === 'set' && (
            <div>
              <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">Set components</label>
              <div className="space-y-2" data-testid="edit-set-components">
                {(editForm.set_components || []).map((c, i) => (
                  <div key={i} className="flex items-center gap-2" data-testid={`edit-component-${i}`}>
                    <Input
                      maxLength={40}
                      value={c.label || ''}
                      onChange={(e) => {
                        const next = editForm.set_components.map((x, idx) => idx === i ? { ...x, label: e.target.value } : x);
                        setEditForm({ ...editForm, set_components: next });
                      }}
                      placeholder="Hoodie / Trousers"
                      className="input-brutalist flex-1"
                      data-testid={`edit-component-label-${i}`}
                    />
                    <select
                      value={c.role}
                      onChange={(e) => {
                        const next = editForm.set_components.map((x, idx) => idx === i ? { ...x, role: e.target.value } : x);
                        setEditForm({ ...editForm, set_components: next });
                      }}
                      className="input-brutalist w-28 text-xs"
                      data-testid={`edit-component-role-${i}`}
                    >
                      {ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                    </select>
                    {editForm.set_components.length > 2 && (
                      <button
                        type="button"
                        onClick={() => setEditForm({
                          ...editForm,
                          set_components: editForm.set_components.filter((_, idx) => idx !== i),
                        })}
                        className="p-2 text-[#9CA3AF] hover:text-red-400"
                        aria-label="Remove component"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
              <button
                type="button"
                className="mt-2 text-[11px] text-[#39FF14] hover:underline inline-flex items-center gap-1"
                data-testid="edit-add-component"
                onClick={() => setEditForm({
                  ...editForm,
                  set_components: [...(editForm.set_components || []), { label: 'Accessory', role: 'accessory' }],
                })}
              >
                <Plus className="w-3 h-3" /> Add piece
              </button>
            </div>
          )}

          {/* Sizing mode — only when editing a set */}
          {editForm.listing_type === 'set' && (
            <div>
              <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">Sizing</label>
              <div className="grid grid-cols-2 gap-2" data-testid="edit-sizing-mode-toggle">
                <button
                  type="button"
                  onClick={() => setEditForm({ ...editForm, sizing_mode: 'split' })}
                  className={`px-3 py-2 border text-xs ${editForm.sizing_mode === 'split' ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}
                  data-testid="edit-sizing-split"
                >Split (top + bottom)</button>
                <button
                  type="button"
                  onClick={() => setEditForm({ ...editForm, sizing_mode: 'unified' })}
                  className={`px-3 py-2 border text-xs ${editForm.sizing_mode === 'unified' ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}
                  data-testid="edit-sizing-unified"
                >Same size</button>
              </div>
            </div>
          )}

          {/* Size chips — one of three shapes depending on listing_type + sizing_mode */}
          {editForm.listing_type !== 'set' || editForm.sizing_mode === 'unified' ? (
            <div>
              <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">
                {editForm.listing_type === 'set' ? 'Set sizes' : 'Sizes'}
              </label>
              <div className="flex flex-wrap gap-1.5">
                {ALL_SIZES.map((size) => (
                  <button key={size} type="button" onClick={() => {
                    const sizes = editForm.sizes || [];
                    const nowSelected = !sizes.includes(size);
                    const nextSizes = nowSelected ? [...sizes, size] : sizes.filter(s => s !== size);
                    const nextStock = { ...(editForm.stock_by_size || {}) };
                    if (nowSelected) nextStock[size] = nextStock[size] ?? 0;
                    else delete nextStock[size];
                    setEditForm({ ...editForm, sizes: nextSizes, stock_by_size: nextStock });
                  }} className={`px-3 py-1 border text-xs ${(editForm.sizes || []).includes(size) ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}>
                    {size}
                  </button>
                ))}
              </div>
              {(editForm.sizes || []).length > 0 && (
                <div className="mt-3 border-t border-white/10 pt-3">
                  <p className="text-[10px] uppercase tracking-wider text-[#C0C0C0] mb-2">Quantity per size</p>
                  {editForm._legacy_stock_prompt && (
                    <p className="text-[11px] text-yellow-300 mb-2" data-testid="edit-legacy-stock-prompt">
                      Set a real quantity for each size — this listing used a single pooled number before.
                    </p>
                  )}
                  <div className="grid grid-cols-3 gap-1.5" data-testid="edit-size-qty-grid">
                    {(editForm.sizes || []).map((size) => (
                      <label key={size} className="flex items-center gap-1.5 border border-white/10 bg-[#0F0F0F] px-2 py-1">
                        <span className="text-[10px] text-[#C0C0C0] w-6">{size}</span>
                        <input
                          type="number"
                          min={0}
                          max={100000}
                          value={(editForm.stock_by_size || {})[size] ?? ''}
                          onChange={(e) => {
                            const n = e.target.value === '' ? 0 : Math.max(0, parseInt(e.target.value, 10) || 0);
                            setEditForm({
                              ...editForm,
                              stock_by_size: { ...(editForm.stock_by_size || {}), [size]: n },
                            });
                          }}
                          placeholder="0"
                          className="flex-1 min-w-0 bg-transparent border border-white/10 px-1.5 py-0.5 text-xs text-white focus:border-[#39FF14] focus:outline-none"
                          data-testid={`edit-size-qty-${size}`}
                        />
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">Top sizes</label>
                <div className="flex flex-wrap gap-1.5" data-testid="edit-top-sizes">
                  {ALL_SIZES.map((size) => (
                    <button key={size} type="button" onClick={() => {
                      const tops = editForm.top_sizes || [];
                      setEditForm({ ...editForm, top_sizes: tops.includes(size) ? tops.filter(s => s !== size) : [...tops, size] });
                    }} className={`px-2.5 py-1 border text-[11px] ${(editForm.top_sizes || []).includes(size) ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}>
                      {size}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">Bottom sizes</label>
                <div className="flex flex-wrap gap-1.5" data-testid="edit-bottom-sizes">
                  {ALL_SIZES.map((size) => (
                    <button key={size} type="button" onClick={() => {
                      const bots = editForm.bottom_sizes || [];
                      setEditForm({ ...editForm, bottom_sizes: bots.includes(size) ? bots.filter(s => s !== size) : [...bots, size] });
                    }} className={`px-2.5 py-1 border text-[11px] ${(editForm.bottom_sizes || []).includes(size) ? 'border-[#39FF14] bg-[#39FF14]/10 text-[#39FF14]' : 'border-white/20 text-[#9CA3AF]'}`}>
                      {size}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
          <div>
            <label className="block text-xs text-[#C0C0C0] uppercase tracking-wider mb-2">Images</label>
            <ProductImageReorder
              value={editForm.images || []}
              onChange={(next) => setEditForm({ ...editForm, images: next })}
            />
            <div className="mt-3">
              <ImageUpload multiple stageBeforeUpload maxImages={Math.max(1, 10 - (editForm.images || []).length)} label="Choose photos from device" onUpload={(urls) => setEditForm({ ...editForm, images: [...(editForm.images || []), ...urls] })} />
            </div>
          </div>
          {/* Component prices + bundle-savings toggle (only for sets) */}
          {editForm.listing_type === 'set' && (
            <div className="border border-white/10 p-3">
              <label className="flex items-start gap-3 cursor-pointer" data-testid="edit-sold-separately-label">
                <input
                  type="checkbox"
                  checked={!!editForm.sold_separately}
                  onChange={(e) => setEditForm({ ...editForm, sold_separately: e.target.checked })}
                  className="w-5 h-5 accent-[#39FF14] mt-0.5"
                  data-testid="edit-sold-separately-checkbox"
                />
                <span>
                  <span className="block text-xs font-medium text-white uppercase tracking-wider">Show bundle savings</span>
                  <span className="block text-[11px] text-[#9CA3AF] font-normal normal-case mt-0.5">
                    Buyers see how much they save vs. buying the pieces alone.
                  </span>
                </span>
              </label>
              {editForm.sold_separately && (
                <div className="mt-3 space-y-2">
                  {(editForm.set_components || []).map((c, i) => {
                    const cp = (editForm.component_prices && editForm.component_prices[i]) || {};
                    return (
                      <div key={i} className="flex items-center gap-3">
                        <div className="flex-1 text-xs text-[#C0C0C0]">
                          {c.label || 'Piece'} <span className="text-[#6B7280]">(if sold alone)</span>
                        </div>
                        <div className="flex items-center gap-1">
                          <span className="text-[#9CA3AF] text-xs">£</span>
                          <Input
                            type="number"
                            min="0"
                            step="0.01"
                            value={cp.price != null ? cp.price : ''}
                            onChange={(e) => {
                              const val = e.target.value;
                              const next = [...(editForm.component_prices || [])];
                              while (next.length <= i) next.push({ label: '', price: null });
                              next[i] = {
                                label: (c.label || '').trim(),
                                price: val === '' ? null : parseFloat(val),
                              };
                              setEditForm({ ...editForm, component_prices: next });
                            }}
                            placeholder="0.00"
                            className="input-brutalist w-24 text-right"
                            data-testid={`edit-component-price-${i}`}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          <div className="flex gap-3 pt-2">
            <Button className="btn-primary flex-1" onClick={onSave} disabled={saving} data-testid="save-edit-button">
              {saving ? 'Saving...' : 'Save Changes'}
            </Button>
            <Button className="btn-secondary" onClick={onClose}>Cancel</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
