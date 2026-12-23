import { Routes } from '@angular/router';
import { guestOnly, requireAdmin } from './core/auth/auth.guards';
import { PublicLayout } from './features/public/public-layout';
import { Home } from './features/public/home/home';
import { NotFound } from './features/public/not-found/not-found';

export const routes: Routes = [
  {
    path: 'admin',
    canMatch: [requireAdmin],
    canActivateChild: [requireAdmin],
    loadChildren: () => import('./features/admin/admin.routes').then((m) => m.adminRoutes),
  },
  {
    path: '',
    component: PublicLayout,
    children: [
      { path: '', pathMatch: 'full', title: 'Accueil | Vigie DNS', component: Home },
      {
        path: 'stats',
        title: 'Statistiques globales | Vigie DNS',
        loadComponent: () => import('./features/public/stats/stats').then((m) => m.Stats),
      },
      {
        path: 'me',
        title: 'Mon activité | Vigie DNS',
        loadComponent: () =>
          import('./features/public/my-activity/my-activity').then((m) => m.MyActivity),
      },
      {
        path: 'login',
        title: 'Connexion administrateur | Vigie DNS',
        canActivate: [guestOnly],
        loadComponent: () => import('./features/public/login/login').then((m) => m.Login),
      },
      { path: '**', title: 'Page introuvable | Vigie DNS', component: NotFound },
    ],
  },
];
