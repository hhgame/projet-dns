import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';
import { authProvider } from './core/auth/auth.provider.development';

describe('Portail public', () => {
  let fixture: ComponentFixture<App>;
  let page: HTMLElement;
  let router: Router;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        authProvider,
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    fixture = TestBed.createComponent(App);
    page = fixture.nativeElement;
    router = TestBed.inject(Router);
    fixture.detectChanges();
    await navigate('/');
  });

  async function navigate(path: string) {
    await router.navigateByUrl(path);
    await fixture.whenStable();
  }

  it('propose les trois destinations publiques et deux accès rapides', () => {
    expect(page.querySelector('main h1')?.textContent).toBe('Filtrage DNS');
    const destinations = (selector: string) =>
      [...page.querySelectorAll(selector)].map((link) => link.getAttribute('href'));
    expect(destinations('nav a')).toEqual(['/', '/stats', '/me']);
    expect(destinations('main a')).toEqual(['/stats', '/me']);
    expect(page.querySelector('a[href^="/admin"]')).toBeNull();
    expect(page.querySelector('[aria-current="page"]')?.getAttribute('href')).toBe('/');
  });

  it('ouvre la connexion depuis l’espace administrateur de l’accueil public', async () => {
    expect(router.url).toBe('/');
    const link = page.querySelector<HTMLAnchorElement>('header a[href="/login"]')!;
    expect(link.textContent.trim()).toBe('Espace administrateur');
    expect(link.getAttribute('aria-label')).toBe('Espace administrateur');
    link.click();
    await fixture.whenStable();
    expect(router.url).toBe('/login');
    expect(page.querySelector('form input[type="password"]')).not.toBeNull();
  });

  it.each([
    ['/stats', 'Statistiques globales'],
    ['/me', 'Mon activité'],
  ])('affiche la page publique %s et indique le lien actif', async (path, title) => {
    await navigate(path + '?test=1');
    expect(document.title).toBe(title + ' | Vigie DNS');
    expect(page.querySelector('main h1')?.textContent).toBe(title);
    if (path === '/stats') {
      TestBed.inject(HttpTestingController).expectOne('/api/public/stats').flush(null);
      fixture.detectChanges();
      expect(page.querySelector('main')?.textContent).toContain('Aucune donnée');
    } else {
      expect(page.querySelector('main')?.textContent).toContain('Page en préparation');
    }
    expect(page.querySelectorAll('nav [aria-current="page"]')).toHaveLength(1);
    expect(page.querySelector('nav [aria-current="page"]')?.getAttribute('href')).toBe(path);
    expect(document.activeElement).toBe(page.querySelector('main'));
    expect(page.querySelector('main a')?.getAttribute('href')).toBe('/');
  });

  it('conserve la page 404 pour les URL inconnues', async () => {
    await navigate('/inconnu');
    expect(page.querySelector('main')?.textContent).toContain('Erreur 404');
    expect(page.querySelector('main h1')?.textContent).toBe('Page introuvable');
    expect(page.querySelector('main a')?.getAttribute('href')).toBe('/');
  });

  it.each([
    '/admin',
    '/admin/dashboard',
    '/admin/lists',
    '/admin/exceptions',
    '/admin/groups',
    '/admin/clients',
    '/admin/logs',
  ])('redirige les visiteurs vers la connexion pour %s', async (path) => {
    await navigate(path);
    expect(router.url).toBe('/login');
    expect(page.querySelector('main h1')?.textContent).toBe('Connexion administrateur');
    expect(page.querySelector('aside, app-admin-layout, a[href^="/admin"]')).toBeNull();
    expect(page.querySelector('form input[type="password"]')).not.toBeNull();
  });

  it('permet de sauter la navigation au clavier', () => {
    page.querySelector<HTMLAnchorElement>('a[href="#contenu"]')!.click();
    expect(document.activeElement).toBe(page.querySelector('main'));
  });

  it('conserve le thème sélectionné pendant la navigation', async () => {
    const button = page.querySelector<HTMLButtonElement>('button[aria-pressed]')!;
    expect(button.getAttribute('aria-pressed')).toBe('false');
    button.click();
    await navigate('/me');
    expect(button.getAttribute('aria-pressed')).toBe('true');
    expect(page.querySelector('app-public-layout')?.classList.contains('dark')).toBe(true);
  });
});
