import { Component, input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Icon, IconName } from '../icon/icon';

@Component({
  selector: 'app-page-notice',
  imports: [Icon, RouterLink],
  template: `
    <h1>{{ heading() }}</h1>
    <section class="surface">
      <app-icon [name]="icon()" />
      <div>
        <h2>{{ status() }}</h2>
        <p><ng-content /></p>
      </div>
    </section>
    <a routerLink="/" class="action"><app-icon name="back" />Retour à l’accueil</a>
  `,
  styles: `
    section {
      display: flex;
      align-items: flex-start;
      gap: 1.125rem;
      padding: clamp(1.25rem, 3vw, 2rem);
      margin-block: 1.5rem 1rem;
    }
    section app-icon {
      box-sizing: content-box;
      padding: 0.625rem;
      border-radius: 0.75rem;
      background: var(--section);
      color: var(--accent);
      font-size: 1.375rem;
    }
    p {
      max-width: 64ch;
      margin-top: 0.375rem;
      color: var(--muted);
      text-wrap: pretty;
    }
    @media (max-width: 30rem) {
      section {
        flex-direction: column;
        gap: 0.875rem;
      }
    }
  `,
})
export class PageNotice {
  readonly heading = input.required<string>();
  readonly icon = input.required<IconName>();
  readonly status = input('Page en préparation');
}
