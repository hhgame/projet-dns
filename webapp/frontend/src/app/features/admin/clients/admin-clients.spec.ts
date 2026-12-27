import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { firstValueFrom, Observable } from 'rxjs';
import { vi } from 'vitest';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminListsService, HttpAdminListsService } from '../lists/admin-lists.service';
import { DemoAdminListsService } from '../lists/admin-lists.provider.demo';
import { DnsGroup } from '../groups/admin-groups.model';
import { AdminGroupsService, HttpAdminGroupsService } from '../groups/admin-groups.service';
import { DemoAdminGroupsService } from '../groups/admin-groups.provider.demo';
import { AdminClients } from './admin-clients';
import { AdminClientsService, HttpAdminClientsService } from './admin-clients.service';
import { DemoAdminClientsService } from './admin-clients.provider.demo';
import { readClients, normalizeIp, DnsClient } from './admin-clients.model';

const main: DnsGroup = { id: 1, name: 'Campus', mode: 'blacklist', is_default: true };
const secondary: DnsGroup = { id: 3, name: 'Formation', mode: 'whitelist', is_default: false };
const one: DnsClient = { id: 14, name: 'Portable', ip_address: '192.0.2.17', group_id: 1 };
const two: DnsClient = { id: 15, name: '', ip_address: '2001:db8::17', group_id: 3 };
const api = '/api/admin/clients';
const groupUrl = '/api/admin/groups';
describe('Gestion des clients avec FastAPI simulé', () => {
  let fixture: ComponentFixture<AdminClients>;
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
      imports: [AdminClients],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: auth },
        { provide: AdminListsService, useClass: HttpAdminListsService },
        { provide: AdminGroupsService, useClass: HttpAdminGroupsService },
        { provide: AdminClientsService, useClass: HttpAdminClientsService },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(AdminClients);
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

  function display(items: DnsClient[] = [one, two], groups: DnsGroup[] = [main, secondary]) {
    fixture.detectChanges();
    request().flush(items);
    request('GET', groupUrl).flush(groups);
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

  it('affiche les clients, y compris sans nom, et combine les filtres locaux', () => {
    display();
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    expect(text('tbody')).toContain('Sans nom');
    expect(text('.explanation')).toContain('Campus');
    set('.filters input', 'PORT');
    expect(text('tbody')).toContain(one.ip_address);
    set('.filters select', '3');
    expect(text('.message')).toContain('Aucun client');
    set('.filters input', '2001:0DB8:0:0:0:0:0:0017');
    expect(text('tbody')).toContain('Formation');
    set('.filters input', 'format');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(1);
    click('.filters button');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
  });
  it('propose le groupe par défaut courant et envoie les trois champs avec une IPv6 normalisée', () => {
    display([], [secondary, { ...main, id: 7 }]);
    expect(text('.message')).toContain('Aucun client enregistré');
    click('header .primary');
    expect(page.querySelector<HTMLSelectElement>('#client-group')?.value).toBe('7');
    set('#client-ip', ' 2001:DB8:0:0:0::a ');
    set('#client-name', '  ');
    click('dialog .primary');
    const post = request('POST');
    expect(post.request.body).toEqual({ ip_address: '2001:db8::a', name: '', group_id: 7 });
    post.flush({ id: 40, ...post.request.body }, { status: 201, statusText: 'Created' });
    fixture.detectChanges();
    expect(text('.group')).toContain('Campus');
    expect(text('tbody')).toContain('2001:db8::a');
  });
  it('bloque les IP invalides, les doublons IPv4 et IPv6 et un groupe inconnu', () => {
    display();
    click('header .primary');
    set('#client-ip', '192.0.2.1/24');
    click('dialog .primary');
    expect(text('#ip-error')).toContain('valide');
    for (const ip of [one.ip_address, '2001:0DB8:0:0:0:0:0:0017']) {
      set('#client-ip', ip);
      click('dialog .primary');
      expect(text('#ip-error')).toContain('déjà');
    }
    set('#client-ip', '192.0.2.18');
    set('#client-group', '999');
    click('dialog .primary');
    expect(text('#group-error')).toContain('groupe');
    expect(page.querySelector('dialog')).toBeTruthy();
  });
  it('accepte la même IP lors d’une réaffectation par PATCH partiel', () => {
    display();
    click('tbody tr:last-child .edit');
    set('#client-ip', '2001:DB8::0017');
    set('#client-group', '1');
    click('dialog .primary');
    const patch = request('PATCH', api + '/15');
    expect(patch.request.body).toEqual({ group_id: 1 });
    patch.flush({ ...two, group_id: 1 });
    fixture.detectChanges();
    expect(text('tbody tr:last-child .group')).toBe('Campus');
  });
  it('refuse la collision à la modification, puis change le nom et l’adresse', () => {
    display();
    click('.edit');
    set('#client-ip', two.ip_address);
    click('dialog .primary');
    expect(text('#ip-error')).toContain('déjà');
    set('#client-name', ' Hall  ');
    set('#client-ip', '198.51.100.8');
    click('dialog .primary');
    const patch = request('PATCH', api + '/14');
    expect(patch.request.body).toEqual({ name: 'Hall', ip_address: '198.51.100.8' });
    patch.flush({ ...one, ...patch.request.body });
    fixture.detectChanges();
    expect(text('tbody')).toContain('Hall');
    expect(text('tbody')).not.toContain(one.ip_address);
  });
  it('ignore une modification sans changement', () => {
    display();
    click('.edit');
    click('dialog .primary');
    expect(page.querySelector('dialog')).toBeNull();
  });
  it('annule puis confirme la suppression et précise la règle de repli', () => {
    display();
    click('tbody tr:last-child .delete');
    expect(text('#delete-info')).toContain(two.ip_address);
    expect(text('#delete-info')).toContain('Campus');
    click('dialog .cancel');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    http.expectNone(api + '/15');
    click('tbody tr:last-child .delete');
    click('dialog .danger');
    request('DELETE', api + '/15').flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(page.querySelectorAll('tbody tr')).toHaveLength(1);
    expect(text('tbody')).not.toContain(two.ip_address);
  });
  it.each([409, 422])(
    'conserve le formulaire et les données affichées après un refus %s',
    (status) => {
      display();
      click('.edit');
      set('#client-ip', '192.0.2.19');
      click('dialog .primary');
      request('PATCH', api + '/14').flush(null, { status, statusText: 'Error' });
      fixture.detectChanges();
      expect(text('dialog [role=alert]')).toContain(status === 409 ? 'déjà' : 'Vérifiez');
      expect(page.querySelector<HTMLInputElement>('#client-ip')?.value).toBe('192.0.2.19');
      expect(text('tbody')).toContain(one.ip_address);
    },
  );
  it('invite à relire les données si une ressource a disparu', () => {
    display();
    click('.delete');
    click('dialog .danger');
    request('DELETE', api + '/14').flush(null, { status: 404, statusText: 'Not Found' });
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('Actualisez');
    click('.message button');
    display([two]);
    expect(text('tbody')).not.toContain(one.ip_address);
  });
  it.each([401, 403, 503])('traite le statut %s sans exposer de fiches', (status) => {
    fixture.detectChanges();
    expect(text('.message')).toContain('Chargement');
    request('GET', groupUrl).flush([main, secondary]);
    request().flush(null, { status, statusText: 'Error' });
    fixture.detectChanges();
    expect(page.querySelector('tbody')).toBeNull();
    expect(auth.endSession).toHaveBeenCalledTimes(status === 401 ? 1 : 0);
  });
  it('refuse une référence de groupe inconnue sans la remplacer par le défaut', () => {
    display([two], [main]);
    expect(text('[role=alert]')).toContain('Impossible');
    expect(page.querySelector('header .primary:disabled')).toBeTruthy();
  });
  it('détecte un défaut absent et interdit la création', () => {
    display([], [secondary]);
    expect(text('[role=alert]')).toContain('groupe par défaut');
    expect(page.querySelector('header .primary:disabled')).toBeTruthy();
  });
  it('ne transmet aucune requête avec une session locale', () => {
    auth.adminToken.mockReturnValue(null);
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('démonstration');
  });
});

