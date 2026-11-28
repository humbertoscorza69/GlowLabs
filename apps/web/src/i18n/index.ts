/**
 * Minimal i18n: message catalogs per locale, {placeholder} interpolation and
 * locale-aware formatters built on Intl. English is the default and the
 * fallback. Only UI text is translated; user-created content is shown as is.
 */
import en from "./messages/en.json";
import es from "./messages/es.json";

export const LOCALES = ["en", "es"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";
export const LOCALE_COOKIE = "glowlabs_locale";

type Catalog = { [key: string]: string | Catalog };
const CATALOGS: Record<Locale, Catalog> = { en, es };

export function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && (LOCALES as readonly string[]).includes(value);
}

function lookup(catalog: Catalog, section: string, key: string): string | undefined {
  // Keys are "section.rest"; "rest" may itself contain dots (e.g. "job.claimed").
  const group = catalog[section];
  if (typeof group !== "object") return undefined;
  const value = group[key];
  return typeof value === "string" ? value : undefined;
}

export type Params = Record<string, string | number>;

export function hasMessage(locale: Locale, key: string): boolean {
  const dot = key.indexOf(".");
  return lookup(CATALOGS[locale], key.slice(0, dot), key.slice(dot + 1)) !== undefined;
}

export function translate(locale: Locale, key: string, params?: Params): string {
  const dot = key.indexOf(".");
  const section = key.slice(0, dot);
  const rest = key.slice(dot + 1);
  const template =
    lookup(CATALOGS[locale], section, rest) ?? lookup(CATALOGS[DEFAULT_LOCALE], section, rest) ?? key;
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in params ? String(params[name]) : match,
  );
}

export interface Formatters {
  dateTime(value: string | null | undefined): string;
  /** Calendar date (YYYY-MM-DD), shown without time-zone shifting. */
  date(value: string): string;
  /** Month and year of a calendar date. */
  month(value: string): string;
  number(value: number): string;
  percent(value: number): string;
  duration(ms: number): string;
  bytes(value: number): string;
  /** File size in the largest unit that keeps it readable. */
  fileSize(value: number): string;
  currency(amount: string, currency: string): string;
}

export function formatters(locale: Locale): Formatters {
  const dateTime = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "medium" });
  const date = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  const month = new Intl.DateTimeFormat(locale, { month: "long", year: "numeric" });
  const number = new Intl.NumberFormat(locale);
  const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  const unit = (name: string, digits = 0) =>
    new Intl.NumberFormat(locale, {
      style: "unit",
      unit: name,
      unitDisplay: "short",
      maximumFractionDigits: digits,
    });
  return {
    dateTime: (value) => (value ? dateTime.format(new Date(value)) : "—"),
    date: (value) => date.format(new Date(`${value}T00:00:00`)),
    month: (value) => month.format(new Date(`${value}T00:00:00`)),
    number: (value) => number.format(value),
    percent: (value) => percent.format(value / 100),
    duration: (ms) => (ms < 1000 ? unit("millisecond").format(ms) : unit("second", 2).format(ms / 1000)),
    bytes: (value) => unit("megabyte", 1).format(value / (1024 * 1024)),
    fileSize: (value) =>
      value < 1024
        ? unit("byte").format(value)
        : value < 1024 * 1024
          ? unit("kilobyte", 1).format(value / 1024)
          : unit("megabyte", 1).format(value / (1024 * 1024)),
    currency: (amount, currency) =>
      new Intl.NumberFormat(locale, { style: "currency", currency }).format(Number(amount)),
  };
}
