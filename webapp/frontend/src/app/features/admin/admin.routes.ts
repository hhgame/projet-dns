import { Component, inject } from '@angular/core';
import { ActivatedRoute, Routes } from '@angular/router';
import { AdminLayout, adminSections } from './admin-layout';
import { adminStatsProvider } from './dashboard/admin-stats.provider';
import { Dashboard } from './dashboard/dashboard';
import { adminExceptionsProvider } from './exceptions/admin-exceptions.provider';
import { adminGroupsProvider } from './groups/admin-groups.provider';
import { adminListsProvider } from './lists/admin-lists.provider';
import { adminLogsProvider } from './logs/admin-logs.provider';

@Component({
  selector: 'app-admin-placeholder',
  template: '<h1>{{ title }}</h1><p>Page en préparation</p>',
})
class AdminPlaceholder {
  protected readonly title = inject(ActivatedRoute).snapshot.title;
}

export const adminRoutes: Routes = [
  {
    path: '',
    component: AdminLayout,
    // Partager le catalogue entre les listes, les exceptions et les groupes.
    providers: [adminListsProvider],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      ...adminSections.map(({ path, title }) => {
        if (path === 'dashboard') {
          return { path, title, component: Dashboard, providers: [adminStatsProvider] };
        }
        if (path === 'lists') {
          return {
            path,
            title: 'Listes de filtrage',
            loadComponent: () => import('./lists/admin-lists').then((m) => m.AdminLists),
          };
        }
        if (path === 'exceptions') {
          return {
            path,
            title,
            providers: [adminExceptionsProvider],
            loadComponent: () =>
              import('./exceptions/admin-exceptions').then((m) => m.AdminExceptions),
          };
        }
        if (path === 'groups') {
          return {
            path,
            title,
            providers: [adminGroupsProvider],
            loadComponent: () => import('./groups/admin-groups').then((m) => m.AdminGroups),
          };
        }
        if (path === 'logs') {
          return {
            path,
            title: 'Journaux DNS',
            providers: [adminLogsProvider],
            loadComponent: () => import('./logs/admin-logs').then((m) => m.AdminLogs),
          };
        }
        return { path, title, component: AdminPlaceholder };
      }),
    ],
  },
];
