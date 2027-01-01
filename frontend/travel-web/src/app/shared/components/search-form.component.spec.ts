import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormBuilder, Validators } from '@angular/forms';
import { describe, expect, it } from 'vitest';
import { SearchFormComponent } from './search-form.component';

describe('SearchFormComponent', () => {
  let fixture: ComponentFixture<SearchFormComponent>;

  it('keeps search available for validation feedback and disables it while busy', async () => {
    await TestBed.configureTestingModule({ imports: [SearchFormComponent] }).compileComponents();
    fixture = TestBed.createComponent(SearchFormComponent);
    const form = new FormBuilder().group({
      origin: ['', [Validators.required, Validators.minLength(3)]],
      destination: ['', Validators.required],
      departure_date: ['', Validators.required], return_date: [''], travellers: ['1'], cabin_class: [''],
      check_in: [''], check_out: [''], rooms: ['1'], guests: ['1'], start_date: [''], duration_days: [''],
    });
    fixture.componentInstance.kind = 'flight';
    fixture.componentInstance.form = form;
    fixture.detectChanges();
    const button = fixture.nativeElement.querySelector('button[type="submit"]') as HTMLButtonElement;
    expect(button.disabled).toBe(false);

    form.patchValue({ origin: 'LHR', destination: 'CDG', departure_date: '2026-11-01' });
    fixture.detectChanges();
    expect(button.disabled).toBe(false);

    fixture.componentRef.setInput('busy', true);
    fixture.detectChanges();
    expect(button.disabled).toBe(true);
  });

  it('shows missing hotel criteria after submit instead of leaving search disabled', async () => {
    await TestBed.configureTestingModule({ imports: [SearchFormComponent] }).compileComponents();
    fixture = TestBed.createComponent(SearchFormComponent);
    const form = new FormBuilder().group({
      origin: [''], destination: ['', Validators.required],
      departure_date: [''], return_date: [''],
      check_in: ['', Validators.required], check_out: ['', Validators.required],
      rooms: ['1'], guests: ['1'], travellers: ['1'], cabin_class: [''],
      start_date: [''], duration_days: [''],
    });
    fixture.componentInstance.kind = 'hotel';
    fixture.componentInstance.form = form;
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('button[type="submit"]') as HTMLButtonElement;
    expect(button.disabled).toBe(false);
    button.click();
    fixture.detectChanges();

    expect(form.touched).toBe(true);
    expect(fixture.nativeElement.textContent).toContain('Enter a destination.');
    expect(fixture.nativeElement.textContent).toContain('Choose a check-in date.');
    expect(fixture.nativeElement.textContent).toContain('Choose a check-out date.');
  });
});
