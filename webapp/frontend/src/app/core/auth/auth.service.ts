import { HttpErrorResponse } from '@angular/common/http';
import { computed, inject, Injectable, OnDestroy, signal } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, EMPTY, map, Observable, throwError } from 'rxjs';
import { AuthApi, Credentials, LoginResponse } from './auth-api';
import { normalizeUsername, validPassword } from './login-credentials';

interface AdminSession {
  username: string;
  token: string;
  expiresAt: number;
}

@Injectable({ providedIn: 'root' })
export class AuthService implements OnDestroy {
  private readonly api = inject(AuthApi);
  private readonly router = inject(Router);
  private readonly session = signal<AdminSession | null>(null);
  private expiryTimer?: ReturnType<typeof setTimeout>;

  readonly notice = this.api.notice;
  readonly username = computed(() => this.session()?.username ?? null);

  hasAdminAccess(): boolean {
    const session = this.session();
    return session !== null && Date.now() < session.expiresAt;
  }

  adminToken(): string | null {
    // Une session simulée permet la navigation locale, sans autoriser d’appel HTTP.
    if (this.api.simulated || !this.hasAdminAccess()) return null;
    return this.session()?.token ?? null;
  }

  login({ username, password }: Credentials): Observable<void> {
    const normalized = normalizeUsername(username);
    if (!normalized || !validPassword(password)) {
      return throwError(() => new HttpErrorResponse({ status: 422 }));
    }
    return this.api
      .login({ username: normalized, password })
      .pipe(map((response) => this.startSession(response)));
  }

  endSession(): void {
    this.clearSession();
    void this.router.navigateByUrl('/login', { replaceUrl: true });
  }

  logout(): void {
    const session = this.session();
    this.endSession();
    if (session) {
      // La déconnexion locale reste effective même si le serveur est indisponible.
      this.api
        .logout(session.token)
        .pipe(catchError(() => EMPTY))
        .subscribe();
    }
  }

  ngOnDestroy(): void {
    this.clearSession();
  }

  private startSession(response: LoginResponse): void {
    if (
      !response ||
      typeof response.username !== 'string' ||
      !response.username.trim() ||
      response.token_type !== 'Bearer' ||
      typeof response.access_token !== 'string' ||
      !/^\S+$/.test(response.access_token) ||
      !Number.isInteger(response.expires_in) ||
      response.expires_in <= 0 ||
      response.expires_in > 86400
    ) {
      throw new Error('Réponse de connexion invalide.');
    }

    if (response.role !== 'ADMIN') {
      throw new HttpErrorResponse({ status: 403 });
    }

    const duration = response.expires_in * 1000;
    clearTimeout(this.expiryTimer);
    this.session.set({
      username: response.username,
      token: response.access_token,
      expiresAt: Date.now() + duration,
    });
    this.expiryTimer = setTimeout(() => {
      this.clearSession();
      if (this.router.url.startsWith('/admin')) {
        void this.router.navigateByUrl('/login', { replaceUrl: true });
      }
    }, duration);
  }

  private clearSession(): void {
    clearTimeout(this.expiryTimer);
    this.session.set(null);
  }
}
