export type Decision = 'ALLOWED' | 'BLOCKED';
export type FilterMode = 'blacklist' | 'whitelist';

// Contrat provisoire de GET /api/me/activity. Le serveur identifie et filtre la source.
export interface ActivityResponse {
  readonly client_ip: string;
  readonly group_name: string;
  readonly group_mode: FilterMode;
  readonly total: number;
  readonly allowed: number;
  readonly blocked: number;
  readonly block_rate?: number;
  readonly logs: readonly {
    readonly timestamp: string;
    readonly client_ip?: string;
    readonly domain: string;
    readonly qtype: string;
    readonly action: Decision;
  }[];
}

export interface DnsQuery {
  readonly timestamp: number;
  readonly domain: string;
  readonly type: string;
  readonly decision: Decision;
}

export interface PersonalActivity {
  readonly ip: string;
  readonly group: string;
  readonly mode: FilterMode;
  readonly total: number;
  readonly allowed: number;
  readonly blocked: number;
  readonly blockRate: number | null;
  readonly queries: readonly DnsQuery[];
}

function hasText(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

export function toActivity(data: ActivityResponse | null): PersonalActivity | null {
  if (data === null) return null;

  const { client_ip, group_name, group_mode, total, allowed, blocked, logs } = data;
  if (
    !hasText(client_ip) ||
    !hasText(group_name) ||
    (group_mode !== 'blacklist' && group_mode !== 'whitelist') ||
    ![total, allowed, blocked].every((n) => Number.isSafeInteger(n) && n >= 0) ||
    allowed + blocked !== total ||
    !Array.isArray(logs) ||
    logs.length > total
  ) {
    throw new Error('Données d’activité incohérentes.');
  }

  const queries = logs.map((log): DnsQuery => {
    const timestamp = hasText(log?.timestamp) ? Date.parse(log.timestamp) : NaN;
    if (
      !log ||
      (log.client_ip !== undefined && log.client_ip !== client_ip) ||
      !hasText(log.domain) ||
      !hasText(log.qtype) ||
      !Number.isFinite(timestamp) ||
      (log.action !== 'ALLOWED' && log.action !== 'BLOCKED')
    ) {
      throw new Error('Historique DNS invalide.');
    }

    return {
      timestamp,
      domain: log.domain,
      type: log.qtype,
      decision: log.action,
    };
  });

  return {
    ip: client_ip,
    group: group_name,
    mode: group_mode,
    total,
    allowed,
    blocked,
    blockRate: total === 0 ? null : blocked / total,
    queries: queries.sort((a, b) => b.timestamp - a.timestamp),
  };
}
