import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { describe, expect, it } from 'vitest';
import { AuthService } from '../../core/auth/auth.service';
import { HeaderComponent } from './header.component';

@Component({ standalone: true, template: '' })
class RouteStubComponent {}

describe('HeaderComponent', () => {
  it('does not render a sandbox banner on the home or search routes', async () => {
    TestBed.configureTestingModule({
      imports: [HeaderComponent],
      providers: [
        provideRouter([{ path: 'search/flights', component: RouteStubComponent }]),
        { provide: AuthService, useValue: { isAuthenticated: () => false } },
      ],
    });
    const router = TestBed.inject(Router);
    const fixture = TestBed.createComponent(HeaderComponent);
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('.compass-wave-mark')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('.sandbox-banner')).toBeNull();

    await router.navigateByUrl('/search/flights');
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.sandbox-banner')).toBeNull();
  });
});
