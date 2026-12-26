import { Component, inject } from '@angular/core';
import { ActivatedRoute, Routes } from '@angular/router';
import { AdminLayout, adminSections } from './admin-layout';
import { adminStatsProvider } from './dashboard/admin-stats.provider';
import { Dashboard } from './dashboard/dashboard';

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
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      ...adminSections.map(({ path, title }) =>
        path === 'dashboard'
          ? { path, title, component: Dashboard, providers: [adminStatsProvider] }
          : { path, title, component: AdminPlaceholder },
      ),
    ],
  },
];
