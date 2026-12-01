"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { ErrorMessage, Field } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { ApiError, type InvitationPreview, api } from "@/lib/api";
import { useSession } from "@/lib/session";

const TOKEN_KEY = "glowlabs_invite";

function readStored(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function storeToken(token: string): void {
  try {
    window.sessionStorage.setItem(TOKEN_KEY, token);
  } catch {
    /* storage unavailable: the link must then be opened again after signing in */
  }
}

function clearToken(): void {
  try {
    window.sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* nothing to clear */
  }
}

/** The token comes in the address fragment (never sent to any server). It is
 * moved to this tab's session storage and removed from the address bar. */
function takeToken(): string | null {
  const fragment = window.location.hash.replace(/^#/, "").trim();
  if (fragment) {
    storeToken(fragment);
    window.history.replaceState(window.history.state, "", window.location.pathname);
    return fragment;
  }
  return readStored();
}

type Phase = "reading" | "missing" | "looking" | "ready" | "failed" | "done";

export default function InvitePage() {
  const { t, format } = useLocale();
  const { me, loading, refresh, signOut } = useSession();
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [phase, setPhase] = useState<Phase>("reading");
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const found = takeToken();
    if (!found) {
      setPhase("missing");
      return;
    }
    setToken(found);
    setPhase("looking");
    let cancelled = false;
    api<InvitationPreview>("/invitations/lookup", { method: "POST", body: { token: found } })
      .then((data) => {
        if (cancelled) return;
        setPreview(data);
        setPhase("ready");
      })
      .catch((caught) => {
        if (cancelled) return;
        // A link that can never work again is not kept.
        if (caught instanceof ApiError && caught.status >= 400 && caught.status < 500) clearToken();
        setError(caught);
        setPhase("failed");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function onRegister(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    setFormError(null);
    if (password !== String(form.get("repeat_password") ?? "")) {
      setFormError(new ApiError(0, "validation_error", [{ field: "repeat_password", code: "mismatch" }]));
      return;
    }
    if (password.length < 12) {
      setFormError(new ApiError(0, "validation_error", [{ field: "password", code: "password_too_short" }]));
      return;
    }
    setBusy(true);
    try {
      await api("/invitations/register", {
        method: "POST",
        body: { token, display_name: String(form.get("display_name") ?? "").trim(), password },
      });
      clearToken();
      setToken(null);
      setPhase("done");
    } catch (caught) {
      setFormError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function onAccept() {
    if (!token) return;
    setBusy(true);
    setFormError(null);
    try {
      await api("/invitations/accept", { method: "POST", body: { token } });
      clearToken();
      await refresh();
      router.replace("/brands");
    } catch (caught) {
      setFormError(caught);
      setBusy(false);
    }
  }

  const heading = <h1>{t("invite.title")}</h1>;

  if (phase === "reading" || phase === "looking" || (phase === "ready" && loading)) {
    return (
      <section className="card card-narrow">
        {heading}
        <p className="muted">{t("app.loading")}</p>
      </section>
    );
  }

  if (phase === "missing") {
    return (
      <section className="card card-narrow">
        {heading}
        <p className="notice">{t("invite.missing")}</p>
      </section>
    );
  }

  if (phase === "failed") {
    return (
      <section className="card card-narrow">
        {heading}
        <ErrorMessage error={error} />
        <p className="muted">{t("invite.askAgain")}</p>
      </section>
    );
  }

  if (phase === "done") {
    return (
      <section className="card card-narrow">
        {heading}
        <p className="notice" role="status">
          {t("invite.registered")}
        </p>
        <p>
          <Link className="button" href="/login">
            {t("invite.goToLogin")}
          </Link>
        </p>
      </section>
    );
  }

  if (!preview) return null;

  const summary = (
    <p>
      {t("invite.summary", {
        organization: preview.organization_name,
        role: t(`roles.${preview.role}`),
      })}{" "}
      <strong id="invite-email-shown">{preview.email}</strong>
      <br />
      <small className="muted">{t("invite.expires", { date: format.dateTime(preview.expires_at) })}</small>
    </p>
  );

  // New person: choose a name and a password.
  if (!preview.account_exists) {
    return (
      <section className="card card-narrow" aria-labelledby="invite-title">
        <h1 id="invite-title">{t("invite.title")}</h1>
        {summary}
        <p className="muted">{t("invite.createAccount")}</p>
        <ErrorMessage error={formError} />
        <form method="post" onSubmit={onRegister}>
          <input type="hidden" name="username" value={preview.email} autoComplete="username" readOnly />
          <Field name="display_name" label={t("invite.displayName")} required autoComplete="name" />
          <Field
            name="password"
            label={t("fields.password")}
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
            {t("invite.createSubmit")}
          </button>
        </form>
      </section>
    );
  }

  // Existing account: it signs in and accepts. No password is ever set here.
  const signedInEmail = me?.user.email.toLowerCase();
  return (
    <section className="card card-narrow" aria-labelledby="invite-title">
      <h1 id="invite-title">{t("invite.title")}</h1>
      {summary}
      {!me && (
        <>
          <p className="notice">{t("invite.signInFirst", { email: preview.email })}</p>
          <p>
            <Link className="button" href="/login">
              {t("invite.signIn")}
            </Link>
          </p>
        </>
      )}
      {me && signedInEmail !== preview.email.toLowerCase() && (
        <>
          <p className="notice">{t("invite.wrongAccount", { email: preview.email, current: me.user.email })}</p>
          <p>
            <button type="button" onClick={() => void signOut()}>
              {t("nav.signOut")}
            </button>
          </p>
        </>
      )}
      {me && signedInEmail === preview.email.toLowerCase() && (
        <>
          <ErrorMessage error={formError} />
          <button type="button" disabled={busy} onClick={() => void onAccept()}>
            {t("invite.accept")}
          </button>
        </>
      )}
    </section>
  );
}
