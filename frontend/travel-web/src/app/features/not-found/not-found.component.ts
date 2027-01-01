import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'travel-not-found',
  standalone: true,
  imports: [RouterLink],
  template: `<section class="page-section"><div class="container not-found"><span class="not-found-mark" aria-hidden="true">↗</span><span class="eyebrow">404 · Wrong turn</span><h1>We can’t find that page.</h1><p class="muted">The address may have changed, or the page may no longer exist.</p><a class="button-primary" routerLink="/">Back to the homepage →</a></div></section>`,
  styles: [`.not-found{box-sizing:border-box;min-height:55vh;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;padding:clamp(1.5rem,5vw,3rem);border:1px solid #e1e8ed;border-radius:1rem;background:linear-gradient(135deg,#fff,#f7faf8);box-shadow:0 12px 32px rgb(15 41 46 / 7%)}.not-found-mark{display:grid;width:3rem;height:3rem;place-items:center;margin-bottom:1.2rem;border-radius:.9rem;color:#167451;background:#e8f7ef;font-size:1.4rem}.not-found .eyebrow{color:#16835d}.not-found h1{font-size:clamp(2.5rem,7vw,5rem);max-width:12ch;margin:.5rem 0;color:#0f292e;letter-spacing:-.055em}.not-found p{max-width:36rem;line-height:1.6}.not-found .button-primary{margin-top:.7rem;border-radius:.6rem}`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NotFoundComponent {}
