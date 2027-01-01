export function formatRating(value: number | string | null | undefined): string | null {
  if (value === null || value === undefined || value === '') return null;
  const numericValue = Number(value);
  return Number.isFinite(numericValue) ? numericValue.toFixed(1) : null;
}
