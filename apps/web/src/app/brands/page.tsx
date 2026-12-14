"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorMessage, Field } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { outcomeKey } from "@/lib/instagram";
import { type Brand, api } from "@/lib/api";
import { useSession } from "@/lib/session";

const OPTIONAL = ["industry", "description", "audience", "primary_locale", "website_url", "instagram_handle"];

export default function BrandsPage() {
  const { t, format } = useLocale();
  const router = useRouter();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const [brands, setBrands] = useState<Brand[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // `/brands?instagram=<outcome>` after an authorization whose brand is unknown.
  const [instagramNotice, setInstagramNotice] = useState<string | null>(null);

  useEffect(() => {
    const key = outcomeKey(new URLSearchParams(window.location.search).get("instagram"));
    if (!key) return;
    setInstagramNotice(key);
    router.replace("/brands", { scroll: false });
  }, [router]);

  const load = useCallback(() => {
    if (!orgId) return;
    api<{ items: Brand[] }>(`/orgs/${orgId}/brands`)
      .then((data) => {
        setBrands(data.items);
        setError(null);
      })
      .catch(setError);
  }, [orgId]);

  useEffect(() => {
    setBrands(null);
    load();
  }, [load]);

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const body: Record<string, string> = {
      name: String(form.get("name") ?? ""),
      slug: String(form.get("slug") ?? ""),
    };
    for (const key of OPTIONAL) {
      const value = String(form.get(key) ?? "").trim();
      if (value) body[key] = value;
    }
    setBusy(true);
    setFormError(null);
    try {
      await api<Brand>(`/orgs/${orgId}/brands`, { method: "POST", body });
      formElement.reset();
      load();
    } catch (caught) {
      setFormError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;

  return (
    <>
      <div className="row spread">
        <h1>{t("brands.title")}</h1>
        {brands && <span className="muted">{t("brands.count", { count: format.number(brands.length) })}</span>}
      </div>
      {instagramNotice && (
        <p id="instagram-callback-notice" className="notice" role="status">
          <strong>{t("instagram.callbackNoticeTitle")}:</strong> {t(instagramNotice)}
        </p>
      )}
      <ErrorMessage error={error} />

      <section className="card" aria-label={t("brands.title")}>
        {brands === null && !error && <p className="muted">{t("app.loading")}</p>}
        {brands?.length === 0 && <p className="muted">{t("brands.empty")}</p>}
        {brands && brands.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t("fields.name")}</th>
                  <th scope="col">{t("fields.industry")}</th>
                  <th scope="col">{t("fields.primary_locale")}</th>
                  <th scope="col">{t("fields.updated_at")}</th>
                </tr>
              </thead>
              <tbody>
                {brands.map((brand) => (
                  <tr key={brand.id}>
                    <th scope="row">
                      <Link href={`/brands/${brand.id}`}>{brand.name}</Link>
                    </th>
                    <td>{brand.industry ?? t("common.none")}</td>
                    <td>{brand.primary_locale ?? t("common.none")}</td>
                    <td>{format.dateTime(brand.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {can("brand:write") && (
        <section className="card" aria-labelledby="new-brand-title">
          <h2 id="new-brand-title">{t("brands.new")}</h2>
          <ErrorMessage error={formError} />
          <form onSubmit={onCreate}>
            <div className="form-grid">
              <Field name="name" label={t("fields.name")} required />
              <Field name="slug" label={t("fields.slug")} help={t("brands.slugHelp")} required />
              <Field name="industry" label={t("fields.industry")} />
              <Field name="primary_locale" label={t("fields.primary_locale")} help={t("brands.localeHelp")} />
              <Field name="website_url" label={t("fields.website_url")} type="url" />
              <Field name="instagram_handle" label={t("fields.instagram_handle")} />
            </div>
            <Field name="description" label={t("fields.description")} multiline />
            <Field name="audience" label={t("fields.audience")} multiline />
            <button type="submit" disabled={busy}>
              {busy ? t("brands.creating") : t("brands.create")}
            </button>
          </form>
        </section>
      )}
    </>
  );
}
