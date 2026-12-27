import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { toPublicStats } from './public-stats.model';
import { PublicStatsService as DemoStatsService } from './public-stats.service.demo';
import { Stats } from './stats';

const sample = { total: 2500, allowed: 2175, blocked: 325, active_lists: 8, total_domains: 10530 };

describe('Statistiques publiques', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Stats>;
  let page: HTMLElement;
  let refresh: HTMLButtonElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [Stats],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Stats);
    page = fixture.nativeElement;
    fixture.detectChanges();
    refresh = page.querySelector('button')!;
  });

  afterEach(() => http.verify());

  function request() {
    return http.expectOne({ method: 'GET', url: '/api/public/stats' });
  }

  function text(selector: string) {
    return page.querySelector(selector)?.textContent?.replace(/\s+/g, ' ').trim();
  }

  it('charge sans authentification et présente uniquement les agrégats en français', () => {
    const pending = request();
    expect(pending.request.headers.has('Authorization')).toBe(false);
    expect(page.querySelector('.demo')).toBeNull();
    expect(text('.message')).toContain('Chargement');
    expect(refresh.disabled).toBe(true);
    pending.flush({
      ...sample,
      block_rate: 99,
      client_ip: '192.0.2.1',
      top_blocked: [{ domain: 'prive.example' }],
      logs: ['détail confidentiel'],
    });
    fixture.detectChanges();
    expect(text('.total dd')).toBe('2 500');
    expect(text('.total dt')).toContain('24 h');
    expect(text('#breakdown-title')).toContain('24 dernières heures');
    expect(text('.metrics')).toContain('Domaines distincts');
    expect(text('.configuration')).toContain('listes noires et blanches activées');
    expect(text('.metrics > div:nth-child(2) dd')).toBe('8');
    expect(text('.metrics > div:last-child dd')).toBe('10 530');
    expect(text('tbody tr:first-child')).toContain('2 175');
    expect(text('tbody tr:first-child')).toContain('87 %');
    expect(text('tbody tr:last-child')).toContain('325');
    expect(text('.donut strong')).toBe('13 %');
    expect(page.querySelector('.donut circle:last-child')?.getAttribute('stroke-dasharray')).toBe(
      '13 100',
    );
    expect(page.innerHTML).not.toMatch(/192\.0\.2\.1|prive\.example|confidentiel/);
    expect(refresh.disabled).toBe(false);
  });

  it('actualise une seule fois à la fois et garde les dernières valeurs si la lecture échoue', () => {
    request().flush(sample);
    fixture.detectChanges();
    refresh.click();
    refresh.click();
    fixture.detectChanges();
    expect(refresh.disabled).toBe(true);
    expect(text('.total dd')).toBe('2 500');
    request().error(new ProgressEvent('error'));
    fixture.detectChanges();
    expect(text('[role="alert"]')).toContain('dernières données');
    expect(text('.total dd')).toBe('2 500');
    refresh.click();
    request().flush({ ...sample, total: 2600, allowed: 2275 });
    fixture.detectChanges();
    expect(text('.total dd')).toBe('2 600');
    expect(text('.donut strong')).toBe('12,5 %');
    expect(page.querySelector('[role="alert"]')).toBeNull();
  });

  it('masque les détails des erreurs et permet de réessayer après une indisponibilité', () => {
    request().flush({ message: 'information privée' }, { status: 503, statusText: 'Erreur' });
    fixture.detectChanges();
    expect(text('[role="alert"]')).toContain('Impossible de charger');
    expect(page.textContent).not.toContain('information privée');
    expect(page.querySelector('dl, .donut')).toBeNull();
    expect(text('button')).toBe('Réessayer');
    refresh.click();
    request().flush(sample);
    fixture.detectChanges();
    expect(page.querySelector('[role="alert"]')).toBeNull();
    expect(text('.total dd')).toBe('2 500');
  });

  it('signale une absence de données sans inventer de compteurs', () => {
    request().flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(text('.message')).toContain('Aucune donnée');
    expect(page.querySelector('dl, .donut, [role="alert"]')).toBeNull();
    expect(refresh.disabled).toBe(false);
  });

  it('conserve les informations de filtrage sans calculer de taux pour zéro requête', () => {
    request().flush({ ...sample, total: 0, allowed: 0, blocked: 0 });
    fixture.detectChanges();
    expect(text('.total dd')).toBe('0');
    expect(text('.metrics')).toContain('10 530');
    expect(text('.message')).toContain('Aucune requête');
    expect(page.querySelector('.donut')).toBeNull();
    expect(page.textContent).not.toMatch(/NaN|Infinity|%/);
  });

  it.each([0, 100])('représente correctement un taux de %i pour cent', (blocked) => {
    request().flush({ ...sample, total: 100, allowed: 100 - blocked, blocked });
    fixture.detectChanges();
    expect(text('.donut strong')).toBe(blocked + ' %');
    expect(text('tbody tr:first-child')).toContain(100 - blocked + ' %');
  });

  it('distingue un faible taux de blocage d’un taux nul', () => {
    request().flush({ ...sample, allowed: 2499, blocked: 1 });
    fixture.detectChanges();
    expect(text('.donut strong')).toBe('0,04 %');
    expect(text('tbody tr:first-child td:last-child')).toBe('99,96 %');
  });

  it('affiche le centième du serveur et distingue les faibles volumes des zéros', () => {
    request().flush({ ...sample, total: 32, allowed: 31, blocked: 1, block_rate: 3.13 });
    fixture.detectChanges();
    expect(text('.donut strong')).toBe('3,13 %');
    refresh.click();
    request().flush({ ...sample, total: 100000, allowed: 99999, blocked: 1, block_rate: 0 });
    fixture.detectChanges();
    expect(text('.donut strong')).toBe('< 0,01 %');
    expect(text('tbody tr:first-child td:last-child')).toBe('> 99,99 %');
  });

  it.each([{ total: 1 }, { blocked: -1 }, { active_lists: 1.5 }, { total_domains: 'secret' }])(
    'rejette les compteurs invalides ou incohérents',
    (invalid) => {
      request().flush({ ...sample, ...invalid });
      fixture.detectChanges();
      expect(page.querySelector('[role="alert"]')).not.toBeNull();
      expect(page.querySelector('dl, .donut')).toBeNull();
    },
  );

  it('annule une requête en cours en quittant la page', () => {
    const pending = request();
    fixture.destroy();
    expect(pending.cancelled).toBe(true);
  });
});

describe('Données agrégées', () => {
  it('écarte les champs supplémentaires dès la conversion de la réponse', () => {
    const response = { ...sample, logs: ['privé'], client_ip: '192.0.2.1' };
    expect(toPublicStats(response)).toEqual({
      total: 2500,
      allowed: 2175,
      blocked: 325,
      blockRate: 0.13,
      activeLists: 8,
      totalDomains: 10530,
    });
  });

  it('produit des volumes cohérents en démonstration sans service HTTP', async () => {
    const demo = new DemoStatsService();
    const first = await firstValueFrom(demo.getStats());
    const next = await firstValueFrom(demo.getStats());
    expect(demo.demo).toBe(true);
    expect(next!.total).toBeGreaterThan(first!.total);
    expect(next!.allowed + next!.blocked).toBe(next!.total);
    expect(next!.blockRate).toBe(next!.blocked / next!.total);
  });
});
