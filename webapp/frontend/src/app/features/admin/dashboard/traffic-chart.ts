import { Component, computed, input, linkedSignal } from '@angular/core';
import { TrafficPoint } from './admin-stats.model';

@Component({
  selector: 'app-traffic-chart',
  templateUrl: './traffic-chart.html',
  styleUrl: './traffic-chart.css',
})
export class TrafficChart {
  readonly points = input.required<readonly TrafficPoint[]>();
  protected readonly selected = linkedSignal<readonly TrafficPoint[], number | null>({
    source: this.points,
    computation: () => null,
  });
  protected readonly time = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' })
    .format;
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  private readonly axisNumber = new Intl.NumberFormat('fr-FR', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format;

  protected readonly chart = computed(() => {
    const points = this.points();
    const max = points.reduce((m, p) => Math.max(m, p.allowed, p.blocked), 0);
    if (!max) return null;
    const step = Math.max(1, Math.ceil(max / 4));
    const scale = 10 ** Math.floor(Math.log10(step));
    const tick = Math.ceil(step / scale) * scale;
    const x = (index: number) => (points.length === 1 ? 50 : (100 * index) / (points.length - 1));
    const y = (n: number) => 100 - (100 * n) / (4 * tick);
    const series = (key: 'allowed' | 'blocked') =>
      points.map((p, i) => x(i) + ',' + y(p[key])).join(' ');
    const last = points.length - 1;
    const intervals = Math.min(last, 4);
    const labels = Array.from({ length: intervals + 1 }, (_, i) => {
      const index = intervals ? Math.round((i * last) / intervals) : 0;
      return { x: x(index), time: this.time(Date.parse(points[index].timestamp)) };
    });
    return {
      ticks: [4, 3, 2, 1, 0].map((i) => this.axisNumber(i * tick)),
      labels,
      allowed: series('allowed'),
      blocked: series('blocked'),
      x,
      y,
    };
  });

  protected readonly detail = computed(() => {
    const index = this.selected();
    const graph = this.chart();
    if (index === null || !graph) return null;
    const point = this.points()[index];
    const start = Date.parse(point.timestamp);
    const interval = this.time(start) + ' – ' + this.time(start + 3600000);
    const allowed = this.count(point.allowed);
    const blocked = this.count(point.blocked);
    return {
      interval,
      allowed,
      blocked,
      x: graph.x(index),
      label: `${interval}, ${allowed} autorisées, ${blocked} bloquées`,
    };
  });

  protected inspect(event: PointerEvent): void {
    const width = (event.currentTarget as HTMLElement).clientWidth;
    const ratio = Math.min(1, Math.max(0, event.offsetX / width));
    this.selected.set(Math.round(ratio * (this.points().length - 1)));
  }
}
