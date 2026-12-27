import { HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable, Provider } from '@angular/core';
import { map } from 'rxjs';
import { AdminListsService } from '../lists/admin-lists.service';
import { DemoAdminListsService } from '../lists/admin-lists.provider.demo';
import { GroupChange, GroupFields } from './admin-groups.model';
import { AdminGroupsService } from './admin-groups.service';

@Injectable()
export class DemoAdminGroupsService extends AdminGroupsService {
  readonly demo = true;
  private readonly lists = inject(AdminListsService) as DemoAdminListsService;

  getGroups() {
    return this.lists.getLists().pipe(map(() => this.lists.groups.groups));
  }

  get clients() {
    return this.lists.groups.clients;
  }

  load() {
    return this.lists
      .getLists()
      .pipe(map((catalog) => ({ catalog, groups: this.lists.groups.rows(catalog) })));
  }
  create(fields: GroupFields) {
    return this.lists.getLists().pipe(map(() => this.lists.groups.create(fields)));
  }
  update(id: number, change: GroupChange) {
    return this.lists
      .getLists()
      .pipe(map((catalog) => this.lists.groups.update(id, change, catalog)));
  }
  remove(id: number) {
    return this.lists.getLists().pipe(map(() => this.lists.groups.remove(id)));
  }
  setList(id: number, listId: number, linked: boolean) {
    return this.lists.getLists().pipe(
      map((catalog) => {
        const list = catalog.find((l) => l.id === listId);
        if (!list) throw new HttpErrorResponse({ status: 404 });
        if (linked) this.lists.groups.attach(id, list);
        else this.lists.groups.detach(id, list, catalog);
      }),
    );
  }
}

export const adminGroupsProvider: Provider = {
  provide: AdminGroupsService,
  useClass: DemoAdminGroupsService,
};
