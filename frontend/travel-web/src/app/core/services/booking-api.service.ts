import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  Booking,
  BookingQuote,
  BookingStatus,
  BookingType,
  CancellationResult,
  CreateBookingRequest,
  Page,
  QuoteRequest,
  BookingUpdate,
  PaymentSelection,
} from '../models/api.models';
import { apiUrl, toHttpParams } from './api-url';

@Injectable({ providedIn: 'root' })
export class BookingApiService {
  private readonly http = inject(HttpClient);

  quote(body: QuoteRequest): Observable<BookingQuote> {
    return this.http.post<BookingQuote>(apiUrl('bookings/quote'), body);
  }

  create(body: CreateBookingRequest, idempotencyKey = crypto.randomUUID()): Observable<Booking> {
    return this.http.post<Booking>(apiUrl('bookings'), body, {
      headers: new HttpHeaders({ 'Idempotency-Key': idempotencyKey }),
    });
  }

  list(filters: {
    page?: number;
    page_size?: number;
    status?: BookingStatus;
    booking_type?: BookingType;
    from_date?: string;
    to_date?: string;
  } = {}): Observable<Page<Booking>> {
    return this.http.get<Page<Booking>>(apiUrl('bookings'), {
      params: toHttpParams(filters),
    });
  }

  get(id: string): Observable<Booking> {
    return this.http.get<Booking>(apiUrl(`bookings/${encodeURIComponent(id)}`));
  }

  update(id: string, body: BookingUpdate): Observable<Booking> {
    return this.http.patch<Booking>(apiUrl(`bookings/${encodeURIComponent(id)}`), body);
  }

  retryPayment(id: string, body: PaymentSelection, idempotencyKey: string): Observable<Booking> {
    return this.http.post<Booking>(
      apiUrl(`bookings/${encodeURIComponent(id)}/payment`),
      body,
      { headers: new HttpHeaders({ 'Idempotency-Key': idempotencyKey }) },
    );
  }

  cancel(id: string, reason: string, idempotencyKey: string): Observable<CancellationResult> {
    return this.http.post<CancellationResult>(
      apiUrl(`bookings/${encodeURIComponent(id)}/cancel`),
      reason ? { reason } : {},
      { headers: new HttpHeaders({ 'Idempotency-Key': idempotencyKey }) },
    );
  }
}
