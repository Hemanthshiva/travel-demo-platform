import { Pipe, PipeTransform } from '@angular/core';

@Pipe({ name: 'price', standalone: true, pure: true })
export class PricePipe implements PipeTransform {
  transform(value: number | string | null | undefined, currency = 'GBP'): string {
    const amount = typeof value === 'string' ? Number(value) : value;
    if (amount === null || amount === undefined || !Number.isFinite(amount)) return '—';
    return new Intl.NumberFormat(undefined, {
      style: 'currency', currency, maximumFractionDigits: 2,
    }).format(amount);
  }
}
