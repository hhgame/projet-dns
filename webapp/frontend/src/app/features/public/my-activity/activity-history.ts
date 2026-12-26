import {
  Component,
  computed,
  ElementRef,
  input,
  linkedSignal,
  signal,
  viewChild,
} from '@angular/core';
import { Icon } from '../../../shared/icon/icon';
import { DnsQuery } from './activity.model';

@Component({
  selector: 'app-activity-history',
  imports: [Icon],
  templateUrl: './activity-history.html',
  styleUrl: './activity-history.css',
})
export class ActivityHistory {
  private readonly search = viewChild.required<ElementRef<HTMLInputElement>>('search');
  readonly queries = input.required<readonly DnsQuery[]>();
  protected readonly domain = signal('');
  protected readonly decision = signal('');
  protected readonly pageSize = 10;
  protected readonly date = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short' }).format;
  protected readonly time = new Intl.DateTimeFormat('fr-FR', { timeStyle: 'medium' }).format;

  protected readonly filtered = computed(() => {
    const term = this.domain().trim().toLowerCase();
    const action = this.decision();
    return this.queries().filter(
      (query) =>
        (!action || query.decision === action) && query.domain.toLowerCase().includes(term),
    );
  });

  // Un changement de filtre ou de données ramène la lecture à la première page.
  protected readonly page = linkedSignal({ source: this.filtered, computation: () => 1 });
  protected readonly pages = computed(() => Math.ceil(this.filtered().length / this.pageSize));
  protected readonly start = computed(() => (this.page() - 1) * this.pageSize);
  protected readonly rows = computed(() =>
    this.filtered().slice(this.start(), this.start() + this.pageSize),
  );

  protected clearFilters(): void {
    this.domain.set('');
    this.decision.set('');
    this.search().nativeElement.focus();
  }
}
