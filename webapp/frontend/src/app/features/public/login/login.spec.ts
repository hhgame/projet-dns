import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { AuthApi, HttpAuthApi } from '../../../core/auth/auth-api';
import { AuthService } from '../../../core/auth/auth.service';
import { Login } from './login';

describe('Formulaire de connexion', () => {
  let fixture: ComponentFixture<Login>;
  let http: HttpTestingController;
  let page: HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [Login],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthApi, useClass: HttpAuthApi },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Login);
    page = fixture.nativeElement;
    fixture.detectChanges();
  });

  afterEach(() => {
    vi.useRealTimers();
    http.verify();
  });

  function enter(id: string, value: string) {
    const input = page.querySelector<HTMLInputElement>('#' + id)!;
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }

  function submit() {
    page.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    fixture.detectChanges();
  }

  it('signale les champs invalides et place le focus sans appel HTTP', () => {
    submit();
    expect(page.querySelectorAll('input[aria-invalid="true"]')).toHaveLength(2);
    expect(document.activeElement?.id).toBe('username');
    enter('username', '   ');
    enter('password', 'court');
    submit();
    expect(page.querySelector('#username-error')?.textContent).toContain('Saisissez');
    expect(page.querySelector('#password-error')?.textContent).toContain('8 et 128');
    enter('username', 'admin');
    submit();
    expect(document.activeElement?.id).toBe('password');
  });

  it.each([
    [401, 'Identifiant ou mot de passe incorrect.'],
    [403, 'Identifiant ou mot de passe incorrect.'],
    [422, 'Format de connexion refusé'],
    [429, 'Trop de tentatives'],
    [503, 'Service de connexion indisponible'],
  ] as const)('traite le statut %i et empêche le double envoi', (status, message) => {
    enter('username', '  test  ');
    enter('password', ' test-pass ');
    submit();
    submit();
    const request = http.expectOne('/api/auth/login');
    expect(request.request.body).toEqual({ username: 'test', password: ' test-pass ' });
    expect(page.querySelector<HTMLInputElement>('#password')!.value).toBe('');
    const button = page.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    expect(button.disabled).toBe(true);
    request.flush({ detail: 'Détail interne' }, { status, statusText: 'Erreur' });
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain(message);
    expect(page.textContent).not.toContain('Détail interne');
    expect(button.disabled).toBe(false);
    expect(TestBed.inject(AuthService).hasAdminAccess()).toBe(false);
  });

  it('refuse les caractères non ASCII avant toute conversion et vérifie les limites après nettoyage', () => {
    enter('password', ' test-pass ');
    for (const username of [
      ' ab  ',
      'a'.repeat(65),
      'élève',
      'abK',
      'test user',
      'nom@mail',
      'a/b',
    ]) {
      enter('username', username);
      submit();
      expect(page.querySelector('#username-error')?.textContent).toContain('3 à 64');
      http.expectNone('/api/auth/login');
    }
    const username = 'A.b-_9' + 'Z'.repeat(58);
    enter('username', '  ' + username + '  ');
    submit();
    const req = http.expectOne('/api/auth/login');
    expect(req.request.body).toEqual({ username: username.toLowerCase(), password: ' test-pass ' });
    req.flush(null, { status: 401, statusText: 'Unauthorized' });
  });

  it('compte le mot de passe en unités UTF-16 sans le tronquer', () => {
    enter('username', 'ABC');
    for (const invalid of ['😀'.repeat(3) + 'a', '😀'.repeat(64) + 'a', 'a'.repeat(129)]) {
      enter('password', invalid);
      submit();
      expect(page.querySelector('#password-error')).not.toBeNull();
      http.expectNone('/api/auth/login');
    }
    for (const password of ['😀'.repeat(4), '😀'.repeat(64)]) {
      enter('password', password);
      submit();
      const req = http.expectOne('/api/auth/login');
      expect(req.request.body).toEqual({ username: 'abc', password });
      req.flush(null, { status: 401, statusText: 'Unauthorized' });
    }
  });

  function limited(header: string) {
    enter('username', 'Admin');
    enter('password', 'test-pass');
    submit();
    http
      .expectOne({ method: 'POST', url: '/api/auth/login' })
      .flush(
        { detail: 'Détail interne' },
        { status: 429, statusText: 'Too Many Requests', headers: { 'retry-after': header } },
      );
    fixture.detectChanges();
    expect(page.textContent).not.toContain('Détail interne');
    return page.querySelector<HTMLButtonElement>('button[type=submit]')!;
  }

  it('respecte Retry-After même après une saisie ou une soumission clavier, sans renvoi automatique', () => {
    vi.useFakeTimers();
    const button = limited(' 56 ');
    expect(button.disabled).toBe(true);
    expect(button.textContent).toContain('56 s');
    enter('password', 'next-pass');
    submit();
    expect(page.querySelector('[role=alert]')?.textContent).toContain('Trop de tentatives');
    vi.advanceTimersByTime(55000);
    fixture.detectChanges();
    expect(button.textContent).toContain('1 s');
    expect(button.disabled).toBe(true);
    vi.advanceTimersByTime(1000);
    fixture.detectChanges();
    expect(button.disabled).toBe(false);
    expect(page.querySelector('[role=alert]')).toBeNull();
    http.expectNone('/api/auth/login');
    submit();
    http.expectOne('/api/auth/login').flush(null, { status: 401, statusText: 'Unauthorized' });
  });

  it('accepte une date HTTP et annule le décompte à la fermeture du formulaire', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-27T09:00:00Z'));
    const button = limited('Sun, 27 Dec 2026 09:00:03 GMT');
    expect(button.textContent).toContain('3 s');
    fixture.destroy();
    // Laisser Angular terminer le rendu déjà planifié sans attendre la première seconde.
    vi.advanceTimersByTime(100);
    expect(vi.getTimerCount()).toBe(0);
  });

  it.each(['0', '-1', '1.5', '2 secondes', '9'.repeat(40), 'Sun, 27 Dec 1998 10:00:00 GMT'])(
    'ignore un Retry-After inexploitable (%s)',
    (header) => {
      const button = limited(header);
      expect(button.disabled).toBe(false);
      expect(page.querySelector('[role=alert]')?.textContent).toContain('Trop de tentatives');
    },
  );
});
