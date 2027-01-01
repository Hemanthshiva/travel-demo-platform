import { ChangeDetectionStrategy, Component, EventEmitter, Input, Output } from '@angular/core';
import { FormGroup, ReactiveFormsModule } from '@angular/forms';

@Component({
  selector: 'travel-filter-panel',
  standalone: true,
  imports: [ReactiveFormsModule],
  template: `
    <details class="filter-card card" [class.flight-filter-panel]="kind === 'flight'" [open]="kind === 'flight'">
      <summary>@if (kind === 'flight') { Flight filters } @else { Filter and sort } <span aria-hidden="true">⌄</span></summary>
      <form [formGroup]="form" (ngSubmit)="applied.emit()">
        <div class="form-grid">
          <div class="form-field"><label for="min-price">Minimum price</label><input id="min-price" type="number" min="0" formControlName="min_price" /></div>
          <div class="form-field"><label for="max-price">Maximum price</label><input id="max-price" type="number" min="0" formControlName="max_price" /></div>
          @if (kind === 'flight') {
            <div class="form-field"><label for="airline">Airline code</label><input id="airline" formControlName="airline" maxlength="3" /></div>
            <div class="form-field"><label for="max-stops">Maximum stops</label><select id="max-stops" formControlName="max_stops"><option value="">Any</option><option value="0">Nonstop</option><option value="1">1 stop</option><option value="2">2 stops</option></select></div>
          } @else if (kind === 'hotel') {
            <div class="form-field"><label for="stars">Minimum stars</label><select id="stars" formControlName="min_star_rating"><option value="">Any</option><option value="3">3+</option><option value="4">4+</option><option value="5">5</option></select></div>
            <div class="form-field"><label for="rating">Minimum guest rating</label><select id="rating" formControlName="guest_rating_min"><option value="">Any</option><option value="3">3+</option><option value="4">4+</option><option value="4.5">4.5+</option></select></div>
            <div class="form-field"><label for="amenities">Amenities</label><input id="amenities" formControlName="amenity" placeholder="pool, wifi" /></div>
            <div class="form-field"><label for="hotel-sort">Sort by</label><select id="hotel-sort" formControlName="sort"><option value="price">Price</option><option value="rating">Rating</option><option value="distance">Distance</option></select></div>
          } @else if (kind === 'holiday') {
            <div class="form-field"><label for="rating-min">Minimum rating</label><select id="rating-min" formControlName="rating_min"><option value="">Any</option><option value="3">3+</option><option value="4">4+</option><option value="4.5">4.5+</option></select></div>
            <div class="form-field"><label for="package-type">Package type</label><input id="package-type" formControlName="package_type" /></div>
            <div class="form-field"><label for="holiday-sort">Sort by</label><select id="holiday-sort" formControlName="sort"><option value="price">Price</option><option value="rating">Rating</option></select></div>
          }
          <div class="form-field"><label for="page-size">Results per page</label><select id="page-size" formControlName="page_size">@if (kind === 'flight') { <option value="5">5</option><option value="10">10</option> } @else { <option value="10">10</option><option value="20">20</option><option value="50">50</option> }</select></div>
        </div>
        @if (kind === 'hotel') { <label class="check-line"><input type="checkbox" formControlName="refundable_only" /> Refundable only</label> }
        <div class="action-row filter-actions"><button class="button-primary" type="submit">Apply filters</button><button class="button-quiet" type="button" (click)="cleared.emit()">Clear filters</button></div>
      </form>
    </details>
  `,
  styles: [`.filter-card { margin: 1rem 0; padding: 1rem 1.2rem; border: 1px solid #e1e8ed; border-radius: .9rem; } .flight-filter-panel { margin: 0; padding: 1rem; } .flight-filter-panel form .form-grid { grid-template-columns: 1fr; gap: .8rem; } .flight-filter-panel .filter-actions { align-items: stretch; flex-direction: column; } .flight-filter-panel .action-row button { width: 100%; } summary { display: flex; justify-content: space-between; cursor: pointer; color: #26384a; font-weight: 800; } summary span { color: #16835d; } form { padding-top: 1rem; } .filter-actions { margin-top: 1rem; } .check-line { display: inline-flex; align-items: center; gap: .5rem; margin-top: .8rem; font-size: .9rem; }`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class FilterPanelComponent {
  @Input({ required: true }) kind: 'flight' | 'hotel' | 'holiday' = 'flight';
  @Input({ required: true }) form!: FormGroup;
  @Output() applied = new EventEmitter<void>();
  @Output() cleared = new EventEmitter<void>();
}
