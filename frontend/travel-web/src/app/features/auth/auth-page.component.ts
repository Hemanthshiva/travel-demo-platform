import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AuthService } from '../../core/auth/auth.service';
import { ApiErrorBody } from '../../core/models/api.models';

@Component({
  selector: 'travel-auth-page',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './auth-page.component.html',
  styleUrl: './auth-page.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AuthPageComponent {
  private readonly fb = inject(FormBuilder).nonNullable;
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  readonly registering = this.route.snapshot.data['mode'] === 'register';
  readonly submitting = signal(false);
  readonly error = signal('');
  readonly form = this.fb.group({
    first_name: ['', this.registering ? [Validators.required, Validators.maxLength(100)] : []],
    last_name: ['', this.registering ? [Validators.required, Validators.maxLength(100)] : []],
    email: ['', [Validators.required, Validators.email, Validators.maxLength(254)]],
    password: ['', [Validators.required, Validators.minLength(this.registering ? 12 : 1), Validators.maxLength(128)]],
  });

  submit(): void {
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.error.set('');
    this.submitting.set(true);
    const values = this.form.getRawValue();
    const request = this.registering
      ? this.auth.register({
          first_name: values.first_name.trim(), last_name: values.last_name.trim(),
          email: values.email.trim(), password: values.password,
        })
      : this.auth.login({ email: values.email.trim(), password: values.password });

    request.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => {
        this.submitting.set(false);
        void this.navigateAfterAuthentication();
      },
      error: (failure: unknown) => {
        this.submitting.set(false);
        this.error.set(this.readError(failure));
      },
    });
  }

  private async navigateAfterAuthentication(): Promise<void> {
    const returnUrl = this.route.snapshot.queryParamMap.get('returnUrl');
    const destination = returnUrl?.startsWith('/') && !returnUrl.startsWith('//')
      ? returnUrl
      : '/dashboard';

    try {
      const navigated = await this.router.navigateByUrl(destination);
      if (navigated) return;
      if (destination !== '/dashboard' && await this.router.navigateByUrl('/dashboard')) return;
      this.error.set('You are signed in, but your dashboard could not be opened.');
    } catch {
      this.error.set('You are signed in, but your dashboard could not be opened.');
    }
  }

  private readError(error: unknown): string {
    if (typeof error === 'object' && error !== null && 'error' in error) {
      const body = (error as { error?: ApiErrorBody }).error;
      return body?.error?.message ?? (typeof body?.detail === 'object' ? body.detail?.message : body?.detail) ?? 'Please check your details and try again.';
    }
    return 'Please check your details and try again.';
  }
}
