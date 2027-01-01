import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'travel-footer',
  standalone: true,
  imports: [RouterLink],
  template: `
    <footer class="site-footer">
      <div class="container footer-inner">
        <a class="footer-brand" routerLink="/">wayfarer<span>.</span></a>
        <p>Fictional destinations. Real good planning practice.</p>
        <span class="demo-label">Travel booking demo · No real transactions</span>
      </div>
    </footer>
  `,
  styles: [`.site-footer { margin-top: 4rem; padding: 1.7rem 0; color: #d9e8df; background: #0f292e; } .footer-inner { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: .75rem 1.5rem; } .footer-inner p { margin: 0; color: #bfd1c8; font-size: .9rem; } .footer-brand { color: white; font-weight: 850; font-size: 1.2rem; text-decoration: none; } .footer-brand span { color: #34d399; } .demo-label { color: #bfd1c8; font-size: .78rem; }`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class FooterComponent {}
