import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { vi } from 'vitest';
import { AuthApi, HttpAuthApi, LoginResponse } from './auth-api';
import { AuthService } from './auth.service';

describe('AuthService avec contrat HTTP', () => {
  const credentials = { username: 'test', password: 'test-password' };
  const response: LoginResponse = {
    username: 'test',
    role: 'ADMIN',
    access_token: 'test-token',
    token_type: 'Bearer',
    expires_in: 900,
  };
  let auth: AuthService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthApi, useClass: HttpAuthApi },
      ],
    });
    auth = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    vi.useRealTimers();
    http.verify();
  });

  function login(data: unknown) {
    const result = firstValueFrom(auth.login(credentials));
    const request = http.expectOne({ method: 'POST', url: '/api/auth/login' });
    expect(request.request.body).toEqual(credentials);
    expect(request.request.headers.has('Authorization')).toBe(false);
    request.flush(data as object);
    return result;
  }

  it('normalise les accès directs au service et accepte la réponse de session FastAPI', async () => {
    await expect(
      firstValueFrom(auth.login({ ...credentials, username: 'teKt' })),
    ).rejects.toMatchObject({ status: 422 });
    await expect(
      firstValueFrom(auth.login({ ...credentials, password: 'court' })),
    ).rejects.toMatchObject({ status: 422 });
    http.expectNone('/api/auth/login');
    const result = firstValueFrom(
      auth.login({ username: '  TEST  ', password: '  test-password  ' }),
    );
    const request = http.expectOne({ method: 'POST', url: '/api/auth/login' });
    expect(request.request.body).toEqual({ username: 'test', password: '  test-password  ' });
    const token = 'x'.repeat(41) + '-_';
    request.flush({ ...response, access_token: token });
    await result;
    expect(auth.adminToken()).toBe(token);
  });

  it('envoie le jeton à la déconnexion et ferme la session même en cas d’erreur réseau', async () => {
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    await login(response);
    expect(auth.hasAdminAccess()).toBe(true);
    expect(auth.username()).toBe('test');
    auth.logout();
    expect(auth.hasAdminAccess()).toBe(false);
    const request = http.expectOne({ method: 'POST', url: '/api/auth/logout' });
    expect(request.request.headers.get('Authorization')).toBe('Bearer test-token');
    expect(request.request.body).toBeNull();
    request.error(new ProgressEvent('error'));
    expect(auth.username()).toBeNull();
    expect(navigate).toHaveBeenCalledWith('/login', { replaceUrl: true });
  });

  it.each([
    { ...response, role: 'USER' },
    { ...response, access_token: '' },
    { ...response, expires_in: 0 },
    { ...response, expires_in: '900' },
    { ...response, token_type: 'Basic' },
    {},
  ])('refuse les réponses non conformes ou sans rôle administrateur', async (data) => {
    await expect(login(data)).rejects.toBeDefined();
    expect(auth.hasAdminAccess()).toBe(false);
  });

  it('bloque une session expirée même si le navigateur retarde la minuterie', async () => {
    vi.useFakeTimers();
    await login(response);
    vi.setSystemTime(Date.now() + 901000);
    expect(auth.hasAdminAccess()).toBe(false);
  });

  it('quitte l’administration à l’expiration', async () => {
    vi.useFakeTimers();
    const router = TestBed.inject(Router);
    vi.spyOn(router, 'url', 'get').mockReturnValue('/admin/logs');
    const navigate = vi.spyOn(router, 'navigateByUrl').mockResolvedValue(true);
    await login(response);
    vi.advanceTimersByTime(900000);
    expect(auth.username()).toBeNull();
    expect(navigate).toHaveBeenCalledWith('/login', { replaceUrl: true });
  });
});
