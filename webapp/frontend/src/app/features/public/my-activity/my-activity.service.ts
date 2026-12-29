import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { map, Observable } from 'rxjs';
import { ActivityResponse, PersonalActivity, toActivity } from './activity.model';

@Injectable({ providedIn: 'root' })
export class MyActivityService {
  private readonly http = inject(HttpClient);
  readonly demo = false;

  // Aucun sélecteur d’appareil. Seul le backend détermine l’adresse IP source.
  getActivity(): Observable<PersonalActivity | null> {
    return this.http
      .get<ActivityResponse | null>('/api/me/activity', {
        timeout: 10000,
        cache: 'no-store',
      })
      .pipe(map(toActivity));
  }
}
