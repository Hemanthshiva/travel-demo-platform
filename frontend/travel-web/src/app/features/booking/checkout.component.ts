import { DatePipe, LowerCasePipe, TitleCasePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormArray, FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { of, switchMap } from 'rxjs';
import { Booking, BookingQuote, BookingQuoteLine, CreateBookingRequest, DemoPaymentCard, JsonRecord, MockPaymentToken, PaymentQuote, PromotionalCredit, TravellerInput } from '../../core/models/api.models';
import { AuthService } from '../../core/auth/auth.service';
import { BookingApiService } from '../../core/services/booking-api.service';
import { BookingFlowService } from '../../core/services/booking-flow.service';
import { PaymentApiService } from '../../core/services/payment-api.service';
import { ErrorAlertComponent } from '../../shared/components/error-alert.component';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';
import { PricePipe } from '../../shared/pipes/price.pipe';

interface ConfirmationAirport {
  code: string;
  city: string;
  name: string;
  timezone?: string;
}

interface ConfirmationFlight {
  flightNumber: string;
  airlineName: string;
  origin: ConfirmationAirport;
  destination: ConfirmationAirport;
  departureTime: string;
  arrivalTime: string;
  durationMinutes: number;
  stops: number;
  cabinClass: string;
}

@Component({
  selector: 'travel-checkout',
  standalone: true,
  imports: [DatePipe, LowerCasePipe, TitleCasePipe, ReactiveFormsModule, RouterLink, ErrorAlertComponent, LoadingSpinnerComponent, PricePipe],
  templateUrl: './checkout.component.html',
  styleUrl: './checkout.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class CheckoutComponent {
  private readonly fb = inject(FormBuilder).nonNullable;
  private readonly flow = inject(BookingFlowService);
  private readonly bookingApi = inject(BookingApiService);
  private readonly paymentApi = inject(PaymentApiService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  readonly draft = this.flow.draft;
  readonly quote = signal<BookingQuote | null>(null);
  readonly paymentQuote = signal<PaymentQuote | null>(null);
  readonly credits = signal<PromotionalCredit[]>([]);
  readonly cards = signal<DemoPaymentCard[]>([]);
  readonly cardLoadError = signal('');
  readonly demoNoticeVisible = signal(true);
  readonly rulesExpanded = signal(false);
  readonly copyMessage = signal('');
  readonly success = signal<Booking | null>(null);
  readonly busy = signal(false);
  readonly loading = signal(false);
  readonly error = signal('');
  readonly form = this.fb.group({
    travellers: new FormArray<FormGroup>([]),
    contact_email: [this.auth.user()?.email ?? '', [Validators.required, Validators.email, Validators.maxLength(254)]],
  });
  readonly creditControl = this.fb.control(0, [Validators.min(0)]);
  readonly cardControl = this.fb.control('');
  readonly tokenControl = this.fb.control<MockPaymentToken>('mock_success_token');
  private lastAttemptFingerprint = '';
  private lastAttemptKey: ReturnType<typeof crypto.randomUUID> = crypto.randomUUID();

  constructor() {
    const draft = this.draft();
    if (!draft) return;
    for (let i = 0; i < Math.max(1, draft.traveller_count); i++) this.addTraveller();
    this.paymentApi.credits().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({ next: (values) => this.credits.set(values), error: () => this.credits.set([]) });
    this.paymentApi.cards().pipe(
      switchMap((values) => values.length ? of(values) : this.paymentApi.provisionDemoCards()),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (values) => {
        this.cards.set(values);
        this.cardControl.setValue(values[0]?.id ?? '');
      },
      error: () => this.cardLoadError.set('Demo cards could not be loaded or set up. Refresh the page and try again.'),
    });
  }

  get travellers(): FormArray<FormGroup> { return this.form.controls.travellers; }

  isAiDemoItem(item: BookingQuoteLine): boolean {
    const snapshot = item.item_snapshot;
    const expectedType = {
      FLIGHT: 'FLIGHT',
      HOTEL: 'HOTEL',
      PACKAGE: 'HOLIDAY',
    }[item.item_type];
    return snapshot['type'] === expectedType
      && snapshot['is_demo'] === true
      && typeof snapshot['id'] === 'string'
      && snapshot['id'].startsWith('ai_');
  }

  aiDemoItemLabel(item: BookingQuoteLine): string {
    return {
      FLIGHT: 'Flight',
      HOTEL: 'Hotel',
      PACKAGE: 'Package',
    }[item.item_type];
  }

  bookingTypeLabel(): string {
    const type = this.draft()?.booking_type;
    return ({
      FLIGHT: 'Flight itinerary',
      HOTEL: 'Hotel stay',
      HOLIDAY: 'Holiday package',
      COMBINED: 'Flights + hotel',
    } as const)[type ?? 'FLIGHT'];
  }

  searchRoute(): string {
    const type = this.draft()?.booking_type;
    return ({
      FLIGHT: '/search/flights',
      HOTEL: '/search/hotels',
      HOLIDAY: '/search/holidays',
      COMBINED: '/search/combined',
    } as const)[type ?? 'FLIGHT'];
  }

  fillDemoTraveller(): void {
    const primaryTraveller = this.travellers.at(0);
    if (!primaryTraveller) return;
    primaryTraveller.patchValue({
      first_name: 'Alex',
      last_name: 'Mercer',
      date_of_birth: '1990-01-01',
      traveller_type: 'ADULT',
    });
    this.form.controls.contact_email.setValue('alex.mercer@example.test');
  }

  cardBrandLabel(brand: DemoPaymentCard['brand']): string {
    return {
      VISA: 'Visa',
      MASTERCARD: 'Mastercard',
      AMEX: 'American Express',
    }[brand];
  }

  selectedDemoCard(): DemoPaymentCard | null {
    return this.cards().find((card) => card.id === this.cardControl.value) ?? null;
  }

  isAiDemoBooking(booking: Booking): boolean {
    return booking.items.some((item) => this.isAiDemoBookingItem(item));
  }

  isAiDemoBookingItem(item: Booking['items'][number]): boolean {
    return this.isAiDemoBookingItemSnapshot(item);
  }

  aiDemoBookingLabel(booking: Booking): string {
    const demoItem = booking.items.find((item) => this.isAiDemoBookingItem(item));
    if (!demoItem) return 'Booking';
    return {
      FLIGHT: 'Flight',
      HOTEL: 'Hotel',
      PACKAGE: 'Package',
    }[demoItem.item_type];
  }

  confirmationFlight(item: Booking['items'][number]): ConfirmationFlight | null {
    if (item.item_type !== 'FLIGHT') return null;
    const snapshot = this.bookingItemSnapshot(item);
    const origin = this.confirmationAirport(snapshot['origin']);
    const destination = this.confirmationAirport(snapshot['destination']);
    if (
      typeof snapshot['flight_number'] !== 'string'
      || typeof snapshot['airline_name'] !== 'string'
      || typeof snapshot['departure_time'] !== 'string'
      || typeof snapshot['arrival_time'] !== 'string'
      || typeof snapshot['duration_minutes'] !== 'number'
      || typeof snapshot['stops'] !== 'number'
      || typeof snapshot['cabin_class'] !== 'string'
      || !origin
      || !destination
    ) return null;
    return {
      flightNumber: snapshot['flight_number'],
      airlineName: snapshot['airline_name'],
      origin,
      destination,
      departureTime: snapshot['departure_time'],
      arrivalTime: snapshot['arrival_time'],
      durationMinutes: snapshot['duration_minutes'],
      stops: snapshot['stops'],
      cabinClass: snapshot['cabin_class'],
    };
  }

  bookingItemName(item: Booking['items'][number]): string {
    const snapshot = this.bookingItemSnapshot(item);
    if (typeof item.item_snapshot['display_name'] === 'string') {
      return item.item_snapshot['display_name'];
    }
    if (typeof snapshot['name'] === 'string') return snapshot['name'];
    const flight = this.confirmationFlight(item);
    if (flight) return `${flight.airlineName} · ${flight.flightNumber}`;
    return {
      FLIGHT: 'Flight booking',
      HOTEL: 'Hotel booking',
      PACKAGE: 'Holiday package',
    }[item.item_type];
  }

  confirmationTitle(booking: Booking): string {
    if (booking.status === 'PENDING') return 'Your booking is pending';
    if (booking.status === 'FAILED') return 'Your booking was not completed';
    if (booking.status === 'CANCELLED') return 'This booking has been cancelled';

    const destination = booking.items.map((item) => {
      const flight = this.confirmationFlight(item);
      if (flight) return flight.destination.city;
      const snapshot = this.bookingItemSnapshot(item);
      const place = snapshot['destination'] ?? snapshot['city'];
      if (typeof place === 'string') return place;
      if (typeof place === 'object' && place !== null && !Array.isArray(place)) {
        const city = (place as JsonRecord)['city'];
        if (typeof city === 'string') return city;
      }
      return null;
    }).find((place): place is string => place !== null);
    if (destination) return `Your trip to ${destination} is confirmed`;
    return ({
      FLIGHT: 'Your flight booking is confirmed',
      HOTEL: 'Your hotel stay is confirmed',
      HOLIDAY: 'Your holiday is confirmed',
      COMBINED: 'Your trip is confirmed',
    } as const)[booking.booking_type];
  }

  bookingStatusLabel(status: Booking['status']): string {
    return {
      PENDING: 'Pending',
      CONFIRMED: 'Confirmed',
      CANCELLED: 'Cancelled',
      FAILED: 'Not completed',
      COMPLETED: 'Completed',
    }[status];
  }

  paymentStatusLabel(status: Booking['status']): string {
    return {
      PENDING: 'Payment due',
      CONFIRMED: 'Paid by mock payment',
      CANCELLED: 'No payment completed',
      FAILED: 'No payment completed',
      COMPLETED: 'Paid by mock payment',
    }[status];
  }

  confirmationSubtitle(booking: Booking): string {
    const flight = booking.items
      .map((item) => this.confirmationFlight(item))
      .find((item): item is ConfirmationFlight => item !== null);
    const travelers = `${booking.travellers.length} ${booking.travellers.length === 1 ? 'traveller' : 'travellers'}`;
    if (flight) {
      return `${flight.origin.name} (${flight.origin.code}) → ${flight.destination.name} (${flight.destination.code}) · ${travelers}`;
    }
    return travelers;
  }

  flightLegLabel(booking: Booking, item: Booking['items'][number]): string {
    const flights = booking.items.filter((bookingItem) => bookingItem.item_type === 'FLIGHT');
    const index = flights.findIndex((flight) => flight.id === item.id);
    if (flights.length === 2) return index === 0 ? 'Outbound' : 'Return';
    return `Flight ${index + 1}`;
  }

  durationLabel(minutes: number): string {
    const hours = Math.floor(minutes / 60);
    const remainder = minutes % 60;
    return remainder ? `${hours}h ${remainder}m` : `${hours}h`;
  }

  flightTimeLabel(value: string, timezone?: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat('en-GB', {
      hour: '2-digit',
      minute: '2-digit',
      ...(timezone ? { timeZone: timezone } : {}),
    }).format(date);
  }

  flightDateLabel(value: string, timezone?: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      ...(timezone ? { timeZone: timezone } : {}),
    }).format(date);
  }

  toggleRules(): void {
    this.rulesExpanded.update((expanded) => !expanded);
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

  printTicket(): void {
    window.print();
  }

  searchRouteForBooking(booking: Booking): string {
    return ({
      FLIGHT: '/search/flights',
      HOTEL: '/search/hotels',
      HOLIDAY: '/search/holidays',
      COMBINED: '/search/combined',
    } as const)[booking.booking_type];
  }

  private bookingItemSnapshot(item: Booking['items'][number]): JsonRecord {
    const nestedSnapshot = item.item_snapshot['item_snapshot'];
    if (
      typeof nestedSnapshot === 'object'
      && nestedSnapshot !== null
      && !Array.isArray(nestedSnapshot)
    ) return nestedSnapshot as JsonRecord;
    return item.item_snapshot;
  }

  private confirmationAirport(value: unknown): ConfirmationAirport | null {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
    const airport = value as JsonRecord;
    if (
      typeof airport['code'] !== 'string'
      || typeof airport['city'] !== 'string'
      || typeof airport['name'] !== 'string'
    ) return null;
    return {
      code: airport['code'],
      city: airport['city'],
      name: airport['name'],
      ...(typeof airport['timezone'] === 'string' ? { timezone: airport['timezone'] } : {}),
    };
  }

  private isAiDemoBookingItemSnapshot(item: Booking['items'][number]): boolean {
    const quoteLine = item.item_snapshot;
    const packageSnapshot = quoteLine['item_snapshot'];
    if (
      typeof packageSnapshot !== 'object'
      || packageSnapshot === null
      || Array.isArray(packageSnapshot)
    ) {
      return false;
    }
    const demoSnapshot = packageSnapshot as JsonRecord;
    const expectedType = {
      FLIGHT: 'FLIGHT',
      HOTEL: 'HOTEL',
      PACKAGE: 'HOLIDAY',
    }[item.item_type];
    return demoSnapshot['type'] === expectedType
      && demoSnapshot['is_demo'] === true
      && typeof demoSnapshot['id'] === 'string'
      && demoSnapshot['id'].startsWith('ai_');
  }

  availableCredit(): number {
    const currency = this.quote()?.currency;
    return this.credits().filter((credit) => credit.status === 'ACTIVE' && credit.currency === currency)
      .reduce((sum, credit) => sum + credit.balance, 0);
  }

  requestQuote(): void {
    const draft = this.draft();
    if (!draft || this.form.invalid) { this.form.markAllAsTouched(); return; }
    if (draft.items.some((item) => !item.source_item_id)) { this.error.set('This result has no booking selection ID; a quote cannot be requested.'); return; }
    this.error.set(''); this.busy.set(true);
    const travellers = this.travellerInputs();
    const nonInfantCount = travellers.filter((traveller) => traveller.traveller_type !== 'INFANT').length;
    if (draft.booking_type === 'HOLIDAY' && nonInfantCount < 1) {
      this.busy.set(false);
      this.error.set('A holiday package requires at least one adult or child traveller.');
      return;
    }
    const items = draft.items.map((item) => item.item_type === 'PACKAGE'
      ? { ...item, quantity: nonInfantCount }
      : item);
    this.bookingApi.quote({ booking_type: draft.booking_type, items, travellers, start_date: draft.start_date, ...(draft.end_date ? {end_date:draft.end_date} : {}) })
      .pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (value) => { this.quote.set(value); this.creditControl.setValue(0); this.busy.set(false); this.previewCredit(); },
        error: () => { this.busy.set(false); this.error.set('A booking quote could not be created. Verify item availability and dates.'); },
      });
  }

  previewCredit(): void {
    const quote = this.quote();
    if (!quote) return;
    const amount = Math.min(Math.max(0, Number(this.creditControl.value) || 0), quote.promo_credit_max, quote.subtotal);
    this.creditControl.setValue(amount, { emitEvent: false });
    this.paymentApi.previewCredits(quote.subtotal, amount, quote.currency).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (value) => this.paymentQuote.set(value),
      error: () => { this.paymentQuote.set(null); this.error.set('Credit availability could not be validated.'); },
    });
  }

  confirmBooking(): void {
    const quote = this.quote(); const breakdown = this.paymentQuote();
    if (!quote || !breakdown || this.busy()) return;
    const credits = breakdown.credits_applied;
    const demoCard = breakdown.payable > 0 ? this.selectedDemoCard() : null;
    if (breakdown.payable > 0 && !demoCard) {
      this.error.set('Select one of your saved demo cards.');
      return;
    }
    const method = breakdown.payable === 0 ? 'PROMO_CREDIT' : credits > 0 ? 'COMBINED' : 'MOCK_CARD';
    const body: CreateBookingRequest = {
      quote_id: quote.quote_id,
      travellers: this.travellerInputs(),
      contact_email: this.form.controls.contact_email.value.trim(),
      payment: {
        method,
        promotional_credit_amount: credits,
        ...(breakdown.payable > 0
          ? {
              demo_card_id: demoCard?.id,
              mock_payment_token: this.tokenControl.value,
            }
          : {}),
      },
    };
    const fingerprint = JSON.stringify(body);
    if (fingerprint !== this.lastAttemptFingerprint) {
      this.lastAttemptFingerprint = fingerprint;
      this.lastAttemptKey = crypto.randomUUID();
    }
    this.busy.set(true); this.error.set('');
    this.bookingApi.create(body, this.lastAttemptKey).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (booking) => { this.success.set(booking); this.flow.clear(); this.busy.set(false); },
      error: (failure: unknown) => { this.busy.set(false); this.error.set(this.messageFor(failure)); },
    });
  }

  private travellerInputs(): TravellerInput[] {
    return this.travellers.getRawValue().map((value) => ({
      first_name: String(value['first_name']).trim(),
      last_name: String(value['last_name']).trim(),
      date_of_birth: String(value['date_of_birth'] || '') || null,
      nationality: String(value['nationality'] || '').trim() || null,
      traveller_type: value['traveller_type'] as TravellerInput['traveller_type'],
    }));
  }

  private addTraveller(): void {
    this.travellers.push(this.fb.group({
      first_name: ['', [Validators.required, Validators.maxLength(100)]],
      last_name: ['', [Validators.required, Validators.maxLength(100)]],
      date_of_birth: [''], nationality: [''], traveller_type: ['ADULT' as const, Validators.required],
    }));
  }

  private messageFor(error: unknown): string {
    if (typeof error === 'object' && error !== null && 'status' in error) {
      const status = Number((error as {status: unknown}).status);
      if (status === 402) return 'Demo payment declined. Your booking was not confirmed; select another demo outcome and retry with a fresh quote.';
      if (status === 504) return 'The demo payment timed out. No real payment was processed.';
      if (status === 502) return 'The demo payment failed. No real payment was processed.';
    }
    return 'The booking could not be completed. The quote may have expired; request a fresh quote and try again.';
  }
}
