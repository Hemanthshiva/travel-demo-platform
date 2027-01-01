import { DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ChatResponse } from '../../core/models/api.models';
import { ChatApiService } from '../../core/services/chat-api.service';

type ChatBooking = NonNullable<ChatResponse['bookings']>[number];

interface ChatMessage {
  role: 'assistant' | 'user';
  text: string;
  bookings?: ChatBooking[];
}

@Component({
  selector: 'travel-chat-panel',
  standalone: true,
  imports: [DecimalPipe, FormsModule, RouterLink],
  template: `
    <section id="booking-chat" class="chat-panel" aria-label="Booking assistant">
      <header class="chat-header">
        <div>
          <h2>Booking assistant</h2>
          <p>Ask about your next trip, bookings, or a reference</p>
        </div>
      </header>
      <div class="messages" aria-live="polite" aria-relevant="additions text">
        @for (message of messages(); track $index) {
          <article class="message" [class.user-message]="message.role === 'user'">
            <p>{{ message.text }}</p>
            @for (booking of message.bookings ?? []; track booking.id) {
              <section class="booking-card" [attr.aria-label]="'Booking ' + booking.booking_reference">
                <h3>{{ booking.booking_reference }}</h3>
                <p>{{ booking.booking_type }} · {{ booking.status }}</p>
                <p>{{ booking.start_date }}@if (booking.end_date) { – {{ booking.end_date }} }</p>
                <p>Total: {{ booking.total_amount | number:'1.2-2' }} {{ booking.currency }}</p>
                @if (booking.items.length) {
                  <ul>
                    @for (item of booking.items; track item.id) {
                      <li>{{ itemName(item) }} × {{ item.quantity }}</li>
                    }
                  </ul>
                }
                @if (booking.travellers.length) {
                  <p>Travellers: {{ travellerNames(booking) }}</p>
                }
                <a [routerLink]="['/bookings', booking.id]">View booking</a>
              </section>
            }
          </article>
        }
        @if (sending()) {
          <p class="sending" role="status">Checking your bookings…</p>
        }
      </div>
      @if (error()) {
        <p class="error" role="alert">{{ error() }}</p>
      }
      <form class="composer" (ngSubmit)="send()">
        <label for="chat-message">Your message</label>
        <div class="composer-row">
          <input
            id="chat-message"
            name="message"
            type="text"
            maxlength="500"
            autocomplete="off"
            [ngModel]="draft()"
            (ngModelChange)="draft.set($event)"
            placeholder="Try: what's my next trip?"
          />
          <button type="submit" [disabled]="sending() || !draft().trim()">Send</button>
        </div>
      </form>
    </section>
  `,
  styles: [`
    :host { display: block; min-height: 0; }
    .chat-panel { display: flex; flex-direction: column; min-height: 24rem; height: 100%; overflow: hidden; background: #fff; }
    .chat-header { padding: 1rem 1.25rem; border-bottom: 1px solid #163a41; color: #fff; background: #0f292e; }
    h2, h3, p { margin: 0; }
    .chat-header h2 { color: #fff; font-size: 1.05rem; }
    .chat-header p { margin-top: .2rem; color: #b8c9ca; font-size: .75rem; }
    .messages { flex: 1; min-height: 12rem; overflow: auto; display: flex; flex-direction: column; gap: .75rem; padding: 1rem; background: #f7f9fa; }
    .message { align-self: flex-start; max-width: 92%; padding: .75rem; border: 1px solid #e3e9ed; border-radius: .75rem .75rem .75rem .2rem; background: #fff; }
    .message > p { line-height: 1.45; }
    .user-message { align-self: flex-end; border-color: #0f292e; border-radius: .75rem .75rem .2rem .75rem; color: white; background: #0f292e; }
    .booking-card { margin-top: .65rem; padding: .75rem; border: 1px solid #dfe8e4; border-radius: .6rem; background: #f8fbf9; color: #26384a; }
    .booking-card h3 { font-size: .95rem; }
    .booking-card p, .booking-card ul { margin: .3rem 0; }
    .booking-card ul { padding-left: 1.25rem; }
    .booking-card a { display: inline-block; margin-top: .25rem; color: #167451; font-weight: 700; }
    .composer { padding: .75rem 1rem 1rem; border-top: 1px solid #e1e8ed; background: #fff; }
    .composer label { display: block; margin-bottom: .35rem; color: #43546a; font-size: .75rem; font-weight: 700; }
    .composer-row { display: flex; gap: .5rem; }
    input { flex: 1; min-width: 0; padding: .7rem; border: 1px solid #d8e1e9; border-radius: .55rem; font: inherit; }
    button { padding: .65rem 1rem; border: 0; border-radius: .55rem; color: white; background: #1a56db; font: inherit; font-weight: 700; cursor: pointer; }
    button:disabled { cursor: not-allowed; opacity: .6; }
    .error { margin: 0; padding: .5rem 1rem; color: #8c1d18; }
    .sending { align-self: flex-start; color: var(--muted, #59635e); }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChatPanelComponent {
  private readonly chatApi = inject(ChatApiService);
  private readonly destroyRef = inject(DestroyRef);
  readonly draft = signal('');
  readonly sending = signal(false);
  readonly error = signal('');
  readonly messages = signal<ChatMessage[]>([
    {
      role: 'assistant',
      text: 'Hi! I can find your next trip, list your bookings, or look up a booking reference.',
    },
  ]);

  send(): void {
    const message = this.draft().trim();
    if (!message || this.sending()) return;

    this.draft.set('');
    this.error.set('');
    this.messages.update((messages) => [...messages, { role: 'user', text: message }]);
    this.sending.set(true);
    this.chatApi.send(message).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (response) => {
        this.addResponse(response);
        this.sending.set(false);
      },
      error: () => {
        this.error.set('Your message could not be sent. Please try again.');
        this.sending.set(false);
      },
    });
  }

  travellerNames(booking: ChatBooking): string {
    return booking.travellers
      .map((traveller) => `${traveller.first_name} ${traveller.last_name}`)
      .join(', ');
  }

  itemName(item: ChatBooking['items'][number]): string {
    const displayName = item.item_snapshot['display_name'];
    return typeof displayName === 'string' ? displayName : item.item_type;
  }

  private addResponse(response: ChatResponse): void {
    this.messages.update((messages) => [
      ...messages,
      { role: 'assistant', text: response.reply, bookings: response.bookings ?? undefined },
    ]);
  }
}
