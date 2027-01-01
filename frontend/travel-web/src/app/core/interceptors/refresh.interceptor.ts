import {
  HttpErrorResponse,
  HttpInterceptorFn,
  HttpRequest,
} from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, switchMap, throwError } from 'rxjs';
import { AuthService } from '../auth/auth.service';
import { environment } from '../../../environments/environment';

function shouldRefresh(request: HttpRequest<unknown>, error: unknown): boolean {
  return (
    error instanceof HttpErrorResponse &&
    error.status === 401 &&
    request.url.startsWith(environment.apiBaseUrl) &&
    !request.url.endsWith('/auth/refresh') &&
    !request.url.endsWith('/auth/login') &&
    !request.url.endsWith('/auth/register')
  );
}

export const refreshInterceptor: HttpInterceptorFn = (request, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);

  return next(request).pipe(
    catchError((error: unknown) => {
      if (!shouldRefresh(request, error)) return throwError(() => error);

      const returnUrl = router.url;
      const requestAccessToken = auth.accessToken;
      return auth.refresh().pipe(
        switchMap((tokens) =>
          next(
            request.clone({
              setHeaders: { Authorization: `Bearer ${tokens.access_token}` },
            }),
          ),
        ),
        catchError((refreshError: unknown) => {
          if (!auth.accessToken || auth.accessToken === requestAccessToken) {
            auth.clearSession();
            void router.navigate(['/login'], {
              queryParams: { returnUrl },
            });
          }
          return throwError(() => refreshError);
        }),
      );
    }),
  );
};
