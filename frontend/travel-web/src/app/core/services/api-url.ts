import { HttpParams } from '@angular/common/http';
import { environment } from '../../../environments/environment';

export type QueryValue = string | number | boolean | readonly (string | number | boolean)[] | null | undefined;
export type QueryRecord = Readonly<Record<string, QueryValue>>;

export function apiUrl(path: string): string {
  return `${environment.apiBaseUrl.replace(/\/$/, '')}/${path.replace(/^\//, '')}`;
}

export function toHttpParams(values: QueryRecord): HttpParams {
  let params = new HttpParams();
  for (const [key, rawValue] of Object.entries(values)) {
    if (rawValue === null || rawValue === undefined || rawValue === '') continue;
    if (Array.isArray(rawValue)) {
      for (const value of rawValue) params = params.append(key, String(value));
    } else {
      params = params.set(key, String(rawValue));
    }
  }
  return params;
}
