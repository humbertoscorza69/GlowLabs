# Next work packages (prepared 2026-12-14)

Status: **proposals, nothing here is implemented.** Prepared after the
read-only Instagram connection ([../instagram.md](../instagram.md)). Each
package is separate: its own permissions, its own job kind, its own
authorization from the owner. None of them starts live writes, paid runs or
public exposure without one.

Sources were read on 2026-12-14 through a tool that summarizes pages, so
wording is paraphrase. `D` = `https://developers.facebook.com`. Facts marked
*(unverified)* could not be confirmed on a fetched official page.

---

## WP-1. Comments → brand inbox → lead / handoff (sending disabled)

**Goal.** A real comment on a connected account arrives in the brand's
inbox, runs through the existing ZernFlow-derived workflow
([../conversations.md](../conversations.md)), and produces a lead and a
handoff. A reply is only ever a committed *intent*. Nothing is sent.

**Reused as is.** `domain/conversation_flow.py` (matcher, flow, traversal),
`domain/messaging_policy.py` (gate), `conversations/dispatch.py` (gate then
transport), `conversations/effects.py`, tables `conversation_events`,
`contacts`, `reply_intents`, `handoffs`, the `conversation_flow` job kind,
the conversation page. The Meta boundary and encrypted token of the
connection slice.

**What Meta documents.**

| Fact | Page |
| --- | --- |
| Webhook fields `comments`, `live_comments`, `mentions` need `instagram_manage_comments`; `messages` needs `instagram_manage_messages` | `D/documentation/instagram-platform/webhooks/fields` |
| Subscribe an account: `POST /{ig-id}/subscribed_apps` with `subscribed_fields` | `D/documentation/instagram-platform/webhooks/setup` |
| Verification: GET with `hub.mode`, `hub.challenge`, `hub.verify_token`; deliveries signed `X-Hub-Signature-256` (HMAC-SHA256, app secret) | same |
| The app must be live; `comments` needs advanced access; the account must be public | same |
| Failed deliveries are retried for 36 hours | same |
| Private reply: `POST /{ig-id}/messages` with `recipient.comment_id`; within 7 days of the comment; only one message per comment; follow-ups only after the person answers, within 24 hours of that answer | `D/docs/instagram-platform/private-replies` |
| Private reply needs `instagram_basic`, `instagram_manage_comments`, `instagram_manage_messages` | same |

*(unverified)* The 24-hour window and the 7-day human-agent window are
documented only on the Instagram Login messaging page; no messaging page for
Unified Login was found. Treat both as unconfirmed for this app.

**Blocked on Meta, not on code.** Webhooks need a public HTTPS endpoint, live
mode and advanced access to `instagram_manage_comments` (app review,
business verification). Until then the only source of real comments is
polling `GET /{media-id}/comments`, which needs `instagram_manage_comments`
too. So the first step is offline and the second is polling under standard
access with the tester account.

**Slices.**

1. *Inbox (offline, no new permission).* Brand inbox page listing
   `conversation_events` with state (new, answered by intent, handed off,
   closed), filter by brand, link to lead and handoff. Events still come
   from the existing simulated ingestion. Acceptance: an editor works a
   comment from inbox to handoff without leaving the page; tenant isolation
   tests; EN/ES.
2. *Send intents made safe before any transport exists.*
   - **Commit before send.** An intent row is committed in its own
     transaction, with a unique key `(organization, connection,
     comment_id, purpose)`, before a transport is called. The current slice
     already stores intents; this adds the key and the state machine.
   - **States.** `pending → sending → sent | failed_final | uncertain`.
     `sending` is written and committed before the call.
   - **Uncertain delivery.** A timeout, a dropped connection or a 5xx after
     the request left is `uncertain`, never `failed`. An uncertain intent
     is never resent automatically: Meta allows one private reply per
     comment and documents no idempotency key. It is shown to a person, who
     checks the thread and marks it sent or failed.
   - **Deduplication.** A second intent for the same comment and purpose is
     refused by the unique key. A webhook delivered twice (Meta retries for
     36 hours) maps to the same event by Meta's comment id.
   - **Rules in the gate** (each a tested, pure check): comment younger than
     7 days; no earlier reply to that comment; follow-up only inside 24
     hours of the person's last message; account connected and token valid;
     brand has replies enabled; kill switch.
   - **Sending stays disabled.** The only transport is the fake one. A
     `LiveTransport` class is not written in this package. Acceptance:
     tests for every state transition, the uncertain path, the duplicate
     webhook, and a property test that no path calls a transport twice for
     one intent.
