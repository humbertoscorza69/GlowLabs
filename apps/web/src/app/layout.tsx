import type { Metadata } from "next";
import { cookies } from "next/headers";
import { TopNav } from "@/components/TopNav";
import { DEFAULT_LOCALE, LOCALE_COOKIE, isLocale } from "@/i18n";
import { LocaleProvider } from "@/i18n/LocaleProvider";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = { title: "GlowLabs" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // English unless the user chose otherwise; the choice is stored in a cookie
  // so the very first server render already uses it.
  const stored = (await cookies()).get(LOCALE_COOKIE)?.value;
  const locale = isLocale(stored) ? stored : DEFAULT_LOCALE;

  return (
    <html lang={locale}>
      <body>
        <LocaleProvider initialLocale={locale}>
          <SessionProvider>
            <TopNav />
            <main id="main">{children}</main>
          </SessionProvider>
        </LocaleProvider>
      </body>
    </html>
  );
}
