import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormBuilder, FormGroup, ReactiveFormsModule, Validators, ValidationErrors, AbstractControl } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { debounceTime, distinctUntilChanged, Observable, of, Subject, switchMap, catchError, TimeoutError, timeout } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AuthService } from '../../core/auth/auth.service';
import {
  CombinedSearchResults,
  FlightResult,

  HolidayResult,
  HotelResult,
  Page,
  SearchKind,
  SearchParameters,
  SearchType,
  Suggestion,
  QuoteItemInput,
} from '../../core/models/api.models';
import { BookingFlowService } from '../../core/services/booking-flow.service';
import { SearchApiService } from '../../core/services/search-api.service';
import { UserApiService } from '../../core/services/user-api.service';
import { EmptyStateComponent } from '../../shared/components/empty-state.component';
import { ErrorAlertComponent } from '../../shared/components/error-alert.component';
import { FilterPanelComponent } from '../../shared/components/filter-panel.component';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';
import { ResultCardComponent, ResultKind, TravelResult } from '../../shared/components/result-card.component';
import { SearchFormComponent } from '../../shared/components/search-form.component';
import { PricePipe } from '../../shared/pipes/price.pipe';
import { formatRating } from '../../shared/format-rating';

const HOLIDAY_SEARCH_TIMEOUT_MS = 100_000;

