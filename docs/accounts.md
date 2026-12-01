# Accounts, members and invitations

Status: implemented in migrations `0010` and `0011` (F1-03). `0011` corrects
review findings ACC-R1 and ACC-R2 and is **awaiting Codex review**. The
policies marked **proposed** are a reversible proposal by the implementer
(ADR-023); the owner has not approved them.

There is no public self-registration, no e-mail is ever sent by the
application, and there is no password recovery and no administrator password
reset.

## Roles and what they may do with members

The five roles are unchanged (`owner`, `admin`, `editor`, `reviewer`,
`viewer`). Two permissions were added to the matrix in
`glowlabs/domain/permissions.py`:

| Permission | Roles | Covers |
| --- | --- | --- |
| `member:read` | owner, admin | list the members of the organization |
| `member:manage` | owner, admin | change members, create and withdraw invitations |

Having `member:manage` is not enough for a particular change. **Proposed**
authority rule, one function in the database (`membership_may_assign`) and
one in the API (`glowlabs.domain.accounts.may_assign`), tested to agree:

- An **owner** may give any member any role and may revoke or restore anyone.
- An **administrator** may only change members who are editors, reviewers or
  viewers, and may only give those three roles. An administrator can never
  create, change, revoke or restore an owner or another administrator, and
  cannot promote anyone (itself included) to administrator or owner.
- Editors, reviewers and viewers cannot see or change members.
- **An organization always keeps at least one active owner** whose account is
  active. Removing or demoting the last one is refused (`last_owner`), also
  when two requests arrive at the same moment, and also for the schema owner:
  it is a trigger on `memberships`.

Nothing here gives an administrator of one organization any power in another
organization, or over a user's account: a user's e-mail address, name,
password and other memberships cannot be read or changed through membership
administration.

## Membership status

A membership is `active` or `revoked`. Revoking does not delete anything: the
user, the membership row, its history and every audit event stay.

- The membership is checked on **every request** (`require_org`), so a
  revoked member loses access at once, in sessions that were already signed
  in. The organization also disappears from `GET /auth/me` and from row level
  security (`organizations_visible`).
- The account itself keeps working (it may belong to other organizations).
- An owner (or, for the three lower roles, an administrator) can restore
  access.
- Users are never hard-deleted by the application; there is no such endpoint.

## Where the rules are enforced

The API's runtime database role still has **no write access** to `users` or
`memberships`, and cannot read invitation token digests. Every change goes
through a `SECURITY DEFINER` function of migration `0010`:

| Function | Called by |
| --- | --- |
| `org_members_list()` | `GET /orgs/{org}/members` |
| `membership_change(user, role, status)` | `PATCH /orgs/{org}/members/{user}` |
| `invitation_create(email, role, token_hash, ttl_hours)` | `POST /orgs/{org}/invitations` |
| `invitation_revoke(id)` | `POST /orgs/{org}/invitations/{id}/revoke` |
| `invitation_lookup(token_hash)` | `POST /invitations/lookup` |
| `invitation_accept_existing(token_hash)` | `POST /invitations/accept` |
| `invitation_accept_new(token_hash, name, password_hash)` | `POST /invitations/register` |
| `auth_change_own_password(expected_hash, new_hash)` | `POST /auth/password` |

Each administrative function takes the actor and the organization from the
transaction's tenant context (the same one row level security uses), locks
the organization row, re-reads the actor's own membership under that lock
(active, owner or administrator, account active), applies the authority rule
and writes the audit event. The API's permission checks give the early,
readable answer; the database is what the rules rest on. The worker role can
execute none of these functions.

Refusals are raised with SQLSTATE `GL001` and a stable identifier as the
message; `glowlabs.domain.accounts` maps them to API error codes.

## Invitations (proposed onboarding policy)

No onboarding design existed. Proposal (ADR-023):

1. An owner or administrator creates an invitation for **one e-mail address
   and one role** in their organization (`POST /orgs/{org}/invitations`). The
   role must be one the creator may assign.
2. The answer contains a random 256-bit token, **once**. The web page shows a
   link (`/invite#<token>`) to copy and deliver by hand. Nothing is sent. The
   token is in the URL fragment, which browsers do not send to servers, and
   it travels to the API in request bodies only: it is not in any path, query
   string, log line or audit event. The database stores only its SHA-256
   digest, in a column the API's role cannot read.
3. An invitation is valid for `GLOWLABS_INVITATION_TTL_HOURS` (default 72;
   1 to 720), can be used once, and can be withdrawn while it is open.
   Creating a new invitation for the same address replaces the open one,
   **if the creator may withdraw that one** (ACC-R2, migration `0011`):
   replacing is revoking, so the rule of direct withdrawal applies to every
   open invitation that would be replaced, before anything is written and
   under the organization lock. An administrator therefore cannot replace an
   invitation to become owner or administrator, not even with a lower role;
   the refusal (`invitation_role_not_allowed`) leaves the invitation, its
   link and the audit trail as they were. A permitted replacement is
   recorded as `invitation.revoked` with reason `replaced`.
4. Acceptance depends on whether an account with that address exists:
   - **No account:** the person chooses a name and a password
     (`POST /invitations/register`); the account is created for exactly the
     invited address with the invited role. No session is created; the person
     then signs in.
   - **Account exists:** the person must **sign in** and accept
     (`POST /invitations/accept`). The signed-in account's address must be
     the invited one. Registration with that token is refused
     (`account_exists`). Accepting never reads, sets or resets a password.
