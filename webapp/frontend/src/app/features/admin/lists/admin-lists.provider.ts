import { Provider } from '@angular/core';
import { AdminListsService, HttpAdminListsService } from './admin-lists.service';

export const adminListsProvider: Provider = {
  provide: AdminListsService,
  useClass: HttpAdminListsService,
};
