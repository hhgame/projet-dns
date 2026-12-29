export type LogAction = 'ALLOWED' | 'BLOCKED';
export type LogOrder = 'asc' | 'desc';

export interface DnsLog {
  readonly id: number;
  readonly timestamp: string;
  readonly client_ip: string;
  readonly domain: string;
  readonly qtype: string;
  readonly group_name: string;
  readonly action: LogAction;
  readonly reason: string;
  readonly matched_list_name: string | null;
}

export interface LogsPage {
  readonly items: readonly DnsLog[];
  readonly total: number;
}

export const pageSize = 10;

export interface LogsQuery {
  readonly offset: number;
  readonly order: LogOrder;
  readonly ip: string;
  readonly domain: string;
  readonly group_name: string;
  readonly action: LogAction | '';
  readonly from: string;
  readonly to: string;
}

// Les dates saisies sont inclusives, la borne de fin envoyée à FastAPI est exclusive.
export function dayBoundary(day: string, nextDay = false): string {
  if (!day) return '';
  const date = new Date(day + 'T00:00:00');
  if (nextDay) date.setDate(date.getDate() + 1);
  return date.toISOString();
}

function nonEmpty(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function validLog(item: DnsLog): boolean {
  return (
    !!item &&
    Number.isSafeInteger(item.id) &&
    item.id > 0 &&
    nonEmpty(item.timestamp) &&
    Number.isFinite(Date.parse(item.timestamp)) &&
    [item.client_ip, item.domain, item.qtype, item.group_name].every(nonEmpty) &&
    (item.action === 'ALLOWED' || item.action === 'BLOCKED') &&
    typeof item.reason === 'string' &&
    (item.matched_list_name === null || nonEmpty(item.matched_list_name))
  );
}

export function readPage(data: LogsPage | null, offset: number): LogsPage {
  if (data === null) return { items: [], total: 0 };
  if (
    !Number.isSafeInteger(data.total) ||
    data.total < 0 ||
    !Array.isArray(data.items) ||
    data.items.length !== Math.min(pageSize, Math.max(0, data.total - offset)) ||
    !data.items.every(validLog) ||
    new Set(data.items.map((item) => item.id)).size !== data.items.length
  ) {
    throw new Error('Page de journaux invalide.');
  }
  return data;
}

const formatDate = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short' }).format;
const formatTime = new Intl.DateTimeFormat('fr-FR', { timeStyle: 'medium' }).format;

export function logRow(item: DnsLog) {
  const instant = Date.parse(item.timestamp);
  const blocked = item.action === 'BLOCKED';
  const fallback =
    item.reason === 'whitelist:not-allowed' ? 'Hors liste blanche' : 'Non renseignée';
  return {
    id: item.id,
    timestamp: item.timestamp,
    date: formatDate(instant),
    time: formatTime(instant),
    ip: item.client_ip,
    domain: item.domain,
    type: item.qtype,
    group: item.group_name,
    blocked,
    decision: blocked ? 'Bloquée' : 'Autorisée',
    list: blocked ? (item.matched_list_name ?? fallback) : '—',
  };
}

export type LogRow = ReturnType<typeof logRow>;
