import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { of } from 'rxjs';
import { AuthService } from '../../core/auth/auth.service';
import { Booking, DemoPaymentCard } from '../../core/models/api.models';
import { BookingApiService } from '../../core/services/booking-api.service';
import { BookingFlowService } from '../../core/services/booking-flow.service';
import { PaymentApiService } from '../../core/services/payment-api.service';
import { CheckoutComponent } from './checkout.component';

const cards: DemoPaymentCard[] = [
  {
    id: 'visa-demo',
    cardholder_name: 'DEMO CUSTOMER',
    brand: 'VISA',
    last_four: '4242',
    expiry_month: 12,
    expiry_year: new Date().getFullYear() + 3,
  },
  {
    id: 'mastercard-demo',
    cardholder_name: 'DEMO CUSTOMER',
    brand: 'MASTERCARD',
    last_four: '0005',
    expiry_month: 12,
    expiry_year: new Date().getFullYear() + 3,
  },
  {
    id: 'amex-demo',
    cardholder_name: 'DEMO CUSTOMER',
    brand: 'AMEX',
    last_four: '0009',
    expiry_month: 12,
    expiry_year: new Date().getFullYear() + 3,
  },
];

describe('CheckoutComponent demo card selection', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [CheckoutComponent],
      providers: [
        { provide: AuthService, useValue: { user: () => null } },
        {
          provide: BookingFlowService,
          useValue: { draft: () => ({ traveller_count: 1 }), clear: () => undefined },
        },
        { provide: BookingApiService, useValue: {} },
        {
          provide: PaymentApiService,
          useValue: {
            credits: () => of([]),
            cards: () => of(cards),
            provisionDemoCards: () => of(cards),
          },
        },
        provideRouter([]),
      ],
    });
  });

  it.each(cards)('selects a saved $brand demo card profile', (card) => {
    const fixture = TestBed.createComponent(CheckoutComponent);
    const component = fixture.componentInstance;
    expect(component.cards()).toHaveLength(3);
    component.cardControl.setValue(card.id);

    expect(component.selectedDemoCard()?.id).toBe(card.id);
    fixture.destroy();
  });

  it('provisions demo cards for an account with no saved profiles', () => {
    const provisionDemoCards = vi.fn(() => of(cards));
    TestBed.overrideProvider(PaymentApiService, {
      useValue: {
        credits: () => of([]),
        cards: () => of([]),
        provisionDemoCards,
      },
    });
    const fixture = TestBed.createComponent(CheckoutComponent);
    const component = fixture.componentInstance;

    expect(provisionDemoCards).toHaveBeenCalledOnce();
    expect(component.cards()).toEqual(cards);
    expect(component.cardControl.value).toBe(cards[0].id);
    fixture.destroy();
  });

  it('does not allow payment with a card profile that is not saved', () => {
    const fixture = TestBed.createComponent(CheckoutComponent);
    const component = fixture.componentInstance;
    component.cardControl.setValue('not-a-saved-card');

    expect(component.selectedDemoCard()).toBeNull();
    fixture.destroy();
  });

  it('fills only fictional demo traveller details from the quick-fill action', () => {
    const fixture = TestBed.createComponent(CheckoutComponent);
    const component = fixture.componentInstance;

    component.fillDemoTraveller();

    expect(component.travellers.at(0).getRawValue()).toMatchObject({
      first_name: 'Alex',
      last_name: 'Mercer',
      date_of_birth: '1990-01-01',
      traveller_type: 'ADULT',
    });
    expect(component.form.controls.contact_email.value).toBe('alex.mercer@example.test');
    fixture.destroy();
  });

  it('renders trip, credit, and payable totals in the split quote review', () => {
    const fixture = TestBed.createComponent(CheckoutComponent);
    const component = fixture.componentInstance;
    component.quote.set({
      quote_id: 'quote-1',
      items_snapshot: [{
        item_type: 'PACKAGE',
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        display_name: 'Paris Cultural Escape',
        quantity: 1,
        unit_price: 800,
        total_price: 800,
        currency: 'GBP',
        start_date: '2027-06-01',
        end_date: '2027-06-06',
        item_snapshot: {
          type: 'HOLIDAY',
          id: 'ai_0123456789abcdef0123456789abcdef',
          destination: 'Paris',
          is_demo: true,
        },
      }],
      subtotal: 800,
      promo_credit_max: 100,
      total_amount: 800,
      currency: 'GBP',
      expires_at: '2027-05-01T12:00:00Z',
    });
    component.paymentQuote.set({
      subtotal: 800,
      discount: 50,
      payable: 750,
      currency: 'GBP',
      credits_applied: 50,
    });
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('Review and book');
    expect(text).toContain('DEMO ONLY — no real payment will be processed.');
    expect(text).toContain('Paris Cultural Escape');
    expect(text).toContain('AI demo');
    expect(text).toContain('Promotional credits');
    expect(text).toContain('£800.00');
    expect(text).toContain('£50.00');
    expect(text).toContain('£750.00');
    expect(fixture.nativeElement.querySelector('.checkout-layout')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('.itinerary-item')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('input[autocomplete^="cc-"]')).toBeNull();
    fixture.destroy();
  });

  it('renders a data-driven flight confirmation and expandable booking rules', () => {
    const fixture = TestBed.createComponent(CheckoutComponent);
    const booking: Booking = {
      id: 'booking-1',
      booking_reference: 'WB-TEST-123',
      user_id: 'user-1',
      booking_type: 'FLIGHT',
      status: 'CONFIRMED',
      start_date: '2027-06-01',
      end_date: '2027-06-01',
      total_amount: 420,
      promotional_credit_amount: 20,
      payment_amount: 400,
      currency: 'GBP',
      cancellation_deadline: '2027-05-30T12:00:00Z',
      contact_email: 'traveller@example.test',
      created_at: '2027-05-01T12:00:00Z',
      updated_at: '2027-05-01T12:00:00Z',
      items: [{
        id: 'booking-item-1',
        item_type: 'FLIGHT',
        source_item_id: 'flight-1',
        quantity: 1,
        unit_price: 420,
        total_price: 420,
        item_snapshot: {
          display_name: 'Sample Airways · SA123',
          item_snapshot: {
            type: 'FLIGHT',
            id: 'ai_0123456789abcdef0123456789abcdef',
            is_demo: true,
            flight_number: 'SA123',
            airline_name: 'Sample Airways',
            origin: { code: 'LHR', city: 'London', name: 'London Heathrow', timezone: 'Europe/London' },
            destination: { code: 'DXB', city: 'Dubai', name: 'Dubai International', timezone: 'Asia/Dubai' },
            departure_time: '2027-06-01T09:30:00Z',
            arrival_time: '2027-06-01T19:00:00Z',
            duration_minutes: 390,
            stops: 0,
            cabin_class: 'ECONOMY',
          },
        },
      }],
      travellers: [{
        id: 'traveller-1',
        first_name: 'Alex',
        last_name: 'Mercer',
        date_of_birth: '1990-01-01',
        traveller_type: 'ADULT',
      }],
    };
    fixture.componentInstance.success.set(booking);
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('Your trip to Dubai is confirmed');
    expect(text).toContain('WB-TEST-123');
    expect(text).toContain('Sample Airways');
    expect(text).toContain('LHR · London');
    expect(text).toContain('10:30');
    expect(text).toContain('23:00');
    expect(text).toContain('Alex Mercer');
    expect(text).toContain('Contact: traveller@example.test');
    expect(fixture.nativeElement.querySelector('.checkout-layout')).toBeNull();

    const rulesButton = fixture.nativeElement.querySelector('.rules-toggle') as HTMLButtonElement;
    expect(rulesButton.getAttribute('aria-expanded')).toBe('false');
    rulesButton.click();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.booking-rules')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('.rules-toggle').getAttribute('aria-expanded')).toBe('true');
    fixture.destroy();
  });
});
