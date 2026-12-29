import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { firstValueFrom, Observable } from 'rxjs';
import { vi } from 'vitest';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminListsService, HttpAdminListsService } from '../lists/admin-lists.service';
import { DemoAdminListsService } from '../lists/admin-lists.provider.demo';
import { DnsList } from '../lists/admin-lists.model';
import { AdminExceptions } from './admin-exceptions';
import { AdminExceptionsService, HttpAdminExceptionsService } from './admin-exceptions.service';
import { DemoAdminExceptionsService } from './admin-exceptions.provider.demo';
import { readExceptions } from './admin-exceptions.model';

const list: DnsList = {
  id: 22,
  name: 'Annonces',
  list_type: 'blacklist',
  source_type: 'local',
  source_url: null,
  enabled: true,
  domain_count: 25,
};
const lists = [
  list,
  { ...list, id: 23, name: 'Campus', list_type: 'whitelist' },
  { ...list, id: 24, name: 'Traceurs', enabled: false },
];
const globalRule = { id: 31, domain: 'portail.example', list_id: null };
const specific = { id: 32, domain: 'cours.example', list_id: 22 };
const api = '/api/admin/exceptions';

describe('Gestion des exceptions avec FastAPI simulé', () => {
  let fixture: ComponentFixture<AdminExceptions>;
  let page: HTMLElement;
  let http: HttpTestingController;
  const auth = {
    adminToken: vi.fn<() => string | null>(),
    hasAdminAccess: vi.fn<() => boolean>(),
    endSession: vi.fn(),
  };
  const nativeDialog = typeof HTMLDialogElement.prototype.showModal === 'function';
  beforeAll(() => {
    if (!nativeDialog) {
      HTMLDialogElement.prototype.showModal = function () {
        this.open = true;
      };
      HTMLDialogElement.prototype.close = function () {
        this.open = false;
      };
    }
  });
  afterAll(() => {
    if (!nativeDialog) {
      Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal');
      Reflect.deleteProperty(HTMLDialogElement.prototype, 'close');
    }
  });
  beforeEach(() => {
    auth.adminToken.mockReturnValue('session-test');
    auth.hasAdminAccess.mockReturnValue(true);
    auth.endSession.mockClear();
    TestBed.configureTestingModule({
      imports: [AdminExceptions],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: auth },
        { provide: AdminListsService, useClass: HttpAdminListsService },
        { provide: AdminExceptionsService, useClass: HttpAdminExceptionsService },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(AdminExceptions);
    page = fixture.nativeElement;
  });
  afterEach(() => http.verify());
  function request(method = 'GET', url = api) {
    const req = http.expectOne({ method, url });
    expect(req.request.headers.get('Authorization')).toBe('Bearer session-test');
    expect(req.request.cache).toBe('no-store');
    expect(req.request.timeout).toBe(10000);
    if (method === 'GET' || method === 'DELETE') expect(req.request.body).toBeNull();
    return req;
  }
  function display(empty = false) {
    fixture.detectChanges();
    request().flush(empty ? [] : [globalRule, specific]);
    request('GET', '/api/admin/lists').flush(empty ? [] : lists);
    fixture.detectChanges();
  }
  function click(selector: string) {
    page.querySelector<HTMLButtonElement>(selector)!.click();
    fixture.detectChanges();
  }
  function set(selector: string, value: string) {
    const el = page.querySelector<HTMLInputElement | HTMLSelectElement>(selector)!;
    el.value = value;
    el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input'));
    fixture.detectChanges();
  }
  function text(selector: string) {
    return page.querySelector(selector)?.textContent?.trim();
  }
  it('affiche les portées et combine les filtres locaux sans inclure les whitelists', () => {
    display();
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    expect(text('tbody')).toContain('Toutes les blacklists');
    expect(text('tbody')).toContain('Annonces');
    expect(text('.filters')).not.toContain('Campus');
    set('.filters select', 'specific');
    expect(text('tbody')).not.toContain(globalRule.domain);
    set('.filters select:last-of-type', '22');
    set('.filters input', 'ANNON');
    expect(text('tbody')).toContain(specific.domain);
    set('.filters input', 'portail');
    expect(text('.message')).toContain('Aucune exception');
    click('.filters button');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    set('.filters select', 'global');
    expect(text('tbody')).toContain(globalRule.domain);
    expect(text('tbody')).not.toContain(specific.domain);
  });
  it('crée une exception globale sans liste et attend la réponse avant de la montrer', () => {
    display(true);
    expect(text('.message')).toContain('Aucune exception');
    click('header .primary');
    set('#exception-domain', '  Münich.Example. ');
    click('dialog footer .primary');
    expect(text('#scope-error')).toContain('portée');
    set('#exception-scope', 'global');
    click('dialog footer .primary');
    const req = request('POST');
    expect(req.request.body).toEqual({ domain: 'xn--mnich-kva.example', list_id: null });
    expect(page.querySelector('tbody')).toBeNull();
    req.flush({ ...req.request.body, id: 12 }, { status: 201, statusText: 'Created' });
    fixture.detectChanges();
    expect(text('tbody')).toContain('xn--mnich-kva.example');
    expect(page.querySelector('dialog')).toBeNull();
  });
  it('rejette un domaine invalide et les doublons normalisés, accepte une autre portée', () => {
    display();
    click('header .primary');
    expect(text('#exception-scope')).not.toContain('Campus');
    set('#exception-scope', '22');
    set('#exception-domain', 'https://cours.example');
    click('dialog footer .primary');
    expect(text('#domain-error')).toContain('valide');
    set('#exception-domain', 'COURS.Example.');
    click('dialog footer .primary');
    expect(text('#domain-error')).toContain('déjà');
    set('#exception-scope', '24');
    click('dialog footer .primary');
    const req = request('POST');
    expect(req.request.body).toEqual({ domain: specific.domain, list_id: 24 });
    req.flush({ ...req.request.body, id: 34 });
    fixture.detectChanges();
    expect(text('tbody')).toContain('Traceurs');
  });
  it('préremplit le formulaire et transmet un PATCH partiel y compris list_id nul', () => {
    display();
    click('tbody tr:last-child .edit');
    expect(page.querySelector<HTMLSelectElement>('#exception-scope')!.value).toBe('22');
    set('#exception-scope', 'global');
    click('dialog footer .primary');
    const req = request('PATCH', api + '/32');
    expect(req.request.body).toEqual({ list_id: null });
    req.flush({ ...specific, list_id: null });
    fixture.detectChanges();
    expect(text('tbody tr:last-child .scope')).toBe('Globale');
    click('tbody tr:last-child .edit');
    set('#exception-domain', globalRule.domain);
    click('dialog footer .primary');
    expect(text('#domain-error')).toContain('déjà');
    set('#exception-domain', 'Nouveau.example.');
    click('dialog footer .primary');
    const rename = request('PATCH', api + '/32');
    expect(rename.request.body).toEqual({ domain: 'nouveau.example' });
    rename.flush({ ...specific, domain: 'nouveau.example', list_id: null });
    fixture.detectChanges();
    expect(text('tbody')).toContain('nouveau.example');
  });
  it('autorise l’annulation et exige une confirmation avant la suppression', () => {
    display();
    click('tbody tr:last-child .delete');
    expect(text('#delete-info')).toContain('Annonces');
    click('dialog .cancel');
    http.expectNone(() => true);
    click('tbody tr:last-child .delete');
    click('dialog .danger');
    const r = request('DELETE', api + '/32');
    expect(text('tbody')).toContain(specific.domain);
    r.flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(text('tbody')).not.toContain(specific.domain);
    expect(text('tbody')).toContain(globalRule.domain);
  });
  it.each([409, 422, 503])('conserve la saisie et le tableau après un refus %i', (status) => {
    display();
    click('header .primary');
    set('#exception-domain', 'autre.example');
    set('#exception-scope', 'global');
    click('dialog footer .primary');
    request('POST').flush({ detail: 'diagnostic interne' }, { status, statusText: 'Error' });
    fixture.detectChanges();
    expect(text('dialog [role=alert]')).toBeTruthy();
    expect(page.textContent).not.toContain('diagnostic interne');
    expect(page.querySelector<HTMLInputElement>('#exception-domain')!.value).toBe('autre.example');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
  });
  it.each([401, 403, 404])('retire les données sur %i lors de l’écriture', (status) => {
    display();
    click('.delete');
    click('dialog .danger');
    request('DELETE', api + '/31').flush(null, { status, statusText: 'Error' });
    fixture.detectChanges();
    expect(page.querySelector('dialog')).toBeNull();
    expect(page.querySelector('tbody')).toBeNull();
    if (status === 401) expect(auth.endSession).toHaveBeenCalledOnce();
    else expect(text('[role=alert]')).toBeTruthy();
  });
  it('ne transmet aucun jeton simulé ou expiré', async () => {
    auth.adminToken.mockReturnValue(null);
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('démonstration');
    auth.hasAdminAccess.mockReturnValue(false);
    await expect(
      firstValueFrom(TestBed.inject(AdminExceptionsService).remove(31)),
    ).rejects.toMatchObject({ status: 401 });
    http.expectNone(() => true);
  });
  it('refuse une réponse incohérente et permet de recharger', () => {
    fixture.detectChanges();
    request('GET', '/api/admin/lists').flush(lists);
    request().flush([specific, { ...specific, id: 33 }]);
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('Impossible');
    click('.message button');
    request().flush([specific]);
    request('GET', '/api/admin/lists').flush(lists);
    fixture.detectChanges();
    expect(text('tbody')).toContain('Annonces');
    expect(() => readExceptions([{ ...specific, list_id: 0 }])).toThrow();
    expect(() => readExceptions([{ ...specific, domain: 'exemple_.org' }])).toThrow();
  });
});

describe('Simulation des exceptions', () => {
  it('partage le catalogue, respecte les portées et oublie les changements à la déconnexion', async () => {
    const username = signal<string | null>('admin');
    TestBed.configureTestingModule({
      providers: [
        DemoAdminExceptionsService,
        { provide: AdminListsService, useClass: DemoAdminListsService },
        { provide: AuthService, useValue: { username, hasAdminAccess: () => !!username() } },
      ],
    });
    const service = TestBed.inject(DemoAdminExceptionsService);
    const catalog = TestBed.inject(AdminListsService);
    vi.useFakeTimers();
    try {
      const run = async <T>(op: Observable<T>) => {
        const pending = firstValueFrom(op);
        await vi.advanceTimersByTimeAsync(200);
        return pending;
      };
      const initial = await run(service.load());
      const added = await run(
        catalog.create({
          name: 'Test',
          list_type: 'blacklist',
          source_type: 'local',
          source_url: null,
          enabled: true,
        }),
      );
      const created = await run(service.create({ domain: 'Cours.Test.', list_id: added.id }));
      expect(created.domain).toBe('cours.test');
      const changed = await run(service.update(created.id, { list_id: null }));
      expect(changed.list_id).toBeNull();
      await run(service.remove(created.id));
      await run(service.create({ domain: 'autre.test', list_id: added.id }));
      await run(catalog.remove(added.id));
      expect((await run(service.load())).exceptions).toEqual(initial.exceptions);
      await run(service.create({ domain: 'global.test', list_id: null }));
      username.set(null);
      TestBed.tick();
      username.set('admin');
      expect(await run(service.load())).toEqual(initial);
    } finally {
      vi.useRealTimers();
    }
  });
});