3. *Read real comments (needs owner authorization and the permission).*
   Add `instagram_manage_comments` to the configuration; job
   `instagram_comments_sync` polls recent media's comments for the tester
   account and feeds the inbox. Read-only. Separate permission
   `instagram:comments`.
4. *Webhook receiver (needs HTTPS, live mode, advanced access).* Signature
   check on the raw body, verify-token handshake, store-then-acknowledge,
   dedupe by comment id. Not started until the endpoint decision exists.

**Open decisions for the owner.** Whether replies are ever automatic or
always approved by a person first (proposal: approved first during the
pilot). Who is notified of an `uncertain` intent.

---

## WP-2. Publishing: approved video version → verified publication

**Goal.** One job takes a video version that a person approved and ends in
a publication that GlowLabs has verified at Instagram, or in a clear,
non-repeating failure. Kept apart from reading and messaging: its own
permission (`instagram:publish`, owner and admin), its own job kind
(`instagram_publish`), its own Meta permission (`instagram_content_publish`),
its own kill switch. The read-only connection keeps working without it.

**What Meta documents.**

| Fact | Page |
| --- | --- |
| Container: `POST /{ig-id}/media`, `media_type=REELS`, `video_url`, optional `caption`, `share_to_feed`, `cover_url`, `thumb_offset` | `D/docs/instagram-platform/content-publishing` |
| A hosted file must be publicly reachable at the time of the attempt | same |
| Local file: container with `upload_type=resumable`, then `POST rupload.facebook.com/ig-api-upload/{version}/{container-id}` with `offset`, `file_size` and the bytes | same |
| Poll `GET /{container-id}?fields=status_code`: `IN_PROGRESS`, `FINISHED`, `ERROR`, `EXPIRED`, `PUBLISHED`; about once a minute, at most five minutes | same |
| Publish: `POST /{ig-id}/media_publish` with `creation_id` → `{id}` | `.../reference/ig-user/media_publish` |
| If publish returns no id, read the container's `status_code`; `PUBLISHED` means it went out | content-publishing |
| Containers expire after 24 hours | `.../reference/ig-user/media` |
| Quota: read `GET /{ig-id}/content_publishing_limit`. Pages disagree (50 or 100 per 24 hours) | `.../reference/ig-user/content_publishing_limit` |
| Reel file: MP4 or MOV, H.264 or HEVC, AAC, 23–60 fps, width ≤ 1920, 3 s–15 min, ≤ 300 MB; caption ≤ 2,200 characters | ig-user/media |
| Errors: 2207027 not ready, 2207003 download timeout, 2207008 retry then new container, 2207020 expired, 2207042 daily limit | `.../reference/error-codes` |
| Needs `instagram_basic` and `instagram_content_publish`; standard access covers accounts with a role on the app | content-publishing; unified-login permissions |

No idempotency key and no duplicate-publish guidance is documented.

**Job `instagram_publish` (proposal).**

Input: `{video_version_id, connection_id, caption, share_to_feed}`. The
version must be `approved`; the approval (who, when, which file hash) is
copied into the job so a later change of the version cannot change what is
published.

