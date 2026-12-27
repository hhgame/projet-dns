import { inject, Injectable, Provider } from '@angular/core';
import { map } from 'rxjs';
import { AdminGroupsService } from '../groups/admin-groups.service';
import { DemoAdminGroupsService } from '../groups/admin-groups.provider.demo';
import { ClientFields } from './admin-clients.model';
import { AdminClientsService } from './admin-clients.service';

@Injectable()
export class DemoAdminClientsService extends AdminClientsService {
  readonly demo = true;
  private readonly groups = inject(AdminGroupsService) as DemoAdminGroupsService;

  load() {
    return this.groups
      .getGroups()
      .pipe(map((groups) => ({ groups, clients: this.groups.clients.all() })));
  }
  create(fields: ClientFields) {
    return this.groups
      .getGroups()
      .pipe(map((groups) => this.groups.clients.create(fields, groups)));
  }
  update(id: number, change: Partial<ClientFields>) {
    return this.groups
      .getGroups()
      .pipe(map((groups) => this.groups.clients.update(id, change, groups)));
  }
  remove(id: number) {
    return this.groups.getGroups().pipe(map(() => this.groups.clients.remove(id)));
  }
}
export const adminClientsProvider: Provider = {
  provide: AdminClientsService,
  useClass: DemoAdminClientsService,
};
