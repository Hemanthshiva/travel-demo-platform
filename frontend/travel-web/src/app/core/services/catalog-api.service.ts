import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { Airport, CatalogHolidayResult, CatalogSearchParams, Page, Promotion } from '../models/api.models';
import { apiUrl, toHttpParams } from './api-url';

@Injectable({ providedIn: 'root' })
export class CatalogApiService {
  private readonly http = inject(HttpClient);

  airports(params: CatalogSearchParams = {}): Observable<Page<Airport>> {
    return this.http.get<Page<Airport>>(apiUrl('airports'), {
      params: toHttpParams({ ...params }),
    });
  }

  featuredHolidays(pageSize = 3): Observable<Page<CatalogHolidayResult>> {
    return this.http.get<Page<CatalogHolidayResult>>(apiUrl('holidays/featured'), {
      params: toHttpParams({ page: 1, page_size: pageSize }),
    });
  }

  popularHolidays(pageSize = 6): Observable<Page<CatalogHolidayResult>> {
    return this.http.get<Page<CatalogHolidayResult>>(apiUrl('holidays/popular'), {
      params: toHttpParams({ page: 1, page_size: pageSize }),
    });
  }

  promotions(pageSize = 6): Observable<Page<Promotion>> {
    return this.http.get<Page<Promotion>>(apiUrl('promotions'), {
      params: toHttpParams({ page: 1, page_size: pageSize }),
    });
  }
}
