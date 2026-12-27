// GET /api/public/stats renvoie le trafic sur 24 h et la configuration au moment du relevé.
export interface PublicStatsResponse {
  readonly total: number;
  readonly allowed: number;
  readonly blocked: number;
  readonly active_lists: number;
  readonly total_domains: number;
  readonly block_rate?: number;
}

export interface PublicStats {
  readonly total: number;
  readonly allowed: number;
  readonly blocked: number;
  readonly activeLists: number;
  readonly totalDomains: number;
  readonly blockRate: number | null;
}

export function toPublicStats(data: PublicStatsResponse | null): PublicStats | null {
  if (data === null) return null;

  const { total, allowed, blocked, active_lists, total_domains } = data;
  const counts = [total, allowed, blocked, active_lists, total_domains];
  if (
    !counts.every((value) => Number.isSafeInteger(value) && value >= 0) ||
    allowed + blocked !== total
  ) {
    throw new Error('Compteurs DNS incohérents.');
  }

  // Recalculer la proportion exacte à partir des volumes, même si l’API arrondit block_rate.
  return {
    total,
    allowed,
    blocked,
    activeLists: active_lists,
    totalDomains: total_domains,
    blockRate: total === 0 ? null : blocked / total,
  };
}