5. A former (revoked) member who accepts is restored with the invited role.
   Inviting a former owner or administrator needs an owner, like restoring
   them directly.

Single use, expiry and withdrawal are decided inside one database function
that holds a lock on the invitation, so two simultaneous acceptances cannot
both succeed (the second gets `invitation_used`).

States shown: `pending`, `accepted`, `revoked` (withdrawn or replaced) and
`expired` (pending past its time; not a stored state).

Not done, on purpose: e-mail delivery, public registration, invitations that
are not bound to an address, attempt limiting on the token endpoints (a token
has 256 random bits; revisit together with the login limiter before remote
access is enabled).

## Signing in and password changes cannot overtake each other

Review finding ACC-R1, corrected in migration `0011`. Before, a login could
verify the old password, pause, and then store its session after a password
change had already revoked every session: the old password had produced a
session that survived the change.

Sessions are now issued by the database function `auth_issue_session(user,
verified_hash, token_hash, csrf_token, ttl_hours)`, and the API's database
role has **no `INSERT` privilege on `sessions`** any more, so there is no
other way to create one. The function locks the user's row in share mode,
and issues the session only if the stored hash is still exactly the one the
API verified the password against and the account is active. A password
change updates that row, so the two exclude each other:

| Order | Result |
| --- | --- |
| The change commits first | the login's locked re-check sees the new hash: no session, answer `401 invalid_credentials` (the same as a wrong password, which by then it is) |
| The login locks first | the change waits until the login commits; its revocation of sessions runs after that and revokes the new session as well |

The slow part, verifying the password with Argon2id, stays outside the lock;
under the lock there is one string comparison and one insert. Logins of the
same user do not wait for each other (share lock). Lock order: login takes
only the user's row; a password change takes the user's row and then that
user's sessions. The verified hash is passed as a statement parameter and is
not logged.

## Changing your own password

`POST /auth/password` with the current and the new password, for the
signed-in user only (there is no user parameter).

- Needs a session and its CSRF token; the current password is verified with
  the same Argon2id library as login (`glowlabs.security`).
- New password: 12 to 1024 characters, different from the current one
  (**proposed** policy; no composition rules). As on the login form,
  surrounding whitespace is removed.
- Five wrong current passwords within five minutes block further attempts for
  that user for the rest of the window (HTTP 429). The limiter is in memory,
  per API process, like the login limiter.
- On success the hash is replaced only if the stored hash is still the one
  that was verified, **every session of the user is revoked** (this one
  included) and the cookie is cleared: the user signs in again everywhere.
- One audit event `user.password_changed` per organization the user actively
  belongs to (audit events are per organization). It holds the number of
  sessions ended and nothing else. Passwords and hashes are not logged, not
  audited and not returned.

## Audit events

`member.role_changed`, `member.revoked`, `member.reactivated`,
`invitation.created`, `invitation.revoked`, `invitation.accepted`,
`user.password_changed`. Data: roles and statuses before and after, the
invited address and role, never a token or a password.

## Rolling back migration `0010`

Revision `0009` has no membership status and no invitation table. Going back
would make every revoked member active again and would drop the invitation
records, so the downgrade has a precondition (the rule of ADR-021).

**While no membership was ever revoked and no invitation was ever created:**
the downgrade works and leaves exactly the `0009` schema; no existing row is
changed. (`users.password_changed_at` is dropped; the passwords stay as they
are.)

```powershell
scripts\stop.ps1 -KeepDatabase
scripts\backup.ps1
services\backend\.venv\Scripts\python.exe -m glowlabs.db.migrate --downgrade 0009
```

**Once a revoked membership or any invitation record exists** (pending,
accepted, withdrawn or expired): the downgrade is refused with `downgrade to
0009 refused: N revoked membership(s) and M invitation record(s) exist`. It
is one transaction: the revision, the schema and every row stay as they were.
The same holds for a downgrade to any earlier revision. Restoring access or
deleting records by hand to make the downgrade possible is not a procedure;
stay on `0010` and fix forward. Restoring a backup is a different operation
with data loss (see [budgets.md](budgets.md), "Rolling back migration 0008").

## Rolling back migration `0011`

`0011` changes two functions and one privilege; it holds no data, so its
downgrade cannot strand anything and is not refused. But it restores the
`0010` definitions exactly, **and with them both defects**: a login can again
outlive a password change, and an administrator can again replace an
owner's invitation. Policy:

- Do not downgrade `0011` on a database that people use. There is no data
  reason to, and the code that matches `0010` (commit `4717ef4`) has the
  defects.
- The current code cannot run on `0010`: the schema check reports
  `outdated` and nothing starts; and without `auth_issue_session` nobody
  could sign in. It fails closed.
- If the code must be rolled back for another reason, stop the application,
  take a backup, and accept that the two defects are open until `0011` is
  applied again.

## Tests

`tests/backend/test_members.py`, `test_invitations.py`,
`test_password_change.py`, `test_migration_0010.py`,
`test_account_review_corrections.py` (ACC-R1 in both transaction orders,
ACC-R2, upgrade from `0010`); Codex's probes in
`docs/reviews/account_review_probes.py`; browser journeys in
`apps/web/e2e/accounts.spec.ts`. All accounts in them are synthetic `.test`
addresses.
