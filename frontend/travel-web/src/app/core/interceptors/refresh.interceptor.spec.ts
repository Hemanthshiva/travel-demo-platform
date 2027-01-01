import { HttpClient, HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { AuthService } from '../auth/auth.service';
import { TokenResponse } from '../models/api.models';
import { authTokenInterceptor } from './auth.interceptor';
import { refreshInterceptor } from './refresh.interceptor';

const freshTokens: TokenResponse = {
  access_token: 'fresh-access', refresh_token: 'fresh-refresh', token_type: 'bearer', expires_in: 300,
  user: { id: 'u1', email: 'a@example.test', first_name: 'A', last_name: 'User', role: 'CUSTOMER', is_active: true, created_at: '', updated_at: '' },
};

describe('refreshInterceptor', () => {
  let http: HttpTestingController;
  let client: HttpClient;
  let router: Router;
  let authMock: { accessToken: string; hasRefreshToken: boolean; refresh: ReturnType<typeof vi.fn>; clearSession: ReturnType<typeof vi.fn> };

  beforeEach(() => {
    authMock = { accessToken: 'expired-access', hasRefreshToken: true, refresh: vi.fn(), clearSession: vi.fn() };
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(withInterceptors([authTokenInterceptor, refreshInterceptor])), provideHttpClientTesting(), { provide: AuthService, useValue: authMock }],
    });
    http = TestBed.inject(HttpTestingController);
    client = TestBed.inject(HttpClient);
    router = TestBed.inject(Router);
  });

  afterEach(() => { http.verify(); vi.restoreAllMocks(); });

  it('refreshes once after a 401 and retries using the new access token', () => {
    authMock.refresh.mockReturnValue(of(freshTokens));
    let received: unknown;
    client.get('http://localhost:8000/api/v1/user/profile').subscribe((value) => received = value);
    const original = http.expectOne('http://localhost:8000/api/v1/user/profile');
    expect(original.request.headers.get('Authorization')).toBe('Bearer expired-access');
    original.flush({}, { status: 401, statusText: 'Unauthorized' });
    const retry = http.expectOne('http://localhost:8000/api/v1/user/profile');
    expect(retry.request.headers.get('Authorization')).toBe('Bearer fresh-access');
    retry.flush({ ok: true });
    expect(received).toEqual({ ok: true });
    expect(authMock.refresh).toHaveBeenCalledTimes(1);
  });

  it('clears the session and redirects when refresh fails', () => {
    authMock.refresh.mockReturnValue(throwError(() => new HttpErrorResponse({ status: 401 })));
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    client.get('http://localhost:8000/api/v1/user/profile').subscribe({ error: () => undefined });
    http.expectOne('http://localhost:8000/api/v1/user/profile').flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(authMock.clearSession).toHaveBeenCalled();
    expect(navigate).toHaveBeenCalledWith(['/login'], { queryParams: { returnUrl: '/' } });
  });

  it('does not clear a newer login when an older request refresh fails', () => {
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    authMock.refresh.mockImplementation(() => {
      authMock.accessToken = 'new-login-access';
      return throwError(() => new HttpErrorResponse({ status: 401 }));
    });

    client.get('http://localhost:8000/api/v1/user/profile').subscribe({ error: () => undefined });
    http.expectOne('http://localhost:8000/api/v1/user/profile').flush(
      {},
      { status: 401, statusText: 'Unauthorized' },
    );

    expect(authMock.clearSession).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
    expect(authMock.accessToken).toBe('new-login-access');
  });
});
