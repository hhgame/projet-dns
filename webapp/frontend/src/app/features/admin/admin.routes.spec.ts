import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { adminRoutes } from './admin.routes';

describe('Administration isolée du portail public', () => {
  it('prépare six rubriques et ouvre le tableau de bord par défaut', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: 'admin', children: adminRoutes }])],
    });
    const harness = await RouterTestingHarness.create('/admin');
    const page = harness.routeNativeElement!;
    expect(page.querySelector('h1')?.textContent).toBe('Tableau de bord');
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
      expect(page.querySelector('h1')?.textContent).toBe(link.textContent.trim());
      expect(link.getAttribute('aria-current')).toBe('page');
    }
  });
});
