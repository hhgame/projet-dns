import { Component, input } from '@angular/core';
import { LogOrder, LogRow } from './admin-logs.model';

@Component({
  selector: 'app-logs-table',
  templateUrl: './logs-table.html',
  styleUrl: './logs-table.css',
})
export class LogsTable {
  readonly rows = input.required<readonly LogRow[]>();
  readonly order = input.required<LogOrder>();
}
