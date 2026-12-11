# Tutor Tim Website — Updated Development Roadmap

**Snapshot date:** 11 December 2026  
**Repository:** https://github.com/KieranChristien/Tutor-Tim-Website  
**Branch reviewed:** `master`  
**Latest reviewed commit:** `465229f4c606c9a9a4be70c05c2a18913ae177de` (`Fix import.`)

This is an updated, prioritised snapshot of the development roadmap based on the repository as it currently stands. It
distinguishes implemented backend functionality from completed, user-facing workflows and operationally verified
features.

## Status key

- [x] Implemented and covered by appropriate tests or CI verification.
- [~] Foundation exists, but integration, user-facing work, or operational verification remains.
- [ ] Outstanding.
- [!] Decision or risk that must be resolved.

## Current project position

Tutor Tim has moved beyond a database-only prototype. The repository now has a substantial backend foundation:

- PostgreSQL models, relationships, migrations, and integrity constraints.
- Transactional service logic for credits, packages, payments, and refunds.
- Email-based registration, verification, login, password reset, and account recovery.
- Student account management, including profile updates, password changes, and email changes.
- Authentication security notifications and a queued email delivery system.
- Audit logging and session invalidation for sensitive account operations.
- A PostgreSQL-backed automated test suite and CI pipeline.

The project is **not yet an operational tutoring platform**. The largest missing layer is the application workflow:
administrator pages, Google Calendar integration, availability calculation, the complete booking lifecycle, and
student-facing lesson management.

### Verified engineering baseline

- [x] Flask application factory and extension initialisation.
- [x] SQLAlchemy models and PostgreSQL-specific integrity constraints.
- [x] Alembic migration chain applies to a fresh PostgreSQL database.
- [x] CI runs `flask db upgrade`, `flask db current`, and `flask db check`.
- [x] CI runs the test suite against PostgreSQL 16.
- [x] CI enforces a minimum coverage threshold of 80%.
- [x] Latest confirmed successful CI run: run #38, on 10 December 2026.
- [~] The latest successful CI run predates the commits made on 11 December. CI must be rerun against the current
  `master` HEAD before treating those newer changes as verified.
- [~] Migration downgrade/rollback testing and the production migration procedure remain outstanding.

Latest confirmed successful run: https://github.com/KieranChristien/Tutor-Tim-Website/actions/runs/48655861442

## Phase 1 — Finish the account and authentication experience

**Current state: Core authentication and account self-service are implemented. Remaining work is primarily security UX,
operational verification, and account lifecycle policy.**

### Completed

- [x] Student registration route and form.
- [x] Password hashing using Werkzeug's scrypt configuration.
- [x] Login and logout routes.
- [x] Email verification with expiring, single-use, hashed tokens.
- [x] Forgot-password and password-reset flows.
- [x] Login and verification rate limits.
- [x] CSRF protection initialised globally.
- [x] Session checks tied to the current password hash and session version.
- [x] Safe post-login redirect validation.
- [x] Authentication audit events and error handling.
- [x] Email notification queueing, Mailjet sender, and authentication-email worker foundations.
- [x] Authenticated student account page.
- [x] Profile updates for name and timezone.
- [x] Change-password flow requiring a fresh authenticated session and the current password.
- [x] Successful password changes invalidate other sessions and revoke outstanding authentication tokens.
- [x] The session performing an authenticated password change remains active.
- [x] Password-change security notification queued to the verified account email address.
- [x] Change-email flow requiring fresh authentication and the current password.
- [x] Email-change confirmation using a time-limited, single-use token.
- [x] Email-change recovery notification sent to the original email address.
- [x] Recovery flow restores the original email address following an unauthorised email change.
- [x] Email-change recovery invalidates existing sessions, revokes outstanding contact-change tokens, and requires a
  password reset.
- [x] Password-reset completion clears the mandatory password-reset flag and invalidates existing sessions and
  outstanding authentication tokens.
- [x] Automated tests cover registration, login, verification, password reset, password change, email change, account
  recovery, rate limits, CSRF, and related security behaviour.

### Remaining

- [ ] Align the password-change security notification's wording with its actual destination. The current
  `/forgot-password` destination requests a reset email; it is not itself a dedicated account-recovery procedure. Use an
  accurate button label such as **"Request a password reset"** and make the accompanying text explicit.
- [!] Decide whether Tutor Tim needs a dedicated compromised-account recovery experience separate from ordinary password
  reset. It should only be introduced if it provides meaningful additional recovery guidance or actions rather than
  duplicating `/forgot-password`.
