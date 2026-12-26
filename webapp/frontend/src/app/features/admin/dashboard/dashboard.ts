import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Theme } from '../../../core/theme';
import { Icon } from '../../../shared/icon/icon';
import { DashboardStats } from './admin-stats.model';
import { AdminStatsService } from './admin-stats.service';
import { TrafficChart } from './traffic-chart';
import { RecentQueries } from './recent-queries';

@Component({
  selector: 'app-dashboard',
  imports: [Icon, TrafficChart, RecentQueries],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css',
})
export class Dashboard implements OnInit {
  private readonly service = inject(AdminStatsService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly stats = signal<DashboardStats | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly updatedAt = signal('');
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  private readonly percent = new Intl.NumberFormat('fr-FR', {
    style: 'percent',
    maximumFractionDigits: 1,
  }).format;

  ngOnInit(): void {
    this.refresh();
  }

  protected rate(value: number | null): string {
    if (value === null) return '—';
    if (value > 0 && value < 0.001) return '< ' + this.percent(0.001);
    if (value > 0.999 && value < 1) return '> ' + this.percent(0.999);
    return this.percent(value);
  }

  protected refresh(): void {
    if (this.loading()) return;
    this.loading.set(true);
    this.error.set('');
    this.service
      .getStats()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (stats) => {
          this.stats.set(stats);
          this.updatedAt.set(stats ? new Date().toLocaleTimeString('fr-FR') : '');
        },
        error: (error: unknown) => {
          this.stats.set(null);
          this.updatedAt.set('');
          const status = error instanceof HttpErrorResponse ? error.status : 0;
          if (status === 401) {
            this.auth.endSession();
            return;
          }
          this.error.set(
            status === 403
              ? 'Vous n’avez pas les droits nécessaires pour consulter le tableau de bord.'
              : 'Impossible de charger le tableau de bord. Réessayez dans quelques instants.',
          );
        },
      });
  }
}
