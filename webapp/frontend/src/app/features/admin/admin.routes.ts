import { Routes } from '@angular/router';
import { AdminLayout, adminSections } from './admin-layout';
import { adminClientsProvider } from './clients/admin-clients.provider';
import { adminStatsProvider } from './dashboard/admin-stats.provider';
import { Dashboard } from './dashboard/dashboard';
import { adminExceptionsProvider } from './exceptions/admin-exceptions.provider';
import { adminGroupsProvider } from './groups/admin-groups.provider';
import { adminListsProvider } from './lists/admin-lists.provider';
import { adminLogsProvider } from './logs/admin-logs.provider';

export const adminRoutes: Routes = [
  {
    path: '',
    component: AdminLayout,
    // Partager les catalogues des listes et des groupes entre les rubriques.
    providers: [adminListsProvider, adminGroupsProvider],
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
        if (path === 'clients') {
          return {
            path,
            title,
            providers: [adminClientsProvider],
            loadComponent: () => import('./clients/admin-clients').then((m) => m.AdminClients),
          };
        }
        throw new Error('Rubrique administrateur inconnue.');
      }),
    ],
  },
];
