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
import { AdminGroups } from './admin-groups';
import { AdminGroupsService, HttpAdminGroupsService } from './admin-groups.service';
import { DemoAdminGroupsService } from './admin-groups.provider.demo';
import { readGroups, DnsGroup, emptyWhitelist } from './admin-groups.model';

const list: DnsList = {
  id: 22,
  name: 'Annonces',
  list_type: 'blacklist',
  source_type: 'local',
  source_url: null,
  enabled: true,
  domain_count: 25,
};
const white: DnsList = { ...list, id: 23, name: 'Campus', list_type: 'whitelist' };
const lists = [
  list,
  white,
  { ...list, id: 24, name: 'Traceurs', enabled: false },
  { ...white, id: 25, name: 'Annuaire' },
  { ...white, id: 26, name: 'Vide', domain_count: 0 },
];
const main: DnsGroup = { id: 1, name: 'Default', mode: 'blacklist', is_default: true };
const secondary: DnsGroup = { id: 2, name: 'Invités', mode: 'whitelist', is_default: false };
const api = '/api/admin/groups';
describe('Gestion des groupes avec FastAPI simulé', () => {
  let fixture: ComponentFixture<AdminGroups>;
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
      imports: [AdminGroups],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: auth },
        { provide: AdminListsService, useClass: HttpAdminListsService },
        { provide: AdminGroupsService, useClass: HttpAdminGroupsService },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(AdminGroups);
    page = fixture.nativeElement;
  });
  afterEach(() => http.verify());
  function request(method = 'GET', url = api) {
    const req = http.expectOne({ method, url });
    expect(req.request.headers.get('Authorization')).toBe('Bearer session-test');
    expect(req.request.cache).toBe('no-store');
    expect(req.request.timeout).toBe(10000);
    if (method === 'GET' || method === 'DELETE' || method === 'PUT')
      expect(req.request.body).toBeNull();
    return req;
  }

  function display(groups = [main, secondary], links: DnsList[][] = [[list], [white]]) {
    fixture.detectChanges();
    request().flush(groups);
    request('GET', '/api/admin/lists').flush(lists);
    groups.forEach((g, i) => request('GET', api + '/' + g.id + '/lists').flush(links[i]));
    fixture.detectChanges();
  }
  async function open(selector = 'header .primary') {
    click(selector);
    await fixture.whenStable();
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

  it('recherche un nom ou une liste et filtre par mode sans nouvel appel', () => {
    display();
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    set('.filters input', 'CAMP');
    expect(text('tbody')).toContain('Invités');
    set('.filters select', 'blacklist');
    expect(text('.message')).toContain('Aucun groupe');
    click('.filters button');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
  });
  it('protège le groupe par défaut et refuse de promouvoir une whitelist vide', () => {
    display([main, secondary], [[list], [lists[4]]]);
    expect(text('.warning')).toContain('Aucun domaine autorisé');
    expect(page.querySelector('.delete:disabled')).toBeTruthy();
    expect(page.querySelector('.default button:disabled')).toBeTruthy();
    click('.delete');
    click('.default button');
    expect(page.querySelector('dialog')).toBeNull();
    expect(emptyWhitelist({ ...secondary, lists: [{ ...white, enabled: false }] })).toBe(true);
    expect(emptyWhitelist({ ...secondary, lists: [] })).toBe(true);
  });
  it('refuse les noms vides ou en double et ne propose que les listes compatibles', async () => {
    display();
    await open();
    set('#group-name', '   ');
    click('dialog .primary');
    expect(text('#name-error')).toContain('valide');
    set('#group-name', ' Default ');
    click('dialog .primary');
    expect(text('#name-error')).toContain('déjà');
    expect(text('.choices')).not.toContain('Campus');
    click('input[value="22"]');
    set('#group-mode', 'whitelist');
    expect(text('.choices')).not.toContain('Annonces');
    expect(page.querySelector('input:checked')).toBeNull();
    expect(text('dialog [role=group] [role=alert]')).toContain('Aucun domaine autorisé');
  });
  it('crée sans is_default puis associe deux listes par PUT sans corps', async () => {
    display();
    await open();
    set('#group-name', ' Ateliers ');
    set('#group-mode', 'whitelist');
    click('input[value="23"]');
    click('input[value="25"]');
    click('dialog .primary');
    const post = request('POST');
    expect(post.request.body).toEqual({ name: 'Ateliers', mode: 'whitelist' });
    const group = { ...secondary, id: 3, name: 'Ateliers' };
    post.flush(group);
    request('PUT', api + '/3/lists/23').flush(null, { status: 204, statusText: 'No Content' });
    request('PUT', api + '/3/lists/25').flush(null);
    display([main, secondary, group], [[list], [white], [white, lists[3]]]);
    expect(text('tbody tr:last-child')).toContain('Annuaire');
    expect(text('.notice')).toContain('créé');
  });
  it('renomme et remplace les liens en ajoutant avant de retirer', async () => {
    display();
    await open('tbody tr:last-child .edit');
    expect(page.querySelector('#group-mode:disabled')).toBeTruthy();
    set('#group-name', 'Cours');
    click('input[value="23"]');
    click('input[value="25"]');
    click('dialog .primary');
    const patch = request('PATCH', api + '/2');
    expect(patch.request.body).toEqual({ name: 'Cours' });
    patch.flush({ ...secondary, name: 'Cours' });
    http.expectNone(api + '/2/lists/23');
    request('PUT', api + '/2/lists/25').flush(null);
    request('DELETE', api + '/2/lists/23').flush(null);
    display([main, { ...secondary, name: 'Cours' }], [[list], [lists[3]]]);
    expect(text('tbody')).not.toContain('Campus');
  });
  it('modifie le mode après retrait des liens et ignore un formulaire inchangé', async () => {
    display([main, secondary], [[list], []]);
    await open('tbody tr:last-child .edit');
    click('dialog .primary');
    expect(page.querySelector('dialog')).toBeNull();
    await open('tbody tr:last-child .edit');
    set('#group-mode', 'blacklist');
    click('dialog .primary');
    const patch = request('PATCH', api + '/2');
    expect(patch.request.body).toEqual({ mode: 'blacklist' });
    const updated: DnsGroup = { ...secondary, mode: 'blacklist' };
    patch.flush(updated);
    display([main, updated], [[list], []]);
  });
  it('transfère le défaut par un seul PATCH après confirmation et relit les deux statuts', async () => {
    display();
    await open('.default button');
    http.expectNone(api + '/2');
    click('dialog .primary');
    const patch = request('PATCH', api + '/2');
    expect(patch.request.body).toEqual({ is_default: true });
    patch.flush({ ...secondary, is_default: true });
    display([
      { ...main, is_default: false },
      { ...secondary, is_default: true },
    ]);
    expect(page.querySelectorAll('.delete:disabled')).toHaveLength(1);
    expect(page.querySelector('tbody tr:last-child .delete:disabled')).toBeTruthy();
    await open('tbody tr:last-child .edit');
    click('input[value="23"]');
    expect(page.querySelector('dialog .primary:disabled')).toBeTruthy();
  });
  it('annule puis confirme la suppression sans supprimer de liste', async () => {
    display();
    await open('tbody tr:last-child .delete');
    click('dialog .cancel');
    http.expectNone(api + '/2');
    await open('tbody tr:last-child .delete');
    click('.danger');
    request('DELETE', api + '/2').flush(null, { status: 204, statusText: 'No Content' });
    display([main]);
    expect(page.querySelectorAll('tbody tr')).toHaveLength(1);
  });
  it('signale un groupe référencé et conserve les données après relecture', async () => {
    display();
    await open('tbody tr:last-child .delete');
    click('.danger');
    request('DELETE', api + '/2').flush(null, { status: 409, statusText: 'Conflict' });
    display();
    expect(text('[role=alert]')).toContain('clients');
    expect(text('tbody')).toContain('Invités');
  });
  it('interrompt les écritures et relit les associations après un échec partiel', async () => {
    display();
    await open('tbody tr:last-child .edit');
    click('input[value="23"]');
    click('input[value="25"]');
    click('dialog .primary');
    request('PUT', api + '/2/lists/25').flush(null, { status: 404, statusText: 'Not Found' });
    http.expectNone(api + '/2/lists/23');
    display();
    expect(text('[role=alert]')).toContain('Certaines modifications');
    expect(text('tbody')).toContain('Campus');
    expect(page.querySelector('.notice')).toBeNull();
  });
  it('bloque les écritures si le défaut est absent ou ambigu', () => {
    expect(() => readGroups([main, { ...secondary, is_default: true }])).toThrow();
    expect(() => readGroups([main, { ...secondary, id: 1 }])).toThrow();
    expect(() => readGroups([main, { ...secondary, name: main.name }])).toThrow();
    fixture.detectChanges();
    request('GET', '/api/admin/lists').flush(lists);
    request().flush([secondary]);
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('par défaut');
    expect(page.querySelector('header .primary:disabled')).toBeTruthy();
  });
  it('rejette une association de type incorrect', () => {
    display([main], [[white]]);
    expect(text('[role=alert]')).toContain('Impossible');
    expect(page.querySelector('tbody')).toBeNull();
  });
  it.each([401, 403, 503])('traite une erreur de lecture %s', (status) => {
    fixture.detectChanges();
    request('GET', '/api/admin/lists').flush(lists);
    request().flush(null, { status, statusText: 'Error' });
    fixture.detectChanges();
    expect(auth.endSession).toHaveBeenCalledTimes(status === 401 ? 1 : 0);
    expect(page.querySelector('tbody')).toBeNull();
  });
  it('ne transmet aucune requête avec une session locale', () => {
    auth.adminToken.mockReturnValue(null);
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('démonstration');
  });
});

