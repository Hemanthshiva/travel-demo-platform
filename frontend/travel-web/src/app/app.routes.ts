import { Routes } from '@angular/router';
import { authGuard, guestGuard } from './core/guards/auth.guard';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () => import('./features/landing/landing.component').then((m) => m.LandingComponent),
    title: 'Wayfarer | Find your next trip',
  },
  {
    path: 'search/flights',
    data: { kind: 'flight' },
    loadComponent: () => import('./features/search/search-page.component').then((m) => m.SearchPageComponent),
    title: 'Search flights',
  },
  {
    path: 'search/hotels',
    data: { kind: 'hotel' },
    loadComponent: () => import('./features/search/search-page.component').then((m) => m.SearchPageComponent),
    title: 'Search hotels',
  },
  {
    path: 'search/holidays',
    data: { kind: 'holiday' },
    loadComponent: () => import('./features/search/search-page.component').then((m) => m.SearchPageComponent),
    title: 'Search holidays',
  },
  {
    path: 'search/combined',
    data: { kind: 'combined' },
    loadComponent: () => import('./features/search/search-page.component').then((m) => m.SearchPageComponent),
    title: 'Search flights and hotels',
  },
  {
    path: 'login',
    canActivate: [guestGuard],
    data: { mode: 'login' },
    loadComponent: () => import('./features/auth/auth-page.component').then((m) => m.AuthPageComponent),
    title: 'Log in',
  },
  {
    path: 'register',
    canActivate: [guestGuard],
    data: { mode: 'register' },
    loadComponent: () => import('./features/auth/auth-page.component').then((m) => m.AuthPageComponent),
    title: 'Create an account',
  },
  {
    path: 'dashboard',
    canActivate: [authGuard],
    loadComponent: () => import('./features/user/dashboard.component').then((m) => m.DashboardComponent),
    title: 'Your dashboard',
  },
  {
    path: 'profile',
    canActivate: [authGuard],
    loadComponent: () => import('./features/user/profile.component').then((m) => m.ProfileComponent),
    title: 'Your profile',
  },
  {
    path: 'saved-searches',
    canActivate: [authGuard],
    loadComponent: () => import('./features/user/saved-searches.component').then((m) => m.SavedSearchesComponent),
    title: 'Saved searches',
  },
  {
    path: 'bookings',
    canActivate: [authGuard],
    loadComponent: () => import('./features/booking/booking-pages.component').then((m) => m.BookingPagesComponent),
    title: 'My bookings',
  },
  {
    path: 'bookings/:id',
    canActivate: [authGuard],
    loadComponent: () => import('./features/booking/booking-pages.component').then((m) => m.BookingPagesComponent),
    title: 'Booking details',
  },
  {
    path: 'chat',
    canActivate: [authGuard],
    loadComponent: () => import('./features/chat/chat-page.component').then((m) => m.ChatPageComponent),
    title: 'Booking assistant',
  },
  {
    path: 'checkout',
    canActivate: [authGuard],
    loadComponent: () => import('./features/booking/checkout.component').then((m) => m.CheckoutComponent),
    title: 'Demo checkout',
  },
  {
    path: '**',
    loadComponent: () => import('./features/not-found/not-found.component').then((m) => m.NotFoundComponent),
    title: 'Page not found',
  },
];
