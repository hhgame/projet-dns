import { Component } from '@angular/core';
import { PageNotice } from '../../../shared/page-notice/page-notice';

@Component({
  selector: 'app-my-activity',
  imports: [PageNotice],
  template: `
    <app-page-notice heading="Mon activité" icon="pulse">
      Vous retrouverez ici les requêtes DNS associées à votre adresse IP et vos statistiques
      personnelles.
    </app-page-notice>
  `,
})
export class MyActivity {}
