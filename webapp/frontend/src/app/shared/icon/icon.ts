import { Component, input } from '@angular/core';

const paths = {
  upload: 'M12 15V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  magnify: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  plus: 'M12 5v14M5 12h14',
  edit: 'M14 5l5 5M4 20l5-1L21 7a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15z',
  trash: 'M3 6h18M9 6V3h6v3m-10 0 1 13a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-13M10 10v7m4-7v7',
  local: 'M5 4h14l3 11v4a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1v-4zM2 14h20M6 17h1m3 0h1',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  sort: 'M5 4v16m-3-3 3 3 3-3M10 5h11M10 10h8M10 15h5',
  reset: 'M3 4v6h6M3 10a9 9 0 1 1 2 8',
  refresh: 'M20 5v5h-5M4 19v-5h5M4 9a8.3 8.3 0 0 1 16 1M20 15a8.3 8.3 0 0 1-16-1',
  allowed: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M7.5 12l3 3 6-6',
  blocked: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M5 5l14 14',
  percent: 'M5 19 19 5M10 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0M20 17a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  lock: 'M6 10h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2ZM7 10V7a5 5 0 0 1 10 0v3m-5 5v2',
  logout: 'M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5m5-15 6 6-6 6m6-6H9',
  eye: 'M2 12q10-15 20 0-10 15-20 0Zm13 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  eyeOff: 'M3 3l18 18M6 6.5Q3 9 2 12q7 11 15 5.5M10 5q7-2 12 7l-2 3M9 10a3 3 0 0 0 5 4',
  home: 'M3 10.5q0-1 .8-1.6l7-5.7q1.2-1 2.4 0l7 5.7q.8.6.8 1.6V19a2 2 0 0 1-2 2h-4v-6a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v6H5a2 2 0 0 1-2-2Z',
  globe:
    'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2c5.5 5.5 5.5 14.5 0 20-5.5-5.5-5.5-14.5 0-20Z',
  chart: 'M3 20.5h18 M5 16v-5m7 5V3.5M19 16V8',
  pulse: 'M2 12h4.5q.8 0 1-.8l2.2-7.5q.2-.8.5 0l3.9 16.6q.2.8.5 0l2.2-7.5q.2-.8 1-.8H22',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  back: 'M20 12H4m7 7-7-7 7-7',
  moon: 'M20.9 13A9 9 0 0 1 11 3a9 9 0 1 0 9.9 10Z',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 11v5m0-9v.2',
  close: 'M6 6l12 12M6 18 18 6',
  dashboard: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  lists: 'M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2',
  exceptions: 'm3 5 9-3 9 3v6q0 7-9 11-9-4-9-11z M8 12l3 3 5-6',
  groups:
    'M14 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M3 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2 M17 4a4 4 0 0 1 0 8m2 3a4 4 0 0 1 3 4v2',
  clients: 'M2 4h20v13H2zM12 17v4m-5 0h10',
  logs: 'M5 2h10l4 4v16H5zM9 10h6m-6 4h6m-6 4h3',
  search: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0m-2 6 6 6M7 10h6',
};

export type IconName = keyof typeof paths;

@Component({
  selector: 'app-icon',
  host: { 'aria-hidden': 'true' },
  template: `
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.85"
      stroke-linecap="round"
      stroke-linejoin="round"
      focusable="false"
    >
      <path [attr.d]="paths[name()]" />
    </svg>
  `,
  styles: `
    :host {
      display: inline-flex;
      flex: none;
      width: 1em;
      height: 1em;
    }
    svg {
      width: 100%;
      height: 100%;
    }
  `,
})
export class Icon {
  readonly name = input.required<IconName>();
  protected readonly paths = paths;
}
