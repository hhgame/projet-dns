import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { firstValueFrom } from 'rxjs';
import { vi } from 'vitest';
import { routes } from '../../app.routes';
import { authProvider } from '../../core/auth/auth.provider.development';
import { AuthService } from '../../core/auth/auth.service';

describe('Administration avec simulation de développement', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        authProvider,
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
  });

  it('refuse un mot de passe erroné sans ouvrir de session', async () => {
    const auth = TestBed.inject(AuthService);
    await expect(
      firstValueFrom(auth.login({ username: 'admin', password: 'mot-de-passe-invalide' })),
    ).rejects.toMatchObject({ status: 401 });
    expect(auth.hasAdminAccess()).toBe(false);
  });

  it('ouvre le tableau de bord et protège les routes après déconnexion', async () => {
    const harness = await RouterTestingHarness.create('/login');
    const login = harness.routeNativeElement!;
    expect(login.textContent).toContain('Simulation locale');
    for (const [id, value] of [
      ['username', 'admin'],
      ['password', 'Vigie-Demo-21!'],
    ]) {
      const field = login.querySelector<HTMLInputElement>('#' + id)!;
      field.value = value;
      field.dispatchEvent(new Event('input'));
    }
    login.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
    const router = TestBed.inject(Router);
    await vi.waitFor(() => expect(router.url).toBe('/admin/dashboard'), { timeout: 3000 });
    await harness.fixture.whenStable();
    const page = harness.routeNativeElement!;
    expect(page.querySelector('h1')?.textContent).toBe('Tableau de bord');
    expect(page.querySelector('.username')?.textContent).toBe('admin');
    expect(TestBed.inject(AuthService).adminToken()).toBeNull();
    await vi.waitFor(() => expect(page.querySelectorAll('app-dashboard tbody tr')).toHaveLength(5));

    await harness.navigateByUrl('/login');
    expect(router.url).toBe('/admin/dashboard');
    await harness.navigateByUrl('/');
    const home = harness.routeNativeElement!;
    expect(home.querySelector('main h1')?.textContent).toBe('Filtrage DNS');
    const link = home.querySelector<HTMLAnchorElement>('header a[href="/admin/dashboard"]')!;
    expect(link.textContent.trim()).toBe('Espace administrateur');
    link.click();
    await harness.fixture.whenStable();
    expect(router.url).toBe('/admin/dashboard');

    harness.routeNativeElement!.querySelector<HTMLButtonElement>('aside button')!.click();
    await harness.fixture.whenStable();
    expect(router.url).toBe('/login');
    expect(TestBed.inject(AuthService).hasAdminAccess()).toBe(false);
    await harness.navigateByUrl('/admin/logs');
    expect(router.url).toBe('/login');
    await harness.navigateByUrl('/admin/lists');
    expect(router.url).toBe('/login');
    await harness.navigateByUrl('/admin/exceptions');
    expect(router.url).toBe('/login');
    await harness.navigateByUrl('/admin/groups');
    expect(router.url).toBe('/login');
    await harness.navigateByUrl('/admin/clients');
    expect(router.url).toBe('/login');
    expect(harness.routeNativeElement!.querySelector('aside')).toBeNull();
  });

  it('ouvre les six rubriques et signale les données indisponibles en session locale', async () => {
    await firstValueFrom(
      TestBed.inject(AuthService).login({ username: 'admin', password: 'Vigie-Demo-21!' }),
    );
    const harness = await RouterTestingHarness.create('/admin/dashboard');
    const page = harness.routeNativeElement!;
    const links = [...page.querySelectorAll<HTMLAnchorElement>('nav a')];
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      '/admin/dashboard',
      '/admin/lists',
      '/admin/exceptions',
      '/admin/groups',
      '/admin/clients',
      '/admin/logs',
    ]);

    for (const link of links) {
      await harness.navigateByUrl(link.pathname);
      await harness.fixture.whenStable();
      if (link.pathname === '/admin/lists') {
        expect(page.querySelector('app-admin-lists h1')?.textContent).toBe('Listes de filtrage');
        expect(page.querySelector('app-admin-lists tbody')).toBeNull();
        expect(page.querySelector('app-admin-lists [role=alert]')?.textContent).toContain(
          'démonstration',
        );
      } else {
        expect(page.querySelector('h1')?.textContent).toBe(
          link.pathname === '/admin/logs' ? 'Journaux DNS' : link.textContent.trim(),
        );
      }
      if (link.pathname === '/admin/logs') {
        expect(page.querySelector('app-admin-logs')).not.toBeNull();
        expect(page.querySelector('app-admin-logs tbody')).toBeNull();
      }
      if (['/admin/exceptions', '/admin/groups', '/admin/clients'].includes(link.pathname)) {
        const component = 'app-admin-' + link.pathname.split('/').pop();
        expect(page.querySelector(component + ' [role=alert]')?.textContent).toContain(
          'démonstration',
        );
        expect(page.querySelector(component + ' tbody')).toBeNull();
      }
      expect(link.getAttribute('aria-current')).toBe('page');
    }
  });
});
