import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { vi } from 'vitest';
import { AuthApi, HttpAuthApi } from '../../../core/auth/auth-api';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminStatsResponse, toDashboard } from './admin-stats.model';
import { DemoAdminStatsService } from './admin-stats.provider.demo';
import { AdminStatsService, HttpAdminStatsService } from './admin-stats.service';
import { Dashboard } from './dashboard';

const sample: AdminStatsResponse = {
  total: 40,
  allowed: 30,
  blocked: 10,
  block_rate: 99,
  total_clients: 16,
  total_groups: 3,
  active_lists: 8,
  timeline: [
    { timestamp: '2026-12-26T10:00:00Z', allowed: 20, blocked: 6 },
    { timestamp: '2026-12-26T09:00:00Z', allowed: 10, blocked: 4 },
  ],
  top_blocked: [
    { domain: 'pub.example', hits: 1 },
    { domain: 'traceur.example', hits: 9 },
  ],
  top_clients: [
    { client_ip: '192.0.2.1', total: 11, blocked: 2 },
    { client_ip: '192.0.2.2', total: 29, blocked: 8 },
  ],
  recent_queries: [
    {
      timestamp: '2026-12-26T10:20:30Z',
      client_ip: '192.0.2.1',
      domain: 'cours.example',
      qtype: 'AAAA',
      action: 'ALLOWED',
    },
    {
      timestamp: '2026-12-26T10:32:10Z',
      client_ip: '192.0.2.2',
      domain: 'pub.example',
      qtype: 'A',
      action: 'BLOCKED',
    },
  ],
};

