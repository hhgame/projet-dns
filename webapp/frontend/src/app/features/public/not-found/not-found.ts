import { Component } from '@angular/core';
import { PageNotice } from '../../../shared/page-notice/page-notice';

@Component({
  selector: 'app-not-found',
  imports: [PageNotice],
  template: `
    <app-page-notice status="Erreur 404" heading="Page introuvable" icon="search">
      Cette page n’existe pas ou a été déplacée. Vérifiez l’adresse ou revenez à l’accueil.
    </app-page-notice>
  `,
})
export class NotFound {}
