import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { firstValueFrom } from 'rxjs';
import { vi } from 'vitest';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminLogs } from './admin-logs';
import { DnsLog, logRow, LogsPage, LogsQuery, readPage } from './admin-logs.model';
import { DemoAdminLogsService } from './admin-logs.provider.demo';
import { AdminLogsService, HttpAdminLogsService } from './admin-logs.service';
import { logsCsv } from './logs-csv';

const blocked: DnsLog = {
  id: 20,
  timestamp: '2026-12-26T10:13:52Z',
  client_ip: '192.0.2.17',
  domain: 'publicite.example',
  qtype: 'A',
  group_name: 'Personnel',
  action: 'BLOCKED',
  reason: 'blacklist:Publicités',
  matched_list_name: 'Publicités',
};
const allowed: DnsLog = {
  ...blocked,
  id: 19,
  timestamp: '2026-12-26T10:12:53Z',
  client_ip: '2001:db8::17',
  domain: 'cours.example',
  qtype: 'AAAA',
  action: 'ALLOWED',
  reason: 'exception:Publicités',
};
const firstPage = {
  total: 11,
  items: Array.from({ length: 10 }, (_, i) => ({ ...blocked, id: 20 - i })),
};
const lastPage = { total: 11, items: [{ ...allowed, id: 10 }] };

