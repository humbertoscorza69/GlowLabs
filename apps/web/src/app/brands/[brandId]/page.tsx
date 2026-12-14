"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AssetsSection } from "@/components/assets";
import { BriefsSection } from "@/components/briefs";
import { ConversationsSection } from "@/components/conversations";
import { GoalsSection } from "@/components/goals";
import { InstagramSection } from "@/components/instagram";
import { ErrorMessage, StatusBadge, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Brand, type Job, api, newIdempotencyKey } from "@/lib/api";
import { useSession } from "@/lib/session";

const PROFILE_FIELDS = [
  "slug",
  "industry",
  "description",
  "audience",
  "primary_locale",
  "website_url",
  "instagram_handle",
] as const;

export default function BrandDetailPage() {
  const { brandId } = useParams<{ brandId: string }>();
  const router = useRouter();
  const { t, format } = useLocale();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const [brand, setBrand] = useState<Brand | null>(null);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [goalsVersion, setGoalsVersion] = useState(0);
  // One key per intent to create a snapshot. A double click or a retry after a
  // network error reuses it, so the server creates a single job.
  const idempotencyKey = useRef(newIdempotencyKey());

  useEffect(() => {
    if (!orgId) return;
    setBrand(null);
    api<Brand>(`/orgs/${orgId}/brands/${brandId}`).then(setBrand).catch(setError);
  }, [orgId, brandId]);

  const loadJobs = useCallback(() => {
    if (!orgId) return;
    api<{ items: Job[] }>(`/orgs/${orgId}/jobs?brand_id=${brandId}`)
      .then((data) => setJobs(data.items))
      .catch(() => undefined);
  }, [orgId, brandId]);
  usePolling(loadJobs, 2000, Boolean(orgId));

  async function onSubmit() {
    setBusy(true);
    setSubmitError(null);
    try {
      const job = await api<Job>(`/orgs/${orgId}/jobs`, {
        method: "POST",
        body: { kind: "brand_snapshot", brand_id: brandId },
        headers: { "idempotency-key": idempotencyKey.current },
      });
      idempotencyKey.current = newIdempotencyKey();
      router.push(`/jobs/${job.id}`);
    } catch (caught) {
      setSubmitError(caught);
      setBusy(false);
    }
  }

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;

  return (
    <>
      <p>
        <Link href="/brands">← {t("nav.brands")}</Link>
      </p>
      <ErrorMessage error={error} />
      {!brand && !error && <p className="muted">{t("app.loading")}</p>}
      {brand && (
        <>
          <h1>{brand.name}</h1>
          <section className="card" aria-labelledby="profile-title">
            <h2 id="profile-title">{t("brands.detail")}</h2>
            <dl className="facts">
              {PROFILE_FIELDS.map((field) => (
                <div key={field} style={{ display: "contents" }}>
                  <dt>{t(`fields.${field}`)}</dt>
                  <dd>{brand[field] ?? t("common.none")}</dd>
                </div>
              ))}
              <dt>{t("fields.version")}</dt>
              <dd>{format.number(brand.version)}</dd>
              <dt>{t("fields.updated_at")}</dt>
              <dd>{format.dateTime(brand.updated_at)}</dd>
            </dl>
          </section>

          {orgId && (
            <GoalsSection orgId={orgId} brandId={brandId} canWrite={can("goal:write")}
                          onChanged={() => setGoalsVersion((version) => version + 1)} />
          )}
          {orgId && (
            <BriefsSection orgId={orgId} brandId={brandId} canSubmit={can("job:submit")}
                           goalsVersion={goalsVersion} />
          )}
          {orgId && (
            <InstagramSection orgId={orgId} brandId={brandId} canRead={can("instagram:read")}
                              canSync={can("instagram:sync")} canConnect={can("instagram:connect")} />
          )}
          {orgId && (
            <ConversationsSection orgId={orgId} brandId={brandId} canRead={can("conversation:read")}
                                  canSimulate={can("conversation:simulate")} />
          )}
          {orgId && <AssetsSection orgId={orgId} brandId={brandId} canWrite={can("asset:write")} />}

          <section className="card" aria-labelledby="snapshot-title">
            <h2 id="snapshot-title">{t("jobs.snapshotTitle")}</h2>
            <p className="muted">{t("jobs.snapshotHelp")}</p>
            <ErrorMessage error={submitError} />
            {can("job:submit") ? (
              <button type="button" onClick={onSubmit} disabled={busy}>
                {busy ? t("jobs.submitting") : t("jobs.submit")}
              </button>
            ) : (
              <p className="notice">{t("errors.forbidden")}</p>
            )}
          </section>

          <section className="card" aria-labelledby="jobs-title">
            <h2 id="jobs-title">{t("jobs.title")}</h2>
            {jobs?.length === 0 && <p className="muted">{t("jobs.empty")}</p>}
            {jobs && jobs.length > 0 && (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("jobs.created")}</th>
                      <th scope="col">{t("jobs.kind")}</th>
                      <th scope="col">{t("jobs.status")}</th>
                      <th scope="col">{t("jobs.progress")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((job) => (
                      <tr key={job.id}>
                        <th scope="row">
                          <Link href={`/jobs/${job.id}`}>{format.dateTime(job.created_at)}</Link>
                        </th>
                        <td>{t(`kinds.${job.kind}`)}</td>
                        <td>
                          <StatusBadge status={job.status} />
                        </td>
                        <td>{format.percent(job.progress)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
