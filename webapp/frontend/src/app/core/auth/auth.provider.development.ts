import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, isDevMode, Provider } from '@angular/core';
import { map, Observable, of, timer } from 'rxjs';
import { AuthApi, Credentials, LoginResponse } from './auth-api';

// Ce fichier remplace auth.provider.ts en développement et en démonstration.
@Injectable()
export class SimulatedAuthApi extends AuthApi {
  override readonly simulated = true;
  override readonly notice = 'Simulation locale · Développement';

  login({ username, password }: Credentials): Observable<LoginResponse> {
    const valid = isDevMode() && username === 'admin' && password === 'Vigie-Demo-21!';
    return timer(300).pipe(
      map(() => {
        if (!valid) {
          throw new HttpErrorResponse({ status: 401 });
        }
        return {
          username,
          role: 'ADMIN',
          token_type: 'Bearer',
          access_token: 'vigie-local-simulation',
          expires_in: 900,
        };
      }),
    );
  }

  logout(): Observable<void> {
    return of(undefined);
  }
}

export const authProvider: Provider = { provide: AuthApi, useClass: SimulatedAuthApi };
