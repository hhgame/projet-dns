import { Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../../core/auth/auth.service';
import { Theme } from '../../core/theme';
import { Icon, IconName } from '../../shared/icon/icon';

export const adminSections = [
  { path: 'dashboard', title: 'Tableau de bord', icon: 'dashboard' },
  { path: 'lists', title: 'Listes', icon: 'lists' },
  { path: 'exceptions', title: 'Exceptions', icon: 'exceptions' },
  { path: 'groups', title: 'Groupes', icon: 'groups' },
  { path: 'clients', title: 'Clients', icon: 'clients' },
  { path: 'logs', title: 'Journaux', icon: 'logs' },
] as const satisfies readonly { path: string; title: string; icon: IconName }[];

@Component({
  selector: 'app-admin-layout',
  imports: [Icon, RouterLink, RouterLinkActive, RouterOutlet],
  templateUrl: './admin-layout.html',
  styleUrl: './admin-layout.css',
  host: { '[class.dark]': 'darkMode()' },
})
export class AdminLayout {
  protected readonly auth = inject(AuthService);
  protected readonly darkMode = inject(Theme).darkMode;
  protected readonly sections = adminSections;
}
