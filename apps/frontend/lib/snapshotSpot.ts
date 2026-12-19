export type SnapshotPrice = {
  spot_price?: number | null;
  spot_price_source?: string | null;
  spot_price_as_of?: string | null;
  straddle_features?: Array<{ atm_strike: number }>;
};

export function snapshotSpot(detail: SnapshotPrice | null | undefined) {
  const price = detail?.spot_price;
  if (price == null || !Number.isFinite(price) || price <= 0) return null;
  // Older option-backed snapshots put the first strike in the stock price field.
  if (!detail?.spot_price_source && price === detail?.straddle_features?.[0]?.atm_strike) return null;
  return price;
}
