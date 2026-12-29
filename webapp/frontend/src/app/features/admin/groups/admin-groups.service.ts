import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import {
  concatMap,
  defer,
  endWith,
  forkJoin,
  from,
  ignoreElements,
  map,
  mergeMap,
  Observable,
  of,
  switchMap,
  throwError,
  toArray,
} from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminListsService, LocalSessionError } from '../lists/admin-lists.service';
import { DnsList, readLists } from '../lists/admin-lists.model';
import {
  DnsGroup,
  GroupFields,
  GroupChange,
  GroupData,
  GroupRow,
  GroupDraft,
  readGroup,
  readGroups,
  validId,
} from './admin-groups.model';

export abstract class AdminGroupsService {
  abstract readonly demo: boolean;
  abstract getGroups(): Observable<readonly DnsGroup[]>;
  abstract load(): Observable<GroupData>;
  abstract create(fields: GroupFields): Observable<DnsGroup>;
  abstract update(id: number, change: GroupChange): Observable<DnsGroup>;
  abstract remove(id: number): Observable<void>;
  abstract setList(id: number, listId: number, linked: boolean): Observable<void>;

  save(current: GroupRow | null, draft: GroupDraft): Observable<void> {
    const { name, mode, lists } = draft;
    const change = {
      ...(name !== current?.name ? { name } : {}),
      ...(mode !== current?.mode ? { mode } : {}),
    };
    const previous = current?.lists ?? [];
    const before = new Set(previous.map((list) => list.id));
    const after = new Set(lists.map((list) => list.id));
    const added = [...after].filter((id) => !before.has(id));
    const removed = [...before].filter((id) => !after.has(id));
    const group = !current
      ? this.create({ name, mode })
      : Object.keys(change).length
        ? this.update(current.id, change)
        : of(current);
    // Chaque lien est une opération distincte. Préserver la couverture pendant un remplacement.
    return group.pipe(
      concatMap((g) => {
        if (g.mode !== mode) throw new Error('Mode différent de celui demandé.');
        return from([...added, ...removed]).pipe(
          concatMap((id) => this.setList(g.id, id, after.has(id))),
          ignoreElements(),
          endWith(undefined),
        );
      }),
    );
  }
}

@Injectable()
export class HttpAdminGroupsService extends AdminGroupsService {
  readonly demo = false;
  private readonly auth = inject(AuthService);
  private readonly http = inject(HttpClient);
  private readonly lists = inject(AdminListsService);
  private readonly url = '/api/admin/groups';

  getGroups() {
    return this.request<DnsGroup[]>('GET').pipe(map(readGroups));
  }

  load(): Observable<GroupData> {
    return forkJoin({
      groups: this.getGroups(),
      catalog: this.lists.getLists(),
    }).pipe(
      switchMap(({ groups, catalog }) =>
        from(groups).pipe(
          mergeMap(
            (group) =>
              this.getLists(group.id).pipe(
                map((lists) => {
                  if (
                    lists.some(
                      (l) =>
                        l.list_type !== group.mode ||
                        !catalog.some((c) => c.id === l.id && c.list_type === group.mode),
                    )
                  ) {
                    throw new Error('Association incohérente.');
                  }
                  return { ...group, lists };
                }),
              ),
            4,
          ),
          toArray(),
          map((rows) => ({ groups: rows.sort((a, b) => a.id - b.id), catalog })),
        ),
      ),
    );
  }

  private getLists(id: number) {
    return this.request<DnsList[]>('GET', [id, 'lists']).pipe(
      map((data) => {
        if (!Array.isArray(data)) throw new Error('Associations manquantes.');
        return readLists(data);
      }),
    );
  }

  create(fields: GroupFields) {
    return this.request<DnsGroup>('POST', [], fields).pipe(map((g) => readGroup(g)));
  }

  update(id: number, change: GroupChange) {
    return this.request<DnsGroup>('PATCH', [id], change).pipe(map((g) => readGroup(g, id)));
  }

  remove(id: number) {
    return this.request<void>('DELETE', [id]);
  }

  setList(id: number, listId: number, linked: boolean) {
    return this.request<void>(linked ? 'PUT' : 'DELETE', [id, 'lists', listId]);
  }

  private request<T>(
    method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE',
    path: [] | [number] | [number, 'lists'] | [number, 'lists', number] = [],
    body?: GroupChange,
  ) {
    return defer(() => {
      const token = this.auth.adminToken();
      if (!token)
        return throwError(() =>
          this.auth.hasAdminAccess()
            ? new LocalSessionError()
            : new HttpErrorResponse({ status: 401 }),
        );
      if ((path.length && !validId(path[0])) || (path.length === 3 && !validId(path[2]))) {
        throw new Error('Identifiant invalide.');
      }
      return this.http.request<T>(method, [this.url, ...path].join('/'), {
        body,
        headers: { Authorization: 'Bearer ' + token },
        cache: 'no-store',
        timeout: 10000,
      });
    });
  }
}
