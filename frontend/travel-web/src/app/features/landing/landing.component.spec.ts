import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { afterEach, describe, expect, it } from 'vitest';
import { LandingComponent } from './landing.component';

describe('LandingComponent featured holidays', () => {
  let http: HttpTestingController;

  afterEach(() => http.verify());

  it('loads featured packages without dates and falls back to popular packages', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(LandingComponent);
    fixture.detectChanges();

    const featured = http.expectOne(
      (request) => request.url.endsWith('/api/v1/holidays/featured'),
    );
    expect(featured.request.params.has('start_date')).toBe(false);
    expect(featured.request.params.has('destination')).toBe(false);
    featured.flush({ items: [], page: 1, page_size: 3, total: 0, pages: 0 });

    const popularRequests = http.match(
      (request) => request.url.endsWith('/api/v1/holidays/popular'),
    );
    expect(popularRequests).toHaveLength(2);
    const fallback = popularRequests.find(
      (request) => request.request.params.get('page_size') === '3',
    );
    const destinations = popularRequests.find(
      (request) => request.request.params.get('page_size') === '6',
    );
    expect(fallback).toBeDefined();
    expect(destinations).toBeDefined();

    fallback!.flush({
      items: [{
        name: 'Kyoto Spring Escape',
        destination: 'Kyoto',
        description: 'A fictional spring trip.',
        duration_days: 7,
        price: 1200,
        currency: 'GBP',
        rating: 4.8,
        package_type: 'CULTURAL',
        included_items: ['Accommodation'],
        available_from: '2027-03-20',
        available_until: '2027-06-20',
        is_featured: false,
        flexible_dates: true,
        season_tags: 'spring,cultural',
        popularity_score: 90,
        is_ai_generated: false,
        indicative_price: false,
      }],
      page: 1,
      page_size: 3,
      total: 1,
      pages: 1,
    });
    destinations!.flush({ items: [], page: 1, page_size: 6, total: 0, pages: 0 });
    const promotions = http.expectOne(
      (request) => request.url.endsWith('/api/v1/promotions'),
    );
    promotions.flush({ items: [], page: 1, page_size: 6, total: 0, pages: 0 });

    await fixture.whenStable();
    expect(fixture.componentInstance.packages().map((holiday) => holiday.destination)).toEqual([
      'Kyoto',
    ]);
  });

  it('loads clearly labeled AI examples when featured and popular catalog data are empty', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(LandingComponent);
    fixture.detectChanges();

    http.expectOne((request) => request.url.endsWith('/api/v1/holidays/featured')).flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
    });
    const popularRequests = http.match(
      (request) => request.url.endsWith('/api/v1/holidays/popular'),
    );
    expect(popularRequests).toHaveLength(2);
    popularRequests.find((request) => request.request.params.get('page_size') === '3')!.flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
    });
    popularRequests.find((request) => request.request.params.get('page_size') === '6')!.flush({
      items: [], page: 1, page_size: 6, total: 0, pages: 0,
    });

    const search = http.expectOne(
      (request) => request.url.endsWith('/api/v1/search/holidays'),
    );
    expect(search.request.params.get('flexible')).toBe('true');
    expect(search.request.params.get('page_size')).toBe('3');
    search.flush({
      items: [{
        id: 'ai_0123456789abcdef0123456789abcdef',
        source_item_id: 'ai_0123456789abcdef0123456789abcdef',
        source: 'ai_generated',
        is_bookable: true,
        is_ai_generated: true,
        name: 'Kyoto Garden Escape',
        destination: 'Kyoto',
        description: 'A fictional trip with a demo package snapshot.',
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
          name: 'Kyoto Garden Escape',
          price: '1850',
          currency: 'GBP',
          is_demo: true,
        },
        indicative_price: false,
      }],
      page: 1,
      page_size: 3,
      total: 1,
      pages: 1,
      source: 'groq',
      recommendations: [],
    });
    http.expectOne((request) => request.url.endsWith('/api/v1/promotions')).flush({
      items: [], page: 1, page_size: 6, total: 0, pages: 0,
    });

    await fixture.whenStable();
    fixture.detectChanges();

    expect(fixture.componentInstance.packages()).toHaveLength(1);
    expect(fixture.componentInstance.hasAiGeneratedPackages).toBe(true);
    expect(fixture.nativeElement.textContent).toContain('AI demo package');
    expect(fixture.nativeElement.textContent).toContain('bookable with their displayed demo snapshot price');
    expect(fixture.nativeElement.textContent).not.toContain('AI-Generated Example');
    expect(fixture.nativeElement.textContent).toContain('1,850');
    expect(fixture.nativeElement.textContent).toContain('/ person');
  });

  it('routes the homepage package form to holiday search with the selected trip criteria', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    const fixture = TestBed.createComponent(LandingComponent);
    fixture.detectChanges();

    http.expectOne((request) => request.url.endsWith('/api/v1/holidays/featured')).flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
    });
    const popularRequests = http.match(
      (request) => request.url.endsWith('/api/v1/holidays/popular'),
    );
    popularRequests.find((request) => request.request.params.get('page_size') === '3')!.flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
    });
    popularRequests.find((request) => request.request.params.get('page_size') === '6')!.flush({
      items: [], page: 1, page_size: 6, total: 0, pages: 0,
    });
    http.expectOne((request) => request.url.endsWith('/api/v1/search/holidays')).flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
      source: 'catalog', recommendations: [],
    });
    http.expectOne((request) => request.url.endsWith('/api/v1/promotions')).flush({
      items: [], page: 1, page_size: 6, total: 0, pages: 0,
    });
    await fixture.whenStable();

    fixture.componentInstance.searchForm.patchValue({
      destination: 'Paris',
      start_date: '2027-01-10',
      return_date: '2027-01-17',
      travellers: '2',
      flexible: true,
    });
    fixture.componentInstance.searchPackages();

    expect(navigate).toHaveBeenCalledWith(['/search/holidays'], {
      queryParams: {
        destination: 'Paris',
        start_date: '2027-01-10',
        duration_days: 8,
        travellers: 2,
        flexible: true,
      },
    });
  });

  it('rejects an earlier return date on the homepage form', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate');
    const fixture = TestBed.createComponent(LandingComponent);
    fixture.componentInstance.searchForm.patchValue({
      start_date: '2027-01-10',
      return_date: '2027-01-09',
    });

    fixture.componentInstance.searchPackages();

    expect(fixture.componentInstance.searchForm.hasError('invalidDateRange')).toBe(true);
    expect(navigate).not.toHaveBeenCalled();
    http.expectOne((request) => request.url.endsWith('/api/v1/holidays/featured')).flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
    });
    http.match((request) => request.url.endsWith('/api/v1/holidays/popular')).forEach((request) => {
      const pageSize = Number(request.request.params.get('page_size'));
      request.flush({ items: [], page: 1, page_size: pageSize, total: 0, pages: 0 });
    });
    await Promise.resolve();
    http.expectOne((request) => request.url.endsWith('/api/v1/search/holidays')).flush({
      items: [], page: 1, page_size: 3, total: 0, pages: 0,
      source: 'catalog', recommendations: [],
    });
    http.expectOne((request) => request.url.endsWith('/api/v1/promotions')).flush({
      items: [], page: 1, page_size: 6, total: 0, pages: 0,
    });
  });
});
