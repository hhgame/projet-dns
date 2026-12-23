import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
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

  afterEach(() => http.verify());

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
    request.flush({ message: 'Détail interne' }, { status, statusText: 'Erreur' });
    fixture.detectChanges();
    expect(page.querySelector('[role=alert]')?.textContent).toContain(message);
    expect(page.textContent).not.toContain('Détail interne');
    expect(button.disabled).toBe(false);
    expect(TestBed.inject(AuthService).hasAdminAccess()).toBe(false);
  });
});
