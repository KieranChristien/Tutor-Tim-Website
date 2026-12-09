# Tutor Tim Website — Updated Development Roadmap

**Snapshot date:** 9 December 2026  
**Repository:** https://github.com/KieranChristien/Tutor-Tim-Website  
**Branch reviewed:** `master`  
**Latest reviewed commit:** `e3929bf4c572360752c672118f9d5e8bd606ffae` (`Refactor tests.`)

This is an updated, prioritised snapshot of the development roadmap based on the repository as it currently stands. It
does not treat a model or service as a finished user-facing feature.

## Status key

- [x] Implemented and covered by appropriate tests or CI verification.
- [~] Foundation exists, but integration, user-facing work, or operational verification remains.
- [ ] Outstanding.
- [!] Decision or risk that must be resolved.

## Current project position

Tutor Tim has moved beyond a database-only prototype. The repository now has a substantial backend foundation:
PostgreSQL models and constraints, transactional service logic for credits and payments, working email-based
authentication flows, queued authentication emails, and a green CI pipeline.

The project is **not yet an operational tutoring platform**. The largest missing layer is the application workflow:
student and administrator pages, Google Calendar integration, availability calculation, and the complete booking
lifecycle.

### Verified engineering baseline

- [x] Flask application factory and extension initialisation.
- [x] SQLAlchemy models and PostgreSQL-specific integrity constraints.
- [x] Alembic migration chain applies to a fresh PostgreSQL database.
- [x] CI runs `flask db upgrade`, `flask db current`, and `flask db check`.
- [x] CI runs the test suite against PostgreSQL 16.
- [x] Latest CI run succeeded: **402 passed, 1 warning, 87.85% total statement coverage**.
- [x] CI enforces a minimum coverage threshold of 80%.
- [~] Migration downgrade/rollback testing and the production migration procedure remain outstanding.

Latest run: https://github.com/KieranChristien/Tutor-Tim-Website/actions/runs/48367570329

## Phase 1 — Finish the account and authentication experience

**Current state: Core email authentication is implemented; account self-service and operational completion remain.**

### Completed

- [x] Student registration route and form.
- [x] Password hashing using Werkzeug's scrypt configuration.
- [x] Login and logout routes.
- [x] Email verification with expiring, single-use, hashed tokens.
- [x] Forgot-password and password-reset flows.
- [x] Login and verification rate limits.
- [x] CSRF protection initialised globally.
- [x] Session checks tied to the current password hash.
- [x] Safe post-login redirect validation.
- [x] Authentication audit events and error handling.
- [x] Email notification queueing, Mailjet sender, and authentication-email worker foundations.
- [x] Automated tests cover registration, login, verification, reset, rate limits, CSRF, and related security behaviour.

### Remaining

- [ ] Build the authenticated student profile page.
- [ ] Implement profile updates for name and contact details.
- [ ] Implement change-password flow requiring current credentials.
- [ ] Implement change-email flow with re-verification.
- [ ] Decide whether phone verification is needed for the first release.
- [ ] Keep phone verification disabled until an SMS provider and delivery worker are actually implemented. The
  application currently fails startup if `PHONE_VERIFICATION_ENABLED` is set to true.
- [ ] Define session lifetime, renewal, and reauthentication policy for sensitive actions.
- [ ] Create a secure first-administrator provisioning procedure; public registration must never grant admin privileges.
- [ ] Define account deletion, deactivation, and anonymisation behaviour for historical records.
- [ ] Test real Mailjet delivery in a non-production environment, including domain authentication, failure handling, and
  retries.

**Exit criteria:** A student can register, verify an email address, sign in, recover access, manage their profile, and
sign out. An administrator can be provisioned safely without a public admin-registration path.

## Phase 2 — Build the administrator application

**Current state: Authorisation primitives exist; the production admin interface does not.**

- [x] User roles and reusable admin/self-or-admin authorisation decorators.
- [x] Tests exercise admin access restrictions and fresh-authentication requirements.
- [x] Audit-log model exists.
- [~] Authentication events are audited, but the full set of sensitive administrator actions is not yet implemented.
- [ ] Create an admin blueprint and protected dashboard.
- [ ] Add student search, student detail, and account status management.
- [ ] Add lesson-type management, including duration and slot interval.
- [ ] Add package creation, editing, activation, and deactivation.
- [ ] Add availability-rule and availability-exception management.
- [ ] Add lesson list/detail and manual lesson management.
- [ ] Add credit balance and transaction views, including audited manual adjustments.
- [ ] Add payment, refund, webhook, notification, and calendar-sync operational views.
- [ ] Audit all sensitive admin mutations with actor, action, target, timestamp, and reason where appropriate.

**Exit criteria:** The tutor can perform normal operational administration through protected pages, without editing
database rows manually.

## Phase 3 — Implement Google Calendar integration

**Current state: Calendar data model only; external integration is not implemented.**

