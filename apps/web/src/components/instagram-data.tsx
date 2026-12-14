"use client";

import { useLocale } from "@/i18n/LocaleProvider";
import {
  type Cell,
  type InstagramConnection,
  type InstagramMedia,
  METRIC_COLUMNS,
  PROFILE_COUNTS,
  metricCell,
  profileCell,
  reasonKey,
  safeLink,
  truncate,
} from "@/lib/instagram";

/** Profile counts. A count Meta did not return is "Unavailable" with its reason, never 0. */
export function InstagramProfile({ profile }: { profile: NonNullable<InstagramConnection["profile"]> }) {
  const { t, format } = useLocale();
  const text = (field: string) => (typeof profile[field] === "string" && profile[field] ? String(profile[field]) : null);
  const show = (cell: Cell) =>
    cell.kind === "value" ? (
      format.number(cell.value)
    ) : (
      <span data-unavailable={cell.reason} title={t(reasonKey(cell.reason))}>
        {t("instagram.unavailableValue")} ({t(reasonKey(cell.reason))})
      </span>
    );
  return (
    <div data-testid="instagram-profile">
      <h3>{t("instagram.profileTitle")}</h3>
      <dl className="facts">
        {text("name") && (
          <>
            <dt>{t("instagram.profileName")}</dt>
            <dd>{text("name")}</dd>
          </>
        )}
        {text("biography") && (
          <>
            <dt>{t("instagram.profileBiography")}</dt>
            <dd>{text("biography")}</dd>
          </>
        )}
        {PROFILE_COUNTS.map(({ id, field }) => (
          <div key={id} style={{ display: "contents" }}>
            <dt>{t(`instagram.${id}`)}</dt>
            <dd data-testid={`instagram-profile-${id}`}>{show(profileCell(profile, field))}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** Recent posts and their numbers. A missing number is "—" with its reason. */
export function InstagramMediaTable({ items }: { items: InstagramMedia[] }) {
  const { t, format } = useLocale();
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">{t("instagram.colDate")}</th>
            <th scope="col">{t("instagram.colType")}</th>
            <th scope="col">{t("instagram.colCaption")}</th>
            <th scope="col">{t("instagram.colLink")}</th>
            {METRIC_COLUMNS.map(({ id }) => (
              <th scope="col" key={id}>
                {t(`instagram.${id}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((media) => {
            const link = safeLink(media.permalink);
            return (
              <tr key={media.id} data-testid="instagram-media">
                <th scope="row">{format.dateTime(media.posted_at)}</th>
                <td>{media.media_product_type ?? media.media_type ?? t("common.none")}</td>
                <td>{truncate(media.caption) || t("instagram.noCaption")}</td>
                <td>
                  {link ? (
                    <a href={link} target="_blank" rel="noopener noreferrer">
                      {t("instagram.openPost")}
                    </a>
                  ) : (
                    t("common.none")
                  )}
                </td>
                {METRIC_COLUMNS.map(({ id, metric }) => {
                  const cell = metricCell(media, metric);
                  if (cell.kind === "value") {
                    return (
                      <td key={id} data-metric={id}>
                        {format.number(cell.value)}
                      </td>
                    );
                  }
                  const reason = t(reasonKey(cell.reason));
                  return (
                    <td key={id} data-metric={id} data-unavailable={cell.reason} title={reason}>
                      <span role="img" aria-label={reason}>
                        {t("common.none")}
                      </span>
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
