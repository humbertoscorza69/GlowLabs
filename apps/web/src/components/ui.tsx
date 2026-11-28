"use client";

import { useEffect, useRef } from "react";
import { useLocale } from "@/i18n/LocaleProvider";
import { ApiError, type JobStatus } from "@/lib/api";

/** Translated API error, including per-field validation messages. */
export function ErrorMessage({ error }: { error: unknown }) {
  const { t, tCode } = useLocale();
  if (!error) return null;
  const apiError = error instanceof ApiError ? error : new ApiError(0, "unknown");
  return (
    <div className="alert" role="alert">
      <p>{tCode("errors", apiError.code, "errors.unknown")}</p>
      {apiError.details.length > 0 && (
        <ul>
          {apiError.details.map((detail, index) => (
            <li key={index}>
              {tCode("validation", detail.code, "validation.generic").replace(
                "{field}",
                tCode("fields", detail.field) || t("common.unknown"),
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function StatusBadge({ status }: { status: JobStatus }) {
  const { t } = useLocale();
  return <span className={`badge badge-${status}`}>{t(`status.${status}`)}</span>;
}

export function Field({
  name,
  label,
  help,
  required,
  type = "text",
  multiline,
  autoComplete,
}: {
  name: string;
  label: string;
  help?: string;
  required?: boolean;
  type?: string;
  multiline?: boolean;
  autoComplete?: string;
}) {
  const helpId = help ? `${name}-help` : undefined;
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      {multiline ? (
        <textarea id={name} name={name} rows={3} aria-describedby={helpId} />
      ) : (
        <input
          id={name}
          name={name}
          type={type}
          required={required}
          autoComplete={autoComplete}
          aria-describedby={helpId}
        />
      )}
      {help && (
        <small id={helpId} className="muted">
          {help}
        </small>
      )}
    </div>
  );
}

/** Call `callback` now and every `intervalMs` while `active`. */
export function usePolling(callback: () => void, intervalMs: number, active: boolean): void {
  const saved = useRef(callback);
  useEffect(() => {
    saved.current = callback;
  });
  useEffect(() => {
    saved.current();
    if (!active) return;
    const timer = window.setInterval(() => saved.current(), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs, active]);
}
