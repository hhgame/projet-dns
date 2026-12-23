import { Routes } from '@angular/router';
import { PublicLayout } from './features/public/public-layout';
import { Home } from './features/public/home/home';
import { NotFound } from './features/public/not-found/not-found';

export const routes: Routes = [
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
      // L’administration restera hors du routeur public jusqu’à la mise en place des contrôles d’accès.
      { path: '**', title: 'Page introuvable | Vigie DNS', component: NotFound },
    ],
  },
];