- [x] Calendar connection model supports Google account/calendar identity, stored encrypted-token data, scopes, and sync
  metadata.
- [ ] Configure Google Cloud project, Calendar API, OAuth consent, credentials, and redirect URLs.
- [ ] Implement OAuth state validation and callback/error handling.
- [ ] Implement secure refresh-token encryption and key management for deployed environments.
- [ ] Connect and disconnect the tutor's Google account.
- [ ] Retrieve busy periods using Google Calendar FreeBusy.
- [ ] Create, update, and cancel calendar events for Tutor Tim lessons.
- [ ] Persist event IDs and connection references.
- [ ] Implement retry-safe, idempotent calendar operations.
- [ ] Define how manually edited/deleted Google events are reconciled with Tutor Tim bookings.
- [ ] Implement incremental sync, sync-token expiry recovery, and failure monitoring.
- [ ] Keep private event titles/details hidden from students.

**Exit criteria:** The tutor can connect a calendar, availability checks account for busy time, and confirmed Tutor Tim
lessons are synchronised and recoverable.

## Phase 4 — Complete availability and booking

**Current state: Scheduling models and database protections exist; booking is only a small service foundation.**

- [x] Availability rule and exception models.
- [x] Database constraints protect against overlapping configured availability periods.
- [x] Lesson constraints prevent overlapping active lessons at the database level.
- [~] `booking.py` contains a conflict lookup and a persistence helper, but not a complete booking workflow.
- [ ] Implement an availability calculation service using tutor rules, exceptions, settings, lesson duration, buffers,
  advance limits, and Google Calendar busy periods.
- [ ] Generate bookable slots for a requested date range.
- [ ] Handle timezone conversion and daylight-saving transitions explicitly.
- [ ] Build the student-facing booking calendar and slot-selection interface.
- [ ] Implement booking confirmation with a transaction that rechecks availability and credit eligibility at commit
  time.
- [ ] Add booking cancellation and rescheduling policies, including notice periods and credit outcomes.
- [ ] Add concurrency tests for two students attempting to claim the same slot.
- [ ] Add tests for timezone boundaries, daylight-saving changes, buffers, exceptions, and calendar API failure.
- [ ] Send booking confirmation and cancellation notifications.

**Exit criteria:** A student can see genuinely available slots, book one without double-booking, and manage the
resulting appointment reliably.

## Phase 5 — Deliver the student dashboard and lesson management

**Current state: Data models and credit ledger exist; student-facing lesson pages do not.**

- [ ] Build the student dashboard.
- [ ] Display upcoming, completed, cancelled, and historical lessons.
- [ ] Display lesson package balances and credit transaction history.
- [ ] Display payment and package-purchase history.
- [ ] Add lesson detail pages and cancellation/rescheduling actions.
- [ ] Show dates/times in the student's preferred IANA timezone.
- [ ] Display notifications and actionable account messages.
- [~] Credit service supports ledger-based changes, validation, idempotency, and balance reconciliation; connect it to
  the complete booking lifecycle.

**Exit criteria:** Students can manage their own lessons and understand their credit balance and history without
administrator intervention.

## Phase 6 — Finish packages, checkout, payments, and refunds

**Current state: Strong domain/service foundations; no complete provider-facing checkout flow.**

- [x] Package, student-package, payment, refund, and webhook-event models.
- [x] Package-purchase service creates purchase/payment records with idempotency handling.
- [x] Payment processing service handles verified success, failure, and cancellation outcomes.
- [x] Payment success is connected to the credit ledger.
- [x] Refund services support recording/finalising refund outcomes and associated credit changes.
- [x] Webhook persistence requires a verified-webhook object and records provider event identity.
- [~] Provider-specific adapters, signature verification, checkout creation, webhook routes, and reconciliation are not
  implemented.
- [ ] Choose the initial payment provider and document the supported methods/currencies.
- [ ] Implement provider checkout/session creation and safe return handling.
- [ ] Implement provider-specific webhook signature verification before constructing verified events.
- [ ] Implement webhook endpoints, replay protection, idempotent processing, and reconciliation for missing/out-of-order
  events.
- [ ] Build the student package catalogue and purchase flow.
- [ ] Build administrator payment/refund review tools.
- [ ] Test end-to-end purchase, failed payment, duplicate webhook, partial refund, full refund, and credit restoration
  scenarios against a provider sandbox.

**Exit criteria:** A student can purchase a package, receive credits only after a verified successful payment, and
receive correct credit/payment treatment when a refund occurs.

## Phase 7 — Reviews and public testimonials

**Current state: Review data structures exist; workflows are not implemented.**

- [x] Review and review-eligibility-event models.
- [~] Eligibility and moderation are represented in the schema, but application services and interfaces remain
  outstanding.
- [ ] Define eligibility rules based on completed lessons and administrator overrides.
- [ ] Implement review submission and editing policy.
- [ ] Implement administrator moderation, approval, rejection, and audit history.
- [ ] Replace static homepage testimonials with approved database-backed reviews.
- [ ] Add abuse prevention and input validation.

