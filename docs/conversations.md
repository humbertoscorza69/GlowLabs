# Conversations: the offline comment → reply → lead → handoff slice

Status: **implemented, awaiting independent review.**

**Everything in it is simulated.** Comments are invented by a signed-in
member. No Instagram account is connected, there is no webhook, and no
message is sent: the only transport is a fake that delivers nothing. The
slice works with no Zernio, no Supabase and no AI provider configured. Its
messaging rules are placeholders that were **not** checked against Meta's
documentation.

The flow: a comment contains `price` → the messaging policy gate is asked →
one intended private reply is recorded (or a denial with its reason) → one
lead is created or updated → one handoff to a person is queued.

## Demo path

`scripts\demo.ps1 -KeepRunning` runs `scripts\demo_conversation.py` after the
other walk-throughs and prints one PASS line per case with the address of
each trace. By hand: sign in as `owner@aurora.test` → **Brands** → **Café
Lumen** → **Conversations (simulated)** → **Simulate comment** → **Open
trace**. Untick "Messaging allowed" to see a denial. "Send the same event
again" shows that nothing is recorded twice.

## What runs where

| Part | File | Knows about |
| --- | --- | --- |
| Flow definition and interpreter (pure) | `glowlabs/domain/conversation_flow.py` | nodes, edges, keywords. No database, no transport, no policy |
| Policy gate (pure, deterministic) | `glowlabs/domain/messaging_policy.py` | the reply text and stated facts. Nothing else |
| Transport boundary and the fake | `glowlabs/conversations/transport.py` | one account reference, one comment id, one text, one idempotency key |
| Dispatch: gate first, then transport | `glowlabs/conversations/dispatch.py` | the only place where the three meet |
| Job kind, the one flow, result contract | `glowlabs/domain/conversation.py` | `conversation_flow`, `conversation_flow.v1`, `price_inquiry.v1` |
| Handler (child process, no database) | `glowlabs/worker/conversation_handler.py` | the job input |
| Recording the outcome | `glowlabs/conversations/effects.py` | runs in the worker, in the transaction that commits the job result |
| API | `glowlabs/api/routes_conversations.py` | session, membership, permissions, tenant context |
| Schema | migration `0014` | `conversation_events`, `contacts`, `reply_intents`, `handoffs` |

Reused unchanged: sign-in and sessions, memberships and roles, row-level
security, the job queue (idempotency key, lease, fencing, cancellation),
the handler line protocol, the usage ledger (one row per attempt) and the
audit trail. One contact store (`contacts`), one runner (the job queue).

Permissions: `conversation:read` (owner, admin, editor, reviewer),
`conversation:simulate` (owner, admin, editor).

## Guarantees and where they live

- **One event, once.** `conversation_events` is unique per organization and
  platform on the event id and, separately, on the comment id. A second
  delivery returns the first event (`200`, `duplicate: true`), queues nothing
  and writes one `conversation.event_duplicate` audit row. The job's
  idempotency key is the event's id.
- **One reply intent per event and node, one handoff per event, one contact
  per brand and platform user**: unique constraints; the writes are
  `ON CONFLICT` statements.
- **Gate before transport.** `dispatch_private_reply` evaluates the policy
  and returns before touching the transport when it denies. A denial is
  stored on the event (`outcome = reply_denied`, `denial_reason`), in the job
  result and as a `conversation.reply_denied` audit row. No intent row.
- **All or nothing.** The job result, the lead, the intent, the handoff and
  their audit rows are committed in one transaction under the job's tenant.
- **The handler is not trusted.** The worker validates the result and checks
  it against the stored event before recording anything; a result that names
  another event fails the job and stores nothing.
- **Nothing but simulation can be stored.** CHECK constraints: event source
  `synthetic`; intent status `simulated`, transport `fake`, policy allowed.
- **Tenant scope.** Every table has `organization_id` and a row-level
  security policy; another organization gets 404.

A denied reply still creates the lead and the handoff: the person asked, and
someone should answer by hand. This is a product decision of this slice and
is open to review.

## Reuse: what came from where

Checkouts inspected read-only, outside the product tree. Nothing was
installed, built or run from them.

**ZernFlow** — <https://github.com/zernio-dev/zernflow>, commit
`e33ed4699b90b788fbebd8be38df437feebe2935`, MIT, "Copyright (c) 2026
getlate-dev". No per-file headers, no NOTICE file. One automation traced:

