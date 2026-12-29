import { Provider } from '@angular/core';
import { AuthApi, HttpAuthApi } from './auth-api';

export const authProvider: Provider = { provide: AuthApi, useClass: HttpAuthApi };