describe('Adresses hôtes PostgreSQL', () => {
  it('normalise les écritures équivalentes et conserve les familles distinctes', () => {
    expect(normalizeIp(' 255.255.255.255 ')).toBe('255.255.255.255');
    expect(normalizeIp('0.0.0.0')).toBe('0.0.0.0');
    expect(normalizeIp('0:0:0:0:0:0:0:0')).toBe('::');
    expect(normalizeIp('::1')).toBe('::1');
    expect(normalizeIp('2001:0DB8:0:0:1:0:0:8')).toBe('2001:db8::1:0:0:8');
    expect(normalizeIp('::ffff:192.0.2.1')).toBe('::ffff:c000:201');
    expect(normalizeIp('::ffff:c000:201')).not.toBe(normalizeIp('192.0.2.1'));
  });
  it('rejette réseaux, ports, octets invalides, zones et IPv6 mal formées', () => {
    for (const raw of [
      '',
      ' ',
      '012.0.0.1',
      '256.3.4.5',
      '127.1',
      '-1.0.0.0',
      '0xff.1.1.1',
      '1234',
      '192.0.2.1:53',
      '192.0.2.1/32',
      '2001:db8::/64',
      'fe80::1%eth0',
      '[::1]',
      '[::1]:53',
      ':',
      ':::1',
      '1::2::3',
      'abcd::abcde',
      '::g',
      '1:2:3:4:5:6:7',
      '1:2:3:4:5:6:7:8:9',
      '::ffff:300.1.2.3',
      '::ffff:00.1.2.3',
      'http://[::1]',
      'localhost',
      '2001:db8::1\n:3',
    ]) {
      expect(normalizeIp(raw), raw).toBeNull();
    }
  });
  it('détecte les doublons et les réponses incohérentes du serveur', () => {
    for (const extra of [
      { ...two, id: 14 },
      { ...two, ip_address: 'invalid' },
      { ...two, group_id: 0 },
      { ...two, id: 20, ip_address: '2001:DB8::0017' },
      { ...two, id: 20, ip_address: one.ip_address },
    ]) {
      expect(() => readClients([one, two, extra])).toThrow();
    }
  });
});

