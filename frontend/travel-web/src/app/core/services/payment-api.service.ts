import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { DemoPaymentCard, PaymentQuote, PromotionalCredit } from '../models/api.models';
import { apiUrl, toHttpParams } from './api-url';

@Injectable({ providedIn: 'root' })
export class PaymentApiService {
  private readonly http = inject(HttpClient);

  credits(): Observable<PromotionalCredit[]> {
    return this.http.get<PromotionalCredit[]>(apiUrl('payments/credits'));
  }

  cards(): Observable<DemoPaymentCard[]> {
    return this.http.get<DemoPaymentCard[]>(apiUrl('payments/cards'));
  }

  provisionDemoCards(): Observable<DemoPaymentCard[]> {
    return this.http.post<DemoPaymentCard[]>(apiUrl('payments/cards/demo'), {});
  }

  previewCredits(subtotal: number, promotionalCreditAmount: number, currency: string): Observable<PaymentQuote> {
    return this.http.post<PaymentQuote>(apiUrl('payments/credits/apply'), {
      subtotal,
      promotional_credit_amount: promotionalCreditAmount,
      currency,
    });
  }

  transactions(page = 1, pageSize = 20) {
    return this.http.get(apiUrl('payments/transactions'), {
      params: toHttpParams({ page, page_size: pageSize }),
    });
  }
}
