import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

// Utilisé par canMatch avant le chargement, puis par canActivateChild entre rubriques.
export function requireAdmin() {
  return inject(AuthService).hasAdminAccess() || inject(Router).parseUrl('/login');
}

export const guestOnly: CanActivateFn = () =>
  !inject(AuthService).hasAdminAccess() || inject(Router).parseUrl('/admin/dashboard');
