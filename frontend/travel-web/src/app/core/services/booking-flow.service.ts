import { Injectable, signal } from '@angular/core';
import { BookingType, QuoteItemInput } from '../models/api.models';

export interface BookingDraft {
  booking_type: BookingType;
  items: QuoteItemInput[];
  start_date: string;
  end_date?: string;
  traveller_count: number;
  room_count: number;
  guest_count: number;
}

@Injectable({ providedIn: 'root' })
export class BookingFlowService {
  private readonly activeDraft = signal<BookingDraft | null>(null);
  readonly draft = this.activeDraft.asReadonly();

  begin(draft: BookingDraft): void {
    this.activeDraft.set(draft);
  }

  clear(): void {
    this.activeDraft.set(null);
  }
}
