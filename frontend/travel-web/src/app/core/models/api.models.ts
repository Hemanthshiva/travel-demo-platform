import type { components as OpenApiComponents } from './api.generated';

export type SearchKind = 'flight' | 'hotel' | 'holiday' | 'combined';
export type SearchType = 'FLIGHT' | 'HOTEL' | 'HOLIDAY' | 'COMBINED';
export type BookingType = SearchType;
export type BookingStatus =
  | 'PENDING'
  | 'CONFIRMED'
  | 'CANCELLED'
  | 'FAILED'
  | 'COMPLETED';
export type TravellerType = 'ADULT' | 'CHILD' | 'INFANT';
export type MockPaymentToken =
  | 'mock_success_token'
  | 'mock_declined_token'
  | 'mock_failed_token'
  | 'mock_timeout_token';
export type PaymentMethod = 'MOCK_CARD' | 'PROMO_CREDIT' | 'COMBINED';
export type JsonRecord = Record<string, unknown>;
export type SearchParameters = Record<string, string | number | boolean | string[]>;

export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
}

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
    correlation_id?: string;
  };
  detail?: { code?: string; message?: string } | string;
}

export interface Airport {
  code: string;
  name: string;
  city: string;
  country: string;
  timezone: string;
}

export type AirportSummary = Airport;

export interface Suggestion {
  type: 'airport' | 'destination';
  value: string;
  label: string;
  code?: string | null;
  city?: string | null;
  country: string;
}

export interface Promotion {
  code: string;
  description: string;
  discount_type: string;
  discount_value: number;
  valid_from: string;
  valid_until: string;
}

export interface FlightResult {
  /** Catalog UUID or AI demo ID used by Booking. */
  source_item_id?: string | null;
  source?: 'catalog' | 'ai_generated';
  is_bookable?: boolean;
  item_snapshot?: JsonRecord;
  flight_number: string;
  airline_code: string;
  airline_name: string;
  origin: AirportSummary;
  destination: AirportSummary;
  departure_time: string;
  arrival_time: string;
  duration_minutes: number;
  stops: number;
  cabin_class: string;
  available_seats: number;
  price: number;
  currency: string;
  is_ai_generated: boolean;
  indicative_price: boolean;
}

export interface HotelResult {
  /** Catalog UUID or AI demo ID used by Booking. */
  source_item_id?: string | null;
  source?: 'catalog' | 'ai_generated';
  is_bookable?: boolean;
  item_snapshot?: JsonRecord;
  name: string;
  city: string;
  country: string | null;
  address: string;
  latitude: number | null;
  longitude: number | null;
  star_rating: number | null;
  guest_rating: number | null;
  description: string;
  amenities: string[];
  lowest_nightly_price: number;
  currency: string;
  distance_km?: number | null;
  is_ai_generated: boolean;
  indicative_price: boolean;
}

export interface HolidayResult {
  id: string;
  source: 'catalog' | 'ai_generated';
  /** Mirrors id for the shared Booking selection contract. */
  source_item_id?: string | null;
  is_bookable: boolean;
  is_ai_generated: boolean;
  name: string;
  destination: string;
  description: string;
  duration_days: number;
  price: number;
  currency: string;
  rating: number;
  package_type: string;
  included_items: string[];
  available_from: string;
  available_to: string;
  start_date: string | null;
  end_date: string | null;
  item_snapshot: JsonRecord;
  available_until?: string | null;
  is_featured?: boolean | null;
  display_period?: string | null;
  flexible_dates?: boolean | null;
  season_tags?: string | null;
  popularity_score?: number | null;
  indicative_price: boolean;
}

export interface CatalogHolidayResult {
  source_item_id: string;
  name: string;
  destination: string;
  description: string;
  duration_days: number;
  price: number;
  currency: string;
  rating: number | null;
  package_type: string;
  included_items: string[];
  available_from: string | null;
  available_until: string | null;
  is_featured?: boolean | null;
  display_period?: string | null;
  flexible_dates?: boolean | null;
  season_tags?: string | null;
  popularity_score?: number | null;
  is_ai_generated?: boolean;
  indicative_price?: boolean;
}

export interface HolidayRecommendation {
  destination: string;
  title: string;
  summary: string;
  duration_days: number;
  season_tag?: string;
  highlights: string[];
  estimated_price_gbp: number;
}

export interface HolidaySearchResponse extends Page<HolidayResult> {
  source: 'catalog' | 'groq' | 'mixed';
  recommendations: HolidayRecommendation[];
}

export interface CombinedSearchResults {
  flights: FlightResult[];
  hotels: HotelResult[];
  bundles: { flight: FlightResult; hotel: HotelResult }[];
}

export type SearchResults = Page<JsonRecord> | CombinedSearchResults;

