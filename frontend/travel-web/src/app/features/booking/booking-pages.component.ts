import { DatePipe, LowerCasePipe, TitleCasePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormArray, FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AirportSummary, Booking, BookingStatus, BookingType, DemoFlightSnapshot, DemoHolidayPackageSnapshot, DemoHotelSnapshot, DemoPaymentCard, MockPaymentToken, PaymentSelection } from '../../core/models/api.models';
import { BookingApiService } from '../../core/services/booking-api.service';
import { PaymentApiService } from '../../core/services/payment-api.service';
import { BookingStatusBadgeComponent } from '../../shared/components/booking-status-badge.component';
import { ConfirmationDialogComponent } from '../../shared/components/confirmation-dialog.component';
import { EmptyStateComponent } from '../../shared/components/empty-state.component';
import { ErrorAlertComponent } from '../../shared/components/error-alert.component';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';
import { PricePipe } from '../../shared/pipes/price.pipe';
import { of, switchMap } from 'rxjs';

interface BookingFlightDetails {
  airline_code: string;
  airline_name: string;
  flight_number: string;
  origin: AirportSummary;
  destination: AirportSummary;
  departure_time: string;
  arrival_time: string;
  duration_minutes: number;
  stops: number;
  cabin_class: string;
}

@Component({
  selector: 'travel-booking-pages',
  standalone: true,
  imports: [DatePipe, LowerCasePipe, TitleCasePipe, RouterLink, ReactiveFormsModule, MatDialogModule, BookingStatusBadgeComponent, EmptyStateComponent, ErrorAlertComponent, LoadingSpinnerComponent, PricePipe],
  templateUrl: './booking-pages.component.html',
  styleUrl: './booking-pages.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class BookingPagesComponent {
  private readonly api = inject(BookingApiService);
  private readonly paymentApi = inject(PaymentApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly dialog = inject(MatDialog);
  private readonly destroyRef = inject(DestroyRef);
  private readonly fb = inject(FormBuilder).nonNullable;
  bookingId: string | null = null;
  readonly booking = signal<Booking | null>(null);
  readonly bookings = signal<Booking[]>([]);
  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly demoCards = signal<DemoPaymentCard[]>([]);
  readonly paymentCardsLoading = signal(false);
  readonly paymentCardError = signal('');
  readonly pendingCardControl = this.fb.control('');
  readonly pendingOutcomeControl = this.fb.control<MockPaymentToken>('mock_success_token');
  readonly error = signal('');
  readonly editMode = signal(false);
  readonly fareRulesExpanded = signal(false);
  readonly copyMessage = signal('');
  readonly filterForm = this.fb.group({ status: [''], booking_type: [''] });
  readonly editForm = this.fb.group({
    contact_email: ['', [Validators.email, Validators.maxLength(254)]],
    travellers: this.fb.array<FormGroup>([]),
  });
  private paymentAttempt: { key: string; selection: string } | null = null;
  private paymentAttemptLockedState = false;

  get travellerForms(): FormArray<FormGroup> {
    return this.editForm.controls.travellers;
  }

  bookingFlightSnapshot(line: Booking['items'][number]): BookingFlightDetails | null {
    if (line.item_type !== 'FLIGHT') return null;
    const snapshot = this.bookingItemSnapshot(line);
    const origin = this.airportSnapshot(snapshot['origin']);
    const destination = this.airportSnapshot(snapshot['destination']);
    if (
      origin === null
      || destination === null
      || typeof snapshot['airline_code'] !== 'string'
      || typeof snapshot['airline_name'] !== 'string'
      || typeof snapshot['flight_number'] !== 'string'
      || typeof snapshot['departure_time'] !== 'string'
      || typeof snapshot['arrival_time'] !== 'string'
      || typeof snapshot['duration_minutes'] !== 'number'
      || typeof snapshot['stops'] !== 'number'
      || typeof snapshot['cabin_class'] !== 'string'
    ) return null;
    return {
      airline_code: snapshot['airline_code'],
      airline_name: snapshot['airline_name'],
      flight_number: snapshot['flight_number'],
      origin,
      destination,
      departure_time: snapshot['departure_time'],
      arrival_time: snapshot['arrival_time'],
      duration_minutes: snapshot['duration_minutes'],
      stops: snapshot['stops'],
      cabin_class: snapshot['cabin_class'],
    };
  }

  bookingItemName(line: Booking['items'][number]): string {
    const displayName = line.item_snapshot['display_name'];
    if (typeof displayName === 'string') return displayName;
    const snapshot = this.bookingItemSnapshot(line);
    const name = snapshot['name'];
    if (typeof name === 'string') return name;
    const flight = this.bookingFlightSnapshot(line);
    if (flight) return `${flight.airline_name} · ${flight.flight_number}`;
    return {
      FLIGHT: 'Flight booking',
      HOTEL: 'Hotel booking',
      PACKAGE: 'Holiday package',
    }[line.item_type];
  }

  bookingTitle(item: Booking): string {
    const flight = item.items
      .map((line) => this.bookingFlightSnapshot(line))
      .find((snapshot): snapshot is BookingFlightDetails => snapshot !== null);
    if (flight) return `${flight.origin.city} to ${flight.destination.city}`;
    const firstItem = item.items[0];
    if (firstItem) {
      const snapshot = this.bookingItemSnapshot(firstItem);
      if (firstItem.item_type === 'HOTEL') {
        const city = snapshot['city'];
        if (typeof city === 'string' && city) return `Stay in ${city}`;
      }
      if (firstItem.item_type === 'PACKAGE') {
        const destination = snapshot['destination'];
        if (typeof destination === 'string' && destination) return `Holiday in ${destination}`;
      }
    }
    return ({
      FLIGHT: 'Flight booking',
      HOTEL: 'Hotel booking',
      HOLIDAY: 'Holiday booking',
      COMBINED: 'Combined trip',
    } as const)[item.booking_type];
  }

  bookingSummary(item: Booking): string {
    const dateRange = item.end_date && item.end_date !== item.start_date
      ? `${this.formatDate(item.start_date)} – ${this.formatDate(item.end_date)}`
      : this.formatDate(item.start_date);
    const travellerCounts = new Map<string, number>();
    for (const traveller of item.travellers) {
      const label = traveller.traveller_type.toLowerCase();
      travellerCounts.set(label, (travellerCounts.get(label) ?? 0) + 1);
    }
    const travellers = travellerCounts.size
      ? [...travellerCounts].map(([type, count]) => `${count} ${type[0].toUpperCase()}${type.slice(1)}`).join(', ')
      : 'Traveller details unavailable';
    const cabin = item.items
      .map((line) => this.bookingFlightSnapshot(line)?.cabin_class)
      .find((value): value is string => value !== undefined);
    return [dateRange, travellers, cabin].filter(Boolean).join(' · ');
  }

  paymentStatusLabel(item: Booking): string {
    if (item.status === 'PENDING') {
      return item.payment_amount > 0 ? 'Payment due' : 'Booking pending';
    }
    if (item.status === 'CONFIRMED' || item.status === 'COMPLETED') {
      return item.payment_amount > 0 ? 'Paid by mock payment' : 'Paid with promotional credits';
    }
    return item.status === 'CANCELLED' ? 'Cancelled' : 'Payment not completed';
  }

  durationLabel(minutes: number): string {
    const hours = Math.floor(minutes / 60);
    const remainder = minutes % 60;
    return remainder ? `${hours}h ${remainder}m` : `${hours}h`;
  }

  flightTimeLabel(value: string, timezone: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat('en-GB', {
      hour: '2-digit',
      minute: '2-digit',
      timeZone: timezone,
    }).format(date);
  }

  flightDateLabel(value: string, timezone: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      timeZone: timezone,
    }).format(date);
  }

  toggleFareRules(): void {
    this.fareRulesExpanded.update((expanded) => !expanded);
  }

  printTicket(): void {
    window.print();
  }

  async copyBookingReference(reference: string): Promise<void> {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard access is unavailable.');
      await navigator.clipboard.writeText(reference);
      this.copyMessage.set('Booking reference copied.');
    } catch {
      this.copyMessage.set('Copy is unavailable here. Select the reference and copy it manually.');
    }
  }

  enterEditMode(): void {
    const item = this.booking();
    if (!item || !this.canManageBooking(item)) return;
    this.setEditForm(item);
    this.editMode.set(true);
  }

  exitEditMode(): void {
    const item = this.booking();
    if (item) this.setEditForm(item);
    this.editMode.set(false);
  }

  private formatDate(value: string): string {
    const date = new Date(`${value.slice(0, 10)}T00:00:00Z`);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      timeZone: 'UTC',
    }).format(date);
  }

  private bookingItemSnapshot(line: Booking['items'][number]): Record<string, unknown> {
    const nestedSnapshot = line.item_snapshot['item_snapshot'];
    if (
      typeof nestedSnapshot === 'object'
      && nestedSnapshot !== null
      && !Array.isArray(nestedSnapshot)
    ) return nestedSnapshot as Record<string, unknown>;
    return line.item_snapshot;
  }

  demoPackageSnapshot(
    line: Booking['items'][number],
  ): DemoHolidayPackageSnapshot | null {
    const packageSnapshot = this.demoItemSnapshot(line, 'HOLIDAY');
    if (
      packageSnapshot === null
      || typeof packageSnapshot['name'] !== 'string'
      || typeof packageSnapshot['destination'] !== 'string'
      || typeof packageSnapshot['description'] !== 'string'
      || typeof packageSnapshot['duration_days'] !== 'number'
      || (typeof packageSnapshot['price'] !== 'string' && typeof packageSnapshot['price'] !== 'number')
      || typeof packageSnapshot['currency'] !== 'string'
      || typeof packageSnapshot['rating'] !== 'number'
      || typeof packageSnapshot['package_type'] !== 'string'
      || !Array.isArray(packageSnapshot['included_items'])
      || !packageSnapshot['included_items'].every(
        (item: unknown) => typeof item === 'string',
      )
      || typeof packageSnapshot['available_from'] !== 'string'
      || typeof packageSnapshot['available_to'] !== 'string'
      || typeof packageSnapshot['start_date'] !== 'string'
      || typeof packageSnapshot['end_date'] !== 'string'
    ) {
      return null;
    }
    return {
      type: 'HOLIDAY',
      id: String(packageSnapshot['id']),
      name: String(packageSnapshot['name']),
      destination: String(packageSnapshot['destination']),
      description: String(packageSnapshot['description']),
      duration_days: Number(packageSnapshot['duration_days']),
      price: String(packageSnapshot['price']),
      currency: String(packageSnapshot['currency']),
      rating: Number(packageSnapshot['rating']),
      package_type: String(packageSnapshot['package_type']),
      included_items: packageSnapshot['included_items'].map((item: unknown) => String(item)),
      available_from: String(packageSnapshot['available_from']),
      available_to: String(packageSnapshot['available_to']),
      start_date: String(packageSnapshot['start_date']),
      end_date: String(packageSnapshot['end_date']),
      is_demo: true,
    };
  }

  demoFlightSnapshot(line: Booking['items'][number]): DemoFlightSnapshot | null {
    const snapshot = this.demoItemSnapshot(line, 'FLIGHT');
    if (
      snapshot === null
      || typeof snapshot['flight_number'] !== 'string'
      || typeof snapshot['airline_code'] !== 'string'
      || typeof snapshot['airline_name'] !== 'string'
      || typeof snapshot['departure_time'] !== 'string'
      || typeof snapshot['arrival_time'] !== 'string'
      || typeof snapshot['duration_minutes'] !== 'number'
      || typeof snapshot['stops'] !== 'number'
      || typeof snapshot['cabin_class'] !== 'string'
      || (typeof snapshot['price'] !== 'number' && typeof snapshot['price'] !== 'string')
      || typeof snapshot['currency'] !== 'string'
    ) {
      return null;
    }
    const origin = this.airportSnapshot(snapshot['origin']);
    const destination = this.airportSnapshot(snapshot['destination']);
    if (origin === null || destination === null) return null;
    return {
      type: 'FLIGHT',
      id: String(snapshot['id']),
      is_demo: true,
      flight_number: snapshot['flight_number'],
      airline_code: snapshot['airline_code'],
      airline_name: snapshot['airline_name'],
      origin,
      destination,
      departure_time: snapshot['departure_time'],
      arrival_time: snapshot['arrival_time'],
      duration_minutes: snapshot['duration_minutes'],
      stops: snapshot['stops'],
      cabin_class: snapshot['cabin_class'],
      price: snapshot['price'],
      currency: snapshot['currency'],
    };
  }

  demoHotelSnapshot(line: Booking['items'][number]): DemoHotelSnapshot | null {
    const snapshot = this.demoItemSnapshot(line, 'HOTEL');
    if (
      snapshot === null
      || typeof snapshot['name'] !== 'string'
      || typeof snapshot['city'] !== 'string'
      || (typeof snapshot['country'] !== 'string' && snapshot['country'] !== null)
      || typeof snapshot['address'] !== 'string'
      || typeof snapshot['description'] !== 'string'
      || !Array.isArray(snapshot['amenities'])
      || !snapshot['amenities'].every((amenity: unknown) => typeof amenity === 'string')
      || (typeof snapshot['lowest_nightly_price'] !== 'number' && typeof snapshot['lowest_nightly_price'] !== 'string')
      || typeof snapshot['currency'] !== 'string'
      || typeof snapshot['check_in'] !== 'string'
      || typeof snapshot['check_out'] !== 'string'
    ) {
      return null;
    }
    return {
      type: 'HOTEL',
      id: String(snapshot['id']),
      is_demo: true,
      name: snapshot['name'],
      city: snapshot['city'],
      country: snapshot['country'],
      address: snapshot['address'],
      description: snapshot['description'],
      amenities: snapshot['amenities'].map((amenity: unknown) => String(amenity)),
      lowest_nightly_price: snapshot['lowest_nightly_price'],
      currency: snapshot['currency'],
      check_in: snapshot['check_in'],
      check_out: snapshot['check_out'],
    };
  }

  isAiDemoItem(line: Booking['items'][number]): boolean {
    return this.demoFlightSnapshot(line) !== null
      || this.demoHotelSnapshot(line) !== null
      || this.demoPackageSnapshot(line) !== null;
  }

  private demoItemSnapshot(
    line: Booking['items'][number],
    expectedType: 'FLIGHT' | 'HOTEL' | 'HOLIDAY',
  ): Record<string, unknown> | null {
    const nestedSnapshot = line.item_snapshot['item_snapshot'];
    const expectedItemType = {
      FLIGHT: 'FLIGHT',
      HOTEL: 'HOTEL',
      PACKAGE: 'HOLIDAY',
    }[line.item_type];
    if (
      expectedItemType !== expectedType
      || typeof nestedSnapshot !== 'object'
      || nestedSnapshot === null
      || Array.isArray(nestedSnapshot)
    ) {
      return null;
    }
    const snapshot = nestedSnapshot as Record<string, unknown>;
    return snapshot['type'] === expectedType
      && snapshot['is_demo'] === true
      && typeof snapshot['id'] === 'string'
      && snapshot['id'].startsWith('ai_')
      ? snapshot
      : null;
  }

  private airportSnapshot(value: unknown): AirportSummary | null {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      return null;
    }
    const airport = value as Record<string, unknown>;
    if (
      typeof airport['code'] !== 'string'
      || typeof airport['name'] !== 'string'
      || typeof airport['city'] !== 'string'
      || typeof airport['country'] !== 'string'
      || typeof airport['timezone'] !== 'string'
    ) {
      return null;
    }
    return {
      code: airport['code'],
      name: airport['name'],
      city: airport['city'],
      country: airport['country'],
      timezone: airport['timezone'],
    };
  }

  constructor() {
    this.route.paramMap.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => {
      this.bookingId = params.get('id');
      this.booking.set(null);
      this.error.set('');
      this.loading.set(true);
      this.editMode.set(false);
      this.fareRulesExpanded.set(false);
      this.copyMessage.set('');
      if (this.bookingId) this.loadDetail(this.bookingId);
      else this.loadBookings();
    });
  }

  loadBookings(): void {
    this.loading.set(true);
    const { status, booking_type } = this.filterForm.getRawValue();
    this.api.list({ page: 1, page_size: 50, status: status as BookingStatus | undefined, booking_type: booking_type as BookingType | undefined })
      .pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (page) => { this.bookings.set(page.items); this.loading.set(false); this.error.set(''); },
        error: () => { this.loading.set(false); this.error.set('Bookings could not be loaded.'); },
      });
  }

  canManageBooking(item: Booking): boolean {
    return item.status === 'CONFIRMED'
      && item.start_date >= this.today()
      && new Date(item.cancellation_deadline).getTime() > Date.now();
  }

  canManagePendingPayment(item: Booking): boolean {
    return item.status === 'PENDING'
      && item.payment_amount > 0
      && item.start_date >= this.today();
  }

  canCancelPendingBooking(item: Booking): boolean {
    return item.status === 'PENDING' && item.start_date >= this.today();
  }

  paymentAttemptLocked(): boolean {
    return this.paymentAttemptLockedState;
  }

  retryPayment(item: Booking): void {
    if (!this.canManagePendingPayment(item) || !this.pendingCardControl.value) return;
    const selection: PaymentSelection = {
      method: item.promotional_credit_amount > 0 ? 'COMBINED' : 'MOCK_CARD',
      demo_card_id: this.pendingCardControl.value,
      mock_payment_token: this.pendingOutcomeControl.value,
      promotional_credit_amount: item.promotional_credit_amount,
    };
    const selectionFingerprint = JSON.stringify(selection);
    if (this.paymentAttempt?.selection !== selectionFingerprint) {
      this.paymentAttempt = { key: crypto.randomUUID(), selection: selectionFingerprint };
      this.paymentAttemptLockedState = false;
    }
    this.saving.set(true);
    this.error.set('');
    this.api.retryPayment(item.id, selection, this.paymentAttempt.key)
      .pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (updated) => {
          this.booking.set(updated);
          this.saving.set(false);
          this.error.set('');
          this.paymentAttempt = null;
          this.paymentAttemptLockedState = false;
        },
        error: (failure: { status?: number }) => {
          this.saving.set(false);
          if (failure.status !== undefined && failure.status >= 400 && failure.status < 500) {
            this.paymentAttempt = null;
            this.paymentAttemptLockedState = false;
            this.error.set(failure.status === 402
              ? 'Payment was declined. Choose another demo payment outcome and try again.'
              : 'Payment could not be completed. Check the selection and try again.');
          } else {
            this.paymentAttemptLockedState = true;
            this.error.set('Payment could not be confirmed. Retry with the same selection or cancel the booking.');
          }
        },
      });
  }

  saveBookingDetails(): void {
    const id = this.bookingId;
    const booking = this.booking();
    if (!id || !booking || !this.canManageBooking(booking) || this.editForm.invalid) return;
    this.saving.set(true);
    const travellers = this.travellerForms.getRawValue().map((value, index) => ({
      first_name: String(value['first_name']).trim(),
      last_name: String(value['last_name']).trim(),
      date_of_birth: String(value['date_of_birth'] || '') || null,
      nationality: String(value['nationality'] || '').trim() || null,
      traveller_type: booking.travellers[index].traveller_type,
    }));
    this.api.update(id, {
      contact_email: this.editForm.controls.contact_email.value.trim() || null,
      travellers,
    })
      .pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (value) => {
        this.booking.set(value);
        this.setEditForm(value);
        this.editMode.set(false);
        this.saving.set(false);
      },
        error: () => { this.saving.set(false); this.error.set('Booking details could not be updated. The trip may have started or its update window may have closed.'); },
      });
  }

  cancel(item: Booking): void {
    const message = item.status === 'PENDING'
      ? 'This booking has not been paid. Cancelling it will release any held inventory.'
      : 'Cancellation is subject to the deadline and refund rules shown above.';
    this.dialog.open(ConfirmationDialogComponent, { data: { title: 'Cancel this booking?', message, confirmLabel: 'Cancel booking' } })
      .afterClosed().pipe(takeUntilDestroyed(this.destroyRef)).subscribe((confirmed: boolean) => {
        if (!confirmed) return;
        this.error.set('');
        this.api.cancel(item.id, 'Cancelled by traveller', crypto.randomUUID()).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
          next: () => {
            if (this.bookingId) this.loadDetail(this.bookingId);
          },
          error: (failure: { status?: number }) => this.error.set(
            failure.status === 409
              ? 'This booking can no longer be cancelled because its status, travel date, or cancellation deadline does not allow it.'
              : 'Cancellation could not be completed because a booking service is temporarily unavailable. Please retry.',
          ),
        });
      });
  }

  private loadDetail(id: string): void {
    this.api.get(id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (item) => {
        this.booking.set(item);
        this.setEditForm(item);
        this.loading.set(false);
        if (this.canManagePendingPayment(item)) this.loadPendingPaymentCards();
      },
      error: () => { this.error.set('Booking details could not be loaded.'); this.loading.set(false); },
    });
  }

  private loadPendingPaymentCards(): void {
    this.paymentCardsLoading.set(true);
    this.paymentCardError.set('');
    this.paymentApi.cards().pipe(
      switchMap((cards) => cards.length ? of(cards) : this.paymentApi.provisionDemoCards()),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (cards) => {
        this.demoCards.set(cards);
        this.pendingCardControl.setValue(cards[0]?.id ?? '');
        this.paymentCardsLoading.set(false);
      },
      error: () => {
        this.paymentCardError.set('Refresh the page to retry.');
        this.paymentCardsLoading.set(false);
      },
    });
  }

  private setEditForm(item: Booking): void {
    this.editForm.controls.contact_email.setValue(item.contact_email ?? '');
    this.travellerForms.clear();
    for (const traveller of item.travellers) {
      this.travellerForms.push(this.fb.group({
        first_name: [traveller.first_name, [Validators.required, Validators.maxLength(100)]],
        last_name: [traveller.last_name, [Validators.required, Validators.maxLength(100)]],
        date_of_birth: [traveller.date_of_birth ?? ''],
        nationality: [traveller.nationality ?? '', Validators.maxLength(80)],
      }));
    }
  }

  private today(): string {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  }
}
