import { Provider } from '@angular/core';
import { AdminStatsService, HttpAdminStatsService } from './admin-stats.service';

export const adminStatsProvider: Provider = {
  provide: AdminStatsService,
  useClass: HttpAdminStatsService,
};
