import { Component } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, Routes } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../../core/auth/auth.service';
import { BookingFlowService } from '../../core/services/booking-flow.service';
import { SearchPageComponent } from './search-page.component';

@Component({ standalone: true, template: '' })
class CheckoutStubComponent {}

const routes: Routes = [
  {
    path: 'search/flights',
    component: SearchPageComponent,
    data: { kind: 'flight' },
  },
  {
    path: 'search/holidays',
    component: SearchPageComponent,
    data: { kind: 'holiday' },
  },
  {
    path: 'search/hotels',
    component: SearchPageComponent,
    data: { kind: 'hotel' },
  },
  {
    path: 'search/combined',
    component: SearchPageComponent,
    data: { kind: 'combined' },
  },
  { path: 'checkout', component: CheckoutStubComponent },
];

describe('SearchPageComponent saved criteria', () => {
  let http: HttpTestingController;

  afterEach(() => {
    http.verify({ ignoreCancelled: true });
    vi.useRealTimers();
  });

  it('shows the search form before criteria exist and the compact editor only after a search', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const harness = await RouterTestingHarness.create('/search/flights');

    expect(harness.fixture.nativeElement.querySelector('.compact-search-bar')).toBeNull();
    expect(harness.fixture.nativeElement.querySelector('.search-form')).not.toBeNull();

    await router.navigateByUrl(
      '/search/flights?origin=LHR&destination=CDG&departure_date=2027-06-01',
    );
    const searchRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/flights'),
    );
    searchRequest.flush({ items: [], page: 1, page_size: 10, total: 0, pages: 0 });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    expect(harness.fixture.nativeElement.querySelector('.compact-search-bar')).not.toBeNull();
    expect(harness.fixture.nativeElement.querySelector('.search-form')).toBeNull();
  });

  it('saves only fields accepted by the flight criteria schema', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => true } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const harness = await RouterTestingHarness.create('/search/flights');
    const component = harness.routeDebugElement!.componentInstance as SearchPageComponent;

    await router.navigateByUrl(
      '/search/flights?origin=LHR&destination=CDG&departure_date=2027-06-01',
    );
    const flightRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/flights'),
    );
    expect(flightRequest.request.params.get('page_size')).toBe('10');
    expect(flightRequest.request.params.get('sort')).toBe('price');
    flightRequest.flush({
      items: [
        {
          flight_number: 'MW230',
          airline_code: 'MW',
          airline_name: 'Meridian Wings',
          origin: {
            code: 'LHR',
            name: 'London Heathrow',
            city: 'London',
            country: 'United Kingdom',
            timezone: 'Europe/London',
          },
          destination: {
            code: 'CDG',
            name: 'Paris North',
            city: 'Paris',
            country: 'France',
            timezone: 'Europe/Paris',
          },
          departure_time: '2027-06-01T08:00:00Z',
          arrival_time: '2027-06-01T09:15:00Z',
          duration_minutes: 75,
          stops: 1,
          cabin_class: 'ECONOMY',
          available_seats: 4,
          price: 95,
          currency: 'USD',
          is_ai_generated: false,
          indicative_price: false,
        },
      ],
      page: 1,
      page_size: 10,
      total: 1,
      pages: 1,
    });
    await harness.fixture.whenStable();

    component.toggleSaveForm();
    component.saveForm.controls.display_name.setValue('Paris flight');
    component.saveSearch();

    const saveRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/user/saved-searches'),
    );
    expect(saveRequest.request.method).toBe('POST');
    expect(saveRequest.request.body.search_parameters).toMatchObject({
      origin: 'LHR',
      destination: 'CDG',
      departure_date: '2027-06-01',
      travellers: 1,
      sort: 'price',
      page_size: 10,
    });
    expect(saveRequest.request.body.search_parameters).not.toHaveProperty('rooms');
    expect(saveRequest.request.body.search_parameters).not.toHaveProperty('guests');
    saveRequest.flush({});
  });

  it('selects a compatible combined result and continues to checkout with both Catalog IDs', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const harness = await RouterTestingHarness.create(
      '/search/combined?origin=LHR&destination=JFK&departure_date=2027-06-01'
        + '&return_date=2027-06-05&travellers=2&rooms=1&guests=2',
    );
    const request = http.expectOne(
      (candidate) => candidate.url.endsWith('/api/v1/search/combined'),
    );
    const flight = {
      source_item_id: '00000000-0000-4000-8000-000000000001',
      flight_number: 'NA210',
      airline_code: 'NA',
      airline_name: 'Northstar Air',
      origin: { code: 'LHR', name: 'Heathrow', city: 'London', country: 'UK', timezone: 'Europe/London' },
      destination: { code: 'JFK', name: 'JFK', city: 'New York', country: 'US', timezone: 'America/New_York' },
      departure_time: '2027-06-01T07:00:00Z',
      arrival_time: '2027-06-01T15:00:00Z',
      duration_minutes: 480,
      stops: 0,
      cabin_class: 'ECONOMY',
      available_seats: 4,
      price: 520,
      currency: 'USD',
      is_ai_generated: false,
      indicative_price: false,
    };
    const hotel = {
      source_item_id: '00000000-0000-4000-8000-000000000002',
      name: 'New York Central Hotel',
      city: 'New York',
      country: 'US',
      address: '1 Fictional Avenue',
      latitude: 40.7,
      longitude: -74,
      star_rating: 4,
      guest_rating: 4.5,
      description: 'A Catalog hotel.',
      amenities: ['wifi'],
      lowest_nightly_price: 180,
      currency: 'USD',
      is_ai_generated: false,
      indicative_price: false,
    };
    request.flush({ flights: [flight], hotels: [hotel], bundles: [{ flight, hotel }] });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    const bookButton = harness.fixture.nativeElement.querySelector(
      '.bundle-book-button',
    ) as HTMLButtonElement;
    expect(bookButton).not.toBeNull();
    bookButton.click();
    await harness.fixture.whenStable();

    expect(router.url).not.toBe('/checkout');
    expect(harness.fixture.nativeElement.textContent).toContain('Continue to booking');
    expect(harness.fixture.nativeElement.textContent).toContain('Northstar Air NA210 + New York Central Hotel');
    expect(TestBed.inject(BookingFlowService).draft()).toEqual({
      booking_type: 'COMBINED',
      items: [
        { item_type: 'FLIGHT', source_item_id: flight.source_item_id, quantity: 2 },
        { item_type: 'HOTEL', source_item_id: hotel.source_item_id, quantity: 1 },
      ],
      start_date: '2027-06-01',
      end_date: '2027-06-05',
      traveller_count: 2,
      room_count: 1,
      guest_count: 2,
    });
    const continueButton = harness.fixture.nativeElement.querySelector(
      '.selection-actions .button-primary',
    ) as HTMLButtonElement;
    continueButton.click();
    await harness.fixture.whenStable();
    expect(router.url).toBe('/checkout');
  });

  it('keeps an individual Catalog result selected until the customer continues', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const harness = await RouterTestingHarness.create(
      '/search/flights?origin=LHR&destination=CDG&departure_date=2027-06-01&travellers=2',
    );
    const request = http.expectOne(
      (candidate) => candidate.url.endsWith('/api/v1/search/flights'),
    );
    const flight = {
      source_item_id: '00000000-0000-4000-8000-000000000001',
      flight_number: 'NA210',
      airline_code: 'NA',
      airline_name: 'Northstar Air',
      origin: { code: 'LHR', name: 'Heathrow', city: 'London', country: 'UK', timezone: 'Europe/London' },
      destination: { code: 'CDG', name: 'CDG', city: 'Paris', country: 'France', timezone: 'Europe/Paris' },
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
    request.flush({ items: [flight], page: 1, page_size: 10, total: 1, pages: 1 });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    const selectButton = harness.fixture.nativeElement.querySelector(
      '.flight-card-offer button',
    ) as HTMLButtonElement;
    selectButton.click();
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    expect(router.url).not.toBe('/checkout');
    expect(selectButton.getAttribute('aria-pressed')).toBe('true');
    expect(harness.fixture.nativeElement.textContent).toContain(
      'Northstar Air NA210 · London to Paris',
    );
    expect(TestBed.inject(BookingFlowService).draft()?.items).toEqual([
      { item_type: 'FLIGHT', source_item_id: flight.source_item_id, quantity: 2 },
    ]);

    const continueButton = harness.fixture.nativeElement.querySelector(
      '.selection-actions .button-primary',
    ) as HTMLButtonElement;
    continueButton.click();
    await harness.fixture.whenStable();
    expect(router.url).toBe('/checkout');
  });

  it('selects a generated flight demo with its complete snapshot', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create(
      '/search/flights?origin=LHR&destination=JFK&departure_date=2027-01-01&page_size=20',
    );
    const request = http.expectOne(
      (candidate) => candidate.url.endsWith('/api/v1/search/flights'),
    );
    expect(request.request.params.get('page_size')).toBe('10');
    request.flush({
      items: [{
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        source: 'ai_generated',
        is_bookable: true,
        flight_number: 'DEMO-01',
        airline_code: 'AI',
        airline_name: 'Fictional Demo Air',
        origin: {
          code: 'LHR', name: 'London Heathrow', city: 'London',
          country: 'United Kingdom', timezone: 'Europe/London',
        },
        destination: {
          code: 'JFK', name: 'New York Atlantic', city: 'New York',
          country: 'United States', timezone: 'America/New_York',
        },
        departure_time: '2027-01-01T08:00:00Z',
        arrival_time: '2027-01-01T15:10:00Z',
        duration_minutes: 430,
        stops: 1,
        cabin_class: 'ECONOMY',
        available_seats: 0,
        price: 640,
        currency: 'GBP',
        is_ai_generated: true,
        indicative_price: false,
        item_snapshot: {
          type: 'FLIGHT',
          id: 'ai_0123456789abcdef0123456789abcdef',
          flight_number: 'DEMO-01',
          airline_code: 'AI',
          airline_name: 'Fictional Demo Air',
          origin: {
            code: 'LHR', name: 'London Heathrow', city: 'London',
            country: 'United Kingdom', timezone: 'Europe/London',
          },
          destination: {
            code: 'JFK', name: 'New York Atlantic', city: 'New York',
            country: 'United States', timezone: 'America/New_York',
          },
          departure_time: '2027-01-01T08:00:00+00:00',
          arrival_time: '2027-01-01T15:10:00+00:00',
          duration_minutes: 430,
          stops: 1,
          cabin_class: 'ECONOMY',
          price: '640',
          currency: 'GBP',
          is_demo: true,
        },
      }],
      page: 1,
      page_size: 10,
      total: 1,
      pages: 1,
    });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    expect(harness.fixture.nativeElement.textContent).not.toContain('AI-Generated Example');
    expect(harness.fixture.nativeElement.querySelector('.ai-badge')).toBeNull();
    expect(harness.fixture.nativeElement.textContent).toContain('Fictional demo schedule');
    expect(harness.fixture.nativeElement.textContent).toContain('Fictional flight snapshot; demo booking only');
    expect(harness.fixture.nativeElement.textContent).not.toContain('seats left');
    const selectButton = harness.fixture.nativeElement.querySelector(
      '.flight-card-offer button',
    ) as HTMLButtonElement;
    expect(selectButton.disabled).toBe(false);
    selectButton.click();
    const flightSelection = TestBed.inject(BookingFlowService).draft()?.items[0];
    expect(flightSelection?.item_type).toBe('FLIGHT');
    expect(flightSelection?.source_item_id).toBe('ai_0123456789abcdef0123456789abcdef');
    expect(flightSelection?.item_snapshot).toMatchObject({
      type: 'FLIGHT',
      is_demo: true,
    });
    expect(harness.fixture.nativeElement.textContent).toContain('LHR');
    expect(harness.fixture.nativeElement.textContent).toContain('JFK');
    expect(harness.fixture.nativeElement.querySelector('.flight-result-card')).not.toBeNull();
    expect(harness.fixture.nativeElement.querySelector('.flight-results-layout')).not.toBeNull();
    expect(harness.fixture.nativeElement.querySelectorAll('.flight-sort-tabs button').length).toBe(3);
    const flightPageSizeOptions = Array.from(
      harness.fixture.nativeElement.querySelectorAll('#page-size option'),
      (option: HTMLOptionElement) => option.value,
    );
    expect(flightPageSizeOptions).toEqual(['5', '10']);

    const earliestSort = harness.fixture.nativeElement.querySelector(
      '.flight-sort-tabs button:nth-child(1)',
    ) as HTMLButtonElement;
    earliestSort.click();
    await harness.fixture.whenStable();
    const sortedRequest = http.expectOne(
      (candidate) => candidate.url.endsWith('/api/v1/search/flights'),
    );
    expect(sortedRequest.request.params.get('sort')).toBe('departure');
    expect(sortedRequest.request.params.get('page_size')).toBe('10');
    sortedRequest.flush({ items: [], page: 1, page_size: 10, total: 0, pages: 0 });
  });

  it('selects a generated hotel demo with its stay snapshot', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create(
      '/search/hotels?destination=Kyoto&check_in=2027-01-01&check_out=2027-01-04',
    );
    const request = http.expectOne(
      (candidate) => candidate.url.endsWith('/api/v1/search/hotels'),
    );
    expect(request.request.params.has('refundable_only')).toBe(false);
    request.flush({
      items: [{
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        source: 'ai_generated',
        is_bookable: true,
        name: 'Fictional Kyoto Stay',
        city: 'Kyoto',
        country: null,
        address: 'Fictional demo stay',
        latitude: null,
        longitude: null,
        star_rating: null,
        guest_rating: null,
        description: 'A fictional stay idea near the destination.',
        amenities: ['Walkable location', 'Breakfast idea'],
        lowest_nightly_price: 180,
        currency: 'GBP',
        is_ai_generated: true,
        indicative_price: false,
        item_snapshot: {
          type: 'HOTEL',
          id: 'ai_0123456789abcdef0123456789abcdef',
          name: 'Fictional Kyoto Stay',
          city: 'Kyoto',
          country: null,
          address: 'Fictional demo stay',
          description: 'A fictional stay idea near the destination.',
          amenities: ['Walkable location', 'Breakfast idea'],
          lowest_nightly_price: '180',
          currency: 'GBP',
          check_in: '2027-01-01',
          check_out: '2027-01-04',
          is_demo: true,
        },
      }],
      page: 1,
      page_size: 20,
      total: 1,
      pages: 1,
    });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    expect(harness.fixture.nativeElement.textContent).not.toContain('AI-Generated Example');
    expect(harness.fixture.nativeElement.querySelector('.ai-badge')).toBeNull();
    expect(harness.fixture.nativeElement.textContent).toContain('Fictional hotel snapshot; demo booking only');
    expect(harness.fixture.nativeElement.textContent).not.toContain('★');
    const selectButton = harness.fixture.nativeElement.querySelector(
      '.booking-action button.button-primary',
    ) as HTMLButtonElement;
    expect(selectButton.disabled).toBe(false);
    selectButton.click();
    const hotelSelection = TestBed.inject(BookingFlowService).draft()?.items[0];
    expect(hotelSelection?.item_type).toBe('HOTEL');
    expect(hotelSelection?.source_item_id).toBe('ai_0123456789abcdef0123456789abcdef');
    expect(hotelSelection?.item_snapshot).toMatchObject({
      type: 'HOTEL',
      check_in: '2027-01-01',
      check_out: '2027-01-04',
      is_demo: true,
    });
  });

  it('selects an AI holiday package with its demo snapshot and itinerary dates', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create(
      '/search/holidays?destination=Kyoto&flexible=true',
    );
    const component = harness.routeDebugElement!.componentInstance as SearchPageComponent;

    const holidayRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/holidays'),
    );
    expect(holidayRequest.request.params.get('destination')).toBe('Kyoto');
    expect(holidayRequest.request.params.get('flexible')).toBe('true');
    expect(component.searchForm.controls['exact_dates'].value).toBe(false);
    holidayRequest.flush({
      items: [{
        id: 'ai_0123456789abcdef0123456789abcdef',
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        source: 'ai_generated',
        is_bookable: true,
        is_ai_generated: true,
        name: 'A slow week in Kyoto',
        destination: 'Kyoto',
        description: 'Explore temples and gardens at an easy pace.',
        duration_days: 7,
        price: 1450,
        currency: 'GBP',
        rating: 4.6,
        package_type: 'Cultural',
        included_items: ['Hotel', 'Breakfast', 'Garden visits'],
        available_from: '2027-01-01',
        available_to: '2027-11-01',
        start_date: '2027-03-01',
        end_date: '2027-03-08',
        item_snapshot: {
          type: 'HOLIDAY',
          id: 'ai_0123456789abcdef0123456789abcdef',
          name: 'A slow week in Kyoto',
          price: '1450',
          currency: 'GBP',
          is_demo: true,
        },
        indicative_price: false,
      }],
      page: 1,
      page_size: 20,
      total: 1,
      pages: 1,
      source: 'groq',
      recommendations: [],
    });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    expect(harness.fixture.nativeElement.querySelector('#exact-dates').checked).toBe(false);
    expect(harness.fixture.nativeElement.querySelector('travel-result-card')).not.toBeNull();
    expect(harness.fixture.nativeElement.querySelector('travel-empty-state')).toBeNull();
    expect(harness.fixture.nativeElement.textContent).toContain('AI-generated flights, hotels, and holiday packages are fictional, bookable demo data');
    expect(harness.fixture.nativeElement.textContent).toContain('AI demo packages');
    expect(harness.fixture.nativeElement.querySelector('.ai-badge')).toBeNull();
    expect(harness.fixture.nativeElement.textContent).toContain('1,450');
    expect(harness.fixture.nativeElement.textContent).toContain('/ person');
    expect(harness.fixture.nativeElement.textContent).toContain('AI demo package');
    expect(harness.fixture.nativeElement.textContent).toContain('A slow week in Kyoto');
    const selectButton = harness.fixture.nativeElement.querySelector(
      '.holiday-book-button',
    ) as HTMLButtonElement;
    expect(selectButton).not.toBeNull();
    selectButton.click();
    await harness.fixture.whenStable();
    expect(TestBed.inject(BookingFlowService).draft()).toMatchObject({
      booking_type: 'HOLIDAY',
      items: [{
        item_type: 'PACKAGE',
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        quantity: 1,
        item_snapshot: { type: 'HOLIDAY', is_demo: true },
      }],
      start_date: '2027-03-01',
      end_date: '2027-03-08',
    });

    component.loading.set(true);
    harness.fixture.detectChanges();
    const searchButton = harness.fixture.nativeElement.querySelector(
      'travel-search-form button[type="submit"]',
    ) as HTMLButtonElement;
    expect(searchButton.disabled).toBe(false);
    expect(searchButton.textContent).toContain('Search trips');
    component.loading.set(false);
  });

  it('guides Catalog holiday bookings to a future date inside the package window', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create(
      '/search/holidays?destination=Paris&flexible=true',
    );
    const component = harness.routeDebugElement!.componentInstance as SearchPageComponent;
    const bookingFlow = TestBed.inject(BookingFlowService);
    const searchRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/holidays'),
    );
    searchRequest.flush({
      items: [{
        id: '00000000-0000-4000-8000-000000000003',
        source_item_id: '00000000-0000-4000-8000-000000000003',
        source: 'catalog',
        is_bookable: true,
        is_ai_generated: false,
        name: 'Paris City Break',
        destination: 'Paris',
        description: 'A seeded Catalog package.',
        duration_days: 5,
        price: 680,
        currency: 'EUR',
        rating: 4.5,
        package_type: 'CITY',
        included_items: ['Hotel', 'Tour'],
        available_from: '2027-03-20',
        available_to: '2027-06-20',
        start_date: null,
        end_date: null,
        item_snapshot: { type: 'HOLIDAY', id: '00000000-0000-4000-8000-000000000003' },
        indicative_price: false,
      }],
      page: 1,
      page_size: 20,
      total: 1,
      pages: 1,
      source: 'catalog',
      recommendations: [],
    });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    const bookButton = harness.fixture.nativeElement.querySelector(
      '.holiday-book-button',
    ) as HTMLButtonElement;
    bookButton.click();
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    const startDateInput = harness.fixture.nativeElement.querySelector(
      '#start_date',
    ) as HTMLInputElement;
    expect(harness.fixture.nativeElement.textContent).toContain(
      'Choose a future start date between 2027-03-20 and 2027-06-20 above',
    );
    expect(harness.fixture.nativeElement.querySelectorAll('.holiday-book-button')).toHaveLength(1);
    expect(harness.fixture.nativeElement.ownerDocument.activeElement).toBe(startDateInput);
    expect(bookingFlow.draft()).toBeNull();

    component.searchForm.controls['start_date'].setValue('2027-03-19');
    bookButton.click();
    expect(harness.fixture.nativeElement.textContent).toContain(
      'Choose a future start date between 2027-03-20 and 2027-06-20 above',
    );
    expect(bookingFlow.draft()).toBeNull();

    component.searchForm.controls['start_date'].setValue('2027-04-01');
    bookButton.click();
    harness.fixture.detectChanges();
    expect(bookingFlow.draft()).toMatchObject({
      booking_type: 'HOLIDAY',
      items: [{
        item_type: 'PACKAGE',
        source_item_id: '00000000-0000-4000-8000-000000000003',
      }],
      start_date: '2027-04-01',
    });
    expect(harness.fixture.nativeElement.textContent).not.toContain(
      'Choose a future start date',
    );
    expect(harness.fixture.nativeElement.querySelector('travel-error')).toBeNull();
  });

  it('returns broad Catalog and AI demo holidays together as selectable packages', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create('/search/holidays');
    const response = {
      items: [{
        id: '00000000-0000-4000-8000-000000000003',
        source_item_id: '00000000-0000-4000-8000-000000000003',
        source: 'catalog',
        is_bookable: true,
        is_ai_generated: false,
        name: 'London City Break',
        destination: 'London',
        description: 'A seeded Catalog package.',
        duration_days: 4,
        price: 780,
        currency: 'GBP',
        rating: 4.5,
        package_type: 'CITY',
        included_items: ['Hotel'],
        available_from: '2026-01-01',
        available_to: '2035-12-31',
        start_date: null,
        end_date: null,
        item_snapshot: { type: 'HOLIDAY', id: '00000000-0000-4000-8000-000000000003' },
        available_until: '2035-12-31',
        indicative_price: false,
      }, {
        id: 'ai_0123456789abcdef0123456789abcdef',
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        source: 'ai_generated',
        is_bookable: true,
        is_ai_generated: true,
        name: 'Spring temples and gardens',
        destination: 'Kyoto',
        description: 'A fictional week among temples and gardens.',
        duration_days: 6,
        price: 1850,
        currency: 'GBP',
        rating: 4.6,
        package_type: 'Cultural',
        included_items: ['Hotel', 'Breakfast', 'Garden visits'],
        available_from: '2027-01-01',
        available_to: '2027-11-01',
        start_date: '2027-03-01',
        end_date: '2027-03-07',
        item_snapshot: {
          type: 'HOLIDAY',
          id: 'ai_0123456789abcdef0123456789abcdef',
          name: 'Spring temples and gardens',
          price: '1850',
          currency: 'GBP',
          is_demo: true,
        },
        indicative_price: false,
      }],
      page: 1,
      page_size: 20,
      total: 2,
      pages: 1,
      source: 'mixed' as const,
      recommendations: [],
    };

    const searchButton = harness.fixture.nativeElement.querySelector(
      'travel-search-form button[type="submit"]',
    ) as HTMLButtonElement;
    expect(searchButton.disabled).toBe(false);
    searchButton.click();
    await harness.fixture.whenStable();

    const searchRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/holidays'),
    );
    expect(searchRequest.request.params.has('destination')).toBe(false);
    expect(searchRequest.request.params.get('flexible')).toBe('true');
    searchRequest.flush(response);
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    expect(harness.fixture.nativeElement.textContent).toContain('2 holiday packages');
    expect(harness.fixture.nativeElement.textContent).toContain('Catalog + AI demo packages');
    expect(harness.fixture.nativeElement.textContent).toContain('Spring temples and gardens');
    expect(harness.fixture.nativeElement.textContent).toContain('1,850');
    expect(harness.fixture.nativeElement.textContent).toContain('AI demo package');
    expect(harness.fixture.nativeElement.querySelectorAll('travel-result-card').length).toBe(2);
    expect(harness.fixture.nativeElement.querySelectorAll('.holiday-book-button').length).toBe(2);

  });

  it('re-enables holiday search with an actionable error when the request stalls', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    vi.useFakeTimers();
    const harness = await RouterTestingHarness.create('/search/holidays?destination=London');
    const request = http.expectOne(
      (candidate) => candidate.url.endsWith('/api/v1/search/holidays'),
    );
    expect(request.request.params.get('destination')).toBe('London');

    await vi.advanceTimersByTimeAsync(100_000);
    harness.fixture.detectChanges();

    const searchButton = harness.fixture.nativeElement.querySelector(
      'travel-search-form button[type="submit"]',
    ) as HTMLButtonElement;
    expect(searchButton.disabled).toBe(false);
    expect(harness.fixture.nativeElement.textContent).toContain('Holiday search took too long');
  });

  it('defaults holiday search to flexible dates and lets advanced matching use exact dates', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create('/search/holidays?destination=Lisbon');
    const component = harness.routeDebugElement!.componentInstance as SearchPageComponent;

    const flexibleRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/holidays'),
    );
    expect(flexibleRequest.request.params.get('flexible')).toBe('true');
    flexibleRequest.flush({
      items: [], page: 1, page_size: 20, total: 0, pages: 0,
      source: 'catalog', recommendations: [],
    });
    await harness.fixture.whenStable();
    harness.fixture.detectChanges();

    const searchButton = harness.fixture.nativeElement.querySelector(
      'travel-search-form button[type="submit"]',
    ) as HTMLButtonElement;
    expect(searchButton.disabled).toBe(false);
    const toggle = harness.fixture.nativeElement.querySelector('#exact-dates') as HTMLInputElement;
    expect(toggle.checked).toBe(false);
    toggle.click();
    harness.fixture.detectChanges();
    expect(component.searchForm.controls['exact_dates'].value).toBe(true);
    component.submitSearch();
    await harness.fixture.whenStable();

    const exactRequest = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/holidays'),
    );
    expect(exactRequest.request.params.get('flexible')).toBe('false');
    exactRequest.flush({
      items: [], page: 1, page_size: 20, total: 0, pages: 0,
      source: 'catalog', recommendations: [],
    });
  });
});