describe('Simulation des clients et des groupes', () => {
  it('utilise les groupes créés, protège les groupes affectés et réinitialise la session', async () => {
    const username = signal<string | null>('admin');
    TestBed.configureTestingModule({
      providers: [
        DemoAdminClientsService,
        { provide: AdminGroupsService, useClass: DemoAdminGroupsService },
        { provide: AdminListsService, useClass: DemoAdminListsService },
        { provide: AuthService, useValue: { username, hasAdminAccess: () => !!username() } },
      ],
    });
    const service = TestBed.inject(DemoAdminClientsService);
    const groups = TestBed.inject(AdminGroupsService);
    vi.useFakeTimers();
    try {
      const run = async <T>(op: Observable<T>) => {
        const result = Promise.allSettled([firstValueFrom(op)]);
        await vi.advanceTimersByTimeAsync(250);
        const [value] = await result;
        if (value.status === 'rejected') throw value.reason;
        return value.value;
      };
      const initial = await run(service.load());
      const group = await run(groups.create({ name: 'Visiteurs', mode: 'blacklist' }));
      const fields = { name: 'Test', group_id: group.id, ip_address: '2001:0DB8::20' };
      const added = await run(service.create(fields));
      expect(added.ip_address).toBe('2001:db8::20');
      await expect(
        run(service.create({ ...fields, ip_address: added.ip_address })),
      ).rejects.toMatchObject({ status: 409 });
      await expect(run(service.update(added.id, { group_id: 500 }))).rejects.toMatchObject({
        status: 404,
      });
      await expect(run(groups.remove(group.id))).rejects.toMatchObject({ status: 409 });
      await run(groups.update(group.id, { is_default: true }));
      const current = await run(service.load());
      expect(current.groups.find((g) => g.is_default)?.id).toBe(group.id);
      expect(current.clients.slice(0, -1)).toEqual(initial.clients);
      await run(groups.update(1, { is_default: true }));
      await run(service.update(added.id, { group_id: 1 }));
      await run(groups.remove(group.id));
      await run(service.remove(added.id));
      expect((await run(service.load())).clients).toEqual(initial.clients);
      await run(service.remove(initial.clients[0].id));
      username.set(null);
      TestBed.tick();
      username.set('admin');
      expect(await run(service.load())).toEqual(initial);
    } finally {
      vi.useRealTimers();
    }
  });
});
