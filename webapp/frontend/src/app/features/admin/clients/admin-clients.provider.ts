import { Provider } from '@angular/core';
import { AdminClientsService, HttpAdminClientsService } from './admin-clients.service';

export const adminClientsProvider: Provider = {
  provide: AdminClientsService,
  useClass: HttpAdminClientsService,
};
