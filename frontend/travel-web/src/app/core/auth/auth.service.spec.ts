import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from './auth.service';
import { TokenResponse } from '../models/api.models';

@Component({ standalone: true, template: '' })
class EmptyRouteComponent {}

const tokenResponse: TokenResponse = {
  access_token: 'access-demo',
  refresh_token: 'refresh-demo',
  token_type: 'bearer',
  expires_in: 300,
  user: {
    id: 'user-1', email: 'guest@example.test', first_name: 'Taylor',
    last_name: 'Guest', role: 'CUSTOMER', is_active: true,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
  },
};

describe('AuthService', () => {
  let auth: AuthService;
  let http: HttpTestingController;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([{ path: 'login', component: EmptyRouteComponent }]),
      ],
    });
    auth = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
    auth.clearSession();
    sessionStorage.clear();
    vi.useRealTimers();
  });

  it('persists the token pair and removes it on logout', () => {
    auth.login({ email: 'guest@example.test', password: 'local-demo-password' }).subscribe();
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(tokenResponse);

    expect(auth.accessToken).toBe('access-demo');
    expect(auth.isAuthenticated()).toBe(true);
    expect(auth.displayName()).toBe('Taylor Guest');
    expect(JSON.parse(sessionStorage.getItem('wayfarer.auth.session.v1') ?? '{}')).toMatchObject({
      access_token: 'access-demo',
      refresh_token: 'refresh-demo',
      user: tokenResponse.user,
    });

    auth.logout().subscribe();
    const logout = http.expectOne('http://localhost:8000/api/v1/auth/logout');
    expect(logout.request.headers.has('Authorization')).toBe(false);
    logout.flush(null);
    expect(auth.isAuthenticated()).toBe(false);
    expect(auth.accessToken).toBeNull();
    expect(sessionStorage.getItem('wayfarer.auth.session.v1')).toBeNull();
  });

  it('restores an authenticated session after the service is recreated', () => {
    auth.login({ email: 'guest@example.test', password: 'local-demo-password' }).subscribe();
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(tokenResponse);
    http.verify();

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([{ path: 'login', component: EmptyRouteComponent }]),
      ],
    });
    auth = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);

    expect(auth.isAuthenticated()).toBe(true);
    expect(auth.accessToken).toBe('access-demo');
    expect(auth.hasRefreshToken).toBe(true);
    expect(auth.user()?.email).toBe('guest@example.test');
  });

  it('persists rotated tokens without treating background refresh as activity', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-07T20:00:00.000Z'));
    auth.login({ email: 'guest@example.test', password: 'local-demo-password' }).subscribe();
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(tokenResponse);
    const initial = JSON.parse(
      sessionStorage.getItem('wayfarer.auth.session.v1') ?? '{}',
    ) as { last_activity_at: number };

    vi.advanceTimersByTime(8 * 60 * 1000);
    auth.refresh().subscribe();
    http.expectOne('http://localhost:8000/api/v1/auth/refresh').flush({
      ...tokenResponse,
      access_token: 'rotated-access',
      refresh_token: 'rotated-refresh',
    });

    const rotated = JSON.parse(
      sessionStorage.getItem('wayfarer.auth.session.v1') ?? '{}',
    ) as { access_token: string; refresh_token: string; last_activity_at: number };
    expect(rotated).toEqual({
      access_token: 'rotated-access',
      refresh_token: 'rotated-refresh',
      user: tokenResponse.user,
      last_activity_at: initial.last_activity_at,
    });

    vi.advanceTimersByTime(7 * 60 * 1000);
    expect(auth.isAuthenticated()).toBe(false);
    const logout = http.expectOne('http://localhost:8000/api/v1/auth/logout');
    expect(logout.request.body).toEqual({ refresh_token: 'rotated-refresh' });
    logout.flush(null);
  });

  it('resets the 15-minute timeout on activity and revokes after inactivity', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-07T20:00:00.000Z'));
    auth.login({ email: 'guest@example.test', password: 'local-demo-password' }).subscribe();
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(tokenResponse);

    vi.advanceTimersByTime(14 * 60 * 1000);
    document.dispatchEvent(new KeyboardEvent('keydown'));
    vi.advanceTimersByTime(15 * 60 * 1000 - 1);
    expect(auth.isAuthenticated()).toBe(true);

    vi.advanceTimersByTime(1);
    expect(auth.isAuthenticated()).toBe(false);
    expect(sessionStorage.getItem('wayfarer.auth.session.v1')).toBeNull();
    const logout = http.expectOne('http://localhost:8000/api/v1/auth/logout');
    expect(logout.request.body).toEqual({ refresh_token: 'refresh-demo' });
    logout.flush(null);
  });

  it('does not restore a session when a refresh response arrives after idle logout', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-07T20:00:00.000Z'));
    auth.login({ email: 'guest@example.test', password: 'local-demo-password' }).subscribe();
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(tokenResponse);

    let refreshFailed = false;
    auth.refresh().subscribe({ error: () => refreshFailed = true });
    const refresh = http.expectOne('http://localhost:8000/api/v1/auth/refresh');
    vi.advanceTimersByTime(15 * 60 * 1000);
    const idleLogout = http.expectOne('http://localhost:8000/api/v1/auth/logout');
    expect(idleLogout.request.body).toEqual({ refresh_token: 'refresh-demo' });
    idleLogout.flush(null);

    refresh.flush({
      ...tokenResponse,
      access_token: 'late-access',
      refresh_token: 'late-refresh',
    });
    expect(refreshFailed).toBe(true);
    expect(auth.isAuthenticated()).toBe(false);
    const revokeLateToken = http.expectOne('http://localhost:8000/api/v1/auth/logout');
    expect(revokeLateToken.request.body).toEqual({ refresh_token: 'late-refresh' });
    revokeLateToken.flush(null);
  });
});
