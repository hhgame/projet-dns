import { Component } from '@angular/core';
import { PageNotice } from '../../../shared/page-notice/page-notice';

@Component({
  selector: 'app-stats',
  imports: [PageNotice],
  template: `
    <app-page-notice heading="Statistiques globales" icon="chart">
      Vous pourrez consulter ici le nombre de requêtes DNS autorisées et bloquées sur l’ensemble du
      réseau.
    </app-page-notice>
  `,
})
export class Stats {}
