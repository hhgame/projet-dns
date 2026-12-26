import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import { Icon } from '../../../shared/icon/icon';
import { PublicStats } from './public-stats.model';
import { PublicStatsService } from './public-stats.service';

@Component({
  selector: 'app-stats',
  imports: [Icon, RouterLink],
  templateUrl: './stats.html',
  styleUrl: './stats.css',
})
export class Stats implements OnInit {
  private readonly service = inject(PublicStatsService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly demo = this.service.demo;
  protected readonly stats = signal<PublicStats | null>(null);
  protected readonly updatedAt = signal('');
  protected readonly loading = signal(false);
  protected readonly failed = signal(false);
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  private readonly formatPercent = new Intl.NumberFormat('fr-FR', {
    style: 'percent',
    maximumFractionDigits: 1,
  }).format;

  ngOnInit(): void {
    this.refresh();
  }

  protected percent(rate: number): string {
    if (rate > 0 && rate < 0.001) return '< ' + this.formatPercent(0.001);
    if (rate > 0.999 && rate < 1) return '> ' + this.formatPercent(0.999);
    return this.formatPercent(rate);
  }

  protected refresh(): void {
    if (this.loading()) return;
    this.loading.set(true);
    this.failed.set(false);
    this.service
      .getStats()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (data) => {
          this.stats.set(data);
          this.updatedAt.set(data ? new Date().toLocaleTimeString('fr-FR') : '');
        },
        error: () => this.failed.set(true),
      });
  }
}