- [ ] If a dedicated compromised-account workflow is introduced, define its scope. Consider reviewing account contact
  details, explaining session invalidation, identifying unauthorised email changes, and providing an assistance route
  when the user no longer controls their registered email address.
- [ ] Define session lifetime, renewal, and reauthentication policy for sensitive actions.
- [ ] Create a secure first-administrator provisioning procedure; public registration must never grant admin privileges.
- [ ] Define account deletion, deactivation, and anonymisation behaviour for historical records.
- [ ] Test real Mailjet delivery in a non-production environment, including domain authentication, failure handling,
  retries, and the delivery of security notifications.
- [ ] Verify that account recovery notifications and security alerts are delivered to the appropriate verified
  addresses.

**Exit criteria:** A student can register, verify an email address, sign in, update their profile, change their
password, change their email address, recover from an unauthorised email change, recover a forgotten password, and sign
out. An administrator can be provisioned safely without a public admin-registration path. Authentication emails have
been verified in a staging environment.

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

**Current state: Account self-service and credit ledger foundations exist; the student lesson-management experience does
not.**

- [x] Student account page for name and timezone management.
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
- [x] Password-reset notification.
- [x] Password-change security notification.
- [x] Email-verification notification.
- [x] Email-change confirmation and recovery notifications.
- [~] Real provider delivery and full operational monitoring still need environment-level verification.
- [ ] Add booking confirmation, cancellation, rescheduling, reminder, payment, and refund notifications.
- [ ] Add scheduling rules and timezone-aware lesson reminders.
- [ ] Define retry limits, dead-letter/manual-retry behaviour, and alerting.
- [ ] Add worker health checks and monitoring for stale leases and repeated failures.
- [ ] Ensure notifications are idempotent and do not leak sensitive information.
- [ ] Ensure email content and call-to-action destinations accurately describe the action they perform.

**Exit criteria:** Important events reliably generate the correct notification, and failed background work is visible
and recoverable.

## Phase 9 — Security, quality, and production readiness

**Current state: Good automated baseline; production operations and end-to-end verification remain.**

- [x] Global CSRF protection.
- [x] Password hashing and account/session eligibility checks.
- [x] Authentication-specific rate limiting and generic credential/recovery responses.
- [x] Admin and ownership authorisation helpers with tests.
- [x] PostgreSQL migration/schema checks in CI.
- [x] Password-reset tokens are hashed, expiring, single-use, and purpose-specific.
- [x] Successful password resets invalidate existing sessions and outstanding authentication tokens.
- [x] Authenticated password changes invalidate other sessions and outstanding authentication tokens.
- [x] Email-change recovery restores the previous verified email address and requires a password reset.
- [x] Sensitive authentication operations have associated audit events.
- [~] The latest successful CI run does not yet cover the newest commits on the current branch.
- [ ] Add tests for all new student/admin routes and end-to-end user journeys.
- [ ] Review account-recovery behaviour for compromised email accounts and loss of access to registered recovery
  addresses.
- [ ] Test the password-change security notification and ensure its wording, CTA, and destination are consistent.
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

1. **Complete authentication polish:** correct the password-change security email's CTA and wording, decide whether a
   dedicated compromised-account experience provides sufficient value, and test real Mailjet delivery in staging.
2. **Re-run CI against the current branch:** verify the latest password-change notification implementation and
   associated tests before moving on.
3. **Build the admin shell:** add protected admin pages for student, lesson-type, package, and availability management.
   This unlocks the configuration the booking engine needs.
4. **Integrate Google Calendar:** implement OAuth and FreeBusy before building the final slot picker, so availability
   reflects the tutor's real calendar.
5. **Build the booking vertical slice:** availability calculation → slot display → credit check → transactional
   booking → calendar event → email confirmation. Test double-booking and retries.
6. **Build the student portal:** dashboard, upcoming/history views, credits, and cancellation/rescheduling.
7. **Complete checkout and provider webhooks:** select one provider for the first release and finish the full
   sandbox-tested purchase/refund lifecycle.
8. **Finish reviews, reminders, deployment, and Calendly retirement.**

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
- Password-reset links, account-recovery links, and security-notification links must have clearly differentiated
  purposes and accurate user-facing wording.
- Never treat a generic password-reset request page as a complete account-compromise recovery process.
- Sensitive account changes must invalidate appropriate sessions and outstanding authentication tokens and generate
  auditable events.
- Notify users through previously verified contact channels when their account security details change.

---

**Overall assessment:** Backend foundations are strong, and the authentication/account self-service milestone is
substantially further along than the previous roadmap indicated. The next major milestone should be a complete, testable
booking vertical slice—not more isolated schema work. The project is ready to move from infrastructure-heavy development
into the application and integration layer.