| Stage | Upstream file | Decision |
| --- | --- | --- |
| Trigger: webhook, signature, dedup | `app/api/webhooks/late/route.ts`, `lib/zernio-webhook.ts`, `supabase/migrations/00012_webhook_events.sql` | **Reference.** The payload and signature are Zernio's, not Meta's. The signature check is skipped when no secret is set and the dedup ledger fails open on a database error; neither was adopted |
| Keyword match | `lib/comment-processor.ts` `matchCommentTrigger` (lines 32-54), tests in `lib/comment-processor.test.ts` | **Extracted and adapted** to Python, with its test cases. Changed: an empty keyword never matches; the keyword is trimmed |
| Flow shape | `lib/flow-engine/types.ts` (`FlowNode`, `FlowEdge`, `TriggerNodeData`, `ConditionNodeData`, `PrivateReplyNodeData`) | **Adapted**: same node/edge/keyword shape, so a later visual builder can share it |
| Condition | `lib/flow-engine/engine.ts` `evaluateCondition` (633-654) | **Extracted and adapted**: same six operators. Fields come from the event, not from a contact row |
| Execution | `engine.ts` `traverseNodes` (257-327), `executeFlow` | **Adapted**: one node at a time, first edge, `sourceHandle` branches, depth cap 50. Sessions, delays, waits and resume are **not** ported: they are Supabase rows plus a Vercel cron |
| Actions | `engine.ts` `executePrivateReply` (916-981), `executeHumanTakeover` (810-831) | **Reference.** Each node builds a Zernio client and writes Supabase while it runs. Here a node returns an effect and does nothing itself |
| Persistence | `supabase/migrations/*` (`comment_logs` unique on channel and comment; `contact_channels` unique on channel and sender) | **Reference** for the unique keys. Tables are GlowLabs' own, with tenant row-level security |

Zernio boundary upstream: `lib/zernio-client.ts` and the SDK calls
`comments.sendPrivateReplyToComment` (`accountId`, `message`, path `postId`,
`commentId`), `comments.replyToInboxPost`, `messages.sendInboxMessage`,
`webhooks.*`. Inbound: `comment{id, postId, text, author{id, username}}`,
`account{id, platform, username}`, header `x-late-signature`. ZernFlow makes
no direct Meta call. It has no 24-hour, 7-day or opt-in check before sending.

Why not reused as it is: the engine takes a Supabase client and imports the
Zernio SDK directly; it is TypeScript inside a Next.js app; GlowLabs' backend
is Python with its own queue. The portable parts are small pure functions,
which is what was ported. The licence of `@zernio/node` was not checked
because nothing of it is used.

**OpenReply** — <https://github.com/diwennee/openreply>, commit
`553bd17c48b1b58d145ad4091377ae1c38e4f320`, MIT, "Copyright (c) 2026 Anish
Raj", "Copyright (c) 2026 Diwen Huang". **Reference only; no code copied.**

| Topic | Upstream file | What the code does (read, not run) |
| --- | --- | --- |
| OAuth | `lib/meta/oauth.ts`, `app/api/instagram/connect`, `callback` | Instagram Login by default, with scopes `instagram_business_basic`, `instagram_business_manage_messages`, `instagram_business_manage_comments`, `instagram_business_manage_insights`; signed state with a 10-minute limit; long-lived token exchange and refresh; token stored encrypted (AES-256-GCM) |
| Webhook | `app/api/webhook/route.ts`, `lib/meta/webhook.ts` | GET handshake with a verify token (plain comparison); POST HMAC-SHA256 over the raw body, constant-time comparison; parses `comments` changes and `messaging`; drops the account's own comments and echoes |
| Deduplication | `lib/queue/process-webhook.ts`, `prisma/schema.prisma` `DmLog` | No event-id ledger. A queue job id per comment (bounded by queue retention) and a unique key on automation and comment at send time |
| Sending | `lib/meta/client.ts` `sendPrivateReply` (192-215) | `POST /{account}/messages` with `recipient: {comment_id}` and `message: {text}`; error codes mapped to token-expired, rate-limit, permission |
| Limits | `lib/utils/rate-limiter.ts`, `lib/queue/dm-worker.ts` | An hourly cap; the 24-hour window is detected from Meta's error text after trying; no check before sending for the private-reply window |
| Tests | `__tests__/oauth.test.ts`, `webhook.test.ts`, `dm-worker.test.ts`, `meta-errors.test.ts` | State tampering and expiry; signature valid, invalid, missing; self-comment and echo filtering; duplicate comment skipped |

Advertised but not found in the code: a deauthorize callback, a data-deletion
callback (there is only a static page), and token revocation at Meta when an
account is disconnected (the row is deleted locally). Its review document
lists three permissions; the code asks for a fourth (insights).

