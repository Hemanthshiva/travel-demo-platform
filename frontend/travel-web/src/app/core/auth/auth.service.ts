import { HttpBackend, HttpClient } from '@angular/common/http';
import { DOCUMENT, isPlatformBrowser } from '@angular/common';
import { DestroyRef, Injectable, PLATFORM_ID, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, catchError, finalize, mergeMap, of, shareReplay, tap, throwError } from 'rxjs';
import { AuthUser, LoginRequest, RegisterRequest, TokenResponse } from '../models/api.models';
import { apiUrl } from '../services/api-url';

const SESSION_STORAGE_KEY = 'wayfarer.auth.session.v1';
const IDLE_TIMEOUT_MS = 15 * 60 * 1000;
const ACTIVITY_STORAGE_INTERVAL_MS = 5 * 1000;

interface StoredAuthSession {
  access_token: string;
  refresh_token: string;
  user: AuthUser;
  last_activity_at: number;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly rawHttp: HttpClient;
  private readonly document = inject(DOCUMENT);
  private readonly isBrowser = isPlatformBrowser(inject(PLATFORM_ID));
  private readonly router = inject(Router, { optional: true });
  private readonly currentUser = signal<AuthUser | null>(null);
  private readonly accessTokenValue = signal<string | null>(null);
  private readonly refreshTokenValue = signal<string | null>(null);
  private refreshRequest: Observable<TokenResponse> | null = null;
  private lastActivityAt = 0;
  private lastActivityPersistedAt = 0;
  private sessionGeneration = 0;
  private idleTimer: ReturnType<typeof globalThis.setTimeout> | null = null;
  private monitoringActivity = false;
  private readonly activityListener = (): void => this.recordActivity();
  private readonly pageHideListener = (): void => this.persistSession();

  readonly user = this.currentUser.asReadonly();
  readonly isAuthenticated = computed(
    () => this.accessTokenValue() !== null && this.currentUser() !== null,
  );
  readonly displayName = computed(() => {
    const user = this.currentUser();
    return user ? `${user.first_name} ${user.last_name}`.trim() : '';
  });

  constructor(backend: HttpBackend, destroyRef: DestroyRef) {
    this.rawHttp = new HttpClient(backend);
    this.restoreSession();
    destroyRef.onDestroy(() => this.stopActivityMonitoring());
  }

  get accessToken(): string | null {
    return this.accessTokenValue();
  }

  get hasRefreshToken(): boolean {
    return this.refreshTokenValue() !== null;
  }

  login(credentials: LoginRequest): Observable<TokenResponse> {
    return this.rawHttp
      .post<TokenResponse>(apiUrl('auth/login'), credentials)
      .pipe(tap((tokens) => this.acceptTokens(tokens)));
  }

  register(request: RegisterRequest): Observable<TokenResponse> {
    return this.rawHttp
      .post<TokenResponse>(apiUrl('auth/register'), request)
      .pipe(tap((tokens) => this.acceptTokens(tokens)));
  }

  refresh(): Observable<TokenResponse> {
    if (this.refreshRequest) return this.refreshRequest;
    const refreshToken = this.refreshTokenValue();
    const generation = this.sessionGeneration;
    if (
      refreshToken
      && this.lastActivityAt > 0
      && Date.now() - this.lastActivityAt >= IDLE_TIMEOUT_MS
    ) {
      this.expireIdleSession();
      return throwError(() => new Error('The session expired after inactivity.'));
    }
    if (!refreshToken) {
      this.clearSession();
      return throwError(() => new Error('No refresh token is available.'));
    }

    let request: Observable<TokenResponse>;
    request = this.rawHttp
      .post<TokenResponse>(apiUrl('auth/refresh'), { refresh_token: refreshToken })
      .pipe(
        mergeMap((tokens) => {
          if (
            generation !== this.sessionGeneration
            || this.refreshTokenValue() !== refreshToken
          ) {
            this.revokeTokens(tokens);
            return throwError(() => new Error('The session is no longer active.'));
          }
          return this.acceptTokens(tokens, false)
            ? of(tokens)
            : throwError(() => new Error('The session expired after inactivity.'));
        }),
        catchError((error: unknown) => {
          if (generation === this.sessionGeneration) this.clearSession();
          return throwError(() => error);
        }),
        finalize(() => {
          if (this.refreshRequest === request) this.refreshRequest = null;
        }),
        shareReplay({ bufferSize: 1, refCount: false }),
      );
    this.refreshRequest = request;
    return request;
  }

  logout(): Observable<void> {
    const refreshToken = this.refreshTokenValue();
    this.clearSession();
    if (!refreshToken) return of(void 0);
    return this.rawHttp
      .post<void>(apiUrl('auth/logout'), { refresh_token: refreshToken })
      .pipe(catchError(() => of(void 0)));
  }

  clearSession(): void {
    this.sessionGeneration += 1;
    this.stopActivityMonitoring();
    this.accessTokenValue.set(null);
    this.refreshTokenValue.set(null);
    this.currentUser.set(null);
    this.refreshRequest = null;
    this.lastActivityAt = 0;
    this.lastActivityPersistedAt = 0;
    this.removeStoredSession();
  }

