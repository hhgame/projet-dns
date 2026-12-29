import { HttpErrorResponse } from '@angular/common/http';
import { DemoClients } from '../clients/clients.demo';
import { DnsList } from '../lists/admin-lists.model';
import { DnsGroup, GroupChange, GroupFields, GroupRow, emptyWhitelist } from './admin-groups.model';

export const initialGroups: readonly DnsGroup[] = [
  { id: 1, name: 'Default', mode: 'blacklist', is_default: true },
  { id: 2, name: 'Mineurs', mode: 'whitelist', is_default: false },
  { id: 3, name: 'Invités', mode: 'blacklist', is_default: false },
  { id: 4, name: 'Kiosques', mode: 'whitelist', is_default: false },
];

function reject(status: number): never {
  throw new HttpErrorResponse({ status });
}

// Les groupes et leurs clients sont réinitialisés ensemble à la déconnexion.
export class DemoGroups {
  readonly clients = new DemoClients();
  private items = [...initialGroups];
  private nextId = initialGroups.length + 1;
  private links = new Map<number, Set<number>>([
    [1, new Set([1, 3, 7])],
    [2, new Set([2, 4])],
    [3, new Set([5, 6])],
    [4, new Set([9])],
  ]);

  get groups(): readonly DnsGroup[] {
    return this.items;
  }

  private find(id: number) {
    return this.items.find((g) => g.id === id) ?? reject(404);
  }

  rows(catalog: readonly DnsList[]): GroupRow[] {
    return this.items.map((g) => ({
      ...g,
      lists: catalog.filter((l) => this.links.get(g.id)?.has(l.id)),
    }));
  }

  private validate(fields: GroupFields, id?: number) {
    if (!fields.name.trim() || !['blacklist', 'whitelist'].includes(fields.mode)) reject(422);
    if (this.items.some((g) => g.id !== id && g.name === fields.name.trim())) reject(409);
  }

  create(fields: GroupFields) {
    this.validate(fields);
    const group = {
      id: this.nextId++,
      name: fields.name.trim(),
      mode: fields.mode,
      is_default: false,
    };
    this.items = [...this.items, group];
    this.links.set(group.id, new Set());
    return group;
  }

  update(id: number, change: GroupChange, catalog: readonly DnsList[]) {
    const current = this.find(id);
    const next = { ...current, ...change, name: (change.name ?? current.name).trim() };
    this.validate(next, id);
    const lists = catalog.filter((l) => this.links.get(id)?.has(l.id));
    if (
      (current.is_default && !next.is_default) ||
      lists.some((l) => l.list_type !== next.mode) ||
      ((next.is_default || this.clients.references(id)) && emptyWhitelist({ ...next, lists }))
    )
      reject(409);
    this.items = this.items.map((g) =>
      g.id === id ? next : next.is_default ? { ...g, is_default: false } : g,
    );
    return next;
  }

  remove(id: number) {
    if (this.find(id).is_default || this.clients.references(id)) reject(409);
    this.items = this.items.filter((g) => g.id !== id);
    this.links.delete(id);
  }

  attach(groupId: number, list: DnsList) {
    if (this.find(groupId).mode !== list.list_type) reject(409);
    this.links.get(groupId)!.add(list.id);
  }

  detach(groupId: number, list: DnsList, catalog: readonly DnsList[]) {
    this.find(groupId);
    this.checkRemoval(list, catalog, groupId);
    this.links.get(groupId)!.delete(list.id);
  }

  checkRemoval(list: DnsList, catalog: readonly DnsList[], groupId?: number) {
    for (const group of this.rows(catalog)) {
      if (groupId !== undefined && group.id !== groupId) continue;
      if (
        (group.is_default || this.clients.references(group.id)) &&
        !emptyWhitelist(group) &&
        emptyWhitelist({ ...group, lists: group.lists.filter((l) => l.id !== list.id) })
      )
        reject(409);
    }
  }

  checkType(id: number) {
    if ([...this.links.values()].some((ids) => ids.has(id))) reject(409);
  }

  forget(id: number) {
    for (const ids of this.links.values()) ids.delete(id);
  }
}
