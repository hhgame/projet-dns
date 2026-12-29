import { HttpErrorResponse } from '@angular/common/http';
import { effect, inject, Injectable, Provider } from '@angular/core';
import { map } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { DnsList } from '../lists/admin-lists.model';
import { AdminListsService } from '../lists/admin-lists.service';
import { normalizeDomain } from '../lists/domains/domains.model';
import { DnsException, ExceptionFields, sameException } from './admin-exceptions.model';
import { AdminExceptionsService } from './admin-exceptions.service';

const examples: readonly DnsException[] = [
  { id: 1, domain: 'portail.example.org', list_id: null },
  { id: 2, domain: 'medias.example.org', list_id: 1 },
  { id: 3, domain: 'cours.example.net', list_id: 3 },
  { id: 4, domain: 'bibliotheque.example.org', list_id: null },
  { id: 5, domain: 'conference.example.net', list_id: 6 },
];

@Injectable()
export class DemoAdminExceptionsService extends AdminExceptionsService {
  readonly demo = true;
  private readonly auth = inject(AuthService);
  private readonly lists = inject(AdminListsService);
  private items = [...examples];
  private nextId = examples.length + 1;

  constructor() {
    super();
    effect(() => {
      if (!this.auth.username()) {
        this.items = [...examples];
        this.nextId = examples.length + 1;
      }
    });
  }

  load() {
    return this.lists.getLists().pipe(
      map((lists) => {
        // Comme la suppression en cascade dans PostgreSQL, sans transformer la portée en globale.
        const ids = new Set(lists.map((list) => list.id));
        this.items = this.items.filter((item) => item.list_id === null || ids.has(item.list_id));
        return { lists, exceptions: [...this.items] };
      }),
    );
  }

  create(fields: ExceptionFields) {
    return this.lists.getLists().pipe(
      map((lists) => {
        const data = this.validate(fields, lists);
        const item = { ...data, id: this.nextId++ };
        this.items.push(item);
        return item;
      }),
    );
  }

  update(id: number, change: Partial<ExceptionFields>) {
    return this.lists.getLists().pipe(
      map((lists) => {
        const index = this.index(id);
        const fields = this.validate({ ...this.items[index], ...change }, lists, id);
        const item = { ...fields, id };
        this.items[index] = item;
        return item;
      }),
    );
  }

  remove(id: number) {
    return this.lists.getLists().pipe(
      map(() => {
        this.items.splice(this.index(id), 1);
      }),
    );
  }

  private index(id: number) {
    const index = this.items.findIndex((item) => item.id === id);
    if (index < 0) throw new HttpErrorResponse({ status: 404 });
    return index;
  }

  private validate(
    fields: ExceptionFields,
    lists: readonly DnsList[],
    id?: number,
  ): ExceptionFields {
    const domain = normalizeDomain(fields.domain);
    const list_id = fields.list_id;
    if (
      !domain ||
      (list_id !== null && !lists.some((l) => l.id === list_id && l.list_type === 'blacklist'))
    ) {
      throw new HttpErrorResponse({ status: 422 });
    }
    const normalized = { domain, list_id };
    if (this.items.some((i) => i.id !== id && sameException(i, normalized)))
      throw new HttpErrorResponse({ status: 409 });
    return normalized;
  }
}

export const adminExceptionsProvider: Provider = {
  provide: AdminExceptionsService,
  useClass: DemoAdminExceptionsService,
};
