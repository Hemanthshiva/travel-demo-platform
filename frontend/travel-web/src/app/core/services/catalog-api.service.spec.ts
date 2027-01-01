import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { CatalogApiService } from './catalog-api.service';

describe('CatalogApiService holiday catalog', () => {
  let http: HttpTestingController;

  afterEach(() => http.verify());

  it('requests featured and popular holiday pages with their requested sizes', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const catalog = TestBed.inject(CatalogApiService);

    catalog.featuredHolidays(3).subscribe();
    catalog.popularHolidays(6).subscribe();

    const featured = http.expectOne(
      (request) => request.url.endsWith('/api/v1/holidays/featured'),
    );
    const popular = http.expectOne(
      (request) => request.url.endsWith('/api/v1/holidays/popular'),
    );
    expect(featured.request.params.get('page')).toBe('1');
    expect(featured.request.params.get('page_size')).toBe('3');
    expect(popular.request.params.get('page')).toBe('1');
    expect(popular.request.params.get('page_size')).toBe('6');
    featured.flush({ items: [], page: 1, page_size: 3, total: 0, pages: 0 });
    popular.flush({ items: [], page: 1, page_size: 6, total: 0, pages: 0 });
  });
});
