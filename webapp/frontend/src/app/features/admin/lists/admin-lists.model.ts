export type ListType = 'blacklist' | 'whitelist';
export type SourceType = 'local' | 'remote';

export interface ListFields {
  readonly name: string;
  readonly list_type: ListType;
  readonly source_type: SourceType;
  readonly source_url: string | null;
  readonly enabled: boolean;
}

export interface DnsList extends ListFields {
  readonly id: number;
  readonly domain_count: number;
}

export type ListChange = ListFields | Pick<ListFields, 'enabled'>;

export function remoteUrl(value: string): URL | null {
  if (!/^https?:\/\/[^/\s]/i.test(value) || /[\s\\]/u.test(value)) return null;
  try {
    const url = new URL(value);
    return url.hostname && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

export function readList(item: DnsList, expectedId?: number): DnsList {
  if (
    !item ||
    !Number.isSafeInteger(item.id) ||
    item.id < 1 ||
    (expectedId !== undefined && item.id !== expectedId) ||
    typeof item.name !== 'string' ||
    !item.name.trim() ||
    (item.list_type !== 'blacklist' && item.list_type !== 'whitelist') ||
    (item.source_type !== 'local' && item.source_type !== 'remote') ||
    (item.source_url !== null && typeof item.source_url !== 'string') ||
    typeof item.enabled !== 'boolean' ||
    !Number.isSafeInteger(item.domain_count) ||
    item.domain_count < 0
  ) {
    throw new Error('Liste de filtrage invalide.');
  }
  return item;
}

export function readLists(data: DnsList[] | null): DnsList[] {
  if (data === null) return [];
  if (!Array.isArray(data)) throw new Error('Réponse de listes invalide.');
  const items = data.map((item) => readList(item));
  if (
    new Set(items.map((item) => item.id)).size !== items.length ||
    new Set(items.map((item) => item.name)).size !== items.length
  ) {
    throw new Error('Doublon dans les listes de filtrage.');
  }
  return items;
}
