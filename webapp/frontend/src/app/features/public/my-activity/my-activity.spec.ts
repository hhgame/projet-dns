import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ActivityResponse, toActivity } from './activity.model';
import { MyActivity } from './my-activity';
import { MyActivityService as DemoService } from './my-activity.service.demo';

const activity: ActivityResponse = {
  client_ip: '192.0.2.4',
  group_name: 'Personnel',
  group_mode: 'whitelist',
  total: 40,
  allowed: 30,
  blocked: 10,
  logs: Array.from({ length: 23 }, (_, index) => ({
    timestamp: new Date(Date.UTC(2026, 11, 12, 9, index)).toISOString(),
    domain: index % 2 === 0 ? 'site' + index + '.campus.example' : 'autre' + index + '.example',
    qtype: index % 2 === 0 ? 'A' : 'AAAA',
    action: index % 3 === 0 ? 'BLOCKED' : 'ALLOWED',
  })),
};

describe('Mon activité', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<MyActivity>;
  let page: HTMLElement;
  let refresh: HTMLButtonElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [MyActivity],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(MyActivity);
    page = fixture.nativeElement;
    fixture.detectChanges();
    refresh = page.querySelector('button')!;
  });

  afterEach(() => http.verify());

  function request() {
    return http.expectOne({ method: 'GET', url: '/api/me/activity' });
  }

  function showActivity() {
    request().flush(activity);
    fixture.detectChanges();
  }

  function text(selector: string) {
    return page.querySelector(selector)?.textContent?.replace(/\s+/g, ' ').trim();
  }

  function filter(selector: 'input' | 'select', value: string) {
    const field = page.querySelector<HTMLInputElement | HTMLSelectElement>(selector)!;
    field.value = value;
    field.dispatchEvent(new Event(selector === 'input' ? 'input' : 'change'));
    fixture.detectChanges();
  }

  function changePage(direction: 'next' | 'prev') {
    page
      .querySelector<HTMLButtonElement>(
        direction === 'next' ? 'nav button:last-child' : 'nav button:first-of-type',
      )!
      .click();
    fixture.detectChanges();
  }

  it('demande uniquement son activité et ne propose aucune saisie d’adresse IP', () => {
    expect(text('.message')).toContain('Chargement');
    expect(refresh.disabled).toBe(true);
    const pending = request();
    expect(pending.request.params.keys()).toEqual([]);
    expect(pending.request.headers.keys()).toEqual([]);
    expect(pending.request.body).toBeNull();
    expect(pending.request.cache).toBe('no-store');
    pending.flush(activity);
    fixture.detectChanges();
    expect(page.querySelector('.demo')).toBeNull();
    expect(page.querySelectorAll('input')).toHaveLength(1);
    expect(page.querySelector('input')?.type).toBe('search');
    expect(text('.identity')).toContain('192.0.2.4');
    expect(text('.identity')).toContain('Personnel');
    expect(text('.identity')).toContain('Liste blanche');
    expect(
      [...page.querySelectorAll('.metrics dd')].map((el) =>
        el.textContent.trim().replace(/\s/g, ''),
      ),
    ).toEqual(['40', '30', '10', '25%']);
    expect(text('tbody tr:first-child .domain')).toBe('site22.campus.example');
    expect(text('tbody tr:first-child .type')).toBe('A');
    expect(text('tbody tr:first-child .decision')).toBe('Autorisée');
    expect(text('tbody tr:first-child .date')).toMatch(/\d{2}\/\d{2}\/2026 \d{2}:\d{2}:\d{2}/);
  });

  it('pagine dans les deux sens et reste dans les limites de l’historique', () => {
    showActivity();
    changePage('prev');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(10);
    expect(text('nav')).toContain('1 à 10 sur 23');
    changePage('next');
    expect(text('tbody tr:first-child .domain')).toBe('site12.campus.example');
    changePage('next');
    changePage('next');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(3);
    expect(text('nav')).toContain('21 à 23 sur 23');
    changePage('prev');
    expect(text('nav')).toContain('Page 2 sur 3');
  });

  it('combine recherche et décision localement et revient à la première page', () => {
    showActivity();
    const metrics = text('.metrics');
    changePage('next');
    filter('input', '  CamPus.exAMPle  ');
    expect(text('nav')).toContain('1 à 10 sur 12');
    changePage('next');
    filter('select', 'BLOCKED');
    expect(text('nav')).toContain('1 à 4 sur 4');
    expect(text('tbody')).not.toMatch(/Autorisée|autre/);
    filter('select', 'ALLOWED');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(8);
    expect(text('tbody')).not.toMatch(/Bloquée|autre/);
    expect(text('.metrics')).toBe(metrics);
    http.expectNone('/api/me/activity');
  });

  it('propose de réinitialiser une recherche sans résultat, même si elle ressemble à une IP', () => {
    showActivity();
    filter('select', 'BLOCKED');
    filter('input', '192.0.2.99');
    expect(text('.empty')).toContain('Aucune requête ne correspond');
    expect(page.querySelector('table, nav')).toBeNull();
    page.querySelector<HTMLButtonElement>('.empty button')!.click();
    fixture.detectChanges();
    expect(page.querySelector('input')?.value).toBe('');
    expect(document.activeElement).toBe(page.querySelector('input'));
    expect(page.querySelector('select')?.value).toBe('');
    expect(text('nav')).toContain('1 à 10 sur 23');
    expect(text('.identity')).toContain('192.0.2.4');
  });

  it('actualise sans envoyer les filtres et évite les doubles chargements', () => {
    showActivity();
    filter('input', 'campus');
    changePage('next');
    refresh.click();
    refresh.click();
    fixture.detectChanges();
    expect(refresh.disabled).toBe(true);
    request().flush({ ...activity, total: 41, allowed: 31, group_mode: 'blacklist' });
    fixture.detectChanges();
    expect(text('.identity')).toContain('Liste noire');
    expect(text('.metrics dd')).toBe('41');
    expect(text('nav')).toContain('1 à 10 sur 12');
    expect(refresh.disabled).toBe(false);
  });

  it('efface les données personnelles en cas d’erreur et permet de réessayer', () => {
    showActivity();
    refresh.click();
    request().flush({ message: 'information privée' }, { status: 403, statusText: 'Forbidden' });
    fixture.detectChanges();
    expect(text('[role="alert"]')).toContain('Impossible de charger');
    expect(page.textContent).not.toMatch(/192\.0\.2|campus|privée/);
    expect(text('button')).toBe('Réessayer');
    refresh.click();
    showActivity();
    expect(page.querySelector('[role="alert"]')).toBeNull();
    expect(page.querySelector('tbody')).not.toBeNull();
  });

  it('distingue une réponse vide d’une erreur', () => {
    request().flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(text('.message')).toContain('Aucune donnée');
    expect(page.querySelector('dl,table,[role="alert"]')).toBeNull();
  });

  it('affiche l’identité sans inventer de taux quand aucune requête n’a été faite', () => {
    request().flush({ ...activity, total: 0, allowed: 0, blocked: 0, logs: [] });
    fixture.detectChanges();
    expect(text('.identity')).toContain('Personnel');
    expect(text('.metrics div:last-child dd')).toBe('—');
    expect(text('.empty')).toContain('Aucune requête DNS');
    expect(page.querySelector('nav,table,input,select')).toBeNull();
  });

  it('refuse une réponse qui mélange les journaux de plusieurs adresses', () => {
    request().flush({
      ...activity,
      logs: [activity.logs[0], { ...activity.logs[1], client_ip: '192.0.2.99' }],
    });
    fixture.detectChanges();
    expect(page.querySelector('[role="alert"]')).not.toBeNull();
    expect(page.textContent).not.toMatch(/192\.0\.2|campus|autre1/);
  });

  it('annule la lecture en quittant la page', () => {
    const pending = request();
    fixture.destroy();
    expect(pending.cancelled).toBe(true);
  });
});

describe('Contrat de l’activité personnelle', () => {
  it.each([
    { total: 39 },
    { allowed: -1 },
    { group_mode: 'autre' },
    { logs: [{ ...activity.logs[0], timestamp: 'invalide' }] },
    { logs: [{ ...activity.logs[0], action: 'autre' }] },
  ])('refuse les réponses incohérentes', (invalid) => {
    expect(() => toActivity({ ...activity, ...invalid } as ActivityResponse)).toThrow();
  });

  it('simule une activité cohérente sans dépendre de l’API', async () => {
    const service = new DemoService();
    const data = (await firstValueFrom(service.getActivity()))!;
    expect(service.demo).toBe(true);
    expect(data.total).toBeGreaterThan(10);
    expect(data.queries).toHaveLength(data.total);
    expect(data.queries.filter((q) => q.decision === 'BLOCKED')).toHaveLength(data.blocked);
    expect(data.blocked + data.allowed).toBe(data.total);
    expect(data.queries.every((q) => q.domain.endsWith('.example'))).toBe(true);
    const refreshed = (await firstValueFrom(service.getActivity()))!;
    expect(refreshed.queries.slice(1)).toEqual(data.queries);
  });
});
