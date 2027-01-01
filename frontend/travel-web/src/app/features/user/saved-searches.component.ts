import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { UserApiService } from '../../core/services/user-api.service';
import { SavedSearch, SearchParameters } from '../../core/models/api.models';
import { EmptyStateComponent } from '../../shared/components/empty-state.component';
import { ErrorAlertComponent } from '../../shared/components/error-alert.component';
import { LoadingSpinnerComponent } from '../../shared/components/loading-spinner.component';
import { ConfirmationDialogComponent } from '../../shared/components/confirmation-dialog.component';

@Component({
  selector: 'travel-saved-searches',
  standalone: true,
  imports: [DatePipe, MatDialogModule, ReactiveFormsModule, EmptyStateComponent, ErrorAlertComponent, LoadingSpinnerComponent],
  template: `
    <section class="page-section saved-page"><div class="container saved-container">
      <header class="saved-heading"><span class="eyebrow">Your travel space</span><h1>Saved searches</h1>
      <p class="muted">Rename, remove, or run your saved criteria again.</p></header>
      @if (error()) { <travel-error [message]="error()" /> }
      @if (loading()) { <travel-loading message="Loading saved searches…" /> }
      @else if (searches().length === 0) { <travel-empty-state title="Nothing saved yet" message="Save search criteria from a results page to find them here." /> }
      @else {
        <div class="saved-list">@for (search of searches(); track search.id) {
          <article class="card saved-row">
            <div class="saved-meta"><div class="saved-type-line"><span class="pill">{{ search.search_type }}</span><span class="muted">Saved {{ search.updated_at | date:'d MMM y' }}</span></div><h2>{{ search.display_name }}</h2><p class="muted">Run these saved criteria again whenever you’re ready to plan.</p></div>
            @if (editingId() === search.id) {
              <form class="rename-form" [formGroup]="renameForm" (ngSubmit)="rename(search)"><label [for]="'rename-' + search.id">Search name</label><input [id]="'rename-' + search.id" formControlName="display_name" maxlength="120" /><div class="action-row"><button class="button-primary" type="submit" [disabled]="renameForm.invalid">Save name</button><button class="button-quiet" type="button" (click)="editingId.set(null)">Cancel</button></div></form>
            } @else {
              <div class="action-row saved-actions"><button class="button-primary" type="button" (click)="rerun(search)">Rerun search →</button><button class="button-secondary" type="button" (click)="beginRename(search)">Rename</button><button class="button-quiet" type="button" (click)="remove(search)">Delete</button></div>
            }
          </article>
        }</div>
      }
    </div></section>`,
  styles: [`.saved-page{min-height:70vh;background:#f5f7fa}.saved-container{max-width:1080px}.saved-heading{padding:1.5rem;margin-bottom:1.3rem;border-radius:1rem;color:#fff;background:#0f292e}.saved-heading .eyebrow{color:#72dfb7}.saved-heading h1{margin:.3rem 0;color:#fff;font-size:clamp(1.8rem,4vw,2.5rem)}.saved-heading p{margin:0;color:#c3d1d2}.saved-list{display:grid;gap:.85rem;margin-top:1.1rem}.saved-row{display:flex;align-items:center;justify-content:space-between;gap:1.5rem;padding:1.25rem 1.4rem;border:1px solid #e1e8ed;border-radius:.9rem}.saved-meta{min-width:0}.saved-type-line{display:flex;align-items:center;flex-wrap:wrap;gap:.6rem}.saved-type-line .pill{color:#167451;background:#e8f7ef}.saved-type-line .muted{font-size:.64rem}.saved-row h2{margin:.55rem 0 .25rem;color:#273a4d;font-size:1.05rem}.saved-row p{margin:0;font-size:.7rem}.saved-actions{justify-content:flex-end}.saved-actions button,.rename-form button{min-height:2.45rem;border-radius:.55rem;font-size:.67rem}.rename-form{display:grid;gap:.5rem;min-width:min(100%,22rem)}.rename-form label{color:#43546a;font-size:.65rem;font-weight:700}.rename-form input{box-sizing:border-box;width:100%;min-height:2.5rem;padding:.5rem .65rem;border:1px solid #d8e1e9;border-radius:.55rem;font:inherit}.action-row{display:flex;gap:.5rem;flex-wrap:wrap}@media(max-width:760px){.saved-row{align-items:stretch;flex-direction:column;gap:1rem}.saved-actions{justify-content:flex-start}.rename-form{min-width:0}}`],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SavedSearchesComponent {
  private readonly api = inject(UserApiService);
  private readonly router = inject(Router);
  private readonly dialog = inject(MatDialog);
  private readonly destroyRef = inject(DestroyRef);
  private readonly fb = inject(FormBuilder).nonNullable;
  readonly searches = signal<SavedSearch[]>([]);
  readonly loading = signal(true);
  readonly error = signal('');
  readonly editingId = signal<string | null>(null);
  readonly renameForm = this.fb.group({ display_name: ['', [Validators.required, Validators.maxLength(120)]] });

  constructor() { this.load(); }

  beginRename(search: SavedSearch): void {
    this.editingId.set(search.id);
    this.renameForm.setValue({ display_name: search.display_name });
  }

  rename(search: SavedSearch): void {
    if (this.renameForm.invalid) return;
    this.api.updateSavedSearch(search.id, { display_name: this.renameForm.controls.display_name.value.trim() })
      .pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (updated) => { this.searches.update((items) => items.map((item) => item.id === updated.id ? updated : item)); this.editingId.set(null); },
        error: () => this.error.set('This saved search could not be renamed.'),
      });
  }

  remove(search: SavedSearch): void {
    this.dialog.open(ConfirmationDialogComponent, { data: { title: 'Delete saved search?', message: `Remove “${search.display_name}” from your saved searches?`, confirmLabel: 'Delete search' } })
      .afterClosed().pipe(takeUntilDestroyed(this.destroyRef)).subscribe((confirmed: boolean) => {
        if (!confirmed) return;
        this.api.deleteSavedSearch(search.id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
          next: () => this.searches.update((items) => items.filter((item) => item.id !== search.id)),
          error: () => this.error.set('This saved search could not be deleted.'),
        });
      });
  }

  rerun(search: SavedSearch): void {
    this.error.set('');
    this.api.runSavedSearch(search.id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => {
        const path: Record<SavedSearch['search_type'], string> = { FLIGHT: 'flights', HOTEL: 'hotels', HOLIDAY: 'holidays', COMBINED: 'combined' };
        const params = { ...search.search_parameters } as SearchParameters;
        void this.router.navigate(['/search', path[search.search_type]], { queryParams: params });
      },
      error: () => this.error.set('The saved search could not be run. Please try again.'),
    });
  }

  private load(): void {
    this.api.savedSearches().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (page) => { this.searches.set(page.items); this.loading.set(false); },
      error: () => { this.error.set('Saved searches could not be loaded.'); this.loading.set(false); },
    });
  }
}