describe('Tableau de bord avec le service HTTP', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Dashboard>;
  let auth: AuthService;
  let page: HTMLElement;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [Dashboard],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthApi, useClass: HttpAuthApi },
        { provide: AdminStatsService, useClass: HttpAdminStatsService },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthService);
    const login = firstValueFrom(auth.login({ username: 'test', password: 'mot-de-passe-test' }));
    http.expectOne('/api/auth/login').flush({
      username: 'test',
      role: 'ADMIN',
      token_type: 'Bearer',
      access_token: 'test-session',
      expires_in: 900,
    });
    await login;
    fixture = TestBed.createComponent(Dashboard);
    page = fixture.nativeElement;
  });

  afterEach(() => {
    vi.useRealTimers();
    http.verify();
  });

  function request() {
    fixture.detectChanges();
    return http.expectOne({ method: 'GET', url: '/api/admin/stats' });
  }
  function text(selector: string) {
    return page.querySelector(selector)?.textContent?.trim().replace(/\s+/g, ' ');
  }
  function refresh() {
    page.querySelector<HTMLButtonElement>('.primary')!.click();
  }

  it('envoie une seule lecture authentifiée et affiche tous les compteurs', () => {
    const r = request();
    expect(r.request.headers.get('Authorization')).toBe('Bearer test-session');
    expect(r.request.body).toBeNull();
    expect(r.request.params.keys()).toEqual([]);
    expect(r.request.cache).toBe('no-store');
    expect(r.request.timeout).toBe(10000);
    expect(text('.message')).toContain('Chargement');
    expect(page.querySelector<HTMLButtonElement>('.primary')?.disabled).toBe(true);
    r.flush(sample);
    fixture.detectChanges();
    expect([...page.querySelectorAll('dd')].map((e) => e.textContent.replace(/\s/g, ''))).toEqual([
      '40',
      '30',
      '10',
      '25%',
      '16',
      '3',
      '8',
    ]);
    expect(text('.rankings ol li span')).toBe('traceur.example');
    expect(text('.rankings section:last-child li span')).toBe('192.0.2.2');
    expect(text('tbody tr:first-child')).toContain('pub.example');
    expect(text('tbody tr:first-child .decision')).toBe('Bloquée');
    expect(text('tbody tr:last-child .decision')).toBe('Autorisée');
    expect(page.querySelectorAll('polyline')).toHaveLength(2);
    expect(page.textContent).not.toContain('Démonstration');
  });

  it('permet de lire les volumes horaires et actualise tous les indicateurs ensemble', () => {
    request().flush(sample);
    fixture.detectChanges();
    const slider = page.querySelector<HTMLInputElement>('input[type=range]')!;
    slider.value = '1';
    slider.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(slider.getAttribute('aria-valuetext')).toContain('20 autorisées, 6 bloquées');
    refresh();
    refresh();
    request().flush({ ...sample, total: 50, allowed: 40, timeline: [] });
    fixture.detectChanges();
    expect(text('.metrics dd')).toBe('50');
    expect(text('app-traffic-chart')).toContain('Aucune donnée');
  });

  it('distingue les 24 tranches sans trafic de la configuration courante', () => {
    const timeline = Array.from({ length: 24 }, (_, i) => ({
      timestamp: new Date(Date.UTC(2026, 11, 26, i, 15, 12)).toISOString(),
      allowed: 0,
      blocked: 0,
    }));
    request().flush({
      total: 0,
      allowed: 0,
      blocked: 0,
      total_clients: 4,
      total_groups: 2,
      active_lists: 7,
      timeline,
      top_blocked: [],
      top_clients: [],
      recent_queries: [],
    });
    fixture.detectChanges();
    expect(text('app-traffic-chart')).toContain('Aucune requête DNS sur les 24 dernières heures');
    expect(text('.network')).toContain('Clients enregistrés');
    expect(text('.network dd')).toBe('4');
    expect(text('#clients-title')).toContain('Adresses IP');
    expect(text('.metrics div:last-child dd')).toBe('—');
  });

  it('conserve les compteurs de configuration lorsque le trafic est nul', () => {
    request().flush({
      ...sample,
      total: 0,
      allowed: 0,
      blocked: 0,
      timeline: [],
      recent_queries: [],
      top_blocked: [],
      top_clients: [],
    });
    fixture.detectChanges();
    expect(text('.metrics div:last-child dd')).toBe('—');
    expect(text('.network dd')).toBe('16');
    expect(text('.rankings')).toContain('Aucun domaine');
    expect(text('app-recent-queries')).toContain('Aucune requête');
    expect(page.textContent).not.toMatch(/NaN|Infinity/);
  });

  it('distingue une réponse sans données d’une panne et permet de réessayer', () => {
    request().flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(text('.message')).toContain('Aucune donnée');
    refresh();
    request().flush({ detail: 'message confidentiel' }, { status: 503, statusText: 'Erreur' });
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('Impossible');
    expect(page.textContent).not.toContain('confidentiel');
    refresh();
    request().flush(sample);
    fixture.detectChanges();
    expect(text('.metrics dd')).toBe('40');
    expect(page.querySelector('[role=alert]')).toBeNull();
  });

  it('retire les informations en cas de refus d’accès à l’actualisation', () => {
    request().flush(sample);
    fixture.detectChanges();
    refresh();
    request().flush({}, { status: 403, statusText: 'Forbidden' });
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('droits');
    expect(page.textContent).not.toMatch(/192\.0\.2|traceur\.example/);
  });

  it('ferme la session sur 401 sans nouvelle requête', () => {
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    request().flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(auth.hasAdminAccess()).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/login', { replaceUrl: true });
  });

  it('ne transmet aucun jeton expiré, même si la minuterie est retardée', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(Date.now() + 901000);
    await expect(
      firstValueFrom(TestBed.inject(AdminStatsService).getStats()),
    ).rejects.toMatchObject({ status: 401 });
    http.expectNone('/api/admin/stats');
  });

  it('annule la lecture à la fermeture du tableau de bord', () => {
    const pending = request();
    fixture.destroy();
    expect(pending.cancelled).toBe(true);
  });
});

describe('Statistiques administrateur', () => {
  it.each([
    { total: 0 },
    { total_groups: -1 },
    { timeline: [sample.timeline[0], sample.timeline[0]] },
    { timeline: [{ ...sample.timeline[0], blocked: 0 }, sample.timeline[1]] },
    {
      timeline: [{ ...sample.timeline[0], timestamp: '2026-12-26T11:00:00Z' }, sample.timeline[1]],
    },
    { top_clients: [{ client_ip: '192.0.2.1', total: 1, blocked: 2 }] },
    { recent_queries: [{ ...sample.recent_queries[0], action: 'unknown' }] },
  ])('refuse une réponse incohérente', (invalid) => {
    expect(() => toDashboard({ ...sample, ...invalid } as AdminStatsResponse)).toThrow();
  });

  it('produit 24 tranches cohérentes et renouvelle les données de démonstration', async () => {
    const service = new DemoAdminStatsService();
    const data = (await firstValueFrom(service.getStats()))!;
    expect(data.timeline).toHaveLength(24);
    expect(data.timeline.reduce((sum, p) => sum + p.allowed, 0)).toBe(data.allowed);
    expect(data.timeline.reduce((sum, p) => sum + p.blocked, 0)).toBe(data.blocked);
    expect(data.top_clients).toHaveLength(5);
    expect(data.top_blocked).toHaveLength(5);
    expect(data.recent_queries).toHaveLength(5);
    expect((await firstValueFrom(service.getStats()))!.total).toBeGreaterThan(data.total);
  });
});
