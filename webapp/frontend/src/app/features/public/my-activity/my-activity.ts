import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import { Icon } from '../../../shared/icon/icon';
import { ActivityHistory } from './activity-history';
import { PersonalActivity } from './activity.model';
import { MyActivityService } from './my-activity.service';

@Component({
  selector: 'app-my-activity',
  imports: [ActivityHistory, Icon, RouterLink],
  templateUrl: './my-activity.html',
  styleUrl: './my-activity.css',
})
export class MyActivity implements OnInit {
  private readonly service = inject(MyActivityService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly demo = this.service.demo;
  protected readonly activity = signal<PersonalActivity | null>(null);
  protected readonly loading = signal(false);
  protected readonly failed = signal(false);
  protected readonly updatedAt = signal('');
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  private readonly percent = new Intl.NumberFormat('fr-FR', {
    style: 'percent',
    maximumFractionDigits: 1,
  }).format;

  ngOnInit(): void {
    this.refresh();
  }

  protected blockRate(rate: number | null): string {
    if (rate === null) return '—';
    if (rate > 0 && rate < 0.001) return '< ' + this.percent(0.001);
    if (rate > 0.999 && rate < 1) return '> ' + this.percent(0.999);
    return this.percent(rate);
  }

  protected refresh(): void {
    if (this.loading()) return;
    this.loading.set(true);
    this.failed.set(false);
    this.service
      .getActivity()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (data) => {
          this.activity.set(data);
          this.updatedAt.set(data ? new Date().toLocaleTimeString('fr-FR') : '');
        },
        error: () => {
          this.activity.set(null);
          this.updatedAt.set('');
          this.failed.set(true);
        },
      });
  }
}
