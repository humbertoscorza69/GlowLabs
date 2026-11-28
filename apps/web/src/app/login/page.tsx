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

  useEffect(() => {
    if (me) router.replace("/brands");
  }, [me, router]);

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
      router.replace("/brands");
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card card-narrow" aria-labelledby="login-title">
      <h1 id="login-title">{t("login.title")}</h1>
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
