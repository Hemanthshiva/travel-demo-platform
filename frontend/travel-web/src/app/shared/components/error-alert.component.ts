import { ChangeDetectionStrategy, Component, Input } from '@angular/core';

@Component({
  selector: 'travel-error',
  standalone: true,
  template: `<div class="error-banner" role="alert"><strong>Something went wrong.</strong> {{ message }}</div>`,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ErrorAlertComponent {
  @Input({ required: true }) message = '';
}
