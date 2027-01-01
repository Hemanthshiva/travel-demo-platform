import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, EventEmitter, Input, Output } from '@angular/core';
import { FlightResult, HolidayResult, HotelResult, QuoteItemInput } from '../../core/models/api.models';
import { formatRating } from '../format-rating';
import { PricePipe } from '../pipes/price.pipe';

export type TravelResult = FlightResult | HotelResult | HolidayResult;
export type ResultKind = 'flight' | 'hotel' | 'holiday';

@Component({
  selector: 'travel-result-card',
  standalone: true,
  imports: [DatePipe, PricePipe],
  templateUrl: './result-card.component.html',
  styleUrl: './result-card.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ResultCardComponent {
  readonly formatRating = formatRating;

  @Input({ required: true }) kind: ResultKind = 'flight';
  @Input({ required: true }) item!: TravelResult;
  @Input() isSelected = false;
  @Output() selected = new EventEmitter<QuoteItemInput>();

  get flight(): FlightResult | null {
    return this.kind === 'flight' ? this.item as FlightResult : null;
  }

  get hotel(): HotelResult | null {
    return this.kind === 'hotel' ? this.item as HotelResult : null;
  }

  get holiday(): HolidayResult | null {
    return this.kind === 'holiday' ? this.item as HolidayResult : null;
  }

  get selectionId(): string | undefined {
    if ('is_bookable' in this.item && this.item.is_bookable === false) {
      return undefined;
    }
    if (this.holiday) {
      return this.holiday.source_item_id ?? this.holiday.id;
    }
    return 'source_item_id' in this.item
      ? this.item.source_item_id ?? undefined
      : undefined;
  }

  flightDurationLabel(minutes: number): string {
    const hours = Math.floor(minutes / 60);
    const remainingMinutes = minutes % 60;
    return remainingMinutes > 0 ? `${hours}h ${remainingMinutes}m` : `${hours}h`;
  }

  holidayImage(destination: string): string {
    const images: Record<string, string> = {
      paris: 'photo-1502602898657-3e91760cbb34',
      barcelona: 'photo-1583422409516-2895a77efded',
      'new york': 'photo-1496442226666-8d4d0e62e6e9',
      tokyo: 'photo-1540959733332-eab4deabeeaf',
    };
    const image = images[destination.trim().toLowerCase()] ?? 'photo-1503220317375-aaad61436b1b';
    return `https://images.unsplash.com/${image}?w=600&q=80`;
  }

  select(): void {
    const selectionId = this.selectionId;
    if (!selectionId) return;
    const itemType = this.kind === 'holiday' ? 'PACKAGE' : this.kind.toUpperCase() as 'FLIGHT' | 'HOTEL';
    const itemSnapshot = 'is_ai_generated' in this.item && this.item.is_ai_generated
      ? { item_snapshot: this.item.item_snapshot }
      : {};
    this.selected.emit({
      item_type: itemType,
      source_item_id: selectionId,
      quantity: 1,
      ...itemSnapshot,
    });
  }
}
