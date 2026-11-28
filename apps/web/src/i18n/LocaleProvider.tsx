"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  type Formatters,
  LOCALE_COOKIE,
  type Locale,
  type Params,
  formatters,
  hasMessage,
  translate,
} from "./index";

interface LocaleContextValue {
  locale: Locale;
  setLocale(locale: Locale): void;
  t(key: string, params?: Params): string;
  /** Translate `prefix.code` if a message exists, otherwise use `fallbackKey`. */
  tCode(prefix: string, code: string | null | undefined, fallbackKey?: string): string;
  format: Formatters;
}

const LocaleContext = createContext<LocaleContextValue | null>(null);

const ONE_YEAR_SECONDS = 60 * 60 * 24 * 365;

export function LocaleProvider({
  initialLocale,
  children,
}: {
  initialLocale: Locale;
  children: React.ReactNode;
}) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale);

  const setLocale = useCallback((next: Locale) => {
    // Persist the preference: the server reads this cookie on the next visit.
    document.cookie = `${LOCALE_COOKIE}=${next}; path=/; max-age=${ONE_YEAR_SECONDS}; samesite=lax`;
    setLocaleState(next);
  }, []);

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  const value = useMemo<LocaleContextValue>(() => {
    const t = (key: string, params?: Params) => translate(locale, key, params);
    return {
      locale,
      setLocale,
      t,
      tCode: (prefix, code, fallbackKey) => {
        if (code && hasMessage(locale, `${prefix}.${code}`)) return t(`${prefix}.${code}`);
        if (code && hasMessage("en", `${prefix}.${code}`)) return t(`${prefix}.${code}`);
        return fallbackKey ? t(fallbackKey) : (code ?? "");
      },
      format: formatters(locale),
    };
  }, [locale, setLocale]);

  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useLocale(): LocaleContextValue {
  const context = useContext(LocaleContext);
  if (!context) throw new Error("useLocale must be used inside LocaleProvider");
  return context;
}