| Step | Committed before the call | Call | On uncertainty |
| --- | --- | --- | --- |
| 1. Preflight | `publication` row, state `preflight`, unique per `(version, connection)` | ffprobe the file against the specification; read the quota | — (no write yet) |
| 2. Container | state `creating_container` | `POST /media` (resumable) | No id back: do **not** create another blindly. Mark `uncertain_container`; a new container is harmless (it expires unpublished), so one retry is allowed and recorded |
| 3. Upload | container id stored | `rupload` | Retry from the stored offset |
| 4. Wait | state `processing` | poll `status_code` | `ERROR`/`EXPIRED`: fail; a new attempt starts at step 2 |
| 5. Publish | state `publishing`, committed | `POST /media_publish` | **Never repeat blindly.** Read the container: `PUBLISHED` → continue to 6; `FINISHED` → not published, one retry allowed; anything else or no answer → `uncertain_publish`, stop, show to a person |
| 6. Verify | media id stored | `GET /{media-id}?fields=id,permalink,timestamp` | Retry the read; reading is safe |
| Result | state `verified`, permalink stored | | |

Result contract `instagram_publish.v1`: `{state, ig_media_id, permalink,
published_at, container_id, attempts, verified: true|false}`. "Published"
is only ever shown when `verified` is true.

**Acceptance.** Tests against a mock: happy path; publish answers with a
timeout and the container says `PUBLISHED` (no second publish); the
container says `FINISHED` (one retry); quota exhausted; file outside the
specification rejected in preflight with no call made; version changed
after approval; second job for the same version and connection refused;
token rejected mid-way. A property test: at most one `media_publish` call
succeeds per publication.

**Blockers.** No video-version or approval entity exists yet (it comes with
the editing engine, WP-3). `instagram_content_publish` is not in the
configuration and must not be added before this package is authorized.
Publishing is a live write: the first real run needs the owner's explicit
go-ahead, on the tester account.

---

## WP-3. Research and editing

### 3a. One Apify Actor, verified: `apify/instagram-reel-scraper`

Not run. No Apify account was created or used.

| Topic | Finding | Source |
| --- | --- | --- |
| Maintainer | Apify itself; not deprecated; modified 2026-12-14 | `https://api.apify.com/v2/acts/apify~instagram-reel-scraper` |
| Pricing | Pay per event. Per 1,000 reels: $2.60 on the Free plan, $2.30 Starter, down to $1.00. $0.001 per run start. Add-ons: transcript $0.048 per started minute, video download $0.02 per started MB, shares count $0.007 per reel (Free-plan prices) | same; `https://apify.com/apify/instagram-reel-scraper` |
| Input | `username` (usernames, profile URLs or reel URLs), `resultsLimit` (per profile; ignored for direct reel URLs), `onlyPostsNewerThan`, `skipPinnedPosts`, `skipTrialReels`, `includeSharesCount`, `includeTranscript`, `includeDownloadedVideo` | `.../input-schema` |
| Login | No cookie or credential field. Public reels only, as a logged-out visitor sees them | Actor page |
| Output | `id`, `shortCode`, `url`, `caption`, `hashtags`, `mentions`, `timestamp`, `ownerUsername`, `ownerFullName`, `ownerId`, `videoUrl`, `audioUrl`, `displayUrl`, `videoDuration`, `videoPlayCount`, `likesCount`, `commentsCount`, `latestComments`, `musicInfo{artist_name, song_name, uses_original_audio, audio_id}`, `productType`, `paidPartnership`, `taggedUsers`, `locationName` and others | Actor page (sample) |
| Not in the sample | `videoViewCount`; field names of transcript and shares count | — |
| Cost cap | Run option `maxTotalChargeUsd` caps the charge for every pricing model; the Actor stops and is not charged above it. Also `timeout`, `memory` | `https://docs.apify.com/api/v2/act-runs-post`; `https://docs.apify.com/platform/actors/running/actors-in-store` |
| Free plan | $5 of usage a month | `https://apify.com/pricing` |
| Retention | Unnamed run storage is deleted after the plan's retention period | `https://docs.apify.com/platform/storage/usage` |
| Video links | `videoUrl` expires; lifetime not stated | input schema |
| Apify terms | The user alone is responsible for the legality of the data and must only process data they are authorized to access; the user indemnifies Apify | `https://docs.apify.com/legal/general-terms-and-conditions` |
| Actor's own note | Public data only; some of it is personal data; scrape only with a legitimate reason | Actor page |
| Instagram's terms | *(unverified: search snippet only, the page could not be fetched)* collecting information by automated means without permission is prohibited | `https://help.instagram.com/581066165581870` |

