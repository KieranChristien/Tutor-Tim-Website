# Tutor Tim Website: Updated Development Roadmap

**Snapshot date:** 25 December 2026  
**Repository:** https://github.com/KieranChristien/Tutor-Tim-Website  
**Branch reviewed:** `master`  
**Latest reviewed commit:** [
`ef75ef35`](https://github.com/KieranChristien/Tutor-Tim-Website/commit/ef75ef35c9da78218f03a714f0db21ac19a032e3) — Add
btree_gist to initial migration.  
**Latest CI run:** [Run #89](https://github.com/KieranChristien/Tutor-Tim-Website/actions/runs/51642605953) —
Successful.

This roadmap reflects the current implementation and distinguishes completed functionality from remaining integrations,
operational workflows, and production-readiness requirements.

## Status key

- [x] Implemented and covered by automated tests.
- [~] Partially implemented; integration, additional testing, or operational verification remains.
- [ ] Not implemented.
- [!] A product, security, or architectural decision is required.

## Current project position

Tutor Tim now has a substantial backend, authentication and security foundation, and a functioning administrator
application.

The administrator can manage students, lesson types, and packages, including creation, editing, activation,
deactivation, and appropriately restricted deletion.

The application also has core payment processing, refund handling, a credit ledger, notification infrastructure, and
scheduling data models.

However, **Tutor Tim is not yet a complete end-to-end tutoring platform.**

The largest remaining areas are:

1. Availability administration and tutor scheduling settings.
2. Google Calendar integration.
3. Complete availability calculations and lesson booking.
4. Student dashboard and lesson management.
5. Payment-provider checkout and webhook integration.
6. Administrative operational tools.
7. Production deployment and verification.

### Verified engineering baseline

- [x] Flask application factory and extension initialisation.
- [x] Centralised application configuration.
- [x] SQLAlchemy models and relationships.
- [x] PostgreSQL-specific integrity and exclusion constraints.
- [x] Database migration and schema validation in CI.
- [x] PostgreSQL integration tests.
- [x] GitHub Actions automated testing.
- [x] Automated test coverage threshold of 80%.
- [x] Latest CI run #89 completed successfully on 24 December 2026.
- [x] Latest test results: 757 passed.
- [x] Latest coverage: 86.33%.
- [x] `flask db upgrade` succeeds against a clean database.
- [x] `flask db check` reports no missing schema operations.
- [x] Centralised application logging with configurable log levels.
- [x] UTC timestamps in application logs.
- [x] Request correlation IDs and `X-Request-ID` response headers.
- [x] Global response security headers.
- [x] SQLAlchemy parameter hiding in logs.
- [x] Dedicated logging and request-hook tests.

### Remaining engineering work

- [!] Establish migration compatibility for databases that have applied the previous migration history. The new
  consolidated initial migration works on a fresh database, but the previous migration revisions have been removed.
- [ ] Document migration and database upgrade procedures.
- [ ] Test migration downgrade and rollback paths where appropriate.
- [ ] Document and rehearse backup and restoration procedures.
- [ ] Address WTForms tuple-choice deprecation warnings before upgrading to WTForms 3.4.
- [ ] Review application logging for accidental sensitive-information exposure.
- [ ] Configure production error reporting, monitoring, and alerting.

---

## Phase 1: Account and authentication experience

**Current state: Core authentication, account management, recovery, and administrator provisioning are implemented.**

### Completed

- [x] Student registration and account creation.
- [x] Password hashing using Werkzeug's scrypt configuration.
- [x] Login and logout functionality.
- [x] Safe post-login redirects.
- [x] Fresh authentication tracking.
- [x] Email verification using hashed, expiring, single-use tokens.
- [x] Forgot-password and password-reset workflows.
- [x] Purpose-specific authentication tokens.
- [x] Authentication rate limiting.
- [x] Registration rate limiting.
- [x] Global CSRF protection.
- [x] Session invalidation using password-hash fingerprints and session versions.
- [x] Authentication audit events.
- [x] Student account management.
- [x] Student name and timezone updates.
- [x] Password changes requiring fresh authentication and the current password.
- [x] Password changes invalidate other sessions and outstanding tokens.
- [x] Email changes requiring fresh authentication and the current password.
- [x] Email-change confirmation.
- [x] Security notifications sent to the original email address.
- [x] Original email recovery following unauthorised changes.
- [x] Mandatory password reset following email-change recovery.
- [x] Transactional notification/outbox infrastructure.
- [x] Mailjet sender and authentication-email worker.
- [x] CLI first-administrator provisioning.
- [x] First-administrator provisioning protected against duplicate provisioning.
- [x] Automated authentication and security tests.

### Remaining

- [~] Review `/account-recovery` and determine whether it sufficiently handles compromised accounts and loss of access
  to registered email addresses.
- [ ] Define session lifetime, renewal, and reauthentication policies.
- [ ] Define account deletion, deactivation, and anonymisation workflows.
- [ ] Test real Mailjet delivery in staging.
- [ ] Test notification delivery failures, retry handling, and security-notification destinations.

**Exit criteria:** Students can safely register, authenticate, manage their accounts, change security information, and
recover from unauthorised account changes. Authentication emails have been verified outside CI.

---

## Phase 2: Administrator application

**Current state: Administrator dashboard, student management, lesson-type management, and package management are
implemented.**

### Completed

#### Administrator foundation

- [x] Role-based authorisation decorators.
- [x] Fresh-authentication requirements for sensitive administrative actions.
- [x] Protected administrator blueprint.
- [x] Administrator dashboard.
- [x] Dashboard metrics for active students, upcoming lessons, lesson types, and packages.
- [x] Administrator account settings.
- [x] Responsive administration layout.
- [x] Responsive sidebar navigation.
- [x] Administration navigation organised by workspace and configuration.
- [x] Administrator deletion confirmation dialog.

#### Student management

- [x] Student directory.
- [x] Student search by name, email, and telephone number.
- [x] Student account-status filtering.
- [x] Student pagination.
- [x] Student detail pages.
- [x] Student lesson and package counts.
- [x] Student activation and deactivation.
- [x] Mandatory reason for student status changes.
- [x] Fresh authentication for status changes.
- [x] Session invalidation and token revocation after status changes.
- [x] Audit events for student administration.
- [x] Student service and route tests.

#### Lesson-type management

- [x] Lesson-type directory.
- [x] Lesson-type creation.
- [x] Lesson-type editing.
- [x] Lesson-type activation and deactivation.
- [x] Name and description validation.
- [x] Lesson duration validation.
- [x] Booking slot interval validation.
- [x] Lesson-type audit events.
- [x] Appropriate database locking.
- [x] Database unique-name error handling.
- [x] Tests for database-level unique-name and unrelated integrity errors.
- [x] Relationship-aware deletion controls.
- [x] Deletion restricted to inactive lesson types without existing relationships.
- [x] Deletion tests covering associated packages and lessons.

#### Package management

- [x] Package directory.
- [x] Package creation.
- [x] Package editing.
- [x] Package activation and deactivation.
- [x] Package lesson-type association.
- [x] Package name validation and uniqueness.
- [x] Package description validation.
- [x] Package lesson-count validation.
- [x] Decimal price validation.
- [x] Currency validation.
- [x] Package display labels.
- [x] Ideal-for descriptions.
- [x] Recommended-pace descriptions.
- [x] One-time acquisition configuration.
- [x] Audit events for package administration.
- [x] Appropriate lesson-type/package locking order.
- [x] Inactive lesson types cannot receive newly activated packages.
- [x] Existing student-package history is preserved when packages change.
- [x] Database unique-name error handling.
- [x] Tests for database integrity errors.
- [x] Relationship-aware package deletion controls.
- [x] Deletion restricted to inactive packages without student-package history.
- [x] Package deletion confirmation.
- [x] Tests covering package deletion restrictions.
- [x] Optimised listing queries for package relationship information.
- [x] Package lesson-type information restricted to the administrative view.

### Remaining

#### Tutor settings

- [ ] Build administrator management for tutor settings.
- [ ] Display and edit the tutor timezone.
- [ ] Configure minimum booking notice.
- [ ] Configure maximum advance-booking period.
- [ ] Configure the cancellation/credit-refund notice period.
- [ ] Allow the administrator to enable or disable booking.
- [ ] Validate timezone identifiers using Python's `zoneinfo`.
- [ ] Ensure the singleton `TutorSetting` record is created and maintained safely.
- [ ] Add service, route, and validation tests.

The `TutorSetting` model already exists in `web/models/settings.py`.

#### Availability management

- [ ] Weekly availability-rule directory.
- [ ] Create availability rules.
- [ ] Edit availability rules.
- [ ] Activate and deactivate availability rules.
- [ ] Validate weekday and time ranges.
- [ ] Handle overlapping active availability rules.
- [ ] Date-specific availability exceptions.
- [ ] Create available and unavailable exceptions.
- [ ] Support full-day exceptions.
- [ ] Support partial-day exceptions.
- [ ] Edit and delete availability exceptions.
- [ ] Prevent overlapping date-specific exceptions.
- [ ] Handle database exclusion-constraint errors cleanly.
- [ ] Record administrator audit events.

#### Lesson administration

- [ ] Searchable lesson directory.
- [ ] Lesson detail pages.
- [ ] Manual lesson creation.
- [ ] Controlled lesson status changes.
- [ ] Lesson cancellation and rescheduling administration.
- [ ] Internal notes and administrative reasons.
- [ ] Lesson history inspection.
- [ ] Audit all administrative lesson changes.

#### Credit and payment administration

- [ ] Display student package balances.
- [ ] Display credit transaction history.
- [ ] Add controlled manual credit adjustments.
- [ ] Require an administrative reason for manual adjustments.
- [ ] Use the existing credit ledger service exclusively.
- [ ] Display payment records.
- [ ] Display payment statuses and provider references.
- [ ] Display refund records.
- [ ] Provide payment/refund reconciliation tools.

#### Operational administration

- [ ] Notification queue management.
- [ ] Failed notification inspection and retry.
- [ ] Background-worker health and status views.
- [ ] Calendar connection and synchronisation status.
- [ ] Administrator audit-log viewer.
- [ ] Useful audit filters and event detail inspection.

**Exit criteria:** The administrator can configure lesson types, packages, availability, and tutor settings, and can
manage students, lessons, credits, and operational exceptions without manually editing database records.

---

## Phase 3: Google Calendar integration

**Current state: Calendar connection and lesson synchronisation data models exist. External Google integration is not
yet implemented.**

### Completed

- [x] Calendar connection model.
- [x] Google account and calendar identity fields.
- [x] Encrypted refresh-token storage field.
- [x] OAuth scopes storage.
- [x] Synchronisation metadata.
- [x] Lesson calendar event references.
- [x] Lesson synchronisation status.

### Remaining

- [ ] Configure Google Cloud project.
- [ ] Enable Google Calendar API.
- [ ] Configure OAuth consent screen.
- [ ] Configure OAuth credentials and redirect URLs.
- [ ] Implement OAuth state validation.
- [ ] Implement OAuth callback and error handling.
- [ ] Implement secure refresh-token encryption.
- [ ] Configure encryption-key management and rotation.
- [ ] Allow the tutor to connect a Google account.
- [ ] Allow the tutor to select a calendar.
- [ ] Allow the tutor to disconnect a calendar.
- [ ] Retrieve calendar busy periods using Google Calendar FreeBusy.
- [ ] Create Google Calendar events for confirmed lessons.
- [ ] Update events when lessons are rescheduled.
- [ ] Cancel events when lessons are cancelled.
- [ ] Persist Google event IDs.
- [ ] Implement retry-safe synchronisation.
- [ ] Implement idempotent calendar operations.
- [ ] Handle manually edited or deleted Google events.
- [ ] Implement incremental synchronisation.
- [ ] Handle expired synchronisation tokens.
- [ ] Add synchronisation failure monitoring.
- [ ] Keep private Google event descriptions hidden from students.

**Exit criteria:** The tutor can connect a Google Calendar, availability calculations account for external busy periods,
and Tutor Tim lessons are reliably synchronised.

---

## Phase 4: Availability and booking

**Current state: Scheduling models and database protections exist. `web/services/booking.py` contains conflict detection
and booking persistence helpers, but there is no complete booking workflow.**

### Completed

- [x] Availability rule model.
- [x] Availability exception model.
- [x] Tutor settings model.
- [x] Lesson scheduling model.
- [x] Database protection against overlapping active availability rules.
- [x] Database protection against overlapping availability exceptions.
- [x] Database protection against overlapping active lessons.
- [x] Booking conflict lookup helper.
- [x] Booking persistence helper.
- [x] Conflict handling for database exclusion-constraint violations.

### Remaining

#### Availability calculation

- [ ] Implement a dedicated availability calculation service.
- [ ] Read weekly availability rules.
- [ ] Apply date-specific availability exceptions.
- [ ] Apply tutor booking settings.
- [ ] Account for lesson duration.
- [ ] Account for slot intervals.
- [ ] Apply minimum booking notice.
- [ ] Apply maximum advance-booking period.
- [ ] Apply any additional booking buffers.
- [ ] Exclude existing lessons.
- [ ] Exclude Google Calendar busy periods.
- [ ] Generate available slots for requested date ranges.
- [ ] Handle timezone conversion.
- [ ] Handle daylight-saving transitions explicitly.
- [ ] Handle ambiguous and nonexistent local times.

#### Student booking

- [ ] Build the student-facing booking calendar.
- [ ] Build date selection.
- [ ] Display available booking slots.
- [ ] Allow students to select a lesson type.
- [ ] Allow students to select an eligible student package.
- [ ] Validate package ownership and credit availability.
- [ ] Recheck availability during booking confirmation.
- [ ] Recheck credit eligibility inside the booking transaction.
- [ ] Lock relevant records during booking.
- [ ] Prevent simultaneous bookings of the same time slot.
- [ ] Record lesson history.
- [ ] Debit credits through the credit ledger.
- [ ] Queue booking confirmation notifications.
- [ ] Trigger Google Calendar synchronisation.

#### Cancellation and rescheduling

- [ ] Define cancellation policy.
- [ ] Define rescheduling policy.
- [ ] Enforce cancellation notice requirements.
- [ ] Determine credit-refund eligibility.
- [ ] Implement cancellation processing.
- [ ] Implement rescheduling processing.
- [ ] Record lesson history and reasons.
- [ ] Synchronise calendar changes.
- [ ] Queue appropriate notifications.

#### Testing

- [ ] Concurrent booking tests.
- [ ] Same-slot contention tests.
- [ ] Timezone boundary tests.
- [ ] Daylight-saving tests.
- [ ] Availability exception tests.
- [ ] Booking notice-period tests.
- [ ] Booking advance-limit tests.
- [ ] Credit eligibility tests.
- [ ] Calendar API failure tests.

**Exit criteria:** Students can view genuinely available appointments, book without double-booking, and manage
appointments reliably.

---

## Phase 5: Student dashboard and lesson management

**Current state: Student account management and credit-ledger foundations exist. The student dashboard and complete
lesson-management interface remain outstanding.**

### Completed

- [x] Student account page.
- [x] Name and timezone management.
- [x] Student-package models.
- [x] Credit balance tracking.
- [x] Credit transaction history model.
- [x] Credit ledger service.
- [x] Credit change idempotency.
- [x] Credit balance reconciliation.

### Remaining

- [ ] Build the student dashboard.
- [ ] Display upcoming lessons.
- [ ] Display completed lessons.
- [ ] Display cancelled lessons.
- [ ] Display historical lessons.
- [ ] Build lesson detail pages.
- [ ] Display lesson dates in the student's preferred IANA timezone.
- [ ] Display student package balances.
- [ ] Display credit transaction history.
- [ ] Display package purchase history.
- [ ] Display payment history.
- [ ] Add lesson cancellation.
- [ ] Add lesson rescheduling.
- [ ] Display account notifications.
- [ ] Display actionable account messages.
- [ ] Ensure students can only access their own records.
- [ ] Add comprehensive route and service tests.

**Exit criteria:** Students can manage their accounts, understand their available credits, and manage their appointments
without administrative intervention.

---

## Phase 6: Packages, checkout, payments, and refunds

**Current state: Package administration, domain models, credit-ledger integration, payment-processing services, and
refund foundations exist. Provider-facing integration remains outstanding.**

### Completed

- [x] Package model.
- [x] Student-package model.
- [x] Payment model.
- [x] Payment refund model.
- [x] Webhook-event model.
- [x] Package purchase service.
- [x] Pending student-package creation.
- [x] Pending payment creation.
- [x] Purchase idempotency.
- [x] Prevention of duplicate one-time package acquisitions.
- [x] Verified successful payment processing.
- [x] Payment amount validation.
- [x] Payment currency validation.
- [x] Credit granting following successful payment.
- [x] Credit ledger integration.
- [x] Payment failure processing.
- [x] Payment cancellation processing.
- [x] `UNSUCCESSFUL_PAYMENT` student-package status.
- [x] Failed and cancelled purchases release one-time acquisition restrictions.
- [x] Retrying unsuccessful one-time purchases using a new idempotency key.
- [x] Prevention of delayed failure events downgrading successful payments.
- [x] Refund recording and finalisation services.
- [x] Credit changes associated with refunds.
- [x] Verified-webhook persistence foundations.
- [x] Payment-processing and package-purchase tests.

### Remaining

- [ ] Select the initial payment provider.
- [ ] Document supported currencies and payment methods.
- [ ] Implement provider-specific payment adapters.
- [ ] Implement checkout/session creation.
- [ ] Store provider order references.
- [ ] Store checkout URLs.
- [ ] Return students to the correct application workflow after checkout.
- [ ] Implement provider webhook signature verification.
- [ ] Validate merchant/account identity.
- [ ] Validate payment amount and currency against the expected purchase.
- [ ] Validate provider payment references.
- [ ] Implement webhook routes.
- [ ] Implement webhook replay protection.
- [ ] Handle duplicate and out-of-order webhook events.
- [ ] Implement retry-safe webhook processing.
- [ ] Implement payment reconciliation.
- [ ] Build the student package catalogue.
- [ ] Build the student package purchasing interface.
- [ ] Integrate successful purchases with the student dashboard.
- [ ] Build administrator payment and refund review tools.
- [ ] Test real purchase flows using the provider sandbox.
- [ ] Test failed payments, cancellations, duplicate webhooks, partial refunds, full refunds, and credit restoration.

**Important:** Payment-processing service methods are not a substitute for provider verification. Credits must only be
granted after the application has independently verified an authentic provider payment event.

**Exit criteria:** Students can purchase packages using a real payment provider, receive credits only after verified
payment, and receive correct credit treatment when payments are refunded.

---

## Phase 7: Reviews and public testimonials

**Current state: Review and eligibility data models exist, but the complete review workflow has not been implemented.**

### Completed

- [x] Review model.
- [x] Review eligibility event model.
- [x] Moderation-related data structures.

### Remaining

- [ ] Define review eligibility based on completed lessons.
- [ ] Define administrator eligibility overrides.
- [ ] Implement review submission.
- [ ] Implement review editing policy.
- [ ] Implement review moderation.
- [ ] Implement review approval and rejection.
- [ ] Record moderation decisions.
- [ ] Add administrator review management.
- [ ] Replace static homepage testimonials with approved database-backed reviews.
- [ ] Implement abuse prevention.
- [ ] Add validation and moderation tests.

**Exit criteria:** Only eligible students can submit reviews, only approved reviews are publicly displayed, and
moderation decisions are auditable.

---

## Phase 8: Notifications and background operations

**Current state: Transactional outbox, background workers, queue leasing, and authentication-email delivery are
implemented. Remaining application notifications and operational monitoring are outstanding.**

### Completed

- [x] Transactional outbox.
- [x] Notification model.
- [x] Queue and worker foundations.
- [x] Worker leasing.
- [x] Worker heartbeat and lease renewal.
- [x] Retry foundations.
- [x] Authentication email worker.
- [x] Mailjet sender.
- [x] Email verification notifications.
- [x] Password-reset notifications.
- [x] Password-change security notifications.
- [x] Email-change confirmation notifications.
- [x] Email-change recovery notifications.
- [x] Background-worker logging.

### Remaining

- [ ] Real Mailjet delivery verification.
- [ ] Booking confirmation emails.
- [ ] Booking cancellation emails.
- [ ] Rescheduling emails.
- [ ] Lesson reminder emails.
- [ ] Payment confirmation emails.
- [ ] Payment failure emails.
- [ ] Refund notifications.
- [ ] Timezone-aware reminder scheduling.
- [ ] Notification retry limits.
- [ ] Dead-letter handling.
- [ ] Manual retry functionality.
- [ ] Stale worker-lease monitoring.
- [ ] Worker health checks.
- [ ] Operational alerting.
- [ ] Notification delivery monitoring.
- [ ] Ensure notification idempotency.
- [ ] Ensure notification templates do not disclose sensitive information.

**Exit criteria:** Important application events generate reliable notifications, and failed background operations are
recoverable and visible to administrators.

---

## Phase 9: Security, quality, and production readiness

**Current state: Strong automated testing, substantial security controls, and passing CI. External integration and
production verification remain.**

### Completed

- [x] Global CSRF protection.
- [x] Secure password hashing.
- [x] Session freshness requirements.
- [x] Password fingerprint and session-version validation.
- [x] Authentication rate limiting.
- [x] Registration rate limiting.
- [x] Generic credential and recovery responses where appropriate.
- [x] Role-based authorisation.
- [x] Ownership checks.
- [x] Expiring, hashed, purpose-specific authentication tokens.
- [x] Session and token invalidation after sensitive account changes.
- [x] Email-change recovery.
- [x] Administrative audit events.
- [x] Database constraint enforcement.
- [x] PostgreSQL migration verification.
- [x] Automated test suite.
- [x] 86.33% test coverage on the latest CI run.
- [x] Centralised logging.
- [x] Request correlation IDs.
- [x] Global response security headers.

### Remaining

- [!] Resolve migration-history compatibility before upgrading any existing persistent database.
- [ ] Test real Mailjet delivery.
- [ ] Test Google OAuth and Calendar synchronisation.
- [ ] Test payment-provider sandbox workflows.
- [ ] Review account recovery for compromised email accounts.
- [ ] Review session lifetime and renewal policy.
- [ ] Review account deletion and anonymisation.
- [ ] Test migration rollback paths where possible.
- [ ] Document PostgreSQL extensions and database permissions.
- [ ] Document production migration procedures.
- [ ] Configure automated backups.
- [ ] Perform a database restoration exercise.
- [ ] Configure production secrets.
- [ ] Configure secure cookie settings.
- [ ] Configure production rate-limit storage.
- [ ] Configure encryption-key management and rotation.
- [ ] Configure error reporting.
- [ ] Configure health checks.
- [ ] Configure operational monitoring and alerting.
- [ ] Perform dependency and security reviews.
- [ ] Perform production configuration review.
- [ ] Deploy to staging.
- [ ] Execute end-to-end acceptance testing.
- [ ] Define data retention policies.
- [ ] Define privacy and anonymisation procedures.

**Exit criteria:** Tutor Tim can be deployed, monitored, backed up, restored, and upgraded safely.

---

## Phase 10: Retire Calendly

**Current state: Not started. Keep Calendly available until the replacement is proven.**

- [ ] Complete availability management.
- [ ] Complete Google Calendar integration.
- [ ] Complete student booking.
- [ ] Complete cancellation and rescheduling.
- [ ] Run Tutor Tim alongside Calendly during a controlled pilot.
- [ ] Reconcile appointments between systems.
- [ ] Verify there are no double-bookings.
- [ ] Migrate any required existing booking information.
- [ ] Update public website links.
- [ ] Update booking-related website copy.
- [ ] Remove Calendly embeds and configuration.
- [ ] Monitor the replacement after cutover.
- [ ] Maintain a rollback plan.

**Exit criteria:** All new bookings are managed through Tutor Tim, and Calendly has been safely retired.

---

## Recommended implementation order

1. Resolve the migration-history compatibility question.
2. Complete administrator tutor settings and availability management.
3. Implement Google Calendar OAuth and synchronisation.
4. Build the complete availability calculation service.
5. Implement student booking, cancellation, and rescheduling.
6. Build the student dashboard and lesson-management experience.
7. Complete payment-provider integration and checkout.
8. Complete administrative lesson, credit, and operational management.
9. Implement reviews and remaining notifications.
10. Complete production readiness and retire Calendly.

## Architectural rules to preserve

- Tutor Tim's database remains the source of truth for bookings, lesson statuses, packages, credits, and payments.
- Google Calendar is an integration and synchronisation target, not the booking authority.
- All credit changes must go through the credit ledger service.
- Routes must not modify credit balances directly.
- Credits must only be granted following server-side payment verification.
- Use idempotency keys for payment, refund, webhook, booking, and notification operations.
- External API calls should not occur inside long-running database transactions.
- Background operations must be recoverable.
- Enforce validation and authorisation on the server.
- Store timestamps in UTC and retain IANA timezones for interpretation and display.
- Preserve historical student-package, lesson, payment, credit-transaction, and audit records.
- Prefer activation/deactivation over destructive deletion.
- Never permit the purchase of packages associated with inactive lesson types.
- Use consistent database lock ordering to prevent avoidable concurrency problems.
- Sensitive administrator and account changes must produce audit events.
- Security notifications must use previously verified contact channels.
- Account-recovery, password-reset, and email-change links must have clearly differentiated purposes.
- Maintain the automated coverage requirement and add regression tests with every new feature.

---

**Overall assessment:** The authentication foundation and administrator application are substantially implemented.
Student, lesson-type, and package administration are now functional, and payment-processing foundations have advanced.

The next major milestone is **Tutor Settings and Availability Administration**. Once that is complete, Google Calendar
integration and the booking lifecycle should become the primary development focus.

The project should now move towards connecting its existing backend components into complete user-facing workflows
rather than adding more isolated database infrastructure.