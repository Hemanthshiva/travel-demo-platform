import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { BehaviorSubject, of } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Booking } from '../../core/models/api.models';
import { BookingApiService } from '../../core/services/booking-api.service';
import { PaymentApiService } from '../../core/services/payment-api.service';
import { BookingPagesComponent } from './booking-pages.component';

const booking = (id: string): Booking => ({
  id,
  booking_reference: `REF-${id}`,
  user_id: 'user-1',
  booking_type: 'FLIGHT',
  status: 'CONFIRMED',
  start_date: '2027-06-01',
  end_date: '2027-06-01',
  total_amount: 100,
  promotional_credit_amount: 0,
  payment_amount: 100,
  currency: 'GBP',
  cancellation_deadline: '2027-06-01T00:00:00Z',
  contact_email: 'traveller@example.test',
  created_at: '2026-10-01T00:00:00Z',
  updated_at: '2026-10-01T00:00:00Z',
  items: [],
  travellers: [],
});

describe('BookingPagesComponent route changes', () => {
  const routeParams = new BehaviorSubject(convertToParamMap({ id: 'booking-1' }));
  const getBooking = vi.fn((id: string) => of(booking(id)));

  beforeEach(() => {
    routeParams.next(convertToParamMap({ id: 'booking-1' }));
    getBooking.mockClear();
    TestBed.configureTestingModule({
      imports: [BookingPagesComponent],
      providers: [
        provideRouter([]),
        {
          provide: ActivatedRoute,
          useValue: { paramMap: routeParams.asObservable() },
        },
        {
          provide: BookingApiService,
          useValue: {
            get: getBooking,
            list: () => of({ items: [], page: 1, page_size: 50, total: 0, pages: 0 }),
          },
        },
        {
          provide: PaymentApiService,
          useValue: { cards: () => of([]), provisionDemoCards: () => of([]) },
        },
      ],
    });
  });

  it('loads a newly selected booking when the route id changes', () => {
    const fixture = TestBed.createComponent(BookingPagesComponent);
    fixture.detectChanges();
    expect(fixture.componentInstance.booking()?.id).toBe('booking-1');

    routeParams.next(convertToParamMap({ id: 'booking-2' }));
    fixture.detectChanges();

    expect(getBooking.mock.calls.map(([id]) => id)).toEqual(['booking-1', 'booking-2']);
    expect(fixture.componentInstance.booking()?.id).toBe('booking-2');
    fixture.destroy();
  });

  it('renders booking details from the saved flight snapshot and exposes rules and edit mode', () => {
    const flightBooking: Booking = {
      ...booking('flight-booking'),
      start_date: '2027-01-03',
      end_date: '2027-01-03',
      cancellation_deadline: '2027-01-03T00:00:00Z',
      items: [{
        id: 'item-1',
        item_type: 'FLIGHT',
        source_item_id: 'flight-1',
        quantity: 1,
        unit_price: 75,
        total_price: 75,
        item_snapshot: {
          display_name: 'Fictional Demo Air · DEMO-01',
          item_snapshot: {
            type: 'FLIGHT',
            id: 'ai_0123456789abcdef0123456789abcdef',
            is_demo: true,
            airline_code: 'FD',
            airline_name: 'Fictional Demo Air',
            flight_number: 'DEMO-01',
            origin: {
              code: 'LGW',
              name: 'London Gatwick Airport',
              city: 'London',
              country: 'United Kingdom',
              timezone: 'Europe/London',
            },
            destination: {
              code: 'GLA',
              name: 'Glasgow International Airport',
              city: 'Glasgow',
              country: 'United Kingdom',
              timezone: 'Europe/London',
            },
            departure_time: '2027-01-03T06:00:00Z',
            arrival_time: '2027-01-03T08:00:00Z',
            duration_minutes: 120,
            stops: 0,
            cabin_class: 'ECONOMY',
            price: 75,
            currency: 'GBP',
          },
        },
      }],
      travellers: [{
        id: 'traveller-1',
        first_name: 'Alex',
        last_name: 'Mercer',
        date_of_birth: '1990-01-01',
        nationality: 'United Kingdom',
        traveller_type: 'ADULT',
      }],
    };
    routeParams.next(convertToParamMap({ id: flightBooking.id }));
    getBooking.mockReturnValueOnce(of(flightBooking));
    const fixture = TestBed.createComponent(BookingPagesComponent);
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('London to Glasgow');
    expect(text).toContain('REF-flight-booking');
    expect(text).toContain('Fictional Demo Air · DEMO-01');
    expect(text).toContain('06:00');
    expect(text).toContain('08:00');
    expect(text).toContain('Alex Mercer');
    expect(text).toContain('Baggage details not provided');
    expect(text).toContain('DEMO ONLY — no real payment will be processed.');
    expect(fixture.nativeElement.textContent).not.toContain('E-Ticket #892-10482910');

    const rulesButton = fixture.nativeElement.querySelector('.rules-button') as HTMLButtonElement;
    rulesButton.click();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Live airline check-in and boarding services are not available');

    const editButton = fixture.nativeElement.querySelector('.edit-toggle') as HTMLButtonElement;
    editButton.click();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.traveller-edit-form')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('.traveller-read-view')).toBeNull();
    expect((fixture.nativeElement.querySelector('#booking-contact') as HTMLInputElement).value).toBe('traveller@example.test');
    fixture.destroy();
  });
});
