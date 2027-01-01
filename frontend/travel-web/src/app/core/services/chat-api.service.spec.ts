import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { ChatApiService } from './chat-api.service';

describe('ChatApiService', () => {
  let http: HttpTestingController;

  afterEach(() => http.verify());

  it('posts a message to the chat endpoint', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const chat = TestBed.inject(ChatApiService);
    const reply = { reply: 'Here are your bookings.', bookings: [] };

    chat.send('my bookings').subscribe((response) => {
      expect(response).toEqual(reply);
    });

    const request = http.expectOne((candidate) => candidate.url.endsWith('/api/v1/chat'));
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({ message: 'my bookings' });
    request.flush(reply);
  });
});
