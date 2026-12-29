export interface TrafficPoint {
  readonly timestamp: string;
  readonly allowed: number;
  readonly blocked: number;
}

export interface BlockedDomain {
  readonly domain: string;
  readonly hits: number;
}

export interface ActiveClient {
  readonly client_ip: string;
  readonly total: number;
  readonly blocked: number;
}

export interface RecentQuery {
  readonly timestamp: string;
  readonly client_ip: string;
  readonly domain: string;
  readonly qtype: string;
  readonly action: 'ALLOWED' | 'BLOCKED';
}

// GET /api/admin/stats, réponse réservée au tableau de bord.
export interface AdminStatsResponse {
  readonly total: number;
  readonly allowed: number;
  readonly blocked: number;
  readonly block_rate?: number;
  readonly total_clients: number;
  readonly total_groups: number;
  readonly active_lists: number;
  readonly timeline: readonly TrafficPoint[];
  readonly top_blocked: readonly BlockedDomain[];
  readonly top_clients: readonly ActiveClient[];
  readonly recent_queries: readonly RecentQuery[];
}

export interface DashboardStats extends AdminStatsResponse {
  readonly blockRate: number | null;
}

function count(value: number): boolean {
  return Number.isSafeInteger(value) && value >= 0;
}

function text(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function date(value: string): boolean {
  return text(value) && Number.isFinite(Date.parse(value));
}

function byTime(a: { timestamp: string }, b: { timestamp: string }): number {
  return Date.parse(a.timestamp) - Date.parse(b.timestamp);
}

function hourlyTraffic({ timeline, allowed, blocked }: AdminStatsResponse): TrafficPoint[] {
  if (
    !Array.isArray(timeline) ||
    timeline.length > 24 ||
    !timeline.every((p) => p && date(p.timestamp) && count(p.allowed) && count(p.blocked))
  ) {
    throw new Error('Série horaire invalide.');
  }
  if (!timeline.length) return [];

  const hourly = [...timeline].sort(byTime);
  if (
    hourly.some((point, i) => i > 0 && byTime(point, hourly[i - 1]) !== 3_600_000) ||
    hourly.reduce((sum, p) => sum + p.allowed, 0) !== allowed ||
    hourly.reduce((sum, p) => sum + p.blocked, 0) !== blocked
  ) {
    throw new Error('Série horaire incohérente.');
  }
  return hourly;
}

export function toDashboard(data: AdminStatsResponse | null): DashboardStats | null {
  if (data === null) return null;
  const {
    total,
    allowed,
    blocked,
    total_clients,
    total_groups,
    active_lists,
    top_blocked,
    top_clients,
    recent_queries,
  } = data;

  if (
    ![total, allowed, blocked, total_clients, total_groups, active_lists].every(count) ||
    allowed + blocked !== total ||
    !Array.isArray(top_blocked) ||
    !top_blocked.every(
      (d) => d && text(d.domain) && count(d.hits) && d.hits > 0 && d.hits <= blocked,
    ) ||
    !Array.isArray(top_clients) ||
    !top_clients.every(
      (c) =>
        c &&
        text(c.client_ip) &&
        count(c.total) &&
        c.total > 0 &&
        c.total <= total &&
        count(c.blocked) &&
        c.blocked <= c.total &&
        c.blocked <= blocked &&
        c.total - c.blocked <= allowed,
    ) ||
    !Array.isArray(recent_queries) ||
    recent_queries.length > total ||
    !recent_queries.every(
      (q) =>
        q &&
        date(q.timestamp) &&
        text(q.client_ip) &&
        text(q.domain) &&
        text(q.qtype) &&
        (q.action === 'ALLOWED' || q.action === 'BLOCKED'),
    )
  ) {
    throw new Error('Données du tableau de bord invalides.');
  }

  return {
    total,
    allowed,
    blocked,
    total_clients,
    total_groups,
    active_lists,
    blockRate: total === 0 ? null : blocked / total,
    timeline: hourlyTraffic(data),
    top_blocked: [...top_blocked].sort((a, b) => b.hits - a.hits).slice(0, 5),
    top_clients: [...top_clients].sort((a, b) => b.total - a.total).slice(0, 5),
    recent_queries: [...recent_queries].sort((a, b) => byTime(b, a)).slice(0, 5),
  };
}
