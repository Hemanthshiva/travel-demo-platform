import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';

@Component({
  selector: 'travel-loading',
  standalone: true,
  imports: [MatProgressSpinnerModule],
  template: `<div class="loading" role="status" aria-live="polite"><mat-spinner [diameter]="32" /><span>{{ message }}</span></div>`,
  styles: [`.loading { display: flex; align-items: center; justify-content: center; gap: .8rem; min-height: 8rem; color: var(--muted); }`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LoadingSpinnerComponent {
  @Input() message = 'Loading…';
}
