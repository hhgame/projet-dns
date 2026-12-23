import { Component, inject } from '@angular/core';
import { ActivatedRoute, Routes } from '@angular/router';
import { AdminLayout, adminSections } from './admin-layout';

@Component({
  selector: 'app-admin-placeholder',
  template: '<h1>{{ title }}</h1><p>Page en préparation</p>',
})
class AdminPlaceholder {
  protected readonly title = inject(ActivatedRoute).snapshot.title;
}

// Ces routes ne sont enregistrées que dans les tests, en attendant l’authentification.
export const adminRoutes: Routes = [
  {
    path: '',
    component: AdminLayout,
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      ...adminSections.map(({ path, title }) => ({ path, title, component: AdminPlaceholder })),
    ],
  },
];
