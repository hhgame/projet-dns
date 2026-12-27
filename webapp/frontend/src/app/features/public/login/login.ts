import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, ElementRef, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, ValidatorFn, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { finalize, map, takeWhile, timer } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import {
  normalizeUsername,
  trimUsername,
  validPassword,
} from '../../../core/auth/login-credentials';
import { Icon } from '../../../shared/icon/icon';

const usernameValidator: ValidatorFn = ({ value }) =>
  normalizeUsername(value) ? null : { username: true };
const passwordValidator: ValidatorFn = ({ value }) =>
  validPassword(value) ? null : { password: true };

function retryDelay(header: string | null): number {
  const value = header?.trim();
  if (!value) return 0;
  // FastAPI envoie un nombre entier de secondes. Un mandataire peut fournir une date HTTP.
  if (/^\d+$/.test(value)) {
    const seconds = Number(value);
    return Number.isSafeInteger(Date.now() + seconds * 1000) ? seconds : 0;
  }
  const date = new Date(value);
  return date.toUTCString() === value && Number.isFinite(date.getTime())
    ? Math.max(0, Math.ceil((date.getTime() - Date.now()) / 1000))
    : 0;
}

@Component({
  selector: 'app-login',
  imports: [ReactiveFormsModule, Icon],
  templateUrl: './login.html',
  styleUrl: './login.css',
})
export class Login {
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private readonly usernameInput =
    viewChild.required<ElementRef<HTMLInputElement>>('usernameInput');
  private readonly passwordInput =
    viewChild.required<ElementRef<HTMLInputElement>>('passwordInput');

  protected readonly form = inject(FormBuilder).nonNullable.group({
    username: ['', [Validators.required, usernameValidator]],
    password: ['', [Validators.required, passwordValidator]],
  });
  protected readonly fields = this.form.controls;
  protected readonly pending = signal(false);
  protected readonly retrySeconds = signal(0);
  protected readonly error = signal('');
  protected readonly revealPassword = signal(false);

  protected submit(): void {
    if (this.pending() || this.retrySeconds()) return;
    this.error.set('');
    this.fields.username.setValue(trimUsername(this.fields.username.value));
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      const input = this.fields.username.invalid ? this.usernameInput() : this.passwordInput();
      input.nativeElement.focus();
      return;
    }

    this.pending.set(true);
    this.revealPassword.set(false);
    const credentials = this.form.getRawValue();
    this.fields.password.reset();
    this.auth
      .login(credentials)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.pending.set(false)),
      )
      .subscribe({
        next: () => void this.router.navigateByUrl('/admin/dashboard', { replaceUrl: true }),
        error: (error: unknown) => {
          const status = error instanceof HttpErrorResponse ? error.status : 0;
          if (status === 401 || status === 403) {
            this.error.set('Identifiant ou mot de passe incorrect.');
          } else if (status === 422) {
            this.error.set(
              'Format de connexion refusé. Vérifiez l’identifiant et le mot de passe.',
            );
          } else if (error instanceof HttpErrorResponse && status === 429) {
            const seconds = retryDelay(error.headers.get('Retry-After'));
            if (seconds) this.waitBeforeRetry(seconds);
            else this.error.set('Trop de tentatives. Patientez avant de réessayer.');
          } else {
            this.error.set('Service de connexion indisponible. Réessayez plus tard.');
          }
          this.passwordInput().nativeElement.focus();
        },
      });
  }

  private waitBeforeRetry(seconds: number): void {
    const deadline = Date.now() + seconds * 1000;
    this.retrySeconds.set(seconds);
    timer(1000, 1000)
      .pipe(
        map(() => Math.max(0, Math.ceil((deadline - Date.now()) / 1000))),
        takeWhile((remaining) => remaining > 0, true),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((remaining) => this.retrySeconds.set(remaining));
  }
}