export interface AuthUser {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface RegisterRequest {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface UserProfile {
  user_id: string;
  preferred_currency: string;
  preferred_language: string;
  notification_opt_in: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProfileUpdate {
  preferred_currency?: string;
  preferred_language?: string;
  notification_opt_in?: boolean;
}

export interface SavedSearch {
  id: string;
  user_id: string;
  search_type: SearchType;
  display_name: string;
  search_parameters: SearchParameters;
  created_at: string;
  updated_at: string;
}

export type SavedSearchPage = Page<SavedSearch>;

export interface SavedSearchCreate {
  display_name: string;
  search_type: SearchType;
  search_parameters: SearchParameters;
}

export interface SavedSearchUpdate {
  display_name?: string;
  search_type?: SearchType;
  search_parameters?: SearchParameters;
}

export interface TravellerInput {
  first_name: string;
  last_name: string;
  date_of_birth?: string | null;
  nationality?: string | null;
  traveller_type: TravellerType;
}

export interface QuoteItemInput {
  item_type: 'FLIGHT' | 'HOTEL' | 'PACKAGE';
  source_item_id: string;
  quantity: number;
  item_snapshot?: JsonRecord;
}

export interface QuoteRequest {
  booking_type: BookingType;
  items: QuoteItemInput[];
  travellers: TravellerInput[];
  start_date: string;
  end_date?: string;
}

export interface BookingQuote {
  quote_id: string;
  items_snapshot: BookingQuoteLine[];
  subtotal: number;
  promo_credit_max: number;
  total_amount: number;
  currency: string;
  expires_at: string;
}

export interface BookingQuoteLine {
  item_type: 'FLIGHT' | 'HOTEL' | 'PACKAGE';
  source_item_id: string;
  display_name: string;
  quantity: number;
  unit_price: number;
  total_price: number;
  currency: string;
  start_date: string;
  end_date: string | null;
  item_snapshot: JsonRecord;
}

export interface PaymentSelection {
  method: PaymentMethod;
  demo_card_id?: string;
  mock_payment_token?: MockPaymentToken;
  promotional_credit_amount: number;
}

export interface DemoPaymentCard {
  id: string;
  cardholder_name: string;
  brand: 'VISA' | 'MASTERCARD' | 'AMEX';
  last_four: string;
  expiry_month: number;
  expiry_year: number;
}

export interface CreateBookingRequest {
  quote_id: string;
  travellers?: TravellerInput[];
  payment: PaymentSelection;
  contact_email?: string;
}

export interface BookingItem {
  id: string;
  item_type: 'FLIGHT' | 'HOTEL' | 'PACKAGE';
  source_item_id: string;
  item_snapshot: JsonRecord;
  quantity: number;
  unit_price: number;
  total_price: number;
}

export interface DemoTravelSnapshot {
  type: 'FLIGHT' | 'HOTEL' | 'HOLIDAY';
  id: string;
  is_demo: true;
  [key: string]: unknown;
}

export interface DemoHolidayPackageSnapshot extends DemoTravelSnapshot {
  type: 'HOLIDAY';
  name: string;
  destination: string;
  description: string;
  duration_days: number;
  price: string | number;
  currency: string;
  rating: number;
  package_type: string;
  included_items: string[];
  available_from: string;
  available_to: string;
  start_date: string;
  end_date: string;
}

export interface DemoFlightSnapshot extends DemoTravelSnapshot {
  type: 'FLIGHT';
  flight_number: string;
  airline_code: string;
  airline_name: string;
  origin: AirportSummary;
  destination: AirportSummary;
  departure_time: string;
  arrival_time: string;
  duration_minutes: number;
  stops: number;
  cabin_class: string;
  price: string | number;
  currency: string;
}

export interface DemoHotelSnapshot extends DemoTravelSnapshot {
  type: 'HOTEL';
  name: string;
  city: string;
  country: string | null;
  address: string;
  description: string;
  amenities: string[];
  lowest_nightly_price: string | number;
  currency: string;
  check_in: string;
  check_out: string;
}

export interface Traveller extends TravellerInput {
  id: string;
}

export interface Booking {
  id: string;
  booking_reference: string;
  user_id: string;
  booking_type: BookingType;
  status: BookingStatus;
  start_date: string;
  end_date: string | null;
  total_amount: number;
  promotional_credit_amount: number;
  payment_amount: number;
  currency: string;
  cancellation_deadline: string;
  contact_email: string | null;
  created_at: string;
  updated_at: string;
  items: BookingItem[];
  travellers: Traveller[];
}

export type ChatRequest = OpenApiComponents['schemas']['booking_ChatRequest'];
export type ChatResponse = OpenApiComponents['schemas']['booking_ChatResponse'];

export interface BookingUpdate {
  travellers?: TravellerInput[];
  contact_email?: string | null;
}

export interface CancellationResult {
  cancelled_ref: string;
  refund_amount: number;
  promo_restored: number;
  status: BookingStatus;
}

export interface PromotionalCredit {
  id: string;
  credit_code: string;
  balance: number;
  currency: string;
  expires_at: string;
  status: 'ACTIVE' | 'EXPIRED' | 'USED_UP';
}

export interface PaymentQuote {
  subtotal: number;
  discount: number;
  payable: number;
  currency: string;
  credits_applied: number;
}

export interface PaymentTransaction {
  transaction_id: string;
  reference: string;
  status: string;
  amount_applied: number;
  payment_method: PaymentMethod;
  created_at: string;
  booking_id: string;
  currency: string;
}

export type PaymentTransactionPage = Page<PaymentTransaction>;

export interface CatalogSearchParams {
  page?: number;
  page_size?: number;
  query?: string;
  country?: string;
}
