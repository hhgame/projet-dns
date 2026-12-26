import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { firstValueFrom, Observable } from 'rxjs';
import { vi } from 'vitest';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminLists } from './admin-lists';
import { DnsList, ListFields, readLists, remoteUrl } from './admin-lists.model';
import { DemoAdminListsService } from './admin-lists.provider.demo';
import { AdminListsService, HttpAdminListsService } from './admin-lists.service';

const local: DnsList = {
  id: 21,
  name: 'Campus',
  enabled: true,
  list_type: 'whitelist',
  source_type: 'local',
  source_url: null,
  domain_count: 38,
};
const remote: DnsList = {
  id: 22,
  name: 'Annonces',
  enabled: false,
  list_type: 'blacklist',
  source_type: 'remote',
  source_url: 'https://dns.example/ads.txt',
  domain_count: 1550,
};
const draft: ListFields = {
  name: 'Travail',
  enabled: true,
  list_type: 'blacklist',
  source_type: 'local',
  source_url: null,
};

describe('Listes de filtrage avec le service HTTP', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<AdminLists>;
  let page: HTMLElement;
  const auth = {
    adminToken: vi.fn<() => string | null>(),
    hasAdminAccess: vi.fn<() => boolean>(),
    endSession: vi.fn<() => void>(),
  };

  // jsdom n’implémente pas encore les deux méthodes natives du dialogue.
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
    auth.endSession.mockReset();
    TestBed.configureTestingModule({
      imports: [AdminLists],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: auth },
        { provide: AdminListsService, useClass: HttpAdminListsService },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(AdminLists);
    page = fixture.nativeElement;
  });

  afterEach(() => http.verify());

  function request(method = 'GET', id?: number) {
    fixture.detectChanges();
    const r = http.expectOne({ method, url: '/api/admin/lists' + (id ? '/' + id : '') });
    expect(r.request.headers.get('Authorization')).toBe('Bearer session-test');
    expect(r.request.timeout).toBe(10000);
    expect(r.request.cache).toBe('no-store');
    if (method === 'GET' || method === 'DELETE') expect(r.request.body).toBeNull();
    return r;
  }

  function display() {
    request().flush([local, remote]);
    fixture.detectChanges();
  }

  function set(selector: string, value: string) {
    const field = page.querySelector<HTMLInputElement | HTMLSelectElement>(selector)!;
    field.value = value;
    field.dispatchEvent(new Event(field.tagName === 'SELECT' ? 'change' : 'input'));
    fixture.detectChanges();
  }

  function click(selector: string) {
    page.querySelector<HTMLButtonElement>(selector)!.click();
    fixture.detectChanges();
  }

  function text(selector: string) {
    return page.querySelector(selector)?.textContent?.trim().replace(/\s+/g, ' ');
  }

  it('charge les listes et combine les filtres locaux sans requête supplémentaire', () => {
    display();
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    expect(text('tbody tr:first-child')).toContain('Campus');
    expect(text('tbody tr:last-child .domains')).toContain('1 550');
    expect(text('tbody tr:last-child .source')).toContain('dns.example');
    expect(page.textContent).not.toContain('Démonstration');
    set('.filters input', '  DNS.EXAMple  ');
    set('.filters select', 'blacklist');
    set('.filters select:last-of-type', 'disabled');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(1);
    set('.filters select:last-of-type', 'enabled');
    expect(page.textContent).toContain('Aucune liste ne correspond');
    click('.filters .action');
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    set('.filters input', 'CAMP');
    expect(text('tbody th')).toBe('Campus');
  });

  it('refuse les noms vides et les doublons, puis crée une liste sans champs générés', () => {
    display();
    click('header .primary');
    set('#list-name', '   ');
    click('dialog footer .primary');
    expect(text('#name-error')).toContain('Saisissez');
    set('#list-name', ' Campus ');
    click('dialog footer .primary');
    expect(text('#name-error')).toContain('déjà utilisé');
    http.expectNone(() => true);
    set('#list-name', '  Travail  ');
    click('dialog footer .primary');
    const r = request('POST');
    expect(r.request.body).toEqual(draft);
    expect(page.querySelector<HTMLButtonElement>('dialog footer .primary')?.disabled).toBe(true);
    r.flush({ ...draft, id: 25, domain_count: 0 }, { status: 201, statusText: 'Created' });
    fixture.detectChanges();
    expect(page.querySelector('dialog')).toBeNull();
    expect(text('tbody th')).toBe('Travail');
    expect(text('.meta')).toContain('2 listes actives sur 3');
  });

  it('valide la source distante et transforme une liste locale en liste distante', () => {
    display();
    click('.edit');
    set('#source-type', 'remote');
    set('#list-type', 'blacklist');
    for (const url of ['', 'file:///tmp/test', 'https://nom:secret@dns.example/']) {
      set('#source-url', url);
      click('dialog footer .primary');
      expect(text('#url-error')).toContain('URL');
    }
    http.expectNone(() => true);
    set('#source-url', 'https://listes.example/campus');
    click('dialog input[type=checkbox]');
    click('dialog footer .primary');
    const r = request('PATCH', 21);
    const change = {
      name: 'Campus',
      enabled: false,
      source_type: 'remote',
      list_type: 'blacklist',
      source_url: 'https://listes.example/campus',
    };
    expect(r.request.body).toEqual(change);
    r.flush({ ...local, ...change });
    fixture.detectChanges();
    expect(text('tbody .source')).toContain('listes.example');
    expect(text('tbody .domains')).toContain('38');
    expect(page.querySelector('[role=switch]')?.getAttribute('aria-checked')).toBe('false');
  });

  it('efface source_url pour une provenance locale et conserve le formulaire sur conflit', () => {
    display();
    click('tbody tr:last-child .edit');
    set('#source-type', 'local');
    expect(page.querySelector('#source-url')).toBeNull();
    set('#list-name', 'Renommée');
    click('dialog footer .primary');
    const edit = request('PATCH', 22);
    expect(edit.request.body.source_url).toBeNull();
    edit.flush({ detail: 'message confidentiel' }, { status: 409, statusText: 'Conflict' });
    fixture.detectChanges();
    expect(text('dialog [role=alert]')).toContain('conflit');
    expect(page.textContent).not.toContain('confidentiel');
    expect(page.querySelector<HTMLInputElement>('#list-name')?.value).toBe('Renommée');
    click('dialog .cancel');
    expect(text('tbody')).toContain('Annonces');
  });

  it('envoie uniquement enabled et attend la réponse avant de changer l’état', () => {
    display();
    click('[role=switch]');
    const r = request('PATCH', 21);
    expect(r.request.body).toEqual({ enabled: false });
    expect(page.querySelector('[role=switch]')?.getAttribute('aria-checked')).toBe('true');
    r.flush({ detail: 'erreur interne' }, { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('opération');
    expect(page.querySelector('[role=switch]')?.getAttribute('aria-checked')).toBe('true');
    click('[role=switch]');
    request('PATCH', 21).flush({ ...local, enabled: false });
    fixture.detectChanges();
    expect(page.querySelector('[role=switch]')?.getAttribute('aria-checked')).toBe('false');
  });

  it('ne supprime qu’après confirmation et attend le succès du DELETE', () => {
    display();
    click('.delete');
    expect(text('#delete-info')).toContain('Campus');
    expect(text('#delete-info')).toContain('exceptions');
    click('dialog .cancel');
    http.expectNone(() => true);
    expect(page.querySelectorAll('tbody tr')).toHaveLength(2);
    click('.delete');
    click('dialog .danger');
    const r = request('DELETE', 21);
    expect(text('tbody')).toContain('Campus');
    r.flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(text('tbody')).not.toContain('Campus');
    expect(page.querySelector('dialog')).toBeNull();
  });

  it('distingue chargement, erreur et collection vide et autorise la première création', () => {
    const r = request();
    expect(page.textContent).toContain('Chargement');
    r.flush({ detail: 'erreur interne' }, { status: 500, statusText: 'Error' });
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('Impossible');
    click('.message .action');
    request().flush([]);
    fixture.detectChanges();
    expect(page.textContent).toContain('Aucune liste de filtrage');
    click('header .primary');
    expect(page.querySelector('dialog')).not.toBeNull();
  });

  it.each([401, 403, 404])(
    'retire les données après une erreur %i sur une modification',
    (status) => {
      display();
      click('.edit');
      click('dialog footer .primary');
      request('PATCH', 21).flush(null, { status, statusText: 'Error' });
      fixture.detectChanges();
      expect(page.querySelector('dialog')).toBeNull();
      expect(page.querySelector('tbody')).toBeNull();
      if (status === 401) expect(auth.endSession).toHaveBeenCalledOnce();
      else expect(page.querySelector('[role=alert]')).not.toBeNull();
    },
  );

  it('ne transmet ni les données ni un jeton simulé ou expiré', async () => {
    auth.adminToken.mockReturnValue(null);
    fixture.detectChanges();
    expect(text('[role=alert]')).toContain('démonstration');
    const service = TestBed.inject(AdminListsService);
    auth.hasAdminAccess.mockReturnValue(false);
    await expect(firstValueFrom(service.create(draft))).rejects.toMatchObject({ status: 401 });
    http.expectNone(() => true);
  });

  it('interrompt les lectures au départ de la page', () => {
    const r = request();
    fixture.destroy();
    expect(r.cancelled).toBe(true);
  });
});