describe('Journaux DNS avec le service HTTP', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<AdminLogs>;
  let page: HTMLElement;
  const auth = {
    adminToken: vi.fn<() => string | null>(),
    hasAdminAccess: vi.fn<() => boolean>(),
    endSession: vi.fn<() => void>(),
  };

  beforeEach(() => {
    auth.adminToken.mockReturnValue('session-test');
    auth.hasAdminAccess.mockReturnValue(true);
    auth.endSession.mockReset();
    TestBed.configureTestingModule({
      imports: [AdminLogs],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: auth },
        { provide: AdminLogsService, useClass: HttpAdminLogsService },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(AdminLogs);
    page = fixture.nativeElement;
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    http.verify();
  });

  function request() {
    fixture.detectChanges();
    return http.expectOne((r) => r.url === '/api/admin/logs');
  }

  function button(selector: string) {
    return page.querySelector<HTMLButtonElement>(selector)!;
  }

  function set(name: string, value: string) {
    const field = page.querySelector<HTMLInputElement | HTMLSelectElement>(
      '[formcontrolname="' + name + '"]',
    )!;
    field.value = value;
    field.dispatchEvent(new Event(name === 'action' ? 'change' : 'input'));
    fixture.detectChanges();
  }

  it('lit avec le jeton, sans corps, sans filtre vide et sans cache', () => {
    const r = request();
    expect(r.request.method).toBe('GET');
    expect(r.request.body).toBeNull();
    expect(r.request.headers.get('Authorization')).toBe('Bearer session-test');
    expect(r.request.cache).toBe('no-store');
    expect(r.request.timeout).toBe(10000);
    expect(r.request.params.toString()).toBe('limit=10&offset=0&order=desc');
    expect(page.textContent).toContain('Chargement');
    expect(button('.export').disabled).toBe(true);
    r.flush({ total: 2, items: [blocked, allowed] });
    fixture.detectChanges();
    expect(page.querySelector('time')?.dateTime).toBe(blocked.timestamp);
    expect(page.querySelector('tbody')?.textContent).toContain('2001:db8::17');
    expect(page.querySelector('tbody tr:first-child .list')?.textContent).toContain('Publicités');
    expect(page.querySelector('tbody tr:last-child .list')?.textContent).not.toContain(
      'Publicités',
    );
    expect(page.querySelector('tbody tr:last-child .decision')?.textContent).toContain('Autorisée');
    expect(button('.export').disabled).toBe(false);
    expect(page.textContent).not.toContain('Démonstration');
  });

  it('envoie les filtres ensemble, annule les anciennes lectures et réinitialise', () => {
    vi.useFakeTimers();
    const pending = request();
    set('domain', '  mediA.example  ');
    expect(pending.cancelled).toBe(true);
    set('ip', '2001:db8::17');
    set('group_name', 'Étudiants & invités');
    set('action', 'BLOCKED');
    set('from', '2026-03-29');
    set('to', '2026-03-29');
    vi.advanceTimersByTime(299);
    http.expectNone(() => true);
    vi.advanceTimersByTime(1);
    const r = request();
    const params = r.request.params;
    expect(params.get('domain')).toBe('mediA.example');
    expect(params.get('ip')).toBe('2001:db8::17');
    expect(params.get('group_name')).toBe('Étudiants & invités');
    expect(r.request.urlWithParams).toContain('%26');
    expect(params.get('action')).toBe('BLOCKED');
    expect(params.get('from')).toBe(new Date(2026, 2, 29).toISOString());
    expect(params.get('to')).toBe(new Date(2026, 2, 30).toISOString());
    r.flush({ total: 0, items: [] });
    fixture.detectChanges();
    expect(page.textContent).toContain('ne correspond');
    button('form .action').click();
    const reset = request();
    expect(reset.request.params.keys()).toEqual(['limit', 'offset', 'order']);
    reset.flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(page.textContent).toContain('Aucune requête DNS enregistrée');
    expect(button('.export').disabled).toBe(true);
  });

  it('refuse une période inversée et permet de corriger les dates', () => {
    vi.useFakeTimers();
    request().flush(firstPage);
    set('from', '2026-12-26');
    set('to', '2026-12-25');
    vi.advanceTimersByTime(400);
    http.expectNone(() => true);
    expect(page.querySelector('#period-error')).not.toBeNull();
    expect(page.querySelector('tbody')).toBeNull();
    set('to', '2026-12-26');
    vi.advanceTimersByTime(300);
    request().flush(firstPage);
    fixture.detectChanges();
    expect(page.querySelector('#period-error')).toBeNull();
  });

  it('pagine et trie côté serveur, actualise la page en cours et revient au début sur tri', () => {
    request().flush(firstPage);
    fixture.detectChanges();
    expect(button('nav button:first-child').disabled).toBe(true);
    button('nav button:last-child').click();
    const next = request();
    expect(next.request.params.get('offset')).toBe('10');
    expect(button('.export').disabled).toBe(true);
    next.flush(lastPage);
    fixture.detectChanges();
    expect(page.querySelectorAll('tbody tr')).toHaveLength(1);
    expect(button('nav button:last-child').disabled).toBe(true);
    button('.primary').click();
    button('.primary').click();
    const refresh = request();
    expect(refresh.request.params.get('offset')).toBe('10');
    refresh.flush(lastPage);
    fixture.detectChanges();
    button('.sort').click();
    const sorted = request();
    expect(sorted.request.params.get('order')).toBe('asc');
    expect(sorted.request.params.get('offset')).toBe('0');
    sorted.flush({ total: 2, items: [allowed, blocked] });
    fixture.detectChanges();
    expect(page.querySelector('tbody .domain')?.textContent).toBe('cours.example');
    expect(page.querySelector('th')?.getAttribute('aria-sort')).toBe('ascending');
  });

  it('revient sur la première page si des entrées ont expiré', () => {
    request().flush(firstPage);
    fixture.detectChanges();
    button('nav button:last-child').click();
    request().flush({ total: 1, items: [] });
    const retry = request();
    expect(retry.request.params.get('offset')).toBe('0');
    retry.flush({ total: 1, items: [blocked] });
    fixture.detectChanges();
    expect(page.querySelector('nav')?.textContent).toContain('Page 1 sur 1');
  });

  it.each([403, 503])(
    'retire les journaux après un échec %i et propose une nouvelle tentative',
    (status) => {
      request().flush(firstPage);
      fixture.detectChanges();
      button('.primary').click();
      request().flush({ detail: 'information privée' }, { status, statusText: 'Erreur' });
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')?.textContent).toContain(
        status === 403 ? 'droits' : 'Impossible',
      );
      expect(page.textContent).not.toMatch(/information privée|192\.0\.2/);
      expect(button('.export').disabled).toBe(true);
      button('.primary').click();
      request().flush(firstPage);
      fixture.detectChanges();
      expect(page.querySelector('[role=alert]')).toBeNull();
    },
  );

  it('ferme la session en cas de réponse 401', () => {
    request().flush(null, { status: 401, statusText: 'Unauthorized' });
    expect(auth.endSession).toHaveBeenCalledOnce();
  });

  it('ne transmet aucun jeton simulé', () => {
    auth.adminToken.mockReturnValue(null);
    fixture.detectChanges();
    http.expectNone(() => true);
    expect(page.textContent).toContain('mode démonstration');
    expect(auth.endSession).not.toHaveBeenCalled();
  });

  it('interdit un export après expiration locale et efface les données', () => {
    request().flush(firstPage);
    fixture.detectChanges();
    auth.hasAdminAccess.mockReturnValue(false);
    const download = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    button('.export').click();
    fixture.detectChanges();
    expect(download).not.toHaveBeenCalled();
    expect(auth.endSession).toHaveBeenCalledOnce();
    expect(page.querySelector('tbody')).toBeNull();
  });

  it('annule une requête au départ de la page', () => {
    const pending = request();
    fixture.destroy();
    expect(pending.cancelled).toBe(true);
  });
});

