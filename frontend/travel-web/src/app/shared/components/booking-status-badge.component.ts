import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { BookingStatus } from '../../core/models/api.models';

@Component({
  selector: 'travel-status-badge',
  standalone: true,
  template: `<span class="status-badge" [class]="'status-badge status-' + status.toLowerCase()">{{ status.replace('_', ' ') }}</span>`,
  styles: [`.status-badge { display: inline-flex; padding: .22rem .65rem; border-radius: 99px; font-size: .74rem; font-weight: 800; letter-spacing: .04em; text-transform: uppercase; } .status-confirmed, .status-completed { color: #14543d; background: #e0f2e6; } .status-pending { color: #76551a; background: #fff2d4; } .status-cancelled { color: #5c6770; background: #e9edf0; } .status-failed { color: #882d2d; background: #fde7e4; }`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class BookingStatusBadgeComponent {
  @Input({ required: true }) status: BookingStatus = 'PENDING';
}
