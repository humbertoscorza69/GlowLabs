"use client";

import { useLocale } from "@/i18n/LocaleProvider";
import type { BriefGoal, EvidenceBrief } from "@/lib/brief";

/** A synthetic Evidence -> Brief result, readable without opening the JSON.
 * The words of the brief are data (English); the labels around them are translated. */
export function BriefResult({ brief: doc }: { brief: EvidenceBrief }) {
  const { t, tCode, format } = useLocale();
  const { goal, evidence, analysis, brief } = doc;
  const accounts = new Map(evidence.reference_accounts.map((account) => [account.ref, account.label]));

  const amount = (value: string | null) => {
    if (value === null) return tCode("baselineReasons", goal.baseline_null_reason, "common.unknown");
    if (goal.unit === "currency" && goal.currency) return format.currency(value, goal.currency);
    return goal.unit === "percent" ? format.percent(Number(value)) : format.number(Number(value));
  };
  const metricName = (g: BriefGoal) => (g.metric === "custom" ? g.metric_label : t(`metrics.${g.metric}`));

  return (
    <div className="brief">
      <p className="notice" role="note">
        <strong>{t("briefs.syntheticTitle")}</strong> {t("briefs.syntheticNotice")}
      </p>

      <h3>{t("briefs.goalTitle")}</h3>
      <dl className="facts">
        <dt>{t("fields.name")}</dt>
        <dd>{goal.name}</dd>
        <dt>{t("fields.metric")}</dt>
        <dd>
          {metricName(goal)} · {t(`dataSources.${goal.data_source}`)}
        </dd>
        <dt>{t("briefs.fromTo")}</dt>
        <dd>
          {amount(goal.baseline_value)} → {amount(goal.target_value)}
        </dd>
        <dt>{t("goals.timeframe")}</dt>
        <dd>
          {format.date(goal.starts_on)} – {format.date(goal.due_on)}
        </dd>
      </dl>

      <h3>{t("briefs.evidenceTitle")}</h3>
      <p className="muted">{t("briefs.evidenceHelp")}</p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">{t("briefs.observation")}</th>
              <th scope="col">{t("briefs.account")}</th>
              <th scope="col">{t("briefs.opening")}</th>
              <th scope="col">{t("briefs.length")}</th>
              <th scope="col">{t("briefs.views")}</th>
              <th scope="col">{t("briefs.relative")}</th>
            </tr>
          </thead>
          <tbody>
            {evidence.observations.map((obs) => (
              <tr key={obs.id}>
                <th scope="row">
                  <code>{obs.id}</code>
                </th>
                <td>{accounts.get(obs.account) ?? obs.account}</td>
                <td>
                  {obs.opening}
                  <br />
                  <small className="muted">{tCode("briefFormats", obs.format)}</small>
                </td>
                <td>{t("briefs.seconds", { n: format.number(obs.duration_seconds) })}</td>
                <td>{obs.metrics.views === null ? t("common.unknown") : format.number(obs.metrics.views)}</td>
                <td>
                  {obs.relative_performance.views_vs_account_median === null
                    ? tCode("briefReasons", obs.relative_performance.null_reason, "common.unknown")
                    : t("briefs.times", { n: format.number(obs.relative_performance.views_vs_account_median) })}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">{evidence.collection.note}</p>

      <h3>{t("briefs.observedTitle")}</h3>
      <ul>
        {analysis.observed.map((fact) => (
          <li key={fact.id}>
            {fact.statement}{" "}
            <small className="muted">
              ({t("briefs.basedOn", { ids: fact.based_on.join(", ") })})
            </small>
          </li>
        ))}
      </ul>

      <h3>{t("briefs.hypothesesTitle")}</h3>
      <p className="muted">{t("briefs.hypothesesHelp")}</p>
      {analysis.hypotheses.map((item) => (
        <div key={item.id} className="hypothesis" data-hypothesis={item.id}>
          <p>
            <span className="badge badge-cancel_requested">{t("briefs.hypothesis")}</span>{" "}
            <small className="muted">{t("briefs.confidence", { level: tCode("briefConfidence", item.confidence) })}</small>
            {item.id === brief.from_insight && <small className="muted"> · {t("briefs.usedForBrief")}</small>}
            <br />
            {item.statement}
          </p>
          <p className="muted">{t("briefs.whyWrong")}</p>
          <ul>
            {item.why_it_may_be_wrong.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      ))}

      <h3>{t("briefs.missingTitle")}</h3>
      <ul>
        {analysis.missing_evidence.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <h3>{t("briefs.notClaimedTitle")}</h3>
      <ul>
        {analysis.not_claimed.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>

      <h3 id="brief-draft-title">{t("briefs.draftTitle")}</h3>
      <p className="muted">{t("briefs.draftHelp")}</p>
      <dl className="facts" aria-labelledby="brief-draft-title">
        <dt>{t("briefs.workingTitle")}</dt>
        <dd>{brief.working_title}</dd>
        <dt>{t("briefs.hook")}</dt>
        <dd>
          <strong>{brief.hook.seconds} s</strong> · {brief.hook.visual}
          <br />
          {t("briefs.textOverlay")}: “{brief.hook.text_overlay}”
        </dd>
        <dt>{t("briefs.beats")}</dt>
        <dd>
          <ol>
            {brief.beats.map((beat) => (
              <li key={beat.order}>
                <strong>{beat.seconds} s</strong> · {beat.what}
              </li>
            ))}
          </ol>
        </dd>
        <dt>{t("briefs.shots")}</dt>
        <dd>
          <ul>
            {brief.suggested_shots.map((shot) => (
              <li key={shot}>{shot}</li>
            ))}
          </ul>
        </dd>
        <dt>{t("briefs.cta")}</dt>
        <dd>
          {t("briefs.ctaSpoken")}: “{brief.cta.spoken}”
          <br />
          {t("briefs.ctaOnScreen")}: “{brief.cta.on_screen}”
          <br />
          {t("briefs.ctaDestination")}: {brief.cta.destination}
        </dd>
      </dl>

      <h3>{t("briefs.measureTitle")}</h3>
      <dl className="facts">
        <dt>{t("briefs.primaryMeasure")}</dt>
        <dd>
          <strong>{brief.evaluation.primary.metric}</strong> · {brief.evaluation.primary.source}
        </dd>
        <dt>{t("briefs.method")}</dt>
        <dd>{brief.evaluation.primary.method}</dd>
        <dt>{t("briefs.threshold")}</dt>
        <dd>{brief.evaluation.primary.success_threshold}</dd>
        <dt>{t("briefs.diagnostics")}</dt>
        <dd>
          <ul>
            {brief.evaluation.diagnostics.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </dd>
        <dt>{t("briefs.doesNotCount")}</dt>
        <dd>{brief.evaluation.what_does_not_count}</dd>
        <dt>{t("briefs.nextTest")}</dt>
        <dd>{brief.evaluation.tests_hypothesis}</dd>
      </dl>
    </div>
  );
}
