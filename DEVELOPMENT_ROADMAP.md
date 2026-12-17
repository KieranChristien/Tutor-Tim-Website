# Tutor Tim Website: Final Development Roadmap

**Snapshot date:** 17 December 2026  
**Repository:** https://github.com/KieranChristien/Tutor-Tim-Website  
**Branch reviewed:** `master`  
**Latest reviewed commit:** [`c96196c14f82a3d16c183a2f7d464bd7d25133c3`](https://github.com/KieranChristien/Tutor-Tim-Website/commit/c96196c14f82a3d16c183a2f7d464bd7d25133c3): `Refine lesson type management.`  
**Latest CI run:** [Run #58](https://github.com/KieranChristien/Tutor-Tim-Website/actions/runs/50139272255): successful against the latest reviewed commit.

This roadmap reflects the repository as it stood on the snapshot date. It separates implemented foundations from complete application workflows and from features that still require external-service or production verification.

## Status key

- [x] Implemented and covered by the current automated test suite / successful CI where applicable.
- [~] Partially implemented; integration, user-facing workflow, specific tests, or operational verification remains.
- [ ] Not implemented.
- [!] A product, security, or architecture decision is still required.

## Current project position

Tutor Tim has a substantial backend and security foundation and has begun moving into the administrator application. It is no longer accurate to describe the project as having no admin interface: the protected admin dashboard, administrator account settings, student management, and lesson-type management are now implemented.

The application is **not yet an operational end-to-end tutoring platform**. The main remaining work is package and availability administration, Google Calendar integration, a complete booking lifecycle, student lesson management, and provider-facing checkout/payment integration.

### Verified engineering baseline

- [x] Flask application factory and extension initialisation.
- [x] SQLAlchemy models, relationships, PostgreSQL-specific integrity constraints, and migration history.
- [x] CI runs against PostgreSQL 16.
- [x] CI verifies migrations using `flask db upgrade`, `flask db current`, and `flask db check`.
- [x] CI runs the full automated test suite and enforces a minimum coverage threshold of 80%.
- [x] Latest CI run #58 completed successfully against commit `c96196c` on 17 December 2026. The migration-verification and automated-test steps both passed.
- [~] A successful CI run verifies the current automated suite; it does not replace staging tests of Mailjet, Google Calendar, payment-provider behaviour, or production operations.
- [ ] Test migration downgrade/rollback paths where safe and document migrations that cannot be reversed.
- [ ] Document and rehearse the production migration, backup, and restore procedures.

## Phase 1: Account and authentication experience

**Current state: Core authentication, account self-service, recovery, and first-administrator provisioning are implemented. Remaining work is operational verification and policy decisions.**

### Completed

- [x] Student registration and account creation.
- [x] Password hashing using Werkzeug's scrypt configuration.
- [x] Login and logout routes, safe post-login redirects, and session freshness tracking.
- [x] Email verification using expiring, single-use, hashed tokens.
- [x] Forgot-password and password-reset flows.
- [x] Password-reset tokens are purpose-specific, expiring, single-use, and stored hashed.
- [x] Login, verification, and password-reset rate limits with non-enumerating responses where appropriate.
- [x] Global CSRF protection.
- [x] Session checks tied to the password hash and session version.
- [x] Authentication audit events and failure handling.
- [x] Student account page with name and timezone updates.
- [x] Password change requires a fresh login and confirmation of the current password.
- [x] Password changes invalidate other sessions, revoke outstanding authentication tokens, preserve the current session, and queue a security notification.
- [x] Email change requires fresh authentication and the current password.
- [x] Email-change confirmation uses a time-limited, single-use token.
- [x] Email-change security notification is sent to the original address, with a recovery link.
- [x] Email-change recovery restores the original verified email, invalidates sessions and relevant tokens, and requires a password reset.
- [x] Password-reset completion clears the mandatory-reset flag and invalidates existing sessions and outstanding authentication tokens.
- [x] Transactional notification/outbox foundations, the authentication-email worker, and the Mailjet sender are implemented.
- [x] A CLI first-administrator provisioning script exists at `scripts/provision_admin.py`. It promotes only an existing active, verified student account, prevents a second first-admin provisioning, uses a PostgreSQL advisory lock, invalidates existing sessions, and writes a system audit event. Public registration does not grant administrator access.
- [x] The password-change security email now points to `/account-recovery` and explains that a password-reset link will be sent.
- [x] Automated tests cover the authentication and account-security flows.

### Remaining

- [~] `/account-recovery` is currently a contextual entry point to the same password-reset request handler used by `/forgot-password`. Decide whether this is sufficient for compromised-account recovery or whether a fuller process is needed, especially when a user has lost access to their registered email address.
- [ ] Define session lifetime, renewal, and reauthentication policy for sensitive actions.
- [ ] Define account deletion, deactivation, and anonymisation behaviour while preserving historical lesson, payment, and audit records.
- [ ] Test real Mailjet delivery in a staging environment, including domain authentication, delivery failures, retries, and security-notification destinations.

**Exit criteria:** A student can register, verify an email address, sign in, manage their profile, change their password and email address, recover from an unauthorised email change, request a password reset, and sign out. The first administrator can be provisioned safely without a public admin-registration path. Authentication emails have been tested outside the CI environment.

## Phase 2: Administrator application

**Current state: The admin foundation, student management, and lesson-type management are implemented. Package, availability, lesson, credit, and operational administration remain.**

### Completed

- [x] Reusable role-based authorisation decorators, including fresh-authentication requirements.
- [x] Protected admin blueprint and dashboard.
- [x] Dashboard metrics for active students, upcoming booked lessons, active lesson types, and active packages.
- [x] Administrator account settings for profile name and timezone.
- [x] Student directory with name/email/phone search, account-status filtering, and pagination.
- [x] Student detail page with lesson and package counts.
- [x] Student activation/deactivation with a required reason and fresh authentication.
- [x] Student status changes invalidate existing sessions, revoke outstanding authentication tokens, and write an audit event including the reason.
- [x] Lesson-type directory, creation, editing, activation, and deactivation.
- [x] Lesson-type validation covers name, description, duration, and booking slot interval.
- [x] Lesson-type changes are audited. Deactivation preserves lesson/package history rather than deleting related records.
- [x] Lesson-type service methods leave commit ownership with the caller and use appropriate flushing/locking behaviour.
- [x] Admin templates and sidebar navigation are implemented for students and lesson types.
- [x] Service and route tests exist for student and lesson-type administration.

### Remaining

- [ ] **Package management: next feature.** Add an administrator package directory and create/edit/activate/deactivate workflows. Validate lesson type, lesson count, price, currency, name, and description. Do not hard-delete packages that have historical purchases. Define and enforce whether a package may be activated or sold when its associated lesson type is inactive; existing purchases and lessons must remain historically valid.
- [ ] Availability-rule management: create, edit, activate, and deactivate weekly availability rules. Validate weekday and time ranges and handle database overlap conflicts clearly.
- [ ] Availability-exception management: create, edit, and remove date-specific unavailable or available periods, including full-day exceptions and partial-day ranges.
- [ ] Lesson administration: searchable lesson list, lesson detail, and controlled manual creation/status changes. Record reasons and audit all sensitive changes.
- [ ] Credit administration: display student package balances and credit transactions; implement any manual credit adjustment through the existing ledger service, with reason, actor, idempotency, and audit history.
- [ ] Payment and refund administration: operational views for payment state, refund state, provider references, and reconciliation problems.
- [ ] Notification and background-job operational views: queued, failed, stale, and retryable work.
- [ ] Calendar connection and synchronisation status views once the calendar integration exists.
- [ ] Add an administrator-facing audit-log viewer with useful filters and detail inspection.
- [ ] Ensure all sensitive administrator mutations record actor, action, target, timestamp, old/new values, and a reason where appropriate.
- [ ] Add focused route tests for the lesson-type creation/update database `IntegrityError` branches: the named unique-name constraint versus unrelated integrity failures. The current code distinguishes these cases, but the route tests do not yet explicitly exercise those database-level branches.
- [ ] Add tests for package, availability, lesson, credit-adjustment, and operational admin workflows as they are introduced.

**Navigation note:** Lesson types are available from the admin sidebar under Configuration. The dashboard's quick-action area currently links to student management and administrator settings only; adding a direct lesson-type shortcut is optional polish, not a blocker.

**Exit criteria:** The tutor can configure lesson types, packages, and availability, and can manage students, lessons, credits, and operational exceptions through protected pages without editing database rows manually.

## Phase 3: Google Calendar integration

**Current state: Calendar connection and lesson synchronisation data models exist; the external Google integration is not implemented.**

- [x] Calendar connection model supports Google account/calendar identity, stored encrypted-token data, scopes, and synchronisation metadata.
- [ ] Configure the Google Cloud project, Calendar API, OAuth consent screen, credentials, and redirect URLs.
- [ ] Implement OAuth state validation, callback handling, and error handling.
- [ ] Implement secure refresh-token encryption and deployed key management/rotation.
- [ ] Allow the tutor to connect and disconnect a Google account/calendar.
- [ ] Retrieve busy periods using Google Calendar FreeBusy.
- [ ] Create, update, and cancel calendar events for Tutor Tim lessons.
- [ ] Persist event IDs and calendar connection references.
- [ ] Make calendar operations retry-safe and idempotent.
- [ ] Define reconciliation when events are manually edited or deleted in Google Calendar.
- [ ] Implement incremental synchronisation, sync-token expiry recovery, and failure monitoring.
- [ ] Keep private Google event titles and details hidden from students.

**Exit criteria:** The tutor can connect a calendar, availability calculations account for busy time, and confirmed Tutor Tim lessons are synchronised and recoverable.

## Phase 4: Availability and booking

**Current state: Scheduling models and database protections exist, and `web/services/booking.py` contains conflict/persistence foundations. A complete booking workflow is not implemented.**

- [x] Availability rule and exception models.
- [x] Database constraints protect against overlapping configured availability periods.
- [x] Lesson database constraints prevent overlapping active lessons.
- [~] Booking service contains conflict lookup and a persistence helper, but not the full booking lifecycle.
- [ ] Implement availability calculation using tutor rules, exceptions, settings, lesson duration, slot interval, buffers, advance-booking limits, existing lessons, and Google Calendar busy periods.
- [ ] Generate bookable slots for a requested date range.
- [ ] Handle timezone conversion and daylight-saving transitions explicitly.
- [ ] Build the student-facing booking calendar and slot-selection interface.
- [ ] Implement booking confirmation in a transaction that rechecks availability and credit eligibility at commit time.
- [ ] Ensure a slot cannot be double-booked under concurrent requests.
- [ ] Implement booking cancellation and rescheduling policies, including notice periods and credit outcomes.
- [ ] Add concurrency tests for two students attempting to claim the same slot.
- [ ] Test timezone boundaries, daylight-saving changes, buffers, exceptions, and calendar API failure.
- [ ] Queue booking confirmation, cancellation, and rescheduling notifications.

**Exit criteria:** A student can see genuinely available slots, book one without double-booking, and manage the resulting appointment reliably.

## Phase 5: Student dashboard and lesson management

**Current state: Student account self-service and credit-ledger foundations exist; the student dashboard and lesson-management workflow do not.**

- [x] Student account page for name and timezone management.
- [ ] Build the student dashboard.
- [ ] Display upcoming, completed, cancelled, and historical lessons.
- [ ] Display package balances and credit transaction history.
- [ ] Display payment and package-purchase history.
- [ ] Add lesson detail pages and cancellation/rescheduling actions.
- [ ] Display lesson dates/times in the student's preferred IANA timezone.
- [ ] Display notifications and actionable account messages.
- [~] Credit service supports ledger-based changes, validation, idempotency, and balance reconciliation; connect it to the complete booking and student-portal workflows.

**Exit criteria:** Students can manage their own lessons and understand their credit balance and history without administrator intervention.

## Phase 6: Packages, checkout, payments, and refunds

**Current state: Domain models and service foundations exist. Administrator package management and provider-facing checkout/webhook workflows are not complete.**

- [x] Package, student-package, payment, refund, and webhook-event models.
- [x] Package-purchase service creates pending student-package and payment records with idempotency handling; it does not call a provider or mark payment successful.
- [x] Payment-processing foundations handle verified success, failure, and cancellation outcomes.
- [x] Successful payment processing is connected to the credit ledger.
- [x] Refund services support recording/finalising refund outcomes and associated credit changes.
- [x] Webhook persistence requires a verified-webhook object and records provider event identity.
- [~] Provider-specific adapters, signature verification, checkout creation, webhook routes, and reconciliation remain outstanding.
- [ ] Select the initial payment provider and document supported methods and currencies.
- [ ] Implement provider checkout/session creation and safe return handling.
- [ ] Verify webhook signatures before constructing verified events.
- [ ] Implement webhook endpoints, replay protection, idempotent processing, and reconciliation for missing or out-of-order events.
- [ ] Build the student package catalogue and purchase flow.
- [ ] Connect package activation and sale eligibility to the lesson-type/package rules established in Phase 2.
- [ ] Build administrator payment/refund review tools.
- [ ] Test end-to-end purchase, failed payment, duplicate webhook, partial refund, full refund, and credit restoration against a provider sandbox.

**Exit criteria:** A student can purchase a package, receive credits only after server-side verification of a successful payment, and receive correct credit/payment treatment when a refund occurs.

## Phase 7: Reviews and public testimonials

**Current state: Review and eligibility data structures exist; workflows are not implemented.**

- [x] Review and review-eligibility-event models.
- [~] Eligibility and moderation are represented in the schema, but application services and interfaces remain outstanding.
- [ ] Define eligibility rules based on completed lessons and administrator overrides.
- [ ] Implement review submission and editing policy.
- [ ] Implement administrator moderation, approval, rejection, and audit history.
- [ ] Replace static homepage testimonials with approved database-backed reviews.
- [ ] Add abuse prevention, input validation, and moderation controls.

**Exit criteria:** Only eligible students can submit reviews, only approved reviews are public, and moderation decisions are auditable.

## Phase 8: Notifications and background operations

**Current state: Transactional outbox, queue/worker foundations, and authentication-email delivery are implemented. Operational monitoring and the remaining event types are outstanding.**

- [x] Transactional outbox and notification models.
- [x] Queue lease/worker foundations.
- [x] Authentication email delivery path using the Mailjet sender and a worker.
- [x] Email verification, password reset, password-change security, email-change confirmation, and email-change recovery notifications are queued.
- [~] Real provider delivery, retry behaviour, and full operational monitoring still require environment-level verification.
- [ ] Add booking confirmation, cancellation, rescheduling, reminder, payment, and refund notifications.
- [ ] Add timezone-aware scheduling rules for lesson reminders.
- [ ] Define retry limits, dead-letter/manual-retry behaviour, and alerting.
- [ ] Add worker health checks and monitoring for stale leases and repeated failures.
- [ ] Ensure notifications are idempotent and do not disclose sensitive information.
- [ ] Ensure email content, CTA labels, and destination URLs accurately describe the action being performed.

**Exit criteria:** Important events reliably generate the correct notification, and failed background work is visible and recoverable.

## Phase 9: Security, quality, and production readiness

**Current state: Strong automated baseline, with successful current CI. External integrations and production operations remain.**

- [x] Global CSRF protection.
- [x] Password hashing, session eligibility checks, and password-hash/session-version invalidation.
- [x] Authentication-specific rate limiting and generic credential/recovery responses.
- [x] Role and ownership authorisation helpers with tests.
- [x] PostgreSQL migration/schema checks in CI.
- [x] Password-reset tokens are hashed, expiring, single-use, and purpose-specific.
- [x] Password resets invalidate existing sessions and outstanding authentication tokens.
- [x] Authenticated password changes invalidate other sessions and outstanding authentication tokens.
- [x] Email-change recovery restores the previous verified email address and requires a password reset.
- [x] Sensitive authentication and current administrator actions have associated audit events.
- [x] Latest CI run #58 passed on the latest reviewed commit, including the migration checks, full automated suite, and 80% coverage gate.
- [ ] Add/maintain tests for every new admin route, service, concurrency boundary, and end-to-end user journey.
- [ ] Test real Mailjet delivery, Google OAuth/Calendar behaviour, and payment-provider sandbox flows.
- [ ] Review account recovery for compromised email accounts and loss of access to registered recovery addresses.
- [ ] Test migration downgrade/rollback paths where safe and document irreversible migrations.
- [ ] Document production migration steps, database roles/permissions, and required PostgreSQL extensions.
- [ ] Configure automated backups and perform a restore exercise.
- [ ] Configure production secrets, secure cookie settings, rate-limit storage, email credentials, and encryption-key rotation.
- [ ] Add structured logs, error reporting, health checks, and operational alerting.
- [ ] Perform dependency/security and deployment-configuration reviews.
- [ ] Deploy to staging and run end-to-end acceptance tests.
- [ ] Define data retention, privacy, account deletion, and anonymisation procedures.

**Exit criteria:** The application can be deployed, monitored, backed up, restored, and safely upgraded using repeatable procedures.

## Phase 10: Retire Calendly

**Current state: Not started. Keep Calendly available until the replacement is proven.**

- [ ] Complete the new booking workflow and Google Calendar synchronisation.
- [ ] Run the new booking system alongside Calendly in a controlled pilot.
- [ ] Reconcile bookings and verify that no conflicting appointments are created.
- [ ] Migrate any required existing booking data.
- [ ] Update public links and website copy.
- [ ] Remove Calendly embeds/configuration only after successful acceptance testing.
- [ ] Monitor the replacement closely after cutover and retain a rollback plan.

**Exit criteria:** All new bookings are managed by Tutor Tim and the old Calendly workflow can be safely retired.

## Recommended immediate priorities

1. **Finish Phase 2 with package management.** Build the package directory, create/edit forms, activation/deactivation, validation, audit events, and tests. Preserve existing purchases and prevent new sales where the associated lesson type is inactive.
2. **Complete the remaining admin configuration and operations.** Add availability rules/exceptions, lesson administration, credit/transaction views, payment/refund/notification operations, and an audit-log viewer.
3. **Close the focused testing gaps.** Add explicit tests for lesson-type database integrity-error handling and add tests as each new admin feature is built. Continue using the successful CI run as the baseline, not as a substitute for external-service testing.
4. **Implement Google Calendar integration.** Complete OAuth, token handling, FreeBusy, event creation/update/cancellation, and retry/reconciliation before relying on calendar-aware availability.
5. **Build the booking vertical slice.** Availability calculation → slot display → credit check → transactional booking → calendar event → notification. Prioritise concurrency, timezones, and daylight-saving tests.
6. **Build the student portal.** Dashboard, lesson history/detail, credit balances, package history, and cancellation/rescheduling.
7. **Complete provider checkout and webhook processing.** Select one provider, finish the sandbox-tested purchase/refund lifecycle, and expose operational review tools.
8. **Finish reviews, reminders, production readiness, and the Calendly cutover.**

## Architectural rules to preserve

- Tutor Tim's database is the source of truth for bookings, lesson status, packages, credits, and payment records.
- Google Calendar is an integration/synchronisation target, not the booking system's authority.
- All credit changes must go through the ledger service; routes must not update balances directly.
- Only grant credits after server-side verification of the payment provider's amount, currency, merchant/account, reference, and signature/event authenticity.
- Use idempotency keys for payment, refund, webhook, booking, and notification operations wherever retries are possible.
- Keep external API calls outside long-running database transactions; make asynchronous work recoverable.
- Enforce authorisation and validation on the server, not only in templates or JavaScript.
- Store event timestamps in UTC and retain IANA timezones for interpretation and display.
- Preserve historical package, student-package, lesson, payment, credit-transaction, and audit records. Prefer activation/deactivation or archival over destructive deletion.
- Do not permit a package to be newly purchased when its lesson type is inactive; define the exact administrative activation policy and enforce it in the service layer as well as the UI.
- Sensitive account and administrator changes must invalidate appropriate sessions/tokens and generate auditable events.
- Notify users through previously verified contact channels when their account security details change.
- Account-recovery links, password-reset links, and security-notification links must have clearly differentiated purposes and accurate user-facing wording.

---

**Overall assessment:** The authentication foundation is substantially complete, the first administrator can be provisioned safely, and Phase 2 has progressed through student and lesson-type management. The latest code has a passing CI run. The next concrete implementation task should be **administrator package management**, followed by availability administration. Once the configuration and calendar foundations are in place, the project should move into a complete booking vertical slice rather than adding more isolated schema work.