**Exit criteria:** Only eligible students can submit reviews, only approved reviews are public, and moderation decisions
are auditable.

## Phase 8 — Notifications and background operations

**Current state: Queue/outbox foundations and authentication-email worker exist.**

- [x] Transactional outbox and notification models.
- [x] Queue lease/worker foundations.
- [x] Authentication email delivery path using Mailjet sender and a worker.
- [~] Real provider delivery and full operational monitoring still need environment-level verification.
- [ ] Add booking confirmation, cancellation, rescheduling, reminder, payment, and refund notifications.
- [ ] Add scheduling rules and timezone-aware lesson reminders.
- [ ] Define retry limits, dead-letter/manual-retry behaviour, and alerting.
- [ ] Add worker health checks and monitoring for stale leases and repeated failures.
- [ ] Ensure notifications are idempotent and do not leak sensitive information.

**Exit criteria:** Important events reliably generate the correct notification, and failed background work is visible
and recoverable.

## Phase 9 — Security, quality, and production readiness

**Current state: Good automated baseline; production operations remain.**

- [x] Global CSRF protection.
- [x] Password hashing and account/session eligibility checks.
- [x] Authentication-specific rate limiting and generic credential/recovery responses.
- [x] Admin and ownership authorisation helpers with tests.
- [x] PostgreSQL migration/schema checks in CI.
- [x] Automated test suite: 402 passing; 87.85% coverage on the latest reviewed commit.
- [ ] Add tests for all new student/admin routes and end-to-end user journeys.
- [ ] Test migration downgrade/rollback paths where safe and document irreversible migrations.
- [ ] Document production migration steps, database roles/permissions, and required PostgreSQL extensions.
- [ ] Set up backups and perform a restore exercise.
- [ ] Configure production secrets, secure cookie settings, rate-limit storage, email credentials, and encryption-key
  rotation.
- [ ] Add structured logs, error reporting, health checks, and operational alerting.
- [ ] Perform dependency/security review and deployment configuration review.
- [ ] Deploy to staging and run end-to-end acceptance tests.
- [ ] Define data retention, privacy, and account deletion procedures.

**Exit criteria:** The application can be deployed, monitored, backed up, restored, and safely upgraded with repeatable
procedures.

## Phase 10 — Retire Calendly

**Current state: Not started. Keep Calendly available until the replacement is proven.**

- [ ] Complete the new booking workflow and Google Calendar synchronisation.
- [ ] Run the new booking system alongside Calendly in a controlled pilot.
- [ ] Reconcile bookings and verify no conflicting appointments are created.
- [ ] Migrate any required existing booking data.
- [ ] Update public links and website copy.
- [ ] Remove Calendly embed/configuration only after successful acceptance testing.
- [ ] Monitor the replacement closely after cutover and retain a rollback plan.

**Exit criteria:** All new bookings are managed by Tutor Tim and the old Calendly workflow can be safely retired.

## Recommended immediate priorities

1. **Close authentication operations:** finish profile/change-password/change-email flows, establish the first-admin
   bootstrap, and verify real email delivery in staging. Keep phone verification disabled until it is genuinely
   supported.
2. **Build the admin shell:** add protected admin pages for student, lesson-type, package, and availability management.
   This unlocks the configuration the booking engine needs.
3. **Integrate Google Calendar:** implement OAuth and FreeBusy before building the final slot picker, so availability
   reflects the tutor's real calendar.
4. **Build the booking vertical slice:** availability calculation → slot display → credit check → transactional
   booking → calendar event → email confirmation. Test double-booking and retries.
5. **Build the student portal:** dashboard, upcoming/history views, credits, and cancellation/rescheduling.
6. **Complete checkout and provider webhooks:** select one provider for the first release and finish the full
   sandbox-tested purchase/refund lifecycle.
7. **Finish reviews, reminders, deployment, and Calendly retirement.**

## Architectural rules to preserve

- Tutor Tim's database remains the source of truth for bookings, lesson status, packages, credits, and payment records.
- Google Calendar is an integration/synchronisation target, not the booking system's authority.
- All credit changes must go through the ledger service; do not update balances directly from routes.
- Only grant credits after server-side verification of the payment provider's amount, currency, merchant/account,
  reference, and signature/event authenticity.
- Use idempotency keys for payment, refund, webhook, booking, and notification operations where retries are possible.
- Keep external API calls outside long-running database transactions; make asynchronous work recoverable.
- Enforce authorisation and validation on the server, not only in templates or JavaScript.
- Store event timestamps in UTC and retain IANA timezones for interpretation and display.

---

**Overall assessment:** Backend foundations are strong and the latest CI run is healthy. The next major milestone should
be a complete, testable booking vertical slice—not more isolated schema work. The project is ready to move from
infrastructure-heavy development into the application and integration layer.
