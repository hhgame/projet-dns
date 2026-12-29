import { DnsList, ListType } from '../lists/admin-lists.model';

export interface GroupFields {
  readonly name: string;
  readonly mode: ListType;
}

export interface DnsGroup extends GroupFields {
  readonly id: number;
  readonly is_default: boolean;
}

export interface GroupRow extends DnsGroup {
  readonly lists: readonly DnsList[];
}

export interface GroupData {
  readonly groups: readonly GroupRow[];
  readonly catalog: readonly DnsList[];
}

export type GroupChange = Partial<GroupFields> & { readonly is_default?: true };
export interface GroupDraft extends GroupFields {
  readonly lists: readonly DnsList[];
}

export function validId(id: number): boolean {
  return Number.isSafeInteger(id) && id > 0;
}

export function readGroup(group: DnsGroup, id?: number): DnsGroup {
  if (
    !group ||
    !validId(group.id) ||
    (id !== undefined && group.id !== id) ||
    typeof group.name !== 'string' ||
    !group.name.trim() ||
    !['blacklist', 'whitelist'].includes(group.mode) ||
    typeof group.is_default !== 'boolean'
  )
    throw new Error('Groupe invalide.');
  return group;
}

export class DefaultGroupError extends Error {}

export function readGroups(data: DnsGroup[]): DnsGroup[] {
  if (!Array.isArray(data)) throw new Error('Tableau de groupes attendu.');
  const groups = data.map((g) => readGroup(g));
  if (groups.filter((g) => g.is_default).length !== 1) throw new DefaultGroupError();
  if (
    new Set(groups.map((g) => g.id)).size !== groups.length ||
    new Set(groups.map((g) => g.name)).size !== groups.length
  )
    throw new Error('Groupe en double.');
  return groups;
}

export function emptyWhitelist(group: GroupDraft): boolean {
  return (
    group.mode === 'whitelist' &&
    !group.lists.some(
      (list) => list.list_type === 'whitelist' && list.enabled && list.domain_count > 0,
    )
  );
}
