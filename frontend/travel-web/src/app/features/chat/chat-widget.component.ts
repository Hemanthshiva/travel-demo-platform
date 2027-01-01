import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { AuthService } from '../../core/auth/auth.service';
import { ChatPanelComponent } from './chat-panel.component';

@Component({
  selector: 'travel-chat-widget',
  standalone: true,
  imports: [ChatPanelComponent],
  template: `
    @if (auth.isAuthenticated()) {
      @if (open()) {
        <section class="chat-drawer" aria-label="Booking assistant chat">
          <button class="close-button" type="button" aria-label="Close chat" (click)="open.set(false)">×</button>
          <travel-chat-panel />
        </section>
      }
      <button
        class="chat-toggle"
        type="button"
        [attr.aria-expanded]="open()"
        aria-controls="booking-chat"
        (click)="open.update((value) => !value)"
      >
        {{ open() ? 'Close chat' : 'Booking help' }}
      </button>
    }
  `,
  styles: [`
    .chat-toggle { position: fixed; z-index: 1000; right: 1.25rem; bottom: 1.25rem; padding: .85rem 1.1rem; border: 0; border-radius: 999px; color: white; background: var(--brand, #176b4d); box-shadow: 0 4px 16px #0003; font: inherit; font-weight: 700; cursor: pointer; }
    .chat-drawer { position: fixed; z-index: 999; right: 1.25rem; bottom: 5.5rem; display: flex; flex-direction: column; width: min(24rem, calc(100vw - 2rem)); height: min(36rem, calc(100vh - 8rem)); overflow: hidden; border: 1px solid var(--border, #d7dfd9); border-radius: .85rem; background: white; box-shadow: 0 12px 36px #0003; }
    .chat-drawer travel-chat-panel { flex: 1; min-height: 0; }
    .close-button { position: absolute; z-index: 2; top: .7rem; right: .75rem; width: 2rem; height: 2rem; padding: 0; border: 0; border-radius: 50%; color: inherit; background: transparent; font-size: 1.5rem; cursor: pointer; }
    @media (max-width: 480px) { .chat-drawer { right: .5rem; bottom: 5rem; width: calc(100vw - 1rem); height: calc(100vh - 6rem); } .chat-toggle { right: .75rem; bottom: .75rem; } }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChatWidgetComponent {
  readonly auth = inject(AuthService);
  readonly open = signal(false);
}