What GlowLabs takes from it: the shape of `PrivateReply` (account, comment
id, text), the list of things to verify below, and the test list.

## The boundary the live adapter replaces

Exactly one class: an implementation of `Transport` in
`glowlabs/conversations/transport.py`.

```python
class Transport(Protocol):
    name: str
    def send_private_reply(self, reply: PrivateReply) -> Receipt: ...
```

`PrivateReply` carries `account_ref`, `comment_id`, `text`,
`idempotency_key`. `Receipt` carries `transport`, `status`, `simulated`,
`reference`. The flow, the gate and the stored records do not change.

What must change with it, and is **not** done:

1. **Send after commit, not before.** Today the transport is called inside
   the handler, before the result is committed. That is safe only because the
   fake does nothing. A live transport needs the intent committed first as
   `pending`, then a separate dispatch step that marks it `sent` or `failed`,
   so a retried job can never send twice. The `reply_intents` unique key and
   the idempotency key are already there for it.
2. **Widen the CHECK constraints** in a new migration: event `source`,
   intent `status` and `transport`.
3. **Real facts for the gate.** Replace the stated eligibility with facts
   read from the stored event and the connected account (comment time,
   whether a reply to this comment already exists, account permissions).
4. **A second inbound source**: a webhook endpoint that verifies the
   signature, resolves the tenant from the account id and inserts into
   `conversation_events` with the same unique keys.
5. **Account connection**: OAuth, encrypted token storage, refresh,
   disconnect and revocation. None exists.
6. **Never call a live transport from a test or demo stack.**

## To verify against official Meta documentation before any live dispatch

Not verified in this session. Nothing below is a claim about Meta.

App settings (the existing GlowLabs Meta app; **not opened or changed**):
login product and flow (Instagram Login or Facebook Login for Business);
valid OAuth redirect URIs; webhook callback URL and verify token; subscribed
fields (comments, messages); app mode (development or live) and who can use
it in each; app review and business verification requirements for each
permission; deauthorize callback URL; data-deletion callback or instructions
URL; privacy policy URL; the Graph API version to pin.

Permissions: which are needed to read comments, to send a private reply to a
comment and to read basic profile data; whether each needs advanced access;
whether insights is needed at all for this flow (OpenReply asks for it; its
own review document does not list it).

Messaging rules: how long after a comment a private reply is allowed and how
many replies per comment (`MAX_COMMENT_AGE_HOURS = 168` is a placeholder);
the standard messaging window after the person answers; text length limit
(`MAX_REPLY_CHARS = 640` is taken from OpenReply's cap, unverified); rate
limits per account; what automated messages must disclose; rules for
handing a conversation to a person; opt-out handling.

Data: what may be stored about a commenter, for how long, and what must be
deleted on a deletion request or deauthorization.

## Tests the direct Meta pilot needs

- **Consent**: the authorize address carries exactly the approved scopes; the
  state is signed, bound to the tenant and the signed-in member, single-use
  and short-lived; a tampered, expired or replayed state is refused; a
  callback for another tenant's state is refused; a denied consent stores
  nothing; tokens are stored encrypted and never logged or returned.
- **Webhook verification**: the GET handshake answers the challenge only for
  the right verify token (constant-time comparison); a POST with a missing,
  malformed or wrong signature is refused before parsing and changes
  nothing; the signature is computed over the raw body; a missing app secret
  refuses everything (never fail open); an unknown account id is dropped.
- **Event deduplication**: the same delivery twice, the same comment under
  two delivery ids, and two concurrent deliveries each produce one event, one
  job, one intent; the account's own comments and message echoes produce
  nothing; a retried job after a transport timeout does not send twice.
- **Revocation**: disconnect revokes at Meta and deletes the token; a
  deauthorize callback with a valid signature disables the account and stops
  pending intents; a forged one is refused; a data-deletion request removes
  the person's contact and events and is auditable; an expired or revoked
  token turns sends into a recorded failure and asks for reconnection.
- **Policy**: every rule against the verified limits, at the boundary values;
  the gate runs before every send; a denial never reaches the transport.

## Limits of this slice

One flow, defined in code. No visual builder, no flow editing, no CRM
pipeline (a contact has one stage, `lead`), no delays or multi-step
conversations, no public comment reply, no direct messages. The handoff is a
row with status `open`; nobody is notified. Usernames in synthetic events are
invented; do not paste real ones.

Schema: head is `0014`. Downgrade to `0013` is refused while any
conversation row or job exists; restore a backup taken before `0014`
instead.
