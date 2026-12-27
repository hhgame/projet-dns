import { Provider } from '@angular/core';
import { AdminGroupsService, HttpAdminGroupsService } from './admin-groups.service';

export const adminGroupsProvider: Provider = {
  provide: AdminGroupsService,
  useClass: HttpAdminGroupsService,
};
