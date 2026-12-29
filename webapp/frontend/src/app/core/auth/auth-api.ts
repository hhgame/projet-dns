import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

export interface Credentials {
  username: string;
  password: string;
}

export interface LoginResponse {
  username: string;
  role: string;
  token_type: string;
  access_token: string;
  expires_in: number;
}

export abstract class AuthApi {
  readonly simulated: boolean = false;
  readonly notice: string | null = null;
  abstract login(credentials: Credentials): Observable<LoginResponse>;
  abstract logout(token: string): Observable<void>;
}

@Injectable()
export class HttpAuthApi extends AuthApi {
  private readonly http = inject(HttpClient);

  login(credentials: Credentials): Observable<LoginResponse> {
    return this.http.post<LoginResponse>('/api/auth/login', credentials, { timeout: 10000 });
  }

  logout(token: string): Observable<void> {
    return this.http.post<void>('/api/auth/logout', null, {
      headers: { Authorization: `Bearer ${token}` },
      timeout: 10000,
    });
  }
}
