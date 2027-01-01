import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { ChatApiService } from '../../core/services/chat-api.service';
import { ChatPanelComponent } from './chat-panel.component';

describe('ChatPanelComponent', () => {
  it('sends the message and renders the assistant reply', () => {
    TestBed.configureTestingModule({
      imports: [ChatPanelComponent],
      providers: [{
        provide: ChatApiService,
        useValue: { send: vi.fn(() => of({ reply: 'Your booking is confirmed.', bookings: null })) },
      }],
    });
    const fixture = TestBed.createComponent(ChatPanelComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    component.draft.set('show my bookings');
    component.send();
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Your booking is confirmed.');
    expect(component.sending()).toBe(false);
  });
});
