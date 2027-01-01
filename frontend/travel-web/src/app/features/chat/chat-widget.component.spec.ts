import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { AuthService } from '../../core/auth/auth.service';
import { ChatApiService } from '../../core/services/chat-api.service';
import { ChatWidgetComponent } from './chat-widget.component';

describe('ChatWidgetComponent', () => {
  it('does not render for unauthenticated users', () => {
    TestBed.configureTestingModule({
      imports: [ChatWidgetComponent],
      providers: [
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
        { provide: ChatApiService, useValue: { send: () => { throw new Error('not expected'); } } },
      ],
    });
    const fixture = TestBed.createComponent(ChatWidgetComponent);
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('button')).toBeNull();
  });
});
