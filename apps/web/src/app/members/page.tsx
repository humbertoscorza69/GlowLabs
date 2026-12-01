"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Invitation, type InvitationCreated, type Member, type MemberList, type Role, api } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function MembersPage() {
  const { t, format } = useLocale();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const canRead = can("member:read");
  const canManage = can("member:manage");
  const [list, setList] = useState<MemberList | null>(null);
  const [invitations, setInvitations] = useState<Invitation[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // Shown once, kept only in memory: a reload makes it disappear for good.
  const [created, setCreated] = useState<InvitationCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    if (!orgId || !canRead) return;
    try {
      setList(await api<MemberList>(`/orgs/${orgId}/members`));
      if (canManage) setInvitations((await api<{ items: Invitation[] }>(`/orgs/${orgId}/invitations`)).items);
      setError(null);
    } catch (caught) {
      setError(caught);
    }
  }, [orgId, canRead, canManage]);

  useEffect(() => {
    setList(null);
    setInvitations(null);
    setCreated(null);
    void load();
  }, [load]);

  async function change(member: Member, body: { role?: Role; status?: "active" | "revoked" }) {
    setBusy(true);
    setError(null);
    try {
      await api<Member>(`/orgs/${orgId}/members/${member.user_id}`, { method: "PATCH", body });
      await load();
    } catch (caught) {
      await load();
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function onInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    setFormError(null);
    setCopied(false);
    try {
      const result = await api<InvitationCreated>(`/orgs/${orgId}/invitations`, {
        method: "POST",
        body: { email: String(form.get("email") ?? "").trim(), role: String(form.get("role")) },
      });
      setCreated(result);
      formElement.reset();
      await load();
    } catch (caught) {
      setFormError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(invitation: Invitation) {
    setBusy(true);
    setError(null);
    try {
      await api<Invitation>(`/orgs/${orgId}/invitations/${invitation.id}/revoke`, { method: "POST" });
      await load();
    } catch (caught) {
      await load();
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function copyLink() {
    const input = document.getElementById("invitation-link") as HTMLInputElement | null;
    if (!input) return;
    input.select();
    try {
      await navigator.clipboard.writeText(input.value);
      setCopied(true);
    } catch {
      setCopied(false); // the text stays selected: copy it by hand
    }
  }

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;

  const link = created ? `${window.location.origin}/invite#${created.token}` : "";

  return (
    <>
      <div className="row spread">
        <h1>{t("members.title")}</h1>
        {canRead && (
          <button type="button" className="button-quiet" onClick={() => void load()}>
            {t("common.refresh")}
          </button>
        )}
      </div>
      {!canRead && <p className="notice">{t("common.noPermission")}</p>}
      {canRead && <p className="muted">{t("members.help")}</p>}
      <ErrorMessage error={error} />

      {canRead && (
        <section className="card" aria-labelledby="members-title">
          <h2 id="members-title">{t("members.list")}</h2>
          {list === null && !error && <p className="muted">{t("app.loading")}</p>}
          {list && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t("fields.name")}</th>
                    <th scope="col">{t("fields.email")}</th>
                    <th scope="col">{t("members.role")}</th>
                    <th scope="col">{t("fields.status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((member) => {
                    const roles = member.assignable_roles.includes(member.role)
                      ? member.assignable_roles
                      : [member.role, ...member.assignable_roles];
                    const editable = member.assignable_roles.length > 0;
                    return (
                      <tr key={member.user_id}>
                        <th scope="row">
                          {member.display_name}
                          {member.is_self && <small className="muted"> ({t("members.you")})</small>}
                          {!member.user_active && <small className="muted"> {t("members.deactivated")}</small>}
                        </th>
                        <td>{member.email}</td>
                        <td>
                          {editable ? (
                            <select
                              aria-label={t("members.roleOf", { email: member.email })}
                              value={member.role}
                              disabled={busy}
                              onChange={(event) => void change(member, { role: event.target.value as Role })}
                            >
                              {roles.map((role) => (
                                <option key={role} value={role}>
                                  {t(`roles.${role}`)}
                                </option>
                              ))}
                            </select>
                          ) : (
                            t(`roles.${member.role}`)
                          )}
                        </td>
                        <td>
                          {t(`memberStatus.${member.status}`)}{" "}
                          {editable &&
                            (member.status === "active" ? (
                              <button
                                type="button"
                                className="button-quiet"
                                disabled={busy}
                                aria-label={t("members.revokeOf", { email: member.email })}
                                onClick={() => void change(member, { status: "revoked" })}
                              >
                                {t("members.revoke")}
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="button-quiet"
                                disabled={busy}
                                aria-label={t("members.restoreOf", { email: member.email })}
                                onClick={() => void change(member, { status: "active" })}
                              >
                                {t("members.restore")}
                              </button>
                            ))}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {canRead && canManage && (
        <section className="card" aria-labelledby="invitations-title">
          <h2 id="invitations-title">{t("members.invitations")}</h2>
          <p className="muted">{t("members.invitationsHelp")}</p>

          {created && (
            <div className="notice" role="status" aria-labelledby="created-title">
              <p id="created-title">
                <strong>{t("members.linkTitle", { email: created.email })}</strong>
              </p>
              <p>{t("members.linkOnce")}</p>
              <div className="row">
                <input
                  id="invitation-link"
                  readOnly
                  value={link}
                  aria-label={t("members.linkLabel")}
                  style={{ flex: "1 1 24rem" }}
                  onFocus={(event) => event.currentTarget.select()}
                />
                <button type="button" onClick={() => void copyLink()}>
                  {t("members.copyLink")}
                </button>
                {copied && <span>{t("members.copied")}</span>}
              </div>
            </div>
          )}

          <ErrorMessage error={formError} />
          <form onSubmit={onInvite}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="invite-email">{t("fields.email")}</label>
                <input id="invite-email" name="email" type="email" required autoComplete="off" />
              </div>
              <div className="field">
                <label htmlFor="invite-role">{t("members.role")}</label>
                <select id="invite-role" name="role" defaultValue="viewer">
                  {(list?.invitable_roles ?? []).map((role) => (
                    <option key={role} value={role}>
                      {t(`roles.${role}`)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <button type="submit" disabled={busy || !list}>
              {t("members.invite")}
            </button>
          </form>

          {invitations?.length === 0 && <p className="muted">{t("members.noInvitations")}</p>}
          {invitations && invitations.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t("fields.email")}</th>
                    <th scope="col">{t("members.role")}</th>
                    <th scope="col">{t("fields.status")}</th>
                    <th scope="col">{t("members.expires")}</th>
                    <th scope="col">{t("activity.action")}</th>
                  </tr>
                </thead>
                <tbody>
                  {invitations.map((invitation) => (
                    <tr key={invitation.id}>
                      <th scope="row">{invitation.email}</th>
                      <td>{t(`roles.${invitation.role}`)}</td>
                      <td>{t(`invitationStatus.${invitation.status}`)}</td>
                      <td>{format.dateTime(invitation.expires_at)}</td>
                      <td>
                        {invitation.status === "pending" && (
                          <button
                            type="button"
                            className="button-quiet"
                            disabled={busy}
                            aria-label={t("members.withdrawOf", { email: invitation.email })}
                            onClick={() => void withdraw(invitation)}
                          >
                            {t("members.withdraw")}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </>
  );
}
