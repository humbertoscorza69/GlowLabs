"use client";

import { useCallback, useEffect, useState } from "react";
import { AuditTable, UsageTable } from "@/components/records";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type AuditEvent, type UsageEvent, api } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function ActivityPage() {
  const { t } = useLocale();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const canAudit = can("audit:read");
  const canUsage = can("usage:read");
  const [audit, setAudit] = useState<AuditEvent[] | null>(null);
  const [usage, setUsage] = useState<UsageEvent[] | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(async () => {
    if (!orgId) return;
    setError(null);
    try {
      if (canAudit) setAudit((await api<{ items: AuditEvent[] }>(`/orgs/${orgId}/audit-events`)).items);
      if (canUsage) setUsage((await api<{ items: UsageEvent[] }>(`/orgs/${orgId}/usage-events`)).items);
    } catch (caught) {
      setError(caught);
    }
  }, [orgId, canAudit, canUsage]);

  useEffect(() => {
    setAudit(null);
    setUsage(null);
    void load();
  }, [load]);

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;

  return (
    <>
      <div className="row spread">
        <h1>{t("activity.title")}</h1>
        <button type="button" className="button-quiet" onClick={() => void load()}>
          {t("common.refresh")}
        </button>
      </div>
      <ErrorMessage error={error} />

      <section className="card" aria-labelledby="usage-title">
        <h2 id="usage-title">{t("activity.usage")}</h2>
        {!canUsage && <p className="notice">{t("common.noPermission")}</p>}
        {canUsage && usage?.length === 0 && <p className="muted">{t("activity.usageEmpty")}</p>}
        {canUsage && usage && usage.length > 0 && <UsageTable events={usage} linkJobs />}
      </section>

      <section className="card" aria-labelledby="audit-title">
        <h2 id="audit-title">{t("activity.audit")}</h2>
        {!canAudit && <p className="notice">{t("common.noPermission")}</p>}
        {canAudit && audit?.length === 0 && <p className="muted">{t("activity.auditEmpty")}</p>}
        {canAudit && audit && audit.length > 0 && <AuditTable events={audit} linkJobs />}
      </section>
    </>
  );
}
