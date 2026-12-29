import { Provider } from '@angular/core';
import { AdminLogsService, HttpAdminLogsService } from './admin-logs.service';

export const adminLogsProvider: Provider = {
  provide: AdminLogsService,
  useClass: HttpAdminLogsService,
};
