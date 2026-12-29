import { HttpErrorResponse } from '@angular/common/http';
import { effect, inject, Injectable, Provider } from '@angular/core';
import { defer, map, switchMap, timer } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { DemoGroups } from '../groups/groups.demo';
import { DnsList, ListChange, ListFields } from './admin-lists.model';
import { AdminListsService } from './admin-lists.service';
import { DemoDomains, demoPreview, parseDomains } from './domains/domains.demo';

// Données en mémoire, exclusivement dans la compilation demo.
const examples: readonly DnsList[] = [
  {
    id: 1,
    name: 'Publicités',
    list_type: 'blacklist',
    source_type: 'remote',
    source_url: 'https://filtres.example/publicites.txt',
    domain_count: 28410,
    enabled: true,
  },
  {
    id: 2,
    name: 'Ressources pédagogiques',
    list_type: 'whitelist',
    source_type: 'local',
    source_url: null,
    domain_count: 324,
    enabled: true,
  },
  {
    id: 3,
    name: 'Traceurs',
    list_type: 'blacklist',
    source_type: 'remote',
    source_url: 'https://vie-privee.example/traceurs.txt',
    domain_count: 12835,
    enabled: true,
  },
  {
    id: 4,
    name: 'Services du campus',
    list_type: 'whitelist',
    source_type: 'local',
    source_url: null,
    domain_count: 86,
    enabled: true,
  },
  {
    id: 5,
    name: 'Confidentialité',
    list_type: 'blacklist',
    source_type: 'remote',
    source_url: 'https://filtres.example/confidentialite.txt',
    domain_count: 5380,
    enabled: true,
  },
  {
    id: 6,
    name: 'Réseaux sociaux',
    list_type: 'blacklist',
    source_type: 'local',
    source_url: null,
    domain_count: 218,
    enabled: false,
  },
  {
    id: 7,
    name: 'Hameçonnage',
    list_type: 'blacklist',
    source_type: 'remote',
    source_url: 'https://securite.example/antiphishing.txt',
    domain_count: 17392,
    enabled: true,
  },
  {
    id: 8,
    name: 'Bibliothèque numérique',
    list_type: 'whitelist',
    source_type: 'local',
    source_url: null,
    domain_count: 163,
    enabled: true,
  },
  {
    id: 9,
    name: 'Postes en libre accès',
    list_type: 'whitelist',
    source_type: 'local',
    source_url: null,
    domain_count: 49,
    enabled: false,
  },
  {
    id: 10,
    name: 'Logiciels indésirables',
    list_type: 'blacklist',
    source_type: 'remote',
    source_url: 'https://securite.example/logiciels.txt',
    domain_count: 9307,
    enabled: true,
  },
];

@Injectable()
export class DemoAdminListsService extends AdminListsService {
  readonly demo = true;
  private readonly auth = inject(AuthService);
  private domains = new DemoDomains();
  groups = new DemoGroups();
  private items = [...examples];
  private nextId = examples.length + 1;

  constructor() {
    super();
    // L’injecteur de route reste vivant lors des changements de rubrique.
    effect(() => {
      if (!this.auth.username()) {
        this.items = [...examples];
        this.domains = new DemoDomains();
        this.groups = new DemoGroups();
        this.nextId = examples.length + 1;
      }
    });
  }

  getLists() {
    return this.run(() => [...this.items]);
  }

  create(fields: ListFields) {
    return this.run(() => {
      this.checkName(fields.name);
      const item = { ...fields, id: this.nextId++, domain_count: 0 };
      this.items.unshift(item);
      return item;
    });
  }

  update(id: number, change: ListChange) {
    return this.run(() => {
      const index = this.indexOf(id);
      if ('name' in change) this.checkName(change.name, id);
      const item = { ...this.items[index], ...change };
      if (item.list_type !== this.items[index].list_type) this.groups.checkType(id);
      if (!item.enabled) this.groups.checkRemoval(this.items[index], this.items);
      this.items[index] = item;
      return item;
    });
  }

  remove(id: number) {
    return this.run(() => {
      const index = this.indexOf(id);
      this.groups.checkRemoval(this.items[index], this.items);
      this.groups.forget(id);
      this.items.splice(index, 1);
      this.domains.forget(id);
    });
  }

  getDomains(id: number, search: string, offset: number) {
    return this.run(() => this.domains.page(this.items[this.indexOf(id)], search, offset));
  }

  addDomain(id: number, domain: string) {
    return this.run(() => this.changeDomains(id, (item) => this.domains.add(item, domain)));
  }

  removeDomain(id: number, domainId: number) {
    return this.run(() =>
      this.changeDomains(id, (item) => {
        if (item.domain_count === 1) this.groups.checkRemoval(item, this.items);
        return this.domains.remove(item, domainId);
      }),
    );
  }

  previewImport(list: DnsList, file: File) {
    return this.parse(file).pipe(
      switchMap((parsed) =>
        this.run(() => demoPreview(parsed, this.items[this.indexOf(list.id)], this.groups.groups)),
      ),
    );
  }

  replaceDomains(list: DnsList, file: File, groupId: number) {
    return this.parse(file).pipe(
      switchMap((parsed) =>
        this.run(() =>
          this.changeDomains(list.id, (item) => {
            if (item.list_type !== list.list_type) throw new HttpErrorResponse({ status: 409 });
            const updated = this.domains.replace(item, parsed, groupId, this.groups.groups);
            this.groups.attach(groupId, updated);
            return updated;
          }),
        ),
      ),
    );
  }

  private parse(file: File) {
    return defer(() => file.arrayBuffer()).pipe(map(parseDomains));
  }

  private changeDomains(id: number, change: (item: DnsList) => DnsList) {
    const index = this.indexOf(id);
    const updated = change(this.items[index]);
    this.items[index] = updated;
    return updated;
  }

  private run<T>(operation: () => T) {
    return timer(200).pipe(
      map(() => {
        if (!this.auth.hasAdminAccess()) throw new HttpErrorResponse({ status: 401 });
        return operation();
      }),
    );
  }

  private checkName(name: string, id?: number): void {
    if (this.items.some((item) => item.id !== id && item.name === name)) {
      throw new HttpErrorResponse({ status: 409 });
    }
  }

  private indexOf(id: number): number {
    const index = this.items.findIndex((item) => item.id === id);
    if (index < 0) throw new HttpErrorResponse({ status: 404 });
    return index;
  }
}

export const adminListsProvider: Provider = {
  provide: AdminListsService,
  useClass: DemoAdminListsService,
};
