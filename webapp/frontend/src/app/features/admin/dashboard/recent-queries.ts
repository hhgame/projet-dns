import { Component, input } from '@angular/core';
import { RecentQuery } from './admin-stats.model';

@Component({
  selector: 'app-recent-queries',
  templateUrl: './recent-queries.html',
  styleUrl: './recent-queries.css',
})
export class RecentQueries {
  readonly queries = input.required<readonly RecentQuery[]>();
  protected readonly date = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short' }).format;
  protected readonly time = new Intl.DateTimeFormat('fr-FR', { timeStyle: 'medium' }).format;
  protected readonly parse = Date.parse;
}
