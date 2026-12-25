const UNIT_LABEL: Record<string, string> = { request: "request", image: "image", megapixel: "megapixel", second: "second of output", "1k_characters": "1,000 characters", "1k_tokens": "1,000 tokens" };

export function usd(n: number) {
  const v = Number(n);
  if (v === 0 || Math.abs(v) >= 0.1) return `$${v.toFixed(2)}`;
  return `$${v.toFixed(4).replace(/0+$/, "")}`; // small per-unit prices: $0.004, $0.056
}

export function formatPrice(m: { price_usd: number; price_unit: string }) {
  return `${usd(m.price_usd)} / ${UNIT_LABEL[m.price_unit] ?? m.price_unit}`;
}