**Bounded first run (proposal, needs authorization; it is a paid provider
call even inside the free credit).** One reference account chosen by the
owner, `resultsLimit` 20, no add-ons, `maxTotalChargeUsd` 0.10, timeout
300 s. Expected charge: 20 × $0.0026 + $0.001 ≈ $0.053. GlowLabs stores
only: `shortCode`, `url`, `caption`, `hashtags`, `timestamp`,
`videoDuration`, `videoPlayCount`, `likesCount`, `commentsCount`,
`musicInfo.song_name`, `ownerUsername`. Not stored: comments, commenters,
tagged users, location, video files. Evidence rows are marked
`source = apify`, with the run id and the date.

**Decision the owner must take first.** Instagram's terms appear to prohibit
automated collection without permission, and Apify puts the legal
responsibility on the customer. This is a legal and reputational decision,
not a technical one. The alternative with no such question: evidence from
the brand's own connected account (this session's slice) and from Reels the
owner supplies as files (3b).

### 3b. Windows CPU test: authorized local Reel → evidence → brief

Not run in this session: nothing was installed. Machine as found: Ryzen 9
9900X (12 cores, 24 threads), 30.9 GiB RAM, ffmpeg and ffprobe 8.1.1 on
PATH, Python 3.12 venv; `faster_whisper`, `whisper` and `scenedetect` are
not installed. An NVIDIA GPU exists; the test ignores it (CPU baseline).