describe('Modèle, export et démonstration des journaux', () => {
  it('rejette un total invalide, les doublons, les décisions inconnues et les dates illisibles', () => {
    for (const data of [
      { items: [], total: -1 },
      { items: [allowed, allowed], total: 2 },
      { items: [{ ...allowed, action: 'other' }], total: 1 },
      { items: [{ ...allowed, timestamp: 'x' }], total: 1 },
      { items: [allowed], total: 12 },
    ])
      expect(() => readPage(data as LogsPage, 0)).toThrow();
  });

  it('décrit un refus hors liste blanche et masque les listes des requêtes autorisées', () => {
    expect(
      logRow({ ...blocked, matched_list_name: null, reason: 'whitelist:not-allowed' }).list,
    ).toBe('Hors liste blanche');
    expect(logRow(allowed).list).toBe('—');
  });

  it('échappe les guillemets, sépare les colonnes et neutralise les formules CSV', () => {
    const row = logRow({
      ...blocked,
      domain: '\t =1+1',
      group_name: 'Nom;"test"\nÉquipe',
      matched_list_name: '@liste',
    });
    const csv = logsCsv([row]);
    expect(csv.startsWith('\uFEFF"Date";"Heure"')).toBe(true);
    expect(csv.split('\r\n')).toHaveLength(3);
    expect(csv).toContain(`"'=1+1"`);
    expect(csv).toContain('"Nom;""test"" Équipe"');
    expect(csv).toContain(`"'@liste"`);
    expect(csv).not.toContain('blacklist:');
    for (const prefix of ['=', '-', '+', '@', '＝', '－', '＋', '＠']) {
      expect(logsCsv([{ ...row, ip: '\u200b\r ' + prefix + 'x' }])).toContain(`"'${prefix}x"`);
    }
  });

  it('simule une recherche combinée paginée, triée et bornée', async () => {
    vi.useFakeTimers();
    try {
      const service = new DemoAdminLogsService();
      const query: LogsQuery = {
        offset: 0,
        order: 'asc',
        domain: 'MEDIAS',
        ip: '192.0.2.35',
        group_name: 'étudiants',
        action: 'BLOCKED',
        from: '',
        to: '',
      };
      const read = async (q: LogsQuery) => {
        const result = firstValueFrom(service.getLogs(q));
        await vi.advanceTimersByTimeAsync(250);
        return result;
      };
      const first = await read(query);
      expect(first.total).toBeGreaterThan(10);
      expect(first.items).toHaveLength(10);
      const next = await read({ ...query, offset: 10 });
      expect(first.items[9].timestamp < next.items[0].timestamp).toBe(true);
      const one = await read({
        ...query,
        from: first.items[0].timestamp,
        to: first.items[1].timestamp,
      });
      expect(one.items).toEqual([first.items[0]]);
      expect((await read({ ...query, action: 'ALLOWED' })).total).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
});
