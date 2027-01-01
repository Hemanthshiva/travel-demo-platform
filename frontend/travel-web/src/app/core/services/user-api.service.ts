import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  ProfileUpdate,
  SavedSearch,
  SavedSearchCreate,
  SavedSearchPage,
  SavedSearchUpdate,
  SearchResults,
  SearchType,
  UserProfile,
} from '../models/api.models';
import { apiUrl, toHttpParams } from './api-url';

@Injectable({ providedIn: 'root' })
export class UserApiService {
  private readonly http = inject(HttpClient);

  profile(): Observable<UserProfile> {
    return this.http.get<UserProfile>(apiUrl('user/profile'));
  }

  updateProfile(changes: ProfileUpdate): Observable<UserProfile> {
    return this.http.patch<UserProfile>(apiUrl('user/profile'), changes);
  }

  savedSearches(page = 1, pageSize = 20, searchType?: SearchType): Observable<SavedSearchPage> {
    return this.http.get<SavedSearchPage>(apiUrl('user/saved-searches'), {
      params: toHttpParams({ page, page_size: pageSize, search_type: searchType }),
    });
  }

  createSavedSearch(body: SavedSearchCreate): Observable<SavedSearch> {
    return this.http.post<SavedSearch>(apiUrl('user/saved-searches'), body);
  }

  updateSavedSearch(id: string, body: SavedSearchUpdate): Observable<SavedSearch> {
    return this.http.patch<SavedSearch>(apiUrl(`user/saved-searches/${encodeURIComponent(id)}`), body);
  }

  deleteSavedSearch(id: string): Observable<void> {
    return this.http.delete<void>(apiUrl(`user/saved-searches/${encodeURIComponent(id)}`));
  }

  runSavedSearch(id: string): Observable<SearchResults> {
    return this.http.post<SearchResults>(
      apiUrl(`user/saved-searches/${encodeURIComponent(id)}/run`),
      {},
    );
  }
}