@Component({
  selector: 'travel-search-page',
  standalone: true,
  imports: [
    ReactiveFormsModule, MatButtonModule, DatePipe, PricePipe, SearchFormComponent,
    FilterPanelComponent, ResultCardComponent, LoadingSpinnerComponent,
    ErrorAlertComponent, EmptyStateComponent,
  ],
  templateUrl: './search-page.component.html',
  styleUrl: './search-page.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SearchPageComponent {
  readonly formatRating = formatRating;

  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly fb = inject(FormBuilder).nonNullable;
  private readonly searchApi = inject(SearchApiService);
  private readonly userApi = inject(UserApiService);
  private readonly bookingFlow = inject(BookingFlowService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly suggestionQueries = new Subject<string>();

  readonly auth = inject(AuthService);
  readonly kind = this.route.snapshot.data['kind'] as SearchKind;
  readonly searching = signal(false);
  readonly loading = signal(false);
  readonly error = signal('');
  readonly notice = signal('');
  readonly suggestions = signal<Suggestion[]>([]);
  readonly results = signal<TravelResult[]>([]);
  readonly flightResults = computed(() =>
    this.results().filter((item): item is FlightResult => 'flight_number' in item),
  );
  readonly holidaySource = signal<'catalog' | 'groq' | 'mixed' | null>(null);
  readonly hasAiGeneratedResults = computed(() =>
    this.results().some((item) => 'is_ai_generated' in item && item.is_ai_generated),
  );
  readonly combined = signal<CombinedSearchResults | null>(null);
  readonly showSaveForm = signal(false);
  readonly flightSearchActive = signal(false);
  readonly flightEditorOpen = signal(false);
  readonly saving = signal(false);
  readonly selectedItemIds = signal<string[]>([]);
  readonly selectedSummary = signal('');
  readonly selectedDraft = this.bookingFlow.draft;
  readonly page = signal(1);
  readonly pages = signal(0);
  readonly total = signal(0);
  readonly saveForm = this.fb.group({ display_name: ['', [Validators.required, Validators.maxLength(120)]] });

  readonly searchForm: FormGroup = this.fb.group({
    origin: ['', this.routeRequiresRoute() ? [Validators.required, Validators.minLength(3), Validators.maxLength(3)] : []],
    destination: ['', this.destinationValidators()],
    departure_date: ['', this.routeRequiresDeparture() ? Validators.required : []],
    return_date: [''],
    check_in: ['', this.kind === 'hotel' ? Validators.required : []],
    check_out: ['', this.kind === 'hotel' ? Validators.required : []],
    start_date: [''],
    duration_days: [''],
    exact_dates: [false],
    travellers: ['1', [Validators.required, Validators.min(1), Validators.max(9)]],
    rooms: ['1', [Validators.required, Validators.min(1), Validators.max(5)]],
    guests: ['1', [Validators.required, Validators.min(1), Validators.max(20)]],
    cabin_class: [''],
  }, { validators: (control) => this.validateDateRange(control) });

  readonly filterForm: FormGroup = this.fb.group({
    min_price: [''], max_price: [''], airline: [''], max_stops: [''],
    min_star_rating: [''], guest_rating_min: [''], amenity: [''],
    refundable_only: [false], rating_min: [''], package_type: [''],
    sort: [this.defaultSort()], page_size: [String(this.defaultPageSize())],
  });

  constructor() {
    this.suggestionQueries.pipe(
      debounceTime(220),
      distinctUntilChanged(),
      switchMap((query) => query.trim().length < 2
        ? of({ items: [] as Suggestion[] })
        : this.searchApi.suggestions(query.trim()).pipe(catchError(() => of({ items: [] as Suggestion[] })))),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe((response) => this.suggestions.set(response.items));

    this.route.queryParamMap.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((query) => {
      this.patchFromQuery(query);
      const params = this.paramsFromQuery(query);
      const hasSearchCriteria = this.hasRequiredSearchCriteria(params);
      this.flightSearchActive.set(this.kind === 'flight' && hasSearchCriteria);
      if (query.keys.length > 0 && hasSearchCriteria) {
        this.executeSearch(params);
      }
    });
  }

  get title(): string {
    return ({
      flight: 'Flights', hotel: 'Hotels', holiday: 'Holiday packages', combined: 'Flights + hotel',
    } satisfies Record<SearchKind, string>)[this.kind];
  }

  get resultKind(): ResultKind {
    return this.kind === 'combined' ? 'flight' : this.kind;
  }

  onSuggestionQuery(query: string): void {
    this.suggestionQueries.next(query);
  }

  selectResult(result: TravelResult, selection: QuoteItemInput): void {
    if (!this.prepareBooking(selection, result)) return;
    this.error.set('');
    this.notice.set('');
    this.selectedItemIds.set([selection.source_item_id]);
    this.selectedSummary.set(this.resultSummary(result));
  }

  isResultSelected(result: TravelResult): boolean {
    const selectionId = 'source_item_id' in result ? result.source_item_id : undefined;
    return !!selectionId && this.selectedItemIds().includes(selectionId);
  }

  isBundleSelected(bundle: CombinedSearchResults['bundles'][number]): boolean {
    const ids = this.selectedItemIds();
    return !!bundle.flight.source_item_id
      && !!bundle.hotel.source_item_id
      && ids.length === 2
      && ids.includes(bundle.flight.source_item_id)
      && ids.includes(bundle.hotel.source_item_id);
  }

  continueToBooking(): void {
    if (!this.bookingFlow.draft()) return;
    void this.router.navigate(['/checkout']);
  }

  clearSelection(): void {
    this.bookingFlow.clear();
    this.selectedItemIds.set([]);
    this.selectedSummary.set('');
  }

  private prepareBooking(selection: QuoteItemInput, result: TravelResult): boolean {
    const values = this.searchForm.getRawValue() as Record<string, string>;
    const holiday = this.kind === 'holiday' ? result as HolidayResult : null;
    const startDate = holiday?.is_ai_generated
      ? holiday.start_date ?? values['start_date']
      : this.kind === 'hotel'
        ? values['check_in']
        : this.kind === 'holiday' ? values['start_date'] : values['departure_date'];
    if (!startDate) {
      if (holiday) {
        this.promptForHolidayStartDate(holiday);
      } else {
        this.error.set('Set a travel date before continuing to checkout.');
      }
      return false;
    }
    if (holiday && !holiday.is_ai_generated) {
      const today = new Date().toISOString().slice(0, 10);
      const firstAvailableDate = holiday.available_from > today
        ? holiday.available_from
        : today;
      if (startDate < firstAvailableDate || startDate > holiday.available_to) {
        this.promptForHolidayStartDate(holiday, firstAvailableDate);
        return false;
      }
    }
    const bookingType: SearchType = this.searchType();
    const quantity = selection.item_type === 'HOTEL'
      ? Number(values['rooms'] || 1)
      : Number(values['travellers'] || 1);
    this.bookingFlow.begin({
      booking_type: bookingType,
      items: [{ ...selection, quantity }],
      start_date: startDate,
      ...(holiday?.is_ai_generated && holiday.end_date
        ? { end_date: holiday.end_date }
        : values['check_out'] ? { end_date: values['check_out'] } : {}),
      traveller_count: Number(values['travellers'] || 1),
      room_count: Number(values['rooms'] || 1),
      guest_count: Number(values['guests'] || 1),
    });
    return true;
  }

  private promptForHolidayStartDate(
    holiday: HolidayResult,
    firstAvailableDate?: string,
  ): void {
    const today = new Date().toISOString().slice(0, 10);
    const dateFrom = firstAvailableDate ?? (
      holiday.available_from > today ? holiday.available_from : today
    );
    this.notice.set(
      `Choose a future start date between ${dateFrom} and ${holiday.available_to} above, then select "View & Book" again.`,
    );
    queueMicrotask(() => {
      const dateInput = document.getElementById('start_date');
      dateInput?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
      dateInput?.focus();
    });
  }

  startCombinedBooking(bundle: CombinedSearchResults['bundles'][number]): void {
    const values = this.searchForm.getRawValue() as Record<string, string>;
    const startDate = values['departure_date'];
    if (
      !startDate
      || !bundle.flight.source_item_id
      || !bundle.hotel.source_item_id
      || bundle.flight.is_bookable === false
      || bundle.hotel.is_bookable === false
      || (bundle.flight.is_ai_generated && !bundle.flight.item_snapshot)
      || (bundle.hotel.is_ai_generated && !bundle.hotel.item_snapshot)
    ) {
      this.error.set('A complete bookable selection and travel date are required to continue.');
      return;
    }
    if (bundle.flight.currency !== bundle.hotel.currency) {
      this.error.set('This combination cannot be quoted because its currencies do not match.');
      return;
    }

    const travellers = Number(values['travellers'] || 1);
    const rooms = Number(values['rooms'] || 1);
    this.bookingFlow.begin({
      booking_type: 'COMBINED',
      items: [
        {
          item_type: 'FLIGHT',
          source_item_id: bundle.flight.source_item_id,
          quantity: travellers,
          ...(bundle.flight.is_ai_generated
            ? { item_snapshot: bundle.flight.item_snapshot }
            : {}),
        },
        {
          item_type: 'HOTEL',
          source_item_id: bundle.hotel.source_item_id,
          quantity: rooms,
          ...(bundle.hotel.is_ai_generated
            ? { item_snapshot: bundle.hotel.item_snapshot }
            : {}),
        },
      ],
      start_date: startDate,
      end_date: values['return_date'] || this.nextCalendarDay(startDate),
      traveller_count: travellers,
      room_count: rooms,
      guest_count: Number(values['guests'] || 1),
    });
    this.selectedItemIds.set([bundle.flight.source_item_id, bundle.hotel.source_item_id]);
    this.selectedSummary.set(
      `${bundle.flight.airline_name} ${bundle.flight.flight_number} + ${bundle.hotel.name}`,
    );
  }

  private resultSummary(result: TravelResult): string {
    if ('flight_number' in result) {
      return `${result.airline_name} ${result.flight_number} · ${result.origin.city} to ${result.destination.city}`;
    }
    if ('lowest_nightly_price' in result) return result.name;
    return `${result.name} · ${result.destination}`;
  }

  submitSearch(): void {
    this.error.set('');
    this.notice.set('');
    if (this.searchForm.invalid) {
      this.searchForm.markAllAsTouched();
      return;
    }
    this.clearSelection();
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: this.mergeCriteriaAndFilters(),
    });
  }

  toggleFlightEditor(): void {
    this.flightEditorOpen.set(true);
    queueMicrotask(() => {
      const form = document.getElementById('flight-search-form');
      form?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      form?.querySelector<HTMLInputElement>('input')?.focus();
    });
  }

  applyFilters(): void {
    this.page.set(1);
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { ...this.mergeCriteriaAndFilters(), page: 1 },
    });
  }

  selectFlightSort(sort: 'price' | 'departure' | 'duration'): void {
    this.filterForm.controls['sort'].setValue(sort);
    this.applyFilters();
  }

  clearFilters(): void {
    this.filterForm.reset({
      min_price: '', max_price: '', airline: '', max_stops: '', min_star_rating: '',
      guest_rating_min: '', amenity: '', refundable_only: false, rating_min: '',
      package_type: '', sort: this.defaultSort(), page_size: String(this.defaultPageSize()),
    });
    const criteria = this.criteriaParams();
    void this.router.navigate([], { relativeTo: this.route, queryParams: criteria });
  }

  changePage(page: number): void {
    if (page < 1 || page > this.pages()) return;
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { ...this.mergeCriteriaAndFilters(), page },
    });
  }

  toggleSaveForm(): void {
    this.showSaveForm.update((visible) => !visible);
    this.saveForm.reset({ display_name: `${this.title} search` });
  }

  saveSearch(): void {
    if (this.saveForm.invalid) {
      this.saveForm.markAllAsTouched();
      return;
    }
    const params = this.mergeCriteriaAndFilters();
    const searchParameters = { ...params };
    this.saving.set(true);
    this.userApi.createSavedSearch({
      display_name: this.saveForm.controls.display_name.value.trim(),
      search_type: this.searchType(),
      search_parameters: searchParameters,
    }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => {
        this.saving.set(false);
        this.showSaveForm.set(false);
        this.notice.set('Search saved to your account.');
      },
      error: (error: unknown) => {
        this.saving.set(false);
        this.error.set(this.errorMessage(error));
      },
    });
  }

  private executeSearch(params: SearchParameters): void {
    this.loading.set(true);
    this.error.set('');
    this.total.set(0);
    this.pages.set(0);
    this.results.set([]);
    this.holidaySource.set(null);
    this.combined.set(null);
    this.page.set(Number(params['page'] ?? 1));
    const fail = (error: unknown) => {
      this.loading.set(false);
      this.results.set([]);
      this.holidaySource.set(null);
      this.combined.set(null);
      this.error.set(this.errorMessage(error));
    };

    if (this.kind === 'combined') {
      this.searchApi.combined(params).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (response) => {
          this.loading.set(false);
          this.combined.set(response);
          this.total.set(response.bundles.length);
          this.pages.set(response.bundles.length > 0 ? 1 : 0);
          this.results.set([]);
        }, error: fail,
      });
      return;
    }
    if (this.kind === 'holiday') {
      this.searchApi.holidays(params).pipe(
        timeout({ first: HOLIDAY_SEARCH_TIMEOUT_MS }),
        takeUntilDestroyed(this.destroyRef),
      ).subscribe({
        next: (response) => {
          this.loading.set(false);
          this.results.set(response.items);

          this.holidaySource.set(response.source);
          this.total.set(response.total);
          this.pages.set(response.pages);
          this.combined.set(null);
        }, error: fail,
      });
      return;
    }
    const request: Observable<Page<TravelResult>> = this.kind === 'flight'
      ? this.searchApi.flights(params) as Observable<Page<TravelResult>>
      : this.searchApi.hotels(params) as Observable<Page<TravelResult>>;
    request.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (response) => {
        this.loading.set(false);
        this.results.set(response.items as TravelResult[]);
        this.total.set(response.total);
        this.pages.set(response.pages);
        this.combined.set(null);
      }, error: fail,
    });
  }

  private criteriaParams(): SearchParameters {
    const fieldsByKind: Record<SearchKind, readonly string[]> = {
      flight: ['origin', 'destination', 'departure_date', 'return_date', 'travellers', 'cabin_class'],
      hotel: ['destination', 'check_in', 'check_out', 'rooms', 'guests'],
      holiday: ['destination', 'start_date', 'duration_days', 'travellers'],
      combined: ['origin', 'destination', 'departure_date', 'return_date', 'travellers', 'rooms'],
    };
    const formValues = this.searchForm.getRawValue() as Record<string, unknown>;
    const criteria = Object.fromEntries(
      fieldsByKind[this.kind].map((field) => [field, formValues[field]]),
    );
    const params = this.toParams(criteria);
    if (this.kind === 'holiday') {
      params['flexible'] = !Boolean(formValues['exact_dates']);
    }
    return params;
  }

  private mergeCriteriaAndFilters(): SearchParameters {
    const criteria = this.criteriaParams();
    if (this.kind === 'combined') return criteria;
    const params: SearchParameters = { ...criteria, ...this.toParams(this.filterForm.getRawValue()) };
    const amenities = String(this.filterForm.controls['amenity'].value || '')
      .split(',').map((value) => value.trim().toLowerCase()).filter(Boolean);
    delete params['amenity'];
    if (amenities.length > 0) params['amenities'] = amenities;
    if (this.kind === 'hotel' && this.filterForm.controls['refundable_only'].value) {
      params['refundable_only'] = true;
    }
    params['page'] = this.page();
    return params;
  }

  private patchFromQuery(query: import('@angular/router').ParamMap): void {
    const raw: Record<string, string> = {};
    for (const key of query.keys) {
      const values = query.getAll(key);
      if (values.length === 1) raw[key] = values[0];
      else if (values.length > 1) raw[key] = values.join(',');
    }
    this.searchForm.patchValue({
      origin: raw['origin'] ?? '', destination: raw['destination'] ?? '',
      departure_date: raw['departure_date'] ?? '', return_date: raw['return_date'] ?? '',
      check_in: raw['check_in'] ?? '', check_out: raw['check_out'] ?? '',
      start_date: raw['start_date'] ?? '', duration_days: raw['duration_days'] ?? '',
      exact_dates: raw['flexible'] === 'false',
      travellers: raw['travellers'] ?? '1', rooms: raw['rooms'] ?? '1',
      guests: raw['guests'] ?? '1', cabin_class: raw['cabin_class'] ?? '',
    });
    this.filterForm.patchValue({
      min_price: raw['min_price'] ?? '', max_price: raw['max_price'] ?? '',
      airline: raw['airline'] ?? '', max_stops: raw['max_stops'] ?? '',
      min_star_rating: raw['min_star_rating'] ?? '', guest_rating_min: raw['guest_rating_min'] ?? '',
      amenity: raw['amenities'] ?? '', refundable_only: raw['refundable_only'] === 'true',
      rating_min: raw['rating_min'] ?? '', package_type: raw['package_type'] ?? '',
      sort: raw['sort'] ?? this.defaultSort(),
      page_size: String(this.normalizePageSize(raw['page_size'])),
    });
  }

  private paramsFromQuery(query: import('@angular/router').ParamMap): SearchParameters {
    const params: SearchParameters = {};
    for (const key of query.keys) {
      const values = query.getAll(key);
      if (values.length > 1) params[key] = values;
      else if (values[0] !== undefined) params[key] = values[0];
    }
    const normalized = this.toParams(params);
    normalized['page_size'] = this.normalizePageSize(normalized['page_size']);
    if (this.kind !== 'combined' && normalized['sort'] === undefined) {
      normalized['sort'] = this.defaultSort();
    }
    if (this.kind === 'holiday' && normalized['flexible'] === undefined) {
      normalized['flexible'] = true;
    }
    return normalized;
  }

  private toParams(values: Record<string, unknown>): SearchParameters {
    const params: SearchParameters = {};
    const numericFields = new Set([
      'travellers', 'rooms', 'guests', 'duration_days', 'min_price', 'max_price',
      'max_stops', 'min_star_rating', 'guest_rating_min', 'rating_min', 'page', 'page_size',
    ]);
    const zeroAllowed = new Set(['min_price', 'max_price', 'max_stops', 'guest_rating_min', 'rating_min']);
    for (const [key, raw] of Object.entries(values)) {
      if (raw === null || raw === undefined || raw === '' || raw === false) continue;
      if (Array.isArray(raw)) {
        params[key] = raw.map(String);
      } else if (typeof raw === 'boolean') {
        params[key] = raw;
      } else if (numericFields.has(key)) {
        const value = Number(raw);
        if (Number.isFinite(value) && (value > 0 || zeroAllowed.has(key))) params[key] = value;
      } else {
        params[key] = String(raw);
      }
    }
    return params;
  }

  private hasRequiredSearchCriteria(params: SearchParameters): boolean {
    if (this.kind === 'flight') return Boolean(params['origin'] && params['destination'] && params['departure_date']);
    if (this.kind === 'hotel') return Boolean(params['destination'] && params['check_in'] && params['check_out']);
    if (this.kind === 'holiday') return true;
    return Boolean(params['origin'] && params['destination'] && params['departure_date']);
  }

  private searchType(): SearchType {
    return ({ flight: 'FLIGHT', hotel: 'HOTEL', holiday: 'HOLIDAY', combined: 'COMBINED' } as const)[this.kind];
  }

  private defaultSort(): string {
    return 'price';
  }

  private nextCalendarDay(value: string): string {
    const nextDay = new Date(`${value}T00:00:00.000Z`);
    nextDay.setUTCDate(nextDay.getUTCDate() + 1);
    return nextDay.toISOString().slice(0, 10);
  }

  private defaultPageSize(): number {
    return this.kind === 'flight' ? 10 : 20;
  }

  private normalizePageSize(value: unknown): number {
    const requested = Number(value ?? this.defaultPageSize());
    const maxPageSize = this.kind === 'flight' ? 10 : 50;
    if (!Number.isFinite(requested) || requested < 1) return this.defaultPageSize();
    return Math.min(Math.floor(requested), maxPageSize);
  }


  private routeRequiresRoute(): boolean {
    return this.kind === 'flight' || this.kind === 'combined';
  }

  private destinationValidators(): import('@angular/forms').ValidatorFn[] {
    if (this.kind === 'flight' || this.kind === 'combined') {
      return [Validators.required, Validators.minLength(3), Validators.maxLength(3)];
    }
    return this.kind === 'hotel'
      ? [Validators.required, Validators.minLength(2), Validators.maxLength(120)]
      : [];
  }

  private routeRequiresDeparture(): boolean {
    return this.kind === 'flight' || this.kind === 'combined';
  }

  private validateDateRange(control: AbstractControl): ValidationErrors | null {
    const value = control.value as Record<string, string>;
    if (this.kind === 'hotel' && value['check_in'] && value['check_out'] && value['check_out'] <= value['check_in']) {
      return { invalidDateRange: 'Check-out must be later than check-in.' };
    }
    if ((this.kind === 'flight' || this.kind === 'combined') && value['departure_date'] && value['return_date'] && value['return_date'] <= value['departure_date']) {
      return { invalidDateRange: 'Return must be later than departure.' };
    }
    return null;
  }

  private errorMessage(error: unknown): string {
    if (error instanceof TimeoutError) {
      return 'Holiday search took too long. Please try again with fewer filters.';
    }
    if (typeof error === 'object' && error !== null && 'error' in error) {
      const body = (error as { error?: { error?: { message?: string }; detail?: { message?: string } | string } }).error;
      return body?.error?.message ?? (typeof body?.detail === 'string' ? body.detail : body?.detail?.message) ?? 'Please try again in a moment.';
    }
    return 'Please try again in a moment.';
  }
}
