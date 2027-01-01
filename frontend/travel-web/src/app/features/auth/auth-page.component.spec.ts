import { Component } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, Routes } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { AuthPageComponent } from './auth-page.component';
import { authGuard } from '../../core/guards/auth.guard';
import { TokenResponse } from '../../core/models/api.models';

@Component({ standalone: true, template: '<h1>User dashboard</h1>' })
class TestDashboardComponent {}

const routes: Routes = [
  { path: 'login', component: AuthPageComponent, data: { mode: 'login' } },
  { path: 'dashboard', component: TestDashboardComponent, canActivate: [authGuard] },
];

const tokenResponse: TokenResponse = {
  access_token: 'access-demo',
  refresh_token: 'refresh-demo',
  token_type: 'bearer',
  expires_in: 300,
  user: {
    id: 'user-1',
    email: 'guest@example.test',
    first_name: 'Taylor',
    last_name: 'Guest',
    role: 'CUSTOMER',
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
};

describe('AuthPageComponent', () => {
  let http: HttpTestingController;

  afterEach(() => http.verify());

  it('navigates to the protected dashboard after login succeeds', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const harness = await RouterTestingHarness.create('/login');
    const loginPage = harness.routeDebugElement!.componentInstance as AuthPageComponent;
    loginPage.form.controls.email.setValue('guest@example.test');
    loginPage.form.controls.password.setValue('local-demo-password');

    loginPage.submit();
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(tokenResponse);
    await harness.fixture.whenStable();

    expect(router.url).toBe('/dashboard');
    expect(harness.routeDebugElement?.componentInstance).toBeInstanceOf(TestDashboardComponent);
  });
});
