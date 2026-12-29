import { HttpErrorResponse } from '@angular/common/http';
import { DnsGroup, validId } from '../groups/admin-groups.model';
import { ClientFields, DnsClient, normalizeIp } from './admin-clients.model';

function reject(status: number): never {
  throw new HttpErrorResponse({ status });
}

export class DemoClients {
  private items: DnsClient[] = [
    { id: 1, name: 'Accueil', ip_address: '192.0.2.17', group_id: 1 },
    { id: 2, name: 'Salle de cours 12', ip_address: '192.0.2.35', group_id: 2 },
    { id: 3, name: 'Bibliothèque', ip_address: '2001:db8::17', group_id: 1 },
    { id: 4, name: 'Poste de prêt', ip_address: '198.51.100.24', group_id: 3 },
    { id: 5, name: '', ip_address: '2001:db8:1::40', group_id: 1 },
  ];
  private nextId = this.items.length + 1;

  all() {
    return [...this.items];
  }

  references(groupId: number) {
    return this.items.some((item) => item.group_id === groupId);
  }

  private index(id: number) {
    const index = this.items.findIndex((item) => item.id === id);
    return index < 0 ? reject(404) : index;
  }

  private validate(fields: ClientFields, groups: readonly DnsGroup[], id?: number): ClientFields {
    const ip_address = normalizeIp(fields.ip_address);
    if (!ip_address || !validId(fields.group_id)) reject(422);
    if (!groups.some((group) => group.id === fields.group_id)) reject(404);
    if (this.items.some((item) => item.id !== id && item.ip_address === ip_address)) reject(409);
    return { ip_address, name: fields.name.trim(), group_id: fields.group_id };
  }

  create(fields: ClientFields, groups: readonly DnsGroup[]) {
    const data = this.validate(fields, groups);
    const item = { ...data, id: this.nextId++ };
    this.items.push(item);
    return item;
  }

  update(id: number, change: Partial<ClientFields>, groups: readonly DnsGroup[]) {
    const index = this.index(id);
    const item = { ...this.validate({ ...this.items[index], ...change }, groups, id), id };
    this.items[index] = item;
    return item;
  }

  remove(id: number) {
    this.items.splice(this.index(id), 1);
  }
}
