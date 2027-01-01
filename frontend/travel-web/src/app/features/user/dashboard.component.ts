import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AuthService } from '../../core/auth/auth.service';
import { Booking } from '../../core/models/api.models';
import { BookingApiService } from '../../core/services/booking-api.service';
import { UserApiService } from '../../core/services/user-api.service';
import { ErrorAlertComponent } from '../../shared/components/error-alert.component';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';
import { BookingStatusBadgeComponent } from '../../shared/components/booking-status-badge.component';
import { PricePipe } from '../../shared/pipes/price.pipe';

@Component({
  selector: 'travel-dashboard', standalone: true,
  imports: [DatePipe, RouterLink, ErrorAlertComponent, LoadingSpinnerComponent, BookingStatusBadgeComponent, PricePipe],
  templateUrl: './dashboard.component.html', styleUrl: './dashboard.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DashboardComponent {
  readonly auth = inject(AuthService);
  private readonly userApi = inject(UserApiService);
  private readonly bookingApi = inject(BookingApiService);
  private readonly destroyRef = inject(DestroyRef);
  readonly profileCurrency = signal('GBP');
  readonly bookings = signal<Booking[]>([]);
  readonly loading = signal(true);
  readonly error = signal('');

  constructor() {
    this.userApi.profile().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (profile) => this.profileCurrency.set(profile.preferred_currency),
      error: () => this.error.set('Your profile could not be loaded.'),
    });
    this.bookingApi.list({ page: 1, page_size: 4 }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (page) => { this.bookings.set(page.items); this.loading.set(false); },
      error: () => { this.loading.set(false); this.error.set('Your bookings could not be loaded.'); },
    });
  }
}
