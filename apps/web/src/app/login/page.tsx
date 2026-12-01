"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { ErrorMessage, Field } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Me, api } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function LoginPage() {
  const { t } = useLocale();
  const { me, signIn } = useSession();
  const router = useRouter();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  // A person who came from an invitation link goes back to it after signing in.
  const landing = () => {
    try {
      return window.sessionStorage.getItem("glowlabs_invite") ? "/invite" : "/brands";
    } catch {
      return "/brands";
    }
  };

  useEffect(() => {
    if (me) router.replace(landing());
  }, [me, router]);

  // One-time notice left by the page that ended the session (password change).
  useEffect(() => {
    try {
      const flag = window.sessionStorage.getItem("glowlabs_notice");
      if (flag) {
        window.sessionStorage.removeItem("glowlabs_notice");
        setNotice(flag);
      }
    } catch {
      /* storage unavailable: no notice */
    }
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const data = await api<Me>("/auth/login", {
        method: "POST",
        body: { email: form.get("email"), password: form.get("password") },
      });
      signIn(data);
      router.replace(landing());
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card card-narrow" aria-labelledby="login-title">
      <h1 id="login-title">{t("login.title")}</h1>
      {notice === "password_changed" && (
        <p className="notice" role="status">
          {t("login.passwordChanged")}
        </p>
      )}
      <ErrorMessage error={error} />
      {/* method="post": if the form is ever submitted before scripts load, the
          browser must not put the credentials in the URL (the GET default). */}
      <form method="post" onSubmit={onSubmit}>
        <Field name="email" label={t("login.email")} type="email" required autoComplete="username" />
        <Field
          name="password"
          label={t("login.password")}
          type="password"
          required
          autoComplete="current-password"
        />
        <button type="submit" disabled={busy}>
          {busy ? t("login.submitting") : t("login.submit")}
        </button>
      </form>
    </section>
  );
}
