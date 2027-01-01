import { ChangeDetectionStrategy, Component, Input } from '@angular/core';

@Component({
  selector: 'travel-empty-state',
  standalone: true,
  template: `<section class="empty card"><span class="empty-icon" aria-hidden="true">✦</span><h3>{{ title }}</h3><p>{{ message }}</p><ng-content /></section>`,
  styles: [`.empty { display: grid; justify-items: center; text-align: center; padding: 2.5rem 1rem; } .empty h3 { margin: .3rem 0; } .empty p { max-width: 36rem; margin-bottom: .4rem; color: var(--muted); } .empty-icon { display: grid; place-items: center; width: 2.6rem; height: 2.6rem; margin-bottom: .6rem; color: var(--brand); border-radius: 50%; background: #e7f2ec; font-size: 1.2rem; }`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EmptyStateComponent {
  @Input() title = 'Nothing here yet';
  @Input() message = 'Try a different search or come back soon.';
}
