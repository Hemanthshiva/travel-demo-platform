import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { catchError, map, of, switchMap } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { CatalogApiService } from '../../core/services/catalog-api.service';
import { SearchApiService } from '../../core/services/search-api.service';
import { CatalogHolidayResult, HolidayResult, Promotion } from '../../core/models/api.models';
import { PricePipe } from '../../shared/pipes/price.pipe';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';
import { formatRating } from '../../shared/format-rating';

@Component({
  selector: 'travel-landing',
  standalone: true,
  imports: [RouterLink, ReactiveFormsModule, PricePipe, LoadingSpinnerComponent],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LandingComponent {
  readonly formatRating = formatRating;

  private readonly catalog = inject(CatalogApiService);
  private readonly search = inject(SearchApiService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly router = inject(Router);
  private readonly fb = inject(FormBuilder).nonNullable;

  readonly today = this.localDate(new Date());
  readonly defaultDeparture = this.localDate(this.addDays(new Date(), 30));
  readonly defaultReturn = this.localDate(this.addDays(new Date(), 37));
  readonly destinations = [
    { city: 'Paris', country: 'France', price: '199', image: 'photo-1502602898657-3e91760cbb34' },
    { city: 'Barcelona', country: 'Spain', price: '249', image: 'photo-1583422409516-2895a77efded' },
    { city: 'New York', country: 'USA', price: '499', image: 'photo-1496442226666-8d4d0e62e6e9' },
    { city: 'Tokyo', country: 'Japan', price: '649', image: 'photo-1540959733332-eab4deabeeaf' },
  ];
  readonly searchForm = this.fb.group({
    destination: ['', [Validators.maxLength(120)]],
    start_date: [this.defaultDeparture],
    return_date: [this.defaultReturn],
    travellers: ['1'],
    flexible: [true],
  }, {
    validators: (control) => {
      const start = control.get('start_date')?.value as string;
      const end = control.get('return_date')?.value as string;
      return start && end && end < start ? { invalidDateRange: true } : null;
    },
  });
  readonly packages = signal<(CatalogHolidayResult | HolidayResult)[]>([]);
  hasAiGeneratedPackages = false;
  readonly popularPackages = signal<CatalogHolidayResult[]>([]);
  readonly promotions = signal<Promotion[]>([]);
  readonly loading = signal(true);

  constructor() {
    const emptyHolidayPage = { items: [] as CatalogHolidayResult[], page: 1, page_size: 3, total: 0, pages: 0 };
    this.catalog.featuredHolidays(3).pipe(
      catchError(() => of(emptyHolidayPage)),
      switchMap((page) => page.items.length > 0
        ? of(page.items)
        : this.catalog.popularHolidays(3).pipe(
          map((popularPage) => popularPage.items),
          catchError(() => of([] as CatalogHolidayResult[])),
        )),
      switchMap((packages) => packages.length > 0
        ? of(packages)
        : this.search.holidays({ flexible: true, page_size: 3 }).pipe(
          map((response) => response.items),
          catchError(() => of([] as HolidayResult[])),
        )),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe((packages) => {
      this.packages.set(packages);
      this.hasAiGeneratedPackages = packages.some((holiday) => holiday.is_ai_generated === true);
      this.loading.set(false);
    });
    this.catalog.popularHolidays(6).pipe(
      catchError(() => of({ items: [], page: 1, page_size: 6, total: 0, pages: 0 })),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe((page) => this.popularPackages.set(page.items));
    this.catalog.promotions().pipe(
      catchError(() => of({ items: [], page: 1, page_size: 6, total: 0, pages: 0 })),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe((page) => this.promotions.set(page.items));
  }

  popularCities(): string[] {
    return [...new Set(this.popularPackages().map((holiday) => holiday.destination))].slice(0, 6);
  }

  searchPackages(): void {
    const values = this.searchForm.getRawValue();
    if (this.searchForm.invalid) {
      this.searchForm.markAllAsTouched();
      return;
    }
    const duration = values.start_date && values.return_date
      ? Math.max(1, this.daysBetween(values.start_date, values.return_date) + 1)
      : null;
    void this.router.navigate(['/search/holidays'], {
      queryParams: {
        destination: values.destination.trim() || null,
        start_date: values.start_date || null,
        duration_days: duration,
        travellers: Number(values.travellers),
        flexible: values.flexible,
      },
    });
  }

  private localDate(value: Date): string {
    const year = value.getFullYear();
    const month = String(value.getMonth() + 1).padStart(2, '0');
    const day = String(value.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }

  private addDays(value: Date, count: number): Date {
    const result = new Date(value);
    result.setDate(result.getDate() + count);
    return result;
  }

  private daysBetween(start: string, end: string): number {
    const startUtc = Date.parse(`${start}T00:00:00Z`);
    const endUtc = Date.parse(`${end}T00:00:00Z`);
    return Math.round((endUtc - startUtc) / 86_400_000);
  }
}
