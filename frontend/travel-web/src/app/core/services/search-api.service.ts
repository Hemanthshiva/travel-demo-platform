import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  CombinedSearchResults,
  Suggestion,
  FlightResult,
  HolidaySearchResponse,
  HotelResult,
  Page,
  SearchKind,
  SearchParameters,
} from '../models/api.models';
import { apiUrl, toHttpParams } from './api-url';

@Injectable({ providedIn: 'root' })
export class SearchApiService {
  private readonly http = inject(HttpClient);

  flights(params: SearchParameters): Observable<Page<FlightResult>> {
    return this.http.get<Page<FlightResult>>(apiUrl('search/flights'), {
      params: toHttpParams(params),
    });
  }

  hotels(params: SearchParameters): Observable<Page<HotelResult>> {
    return this.http.get<Page<HotelResult>>(apiUrl('search/hotels'), {
      params: toHttpParams(params),
    });
  }

  holidays(params: SearchParameters): Observable<HolidaySearchResponse> {
    return this.http.get<HolidaySearchResponse>(apiUrl('search/holidays'), {
      params: toHttpParams(params),
    });
  }

  combined(params: SearchParameters): Observable<CombinedSearchResults> {
    return this.http.get<CombinedSearchResults>(apiUrl('search/combined'), {
      params: toHttpParams(params),
    });
  }

  suggestions(query: string, limit = 8): Observable<{ items: Suggestion[] }> {
    return this.http.get<{ items: Suggestion[] }>(apiUrl('search/suggestions'), {
      params: toHttpParams({ q: query, limit }),
    });
  }

  run(kind: SearchKind, params: SearchParameters) {
    switch (kind) {
      case 'flight': return this.flights(params);
      case 'hotel': return this.hotels(params);
      case 'holiday': return this.holidays(params);
      case 'combined': return this.combined(params);
    }
  }
}
