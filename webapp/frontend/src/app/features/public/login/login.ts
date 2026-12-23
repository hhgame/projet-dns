import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, ElementRef, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { finalize } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Icon } from '../../../shared/icon/icon';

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
    username: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(64)]],
    password: ['', [Validators.required, Validators.minLength(8), Validators.maxLength(128)]],
  });
  protected readonly fields = this.form.controls;
  protected readonly pending = signal(false);
  protected readonly error = signal('');
  protected readonly revealPassword = signal(false);

  protected submit(): void {
    if (this.pending()) return;
    this.error.set('');
    this.fields.username.setValue(this.fields.username.value.trim());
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
          } else if (status === 429) {
            this.error.set('Trop de tentatives. Patientez avant de réessayer.');
          } else {
            this.error.set('Service de connexion indisponible. Réessayez plus tard.');
          }
          this.passwordInput().nativeElement.focus();
        },
      });
  }
}
