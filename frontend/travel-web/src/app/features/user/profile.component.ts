import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { UserApiService } from '../../core/services/user-api.service';
import { ErrorAlertComponent } from '../../shared/components/error-alert.component';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';

@Component({
  selector: 'travel-profile', standalone: true,
  imports: [ReactiveFormsModule, ErrorAlertComponent, LoadingSpinnerComponent],
  templateUrl: './profile.component.html', styleUrl: './profile.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ProfileComponent {
  private readonly api = inject(UserApiService);
  private readonly fb = inject(FormBuilder).nonNullable;
  private readonly destroyRef = inject(DestroyRef);
  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly form = this.fb.group({
    preferred_currency: ['GBP', [Validators.required, Validators.minLength(3), Validators.maxLength(3), Validators.pattern(/^[A-Za-z]{3}$/)]],
    preferred_language: ['en-GB', [Validators.required, Validators.minLength(2), Validators.maxLength(35)]],
    notification_opt_in: [false],
  });

  constructor() {
    this.api.profile().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (profile) => { this.form.patchValue(profile); this.loading.set(false); },
      error: () => { this.error.set('Could not load your profile.'); this.loading.set(false); },
    });
  }

  save(): void {
    if (this.form.invalid) { this.form.markAllAsTouched(); return; }
    this.saving.set(true); this.error.set(''); this.notice.set('');
    const value = this.form.getRawValue();
    this.api.updateProfile({
      preferred_currency: value.preferred_currency.toUpperCase(),
      preferred_language: value.preferred_language,
      notification_opt_in: value.notification_opt_in,
    }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (profile) => { this.form.patchValue(profile); this.notice.set('Your preferences were saved.'); this.saving.set(false); },
      error: () => { this.error.set('Your preferences could not be saved.'); this.saving.set(false); },
    });
  }
}
