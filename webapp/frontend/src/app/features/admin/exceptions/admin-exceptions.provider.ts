import { Provider } from '@angular/core';
import { AdminExceptionsService, HttpAdminExceptionsService } from './admin-exceptions.service';

export const adminExceptionsProvider: Provider = {
  provide: AdminExceptionsService,
  useClass: HttpAdminExceptionsService,
};
