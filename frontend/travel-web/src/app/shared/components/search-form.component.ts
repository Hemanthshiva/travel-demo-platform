import { ChangeDetectionStrategy, Component, EventEmitter, Input, Output } from '@angular/core';
import { FormGroup, ReactiveFormsModule } from '@angular/forms';
import { SearchKind, Suggestion } from '../../core/models/api.models';

@Component({
  selector: 'travel-search-form',
  standalone: true,
  imports: [ReactiveFormsModule],
  templateUrl: './search-form.component.html',
  styleUrl: './search-form.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SearchFormComponent {
  @Input({ required: true }) kind: SearchKind = 'flight';
  @Input({ required: true }) form!: FormGroup;
  @Input() busy = false;
  @Input() suggestions: Suggestion[] = [];
  @Output() submitted = new EventEmitter<void>();
  @Output() suggestionQuery = new EventEmitter<string>();

  emitSuggestionQuery(event: Event): void {
    const target = event.target;
    if (target instanceof HTMLInputElement) this.suggestionQuery.emit(target.value);
  }

  submit(): void {
    this.form.markAllAsTouched();
    this.submitted.emit();
  }

  get heading(): string {
    const labels: Record<SearchKind, string> = {
      flight: 'Find your flight', hotel: 'Find your stay',
      holiday: 'Find your next escape', combined: 'Build a flight + stay trip',
    };
    return labels[this.kind];
  }
}