describe('Modèle et simulation des listes', () => {
  it('refuse les types invalides, les doublons et les compteurs incohérents', () => {
    for (const data of [
      [local, local],
      [{ ...local, list_type: 'other' }],
      [{ ...local, source_type: 'ftp' }],
      [{ ...local, enabled: 1 }],
      [{ ...local, domain_count: -1 }],
    ]) {
      expect(() => readLists(data as DnsList[])).toThrow();
    }
    expect(readLists(null)).toEqual([]);
    expect(remoteUrl('javascript:void(0)')).toBeNull();
    expect(remoteUrl('https://dns.example/ma liste')).toBeNull();
  });

  it('conserve les modifications en mémoire et réinitialise les listes à la déconnexion', async () => {
    const username = signal<string | null>('admin');
    TestBed.configureTestingModule({
      providers: [
        DemoAdminListsService,
        { provide: AuthService, useValue: { username, hasAdminAccess: () => !!username() } },
      ],
    });
    const service = TestBed.inject(DemoAdminListsService);
    vi.useFakeTimers();
    try {
      const run = async <T>(operation: Observable<T>) => {
        const pending = firstValueFrom(operation);
        await vi.advanceTimersByTimeAsync(200);
        return pending;
      };
      const initial = await run(service.getLists());
      const item = await run(service.create(draft));
      expect(item.domain_count).toBe(0);
      const changed = await run(service.update(item.id, { enabled: false }));
      expect(changed.enabled).toBe(false);
      expect((await run(service.getLists()))[0]).toEqual(changed);
      await run(service.remove(item.id));
      expect(await run(service.getLists())).toEqual(initial);
      await run(service.create(draft));
      username.set(null);
      TestBed.tick();
      username.set('admin');
      expect(await run(service.getLists())).toEqual(initial);
    } finally {
      vi.useRealTimers();
    }
  });
});
