"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Asset, api, uploadFile } from "@/lib/api";

export function AssetsSection({ orgId, brandId, canWrite }: { orgId: string; brandId: string; canWrite: boolean }) {
  const { t, tCode, format } = useLocale();
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [uploadError, setUploadError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api<{ items: Asset[] }>(`/orgs/${orgId}/brands/${brandId}/assets`)
      .then((data) => {
        setAssets(data.items);
        setError(null);
      })
      .catch(setError);
  }, [orgId, brandId]);
  useEffect(load, [load]);

  async function onUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = input.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    setUploadError(null);
    try {
      await uploadFile<Asset>(`/orgs/${orgId}/brands/${brandId}/assets`, file);
      if (input.current) input.current.value = "";
      load();
    } catch (caught) {
      setUploadError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="assets-title">
      <h2 id="assets-title">{t("assets.title")}</h2>
      <p className="muted">{t("assets.help")}</p>
      <ErrorMessage error={error} />
      {assets?.length === 0 && <p className="muted">{t("assets.empty")}</p>}
      {assets && assets.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("assets.file")}</th>
                <th scope="col">{t("assets.type")}</th>
                <th scope="col">{t("assets.size")}</th>
                <th scope="col">{t("assets.checksum")}</th>
                <th scope="col">{t("assets.uploaded")}</th>
              </tr>
            </thead>
            <tbody>
              {assets.map((asset) => (
                <tr key={asset.id}>
                  <th scope="row">
                    {/* Same-origin, authorized on every request; always saved as a download. */}
                    <a href={`/api/v1/orgs/${orgId}/assets/${asset.id}/content`} download={asset.original_filename}
                       aria-label={t("assets.downloadNamed", { name: asset.original_filename })}>
                      {asset.original_filename}
                    </a>
                  </th>
                  <td>{tCode("mediaTypes", asset.media_type) || asset.media_type}</td>
                  <td>{format.fileSize(asset.size_bytes)}</td>
                  <td>
                    <code title={asset.sha256}>{asset.sha256.slice(0, 12)}…</code>
                  </td>
                  <td>{format.dateTime(asset.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canWrite && (
        <form onSubmit={onUpload}>
          <ErrorMessage error={uploadError} />
          <div className="field">
            <label htmlFor="asset-file">{t("assets.choose")}</label>
            <input id="asset-file" ref={input} type="file" required aria-describedby="asset-file-help" />
            <small id="asset-file-help" className="muted">
              {t("assets.accepted")}
            </small>
          </div>
          <button type="submit" disabled={busy}>
            {busy ? t("assets.uploading") : t("assets.upload")}
          </button>
        </form>
      )}
    </section>
  );
}
