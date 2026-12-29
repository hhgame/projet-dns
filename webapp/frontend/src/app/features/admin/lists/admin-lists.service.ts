import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { defer, map, Observable, throwError } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { DnsList, ListChange, ListFields, readList, readLists } from './admin-lists.model';
import {
  DomainPage,
  domainsPerPage,
  ImportPreview,
  readDomainPage,
  readImportPreview,
} from './domains/domains.model';

export abstract class AdminListsService {
  abstract readonly demo: boolean;
  abstract getLists(): Observable<readonly DnsList[]>;
  abstract create(fields: ListFields): Observable<DnsList>;
  abstract update(id: number, change: ListChange): Observable<DnsList>;
  abstract remove(id: number): Observable<void>;
  abstract getDomains(id: number, search: string, offset: number): Observable<DomainPage>;
  abstract addDomain(id: number, domain: string): Observable<DnsList>;
  abstract removeDomain(id: number, domainId: number): Observable<DnsList>;
  abstract previewImport(list: DnsList, file: File): Observable<ImportPreview>;
  abstract replaceDomains(list: DnsList, file: File, groupId: number): Observable<DnsList>;
}

export class LocalSessionError extends Error {}

@Injectable()
export class HttpAdminListsService extends AdminListsService {
  readonly demo = false;
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly url = '/api/admin/lists';

  getLists() {
    return this.request<DnsList[] | null>('GET').pipe(map(readLists));
  }

  create(fields: ListFields) {
    return this.request<DnsList>('POST', undefined, fields).pipe(map((item) => readList(item)));
  }

  update(id: number, change: ListChange) {
    return this.request<DnsList>('PATCH', id, change).pipe(map((item) => readList(item, id)));
  }

  remove(id: number) {
    return this.request<void>('DELETE', id);
  }

  getDomains(id: number, search: string, offset: number) {
    let params = new HttpParams().set('limit', domainsPerPage).set('offset', offset);
    if (search.trim()) params = params.set('q', search.trim());
    return this.request<DomainPage>('GET', id, undefined, '/domains', params).pipe(
      map((page) => readDomainPage(page, offset)),
    );
  }

  addDomain(id: number, domain: string) {
    return this.request<DnsList>('POST', id, { domain: domain.trim() }, '/domains').pipe(
      map((item) => readList(item, id)),
    );
  }

  removeDomain(id: number, domainId: number) {
    if (!Number.isSafeInteger(domainId) || domainId < 1) {
      return throwError(() => new Error('Identifiant de domaine invalide.'));
    }
    return this.request<DnsList>('DELETE', id, undefined, '/domains/' + domainId).pipe(
      map((item) => readList(item, id)),
    );
  }

  previewImport(list: DnsList, file: File) {
    return this.request<ImportPreview>(
      'POST',
      list.id,
      this.upload(list, file),
      '/import/preview',
    ).pipe(map((result) => readImportPreview(result, list.list_type)));
  }

  replaceDomains(list: DnsList, file: File, groupId: number) {
    const body = this.upload(list, file);
    body.set('group_id', String(groupId));
    body.set('confirm_replace', 'true');
    return this.request<DnsList>('POST', list.id, body, '/import').pipe(
      map((item) => {
        const updated = readList(item, list.id);
        if (
          !updated.domain_count ||
          updated.list_type !== list.list_type ||
          updated.source_type !== 'local' ||
          updated.source_url !== null ||
          !updated.enabled
        ) {
          throw new Error('Résultat d’import incohérent.');
        }
        return updated;
      }),
    );
  }

  private upload(list: DnsList, file: File) {
    const body = new FormData();
    body.set('file', file);
    body.set('list_type', list.list_type);
    return body;
  }

  private request<T>(
    method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
    id?: number,
    body?: ListChange | FormData | { domain: string },
    suffix = '',
    params?: HttpParams,
  ) {
    return defer(() => {
      const token = this.auth.adminToken();
      if (!token) {
        return throwError(() =>
          this.auth.hasAdminAccess()
            ? new LocalSessionError()
            : new HttpErrorResponse({ status: 401 }),
        );
      }
      const single = !!suffix || method === 'PATCH' || method === 'DELETE';
      if (single && (id === undefined || !Number.isSafeInteger(id) || id < 1)) {
        return throwError(() => new Error('Identifiant de liste invalide.'));
      }
      return this.http.request<T>(method, single ? this.url + '/' + id + suffix : this.url, {
        body,
        params,
        headers: { Authorization: `Bearer ${token}` },
        cache: 'no-store',
        timeout: body instanceof FormData ? 60000 : 10000,
      });
    });
  }
}
