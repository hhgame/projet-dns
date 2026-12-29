const percent = new Intl.NumberFormat('fr-FR', {
  style: 'percent',
  maximumFractionDigits: 2,
}).format;

// Conserver la distinction entre un taux extrême arrondi et un trafic intégralement autorisé ou bloqué.
export function trafficRate(rate: number | null): string {
  if (rate === null) return '—';
  if (rate > 0 && rate < 0.00005) return '< ' + percent(0.0001);
  if (rate >= 0.99995 && rate < 1) return '> ' + percent(0.9999);
  return percent(rate);
}