Input: one Reel file the owner has the right to use (their own or the
brand's), placed by the owner in a folder outside git. No download step.

| Step | Tool | Output | Measured |
| --- | --- | --- | --- |
| Probe | `ffprobe -of json` | duration, streams, fps, size | — |
| Audio | `ffmpeg -vn -ac 1 -ar 16000` | `audio16k.wav` | seconds |
| Frames | `ffmpeg -vf "select='gt(scene,0.3)'"` plus one frame every 2 s, capped at 40 | JPEG frames with timestamps | seconds, count |
| Transcript | `faster-whisper`, model `small`, `device=cpu`, `compute_type=int8`, word timestamps | `transcript.json` `{words:[{start,end,text,p}]}` | seconds, real-time factor, peak RAM |
| Evidence | existing evidence model: one item per transcript sentence and per kept frame, each with its timestamp and file hash | evidence rows | — |
| Brief | existing `evidence_brief` job with the fake provider | brief with every claim linked to evidence | — |

Needs one authorization: `uv add faster-whisper` (MIT; pulls CTranslate2,
MIT) and a one-time model download of about 460 MB from Hugging Face
(`Systran/faster-whisper-small`, MIT). No account, no key, no payment.
Pass criteria: runs with the network disconnected after the model is
cached; transcript of a 60 s Reel in under 60 s on CPU; every brief claim
traces to a timestamp; nothing leaves the machine. "Original brief" means
the brief describes structure and hook timing in GlowLabs' words; the
reference's wording, footage and audio are not copied into it.

### 3c. Editing: Vedit and the supplied skills, compared on the same footage

Not run. Inventory by reading only (archives read in memory, nothing
executed). The comparison below is what the code says, not a result.

| | editar-reels (supplied) | motion-graphics (supplied) | Vedit `bffaf134` |
| --- | --- | --- | --- |
| Licence | "© Viegas Estudio, usable in own videos, not resellable"; no LICENSE file | "free for personal and client projects, © Viegas Estudio"; three.js MIT; fonts OFL with texts | MIT; Poppins OFL with text |
| Transcribe | `openai-whisper`, model `turbo` | `faster-whisper`, optional | `faster-whisper`, CPU int8 fallback |
| Cut decision | Person-approved `keep.json` (segments + word fixes) | — | `autocut.py`: fillers, retakes, silences → `edl.json` |
| Captions | `frases.txt` → `captions.json`, rendered as HTML/GSAP | — | ASS through libass |
| Graphics | HTML/GSAP via `npx hyperframes` (external, not in the archive) | Own JS engine, Playwright Chromium frame capture, three.js | PIL cards |
| Audio | Voice chain, ducking, two-pass loudnorm −14 LUFS, generated music and effects (SynthFlow via puppeteer) | keeps the take's audio | ducking, loudnorm, generated effects |
| Render | ffmpeg | Chromium → ffmpeg; ProRes 4444 layers | ffmpeg |
| Edit plan | `keep.json`, `captions.json`, `sfx.json` | `plan.json` (graphics anchored to words; layers behind/in front) | `edl.json` (sources, clips by word range, overlays, captions, audio, colour) |
| Network at run time | Tailwind and Google Fonts CDNs from `synthflow.html`; RVM weights from GitHub (GPL-3.0, optional matte) | Iconify, Google Fonts (one theme), stock APIs and `yt-dlp` (all optional) | Optional paid TTS (OpenAI, ElevenLabs), `edge-tts` |
| Windows | Windows branches present | Windows branches present; font lookup unverified | `.bat` launchers; CI is Ubuntu only |
| Tests | none | none | unit tests for the pure helpers |

**Things to settle before any of it is reused.**

- **Licence of the supplied skills.** "Not resellable" and "personal and
  client projects" are not open-source licences. GlowLabs is a product for
  several brands. Reuse of their code or templates inside GlowLabs needs
  the author's written permission. Until then they are reference only,
  like the partner's editing skill.
- `anton`, `rajdhani` and `cascadia-mono` fonts in editar-reels are said to
  be OFL but ship without the licence text. 13 sample MP4s and one JPG in
  motion-graphics have no stated licence. `opentype.module.js` has no
  licence file (MIT upstream, inferred).
- RobustVideoMatting weights are GPL-3.0: not to be bundled.
- AGENTS.md: no editing engine is chosen before the partner's editing skill
  is reviewed. This comparison informs that review; it does not replace it.

**Comparison protocol (to run once authorized).** One authorized talking-head
take of 60–90 s, vertical. For each of the three: same machine, CPU only,
network disconnected except where a tool cannot run without it (recorded).
Measure: install steps and size; wall time per stage; whether it completes
unattended; transcript word error against a hand-corrected transcript;
cut accuracy (retakes and silences removed, against a hand-marked list);
caption timing drift; output conformance to the Reel specification in WP-2
(ffprobe); loudness (−14 LUFS ± 1); what a person had to decide by hand.
Judged by the owner and the partner on the three outputs, blind.

**Pieces that can be reused, and how.**

| Piece | From | Reuse |
| --- | --- | --- |
| `edl.json` as the shape of a typed edit plan (clips by word range, word-anchored overlays) | Vedit, MIT | Port as a Pydantic contract with a real validator; Vedit validates ad hoc |
| `autocut.by_words`, `by_silence`, `captions.group_words`, `apply_replacements`, `common.filter_path`, `render.atempo_chain` | Vedit, MIT | Portable with attribution in `THIRD_PARTY_NOTICES.md`; already unit-tested upstream |
| ffmpeg-only scene and silence detection | Vedit `analyze.py` | Same approach as 3b; no extra dependency |
| Word-to-kept-segment mapping; pause and repeat detection; chunk matcher | editar-reels | Idea only until the licence is cleared; they are script-level code and would be rewritten anyway |
| `plan.json` (graphics behind and in front of the speaker, anchored to words) | motion-graphics | Idea only; maps onto EDL overlays |
| Frame-seek capture (HTML scene → frames → ffmpeg) | motion-graphics `render.mjs` | Idea only; Playwright is already a dev dependency of the web app |
| −14 LUFS two-pass loudnorm | all three | Standard ffmpeg; no licence question |

One typed edit plan could serve all three: Vedit's EDL is the most complete
and the other formats are subsets of it. That is an inference from reading
the formats, not something tested.
