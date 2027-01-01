import { ChangeDetectionStrategy, Component } from '@angular/core';
import { ChatPanelComponent } from './chat-panel.component';

@Component({
  selector: 'travel-chat-page',
  standalone: true,
  imports: [ChatPanelComponent],
  template: `
    <section class="chat-page">
      <div class="intro">
        <p class="eyebrow">WAYFARER SUPPORT</p>
        <h1>Your booking assistant</h1>
        <p>Ask what your next trip is, list your bookings, or enter a reference for details.</p>
      </div>
      <travel-chat-panel />
    </section>
  `,
  styles: [`
    .chat-page { display: grid; grid-template-columns: minmax(15rem, .75fr) minmax(20rem, 1.25fr); gap: 1.25rem; max-width: 1240px; min-height: 34rem; margin: 2rem auto; padding: 0 20px; }
    .intro { align-self: start; padding: 1.5rem; border: 1px solid #163a41; border-radius: 1rem; color: #fff; background: #0f292e; box-shadow: 0 10px 28px rgb(15 41 46 / 10%); }
    .eyebrow { color: #72dfb7; font-size: .72rem; font-weight: 800; letter-spacing: .12em; }
    h1 { margin: .55rem 0; color: #fff; font-size: clamp(1.7rem, 3vw, 2.3rem); }
    .intro > p:last-child { margin: 0; color: #c3d1d2; font-size: .88rem; line-height: 1.65; }
    travel-chat-panel { overflow: hidden; min-height: 34rem; border: 1px solid #e1e8ed; border-radius: 1rem; background: #fff; box-shadow: 0 8px 26px rgb(15 41 46 / 8%); }
    @media (max-width: 700px) { .chat-page { grid-template-columns: 1fr; margin: 1rem auto; gap: .8rem; padding-inline: 12px; } .intro { padding: 1rem; } travel-chat-panel { min-height: 32rem; } }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChatPageComponent {}
