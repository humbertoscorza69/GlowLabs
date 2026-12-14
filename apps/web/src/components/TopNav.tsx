"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LOCALES, type Locale } from "@/i18n";
import { useLocale } from "@/i18n/LocaleProvider";
import { isPublicPath } from "@/lib/client-link";
import { useSession } from "@/lib/session";

export function LanguageSelector() {
  const { locale, setLocale, t } = useLocale();
  return (
    <div className="nav-control">
      <label htmlFor="language-select">{t("nav.language")}</label>
      <select
        id="language-select"
        value={locale}
        onChange={(event) => setLocale(event.target.value as Locale)}
      >
        {LOCALES.map((code) => (
          // Each language is named in itself so anyone can find their own.
          <option key={code} value={code} lang={code}>
            {code.toUpperCase()} · {t(`languages.${code}`)}
          </option>
        ))}
      </select>
    </div>
  );
}

export function TopNav() {
  const { t } = useLocale();
  const { me, membership, setOrganization, signOut, can } = useSession();
  const pathname = usePathname();
  const current = (href: string) => (pathname.startsWith(href) ? "page" : undefined);
  // Public pages (a client opening a connection link) show no navigation, whoever is signed in.
  const publicPage = isPublicPath(pathname);

  return (
    <header className="topnav">
      <a className="skip-link" href="#main">
        {t("app.skipToContent")}
      </a>
      <span className="brandmark">{t("app.name")}</span>
      {me && !publicPage && (
        <nav aria-label={t("nav.main")}>
          <Link href="/brands" aria-current={current("/brands")}>
            {t("nav.brands")}
          </Link>
          <Link href="/activity" aria-current={current("/activity")}>
            {t("nav.activity")}
          </Link>
          {can("budget:read") && (
            <Link href="/budgets" aria-current={current("/budgets")}>
              {t("nav.budgets")}
            </Link>
          )}
          {can("member:read") && (
            <Link href="/members" aria-current={current("/members")}>
              {t("nav.members")}
            </Link>
          )}
          <Link href="/account" aria-current={current("/account")}>
            {t("nav.account")}
          </Link>
        </nav>
      )}
      <div className="topnav-right">
        {me && !publicPage && me.memberships.length > 0 && (
          <div className="nav-control">
            <label htmlFor="org-select">{t("nav.organization")}</label>
            <select
              id="org-select"
              value={membership?.organization_id ?? ""}
              onChange={(event) => setOrganization(event.target.value)}
            >
              {me.memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name}
                </option>
              ))}
            </select>
          </div>
        )}
        <LanguageSelector />
        {me && !publicPage && (
          <button
            type="button"
            className="button-quiet"
            onClick={() => void signOut()}
            title={t("nav.signedInAs", { name: me.user.email })}
          >
            {t("nav.signOut")}
          </button>
        )}
      </div>
    </header>
  );
}
