import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import { Icon } from '../../../shared/icon/icon';
import { trafficRate } from '../../../shared/traffic-rate';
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
  protected readonly percent = trafficRate;

  ngOnInit(): void {
    this.refresh();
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