  private acceptTokens(tokens: TokenResponse, markActive = true): boolean {
    if (
      !markActive
      && this.lastActivityAt > 0
      && Date.now() - this.lastActivityAt >= IDLE_TIMEOUT_MS
    ) {
      this.accessTokenValue.set(tokens.access_token);
      this.refreshTokenValue.set(tokens.refresh_token);
      this.currentUser.set(tokens.user);
      this.expireIdleSession();
      return false;
    }
    if (markActive) {
      this.sessionGeneration += 1;
      this.refreshRequest = null;
    }
    this.accessTokenValue.set(tokens.access_token);
    this.refreshTokenValue.set(tokens.refresh_token);
    this.currentUser.set(tokens.user);
    if (markActive || this.lastActivityAt === 0) {
      this.lastActivityAt = Date.now();
      this.lastActivityPersistedAt = this.lastActivityAt;
    }
    this.persistSession();
    this.startActivityMonitoring();
    this.scheduleIdleTimeout();
    return true;
  }

  private restoreSession(): void {
    if (!this.isBrowser) return;
    try {
      const raw = globalThis.sessionStorage.getItem(SESSION_STORAGE_KEY);
      if (!raw) return;
      const stored: unknown = JSON.parse(raw);
      if (!this.isStoredSession(stored)) {
        this.removeStoredSession();
        return;
      }
      if (Date.now() - stored.last_activity_at >= IDLE_TIMEOUT_MS) {
        this.removeStoredSession();
        return;
      }
      this.accessTokenValue.set(stored.access_token);
      this.refreshTokenValue.set(stored.refresh_token);
      this.currentUser.set(stored.user);
      this.lastActivityAt = stored.last_activity_at;
      this.lastActivityPersistedAt = stored.last_activity_at;
      this.startActivityMonitoring();
      this.scheduleIdleTimeout();
    } catch {
      this.removeStoredSession();
    }
  }

  private isStoredSession(value: unknown): value is StoredAuthSession {
    if (typeof value !== 'object' || value === null) return false;
    const session = value as Partial<StoredAuthSession>;
    const user = session.user;
    return typeof session.access_token === 'string'
      && session.access_token.length > 0
      && typeof session.refresh_token === 'string'
      && session.refresh_token.length > 0
      && typeof session.last_activity_at === 'number'
      && Number.isFinite(session.last_activity_at)
      && session.last_activity_at <= Date.now()
      && typeof user === 'object'
      && user !== null
      && typeof user.id === 'string'
      && typeof user.email === 'string'
      && typeof user.first_name === 'string'
      && typeof user.last_name === 'string'
      && typeof user.is_active === 'boolean'
      && user.is_active;
  }

  private startActivityMonitoring(): void {
    if (!this.isBrowser || this.monitoringActivity) return;
    this.monitoringActivity = true;
    for (const eventName of [
      'pointerdown',
      'pointermove',
      'keydown',
      'touchstart',
      'wheel',
      'scroll',
    ]) {
      this.document.addEventListener(eventName, this.activityListener, {
        passive: true,
      });
    }
    this.document.defaultView?.addEventListener('pagehide', this.pageHideListener);
  }

  private stopActivityMonitoring(): void {
    if (!this.monitoringActivity) return;
    this.monitoringActivity = false;
    for (const eventName of [
      'pointerdown',
      'pointermove',
      'keydown',
      'touchstart',
      'wheel',
      'scroll',
    ]) {
      this.document.removeEventListener(eventName, this.activityListener);
    }
    this.document.defaultView?.removeEventListener('pagehide', this.pageHideListener);
    if (this.idleTimer !== null) {
      globalThis.clearTimeout(this.idleTimer);
      this.idleTimer = null;
    }
  }

  private recordActivity(): void {
    if (!this.accessTokenValue() || !this.refreshTokenValue()) return;
    const now = Date.now();
    if (now - this.lastActivityAt >= IDLE_TIMEOUT_MS) {
      this.expireIdleSession();
      return;
    }
    this.lastActivityAt = now;
    if (now - this.lastActivityPersistedAt >= ACTIVITY_STORAGE_INTERVAL_MS) {
      this.lastActivityPersistedAt = now;
      this.persistSession();
    }
    this.scheduleIdleTimeout();
  }

  private scheduleIdleTimeout(): void {
    if (this.idleTimer !== null) globalThis.clearTimeout(this.idleTimer);
    const remaining = Math.max(
      0,
      IDLE_TIMEOUT_MS - (Date.now() - this.lastActivityAt),
    );
    this.idleTimer = globalThis.setTimeout(() => this.expireIdleSession(), remaining);
  }

  private expireIdleSession(): void {
    const refreshToken = this.refreshTokenValue();
    this.clearSession();
    if (refreshToken) this.revokeRefreshToken(refreshToken);
    void this.router?.navigate(['/login'], {
      queryParams: { reason: 'idle' },
    });
  }

  private revokeTokens(tokens: TokenResponse): void {
    this.revokeRefreshToken(tokens.refresh_token);
  }

  private revokeRefreshToken(refreshToken: string): void {
    this.rawHttp
      .post<void>(apiUrl('auth/logout'), { refresh_token: refreshToken })
      .pipe(catchError(() => of(void 0)))
      .subscribe();
  }

  private persistSession(): void {
    if (!this.isBrowser) return;
    const accessToken = this.accessTokenValue();
    const refreshToken = this.refreshTokenValue();
    const user = this.currentUser();
    if (!accessToken || !refreshToken || !user) return;
    const session: StoredAuthSession = {
      access_token: accessToken,
      refresh_token: refreshToken,
      user,
      last_activity_at: this.lastActivityAt,
    };
    try {
      globalThis.sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    } catch {
      return;
    }
  }

  private removeStoredSession(): void {
    if (!this.isBrowser) return;
    try {
      globalThis.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    } catch {
      return;
    }
  }
}
