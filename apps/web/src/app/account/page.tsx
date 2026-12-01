"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { ErrorMessage, Field } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { ApiError, api } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function AccountPage() {
  const { t } = useLocale();
  const { me, loading, endSession } = useSession();
  const router = useRouter();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const current = String(form.get("current_password") ?? "");
    const next = String(form.get("new_password") ?? "");
    setError(null);
    if (next !== String(form.get("repeat_password") ?? "")) {
      setError(new ApiError(0, "validation_error", [{ field: "repeat_password", code: "mismatch" }]));
      return;
    }
    if (next.length < 12) {
      setError(new ApiError(0, "validation_error", [{ field: "new_password", code: "password_too_short" }]));
      return;
    }
    setBusy(true);
    try {
      await api("/auth/password", {
        method: "POST",
        body: { current_password: current, new_password: next },
      });
      // The server ended every session of this account, this one included.
      try {
        window.sessionStorage.setItem("glowlabs_notice", "password_changed");
      } catch {
        /* storage unavailable: the login page just has no notice */
      }
      endSession();
      router.replace("/login");
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;

  return (
    <>
      <h1>{t("account.title")}</h1>
      <section className="card" aria-labelledby="account-info-title">
        <h2 id="account-info-title">{t("account.you")}</h2>
        <dl className="facts">
          <dt>{t("fields.name")}</dt>
          <dd>{me.user.display_name}</dd>
          <dt>{t("fields.email")}</dt>
          <dd id="account-email">{me.user.email}</dd>
        </dl>
      </section>

      <section className="card" aria-labelledby="password-title">
        <h2 id="password-title">{t("account.changePassword")}</h2>
        <p className="muted">{t("account.changePasswordHelp")}</p>
        <ErrorMessage error={error} />
        {/* method="post": a submit before scripts load must not put passwords in the URL. */}
        <form method="post" onSubmit={onSubmit}>
          <input type="hidden" name="username" value={me.user.email} autoComplete="username" readOnly />
          <Field
            name="current_password"
            label={t("fields.current_password")}
            type="password"
            required
            autoComplete="current-password"
          />
          <Field
            name="new_password"
            label={t("fields.new_password")}
            type="password"
            required
            autoComplete="new-password"
            help={t("account.passwordHelp")}
          />
          <Field
            name="repeat_password"
            label={t("fields.repeat_password")}
            type="password"
            required
            autoComplete="new-password"
          />
          <button type="submit" disabled={busy}>
            {t("account.submit")}
          </button>
        </form>
      </section>
    </>
  );
}
