import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import { FlightResult, HolidayResult, HotelResult, QuoteItemInput } from '../../core/models/api.models';
import { ResultCardComponent, ResultKind, TravelResult } from './result-card.component';

const flight: FlightResult = {
  source_item_id: '00000000-0000-4000-8000-000000000001',
  flight_number: 'NA210',
  airline_code: 'NA',
  airline_name: 'Northstar Air',
  origin: { code: 'LHR', name: 'Heathrow', city: 'London', country: 'United Kingdom', timezone: 'Europe/London' },
  destination: { code: 'CDG', name: 'Charles de Gaulle', city: 'Paris', country: 'France', timezone: 'Europe/Paris' },
  departure_time: '2027-06-01T07:00:00Z',
  arrival_time: '2027-06-01T08:15:00Z',
  duration_minutes: 75,
  stops: 0,
  cabin_class: 'ECONOMY',
  available_seats: 4,
  price: 95,
  currency: 'GBP',
  is_ai_generated: false,
  indicative_price: false,
};

const hotel: HotelResult = {
  source_item_id: '00000000-0000-4000-8000-000000000002',
  name: 'London Garden Hotel',
  city: 'London',
  country: 'United Kingdom',
  address: '1 Fictional Avenue',
  latitude: 51.5,
  longitude: -0.1,
  star_rating: 4,
  guest_rating: 4.5,
  description: 'A Catalog hotel.',
  amenities: ['wifi'],
  lowest_nightly_price: 120,
  currency: 'GBP',
  is_ai_generated: false,
  indicative_price: false,
};

const holiday: HolidayResult = {
  id: '00000000-0000-4000-8000-000000000003',
  source: 'catalog',
  source_item_id: '00000000-0000-4000-8000-000000000003',
  is_bookable: true,
  is_ai_generated: false,
  name: 'Paris Cultural Escape',
  destination: 'Paris',
  description: 'A Catalog package.',
  duration_days: 5,
  price: 800,
  currency: 'GBP',
  rating: 4.7,
  package_type: 'CULTURAL',
  included_items: ['Accommodation'],
  available_from: '2027-01-01',
  available_to: '2035-12-31',
  available_until: '2035-12-31',
  start_date: null,
  end_date: null,
  item_snapshot: { type: 'HOLIDAY', id: '00000000-0000-4000-8000-000000000003' },
  indicative_price: false,
};

describe('ResultCardComponent booking selection', () => {
  beforeEach(() => TestBed.configureTestingModule({ imports: [ResultCardComponent] }));

  it.each([
    { kind: 'flight' as const, item: flight, item_type: 'FLIGHT' as const },
    { kind: 'hotel' as const, item: hotel, item_type: 'HOTEL' as const },
    { kind: 'holiday' as const, item: holiday, item_type: 'PACKAGE' as const },
  ])('emits the Catalog selection for a $kind result', ({ kind, item, item_type }) => {
    assertSelectable(kind, item, item_type);
  });

  it('selects a bookable AI flight and carries its demo snapshot', () => {
    const aiId = 'ai_0123456789abcdef0123456789abcdef';
    const aiFlight: FlightResult = {
      ...flight,
      source_item_id: aiId,
      source: 'ai_generated',
      is_bookable: true,
      is_ai_generated: true,
      indicative_price: false,
      available_seats: 0,
      item_snapshot: { type: 'FLIGHT', id: aiId, is_demo: true },
    };
    const fixture = TestBed.createComponent(ResultCardComponent);
    fixture.componentRef.setInput('kind', 'flight');
    fixture.componentRef.setInput('item', aiFlight);
    const selections: QuoteItemInput[] = [];
    fixture.componentInstance.selected.subscribe((selection) => selections.push(selection));
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    expect(button.disabled).toBe(false);
    expect(fixture.nativeElement.textContent).toContain('🤖 Example');
    button.click();
    expect(selections).toEqual([{
      item_type: 'FLIGHT',
      source_item_id: aiId,
      quantity: 1,
      item_snapshot: aiFlight.item_snapshot,
    }]);
    fixture.destroy();
  });

  it('selects a bookable AI hotel and carries its stay snapshot', () => {
    const aiId = 'ai_0123456789abcdef0123456789abcdef';
    const aiHotel: HotelResult = {
      ...hotel,
      source_item_id: aiId,
      source: 'ai_generated',
      is_bookable: true,
      is_ai_generated: true,
      item_snapshot: {
        type: 'HOTEL',
        id: aiId,
        check_in: '2027-06-01',
        check_out: '2027-06-04',
        is_demo: true,
      },
    };
    const fixture = TestBed.createComponent(ResultCardComponent);
    fixture.componentRef.setInput('kind', 'hotel');
    fixture.componentRef.setInput('item', aiHotel);
    const selections: QuoteItemInput[] = [];
    fixture.componentInstance.selected.subscribe((selection) => selections.push(selection));
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('button.button-primary') as HTMLButtonElement;
    expect(button.disabled).toBe(false);
    expect(fixture.nativeElement.textContent).toContain('🤖 Example');
    button.click();
    expect(selections).toEqual([{
      item_type: 'HOTEL',
      source_item_id: aiId,
      quantity: 1,
      item_snapshot: aiHotel.item_snapshot,
    }]);
    fixture.destroy();
  });

  it('emits a bookable AI holiday ID with its complete demo snapshot', () => {
    const aiId = 'ai_0123456789abcdef0123456789abcdef';
    const aiHoliday: HolidayResult = {
      ...holiday,
      id: aiId,
      source_item_id: aiId,
      source: 'ai_generated',
      is_bookable: true,
      is_ai_generated: true,
      start_date: '2027-03-01',
      end_date: '2027-03-07',
      item_snapshot: { type: 'HOLIDAY', id: aiId, is_demo: true },
    };
    const fixture = TestBed.createComponent(ResultCardComponent);
    fixture.componentRef.setInput('kind', 'holiday');
    fixture.componentRef.setInput('item', aiHoliday);
    const selections: QuoteItemInput[] = [];
    fixture.componentInstance.selected.subscribe((selection) => selections.push(selection));
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('AI demo package · bookable test data');
    expect(fixture.nativeElement.textContent).toContain('5 days · CULTURAL');
    expect(fixture.nativeElement.textContent).toContain('★ 4.7');
    expect(fixture.nativeElement.querySelector('.holiday-result-image').getAttribute('src'))
      .toContain('photo-1502602898657-3e91760cbb34');
    const button = fixture.nativeElement.querySelector(
      '.holiday-book-button',
    ) as HTMLButtonElement;
    expect(button.textContent).toContain('View & Book');
    expect(button.disabled).toBe(false);
    button.click();
    expect(selections).toEqual([{
      item_type: 'PACKAGE',
      source_item_id: aiId,
      quantity: 1,
      item_snapshot: aiHoliday.item_snapshot,
    }]);
    fixture.destroy();
  });
});

function assertSelectable(
  kind: ResultKind,
  item: TravelResult,
  item_type: QuoteItemInput['item_type'],
): void {
  const fixture = TestBed.createComponent(ResultCardComponent);
  fixture.componentRef.setInput('kind', kind);
  fixture.componentRef.setInput('item', item);
  const selections: QuoteItemInput[] = [];
  fixture.componentInstance.selected.subscribe((selection) => selections.push(selection));
  fixture.detectChanges();

  const button = fixture.nativeElement.querySelector('button.button-primary') as HTMLButtonElement;
  expect(button.disabled).toBe(false);
  button.click();
  expect(selections).toEqual([{
    item_type,
    source_item_id: item.source_item_id,
    quantity: 1,
  }]);
  fixture.destroy();
}