describe('Groupes en démonstration', () => {
  it('partage le catalogue et les imports, protège le défaut et réinitialise la session', async () => {
    const username = signal<string | null>('admin');
    TestBed.configureTestingModule({
      providers: [
        DemoAdminGroupsService,
        { provide: AdminListsService, useClass: DemoAdminListsService },
        { provide: AuthService, useValue: { username, hasAdminAccess: () => !!username() } },
      ],
    });
    const service = TestBed.inject(DemoAdminGroupsService);
    const catalog = TestBed.inject(AdminListsService);
    vi.useFakeTimers();
    try {
      const run = async <T>(op: Observable<T>) => {
        const pending = firstValueFrom(op);
        const settled = Promise.allSettled([pending]);
        await vi.advanceTimersByTimeAsync(500);
        const [result] = await settled;
        if (result.status === 'rejected') throw result.reason;
        return result.value;
      };
      const initial = await run(service.load());
      await expect(run(service.remove(1))).rejects.toMatchObject({ status: 409 });
      await expect(run(service.remove(2))).rejects.toMatchObject({ status: 409 });
      await expect(run(service.update(4, { is_default: true }))).rejects.toMatchObject({
        status: 409,
      });
      const group = await run(service.create({ name: 'Nouveau', mode: 'whitelist' }));
      await expect(run(service.setList(group.id, 1, true))).rejects.toMatchObject({ status: 409 });
      const entry = initial.catalog.find((l) => l.id === 8)!;
      const file = {
        arrayBuffer: async () => new TextEncoder().encode('cours.example').buffer,
      } as File;
      expect((await run(catalog.previewImport(entry, file))).groups.map((g) => g.id)).toContain(
        group.id,
      );
      await run(catalog.replaceDomains(entry, file, group.id));
      await run(service.setList(group.id, 8, true));
      await run(service.update(group.id, { is_default: true }));
      const current = await run(service.load());
      expect(current.groups.filter((g) => g.is_default).map((g) => g.id)).toEqual([group.id]);
      expect(current.groups.at(-1)?.lists.map((l) => l.id)).toEqual([8]);
      await expect(run(service.setList(group.id, 8, false))).rejects.toMatchObject({ status: 409 });
      await expect(run(catalog.update(8, { enabled: false }))).rejects.toMatchObject({
        status: 409,
      });
      await run(service.update(1, { is_default: true }));
      await run(catalog.remove(8));
      expect((await run(service.load())).groups.at(-1)?.lists).toEqual([]);
      await run(service.remove(group.id));
      username.set(null);
      TestBed.tick();
      username.set('admin');
      expect(await run(service.load())).toEqual(initial);
    } finally {
      vi.useRealTimers();
    }
  });
});
