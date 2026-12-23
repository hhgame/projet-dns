import { Component, inject } from '@angular/core';
import { AuthService } from '../../core/auth/auth.service';
import { Theme } from '../../core/theme';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Icon } from '../../shared/icon/icon';

@Component({
  selector: 'app-public-layout',
  imports: [RouterLink, RouterLinkActive, RouterOutlet, Icon],
  templateUrl: './public-layout.html',
  styleUrl: './public-layout.css',
  host: { '[class.dark]': 'darkMode()' },
})
export class PublicLayout {
  protected readonly auth = inject(AuthService);
  protected readonly darkMode = inject(Theme).darkMode;
  protected readonly links = [
    { path: '/', label: 'Accueil', icon: 'home' },
    { path: '/stats', label: 'Statistiques', icon: 'chart' },
    { path: '/me', label: 'Mon activité', icon: 'pulse' },
  ] as const;
  protected readonly activeMatch = {
    paths: 'exact',
    queryParams: 'ignored',
    matrixParams: 'ignored',
    fragment: 'ignored',
  } as const;

  protected toggleTheme(): void {
    this.darkMode.update((enabled) => !enabled);
  }
}
