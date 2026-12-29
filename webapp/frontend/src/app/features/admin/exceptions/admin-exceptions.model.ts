import { DnsList } from '../lists/admin-lists.model';
import { normalizeDomain } from '../lists/domains/domains.model';

export interface ExceptionFields {
  readonly domain: string;
  readonly list_id: number | null;
}

export interface DnsException extends ExceptionFields {
  readonly id: number;
}

export interface ExceptionData {
  readonly exceptions: readonly DnsException[];
  readonly lists: readonly DnsList[];
}

export function sameException(a: ExceptionFields, b: ExceptionFields): boolean {
  return a.list_id === b.list_id && a.domain === b.domain;
}

export function validId(id: number): boolean {
  return Number.isSafeInteger(id) && id > 0;
}

export function readException(item: DnsException, id?: number): DnsException {
  if (
    !item ||
    !validId(item.id) ||
    (id !== undefined && item.id !== id) ||
    (item.list_id !== null && !validId(item.list_id)) ||
    typeof item.domain !== 'string' ||
    normalizeDomain(item.domain) !== item.domain
  )
    throw new Error('Exception invalide.');
  return item;
}

export function readExceptions(items: DnsException[]): DnsException[] {
  if (!Array.isArray(items)) throw new Error('Tableau d’exceptions attendu.');
  const ids = new Set<number>();
  const rules = new Set<string>();
  for (const item of items) {
    readException(item);
    const key = item.list_id + ':' + item.domain;
    if (ids.has(item.id) || rules.has(key)) throw new Error('Exception en double.');
    ids.add(item.id);
    rules.add(key);
  }
  return items;
}
