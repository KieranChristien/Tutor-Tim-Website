# *Tutor Tim Website: Development Roadmap*

**Project:** Tutor Tim Website  
**Document purpose:** Development checklist, technical planning and progress tracking  
**Last updated:** 6 December 2026  
**Repository:** <https://github.com/KieranChristien/Tutor-Tim-Website>

This document is the central development reference for the Tutor Tim platform. Update it whenever a task is completed, a
technical decision is confirmed, or project scope changes.

## *Status legend*

- [x] Implemented in the repository and sufficiently tested for the task being marked complete.
- [ ] Not started.
- [~] Partially implemented, represented by models/services only, or awaiting verification/integration testing.
- [!] Important consideration, dependency, risk or decision that must be addressed.

**Progress rule:** The existence of a model, service or dependency does not mean the corresponding user-facing feature
is complete. Mark an item `[x]` only when the required implementation and appropriate tests are in place. Where
repository code exists but end-to-end behaviour is not implemented or verified, use `[~]`.

---

# *1. Project objectives*

The goal is to turn the existing Tutor Tim website into a tutoring-management platform.

The platform should allow students to:

- Register and log into personal accounts.
- View and manage their upcoming lessons.
- Book lessons through a custom booking calendar.
- Purchase lesson packages and see their remaining lesson credits.
- View their lesson and payment history.
- Submit reviews about their overall experience with the tutoring service, subject to eligibility rules.
- Manage their contact details and preferred timezone.

The platform should allow the tutor (administrator) to:

- Manage students and their accounts.
- Configure teaching availability.
- View and manage all lesson bookings.
- Connect and synchronise Google Calendar.
- Manage lesson packages, purchases and student credits.
- Review payments, refunds and failed transactions.
- Moderate student reviews.
- Manage cancellations and rescheduling.
- Monitor notifications, calendar synchronisation and background-job failures.

**Main objective:** Replace Calendly with a custom booking system integrated with Google Calendar, while retaining
control of all student, booking, package and credit data within Tutor Tim.

# *2. Existing project infrastructure*

The following components are already present in the repository. Their presence should not be confused with completion of
the corresponding application features.

## *Application and frontend*

- [x] Flask application factory.
- [x] SQLAlchemy database integration.
- [x] Flask-Migrate / Alembic integration.
- [x] Flask-Limiter rate limiting.
- [x] Server-rendered HTML templates.
- [x] Existing CSS and JavaScript.
- [x] Existing homepage and public-facing content.
- [x] Existing email validation helpers.
- [x] Existing password validation helpers.
- [x] Existing phone number validation helpers.
- [x] Flask-WTF and WTForms dependencies installed.
- [~] Main blueprint registration exists, but the application currently registers only the public main routes.
- [~] Existing testimonials/reviews displayed on the homepage are static rather than database-driven.
- [~] Existing Calendly booking integration still needs to be replaced.

## *Database and backend foundations*

- [x] User, role and account-status model fields.
- [x] Authentication-token model for verification and password-reset workflows.
- [x] Lesson, lesson-type and lesson-history models.
- [x] Package, student-package and credit-transaction models.
- [x] Availability-rule and availability-exception models.
- [x] Calendar-connection model.
- [x] Review and review-eligibility-event models.
- [x] Payment, payment-refund and payment-webhook-event models.
- [x] Audit-log model.
- [x] Notification and transactional-outbox models.
- [x] Tutor-settings model.
- [x] Booking, credit, package-purchase, payment-processing, refund, webhook and outbox service foundations.
- [x] Queue lease-management and worker foundations.
- [x] Initial Alembic migration and subsequent payment-reference migration created.
- [x] Fresh PostgreSQL database migration verified through GitHub Actions.
- [x] Migrated schema checked against SQLAlchemy metadata using `flask db check`.
- [x] PostgreSQL-focused automated test suite executed successfully in GitHub Actions.
- [x] GitHub Actions workflow established for automated testing and migration verification.
- [~] Production migration procedure, rollback strategy and database permissions still require documentation and
  verification.

**Repository observations as at 6 December 2026:** The current CI pipeline successfully applies the Alembic migration
chain to a fresh PostgreSQL database, verifies the resulting schema and executes the automated test suite. The test
suite currently reports 211 passing tests and 92% statement coverage. The database and service layers are substantially
more developed than the user-facing application. Google Calendar API adapters, authentication routes, student/admin
interfaces, payment-provider adapters and end-to-end booking flows remain to be implemented.

# *3. Phase 1: Database and application foundations*

Establish and verify the underlying data structures before building the remaining features.

## *Database design*

- [x] Create the initial Alembic migration.
- [x] Create subsequent Alembic migrations for schema changes.
- [x] Apply the current migration chain to a fresh PostgreSQL database using `flask db upgrade`.
- [x] Verify the current migration revision using `flask db current`.
- [x] Verify the migrated schema against SQLAlchemy metadata using `flask db check`.
- [x] Install the PostgreSQL `btree_gist` extension through the initial migration before creating dependent exclusion
  constraints.
- [x] Add a provider order reference to the Payment model, including provider-scoped uniqueness and a non-empty CHECK
  constraint.
- [x] Verify that the provider-reference migration upgrades successfully in CI.
- [~] Review all generated migrations manually before applying them.
- [~] Verify automatic detection of changes to existing CHECK expressions with dedicated regression tests.
- [~] Review automatic detection of PostgreSQL-specific indexes and constraints, including partial indexes and exclusion
  constraints.
- [ ] Test migration downgrades and rollbacks where supported and safe.
- [ ] Test upgrades from all supported existing database revisions as the migration history grows.
- [ ] Document required PostgreSQL extensions and verify production database permissions.
- [ ] Establish and document the production migration procedure.

## *Application structure*

- [~] Create the application factory and extension initialisation.
- [~] Create the route package and main blueprint.
- [ ] Organise routes into dedicated blueprints with clear responsibilities.
- [ ] Create authentication routes.
- [ ] Create student routes.
- [ ] Create booking routes.
- [ ] Create package and payment routes.
- [ ] Create review routes.
- [ ] Create administrator routes.
- [ ] Create Google Calendar integration services/adapters.
- [ ] Create availability calculation services.
- [~] Create booking and credit service foundations; complete and integrate the end-to-end workflows.
- [ ] Define service-layer transaction boundaries and ensure route handlers do not duplicate business logic.

## *Important considerations*

- [ ] Store passwords using an established secure password-hashing implementation.
- [ ] Never store plaintext passwords or recoverable passwords.
- [ ] Protect administrator-only routes with server-side authorisation.
- [ ] Initialise and enforce CSRF protection for state-changing browser requests.
- [ ] Validate all user input on the server.
- [ ] Ensure database transactions protect important operations.
- [ ] Keep external API calls outside long-running database transactions; use recoverable asynchronous work where
  appropriate.
- [ ] Plan for PostgreSQL production deployment.
- [ ] Ensure database migrations work in development, test and production environments.
- [ ] Keep secrets and environment-specific configuration outside source control.

**Phase completion:** The database schema and application architecture are migrated, tested and ready to support the
remaining application features.

# *4. Phase 2: Student accounts and authentication*

Build the student account system. The database already contains user roles, password-hash storage and
authentication-token structures, but the full authentication workflows still need to be implemented.

## *Registration and login*

- [~] User model includes student/admin roles, account status and password-hash storage.
- [~] Authentication-token model supports verification and password-reset token records.
- [ ] Create student registration page and route.
- [ ] Implement secure password hashing and verification.
- [ ] Implement login sessions.
- [ ] Implement logout.
- [ ] Implement email verification using single-use, expiring tokens.
- [ ] Implement forgotten-password requests.
- [ ] Implement password reset using single-use, expiring tokens.
- [ ] Prevent duplicate accounts using normalised email addresses.
- [ ] Add authentication-specific rate limiting.
- [ ] Prevent account and email enumeration through registration and recovery responses.
- [ ] Implement account activation and deactivation.
- [ ] Implement session expiration and session renewal.
- [ ] Regenerate the session identifier after successful authentication and privilege changes.
- [ ] Establish a secure first-administrator provisioning process; do not allow public registration to create
  administrator accounts.

## *Student profiles*

- [ ] Allow students to view their profiles.
- [ ] Allow students to update their names.
- [ ] Allow students to update their email addresses, including re-verification.
- [ ] Allow students to update their phone numbers.
- [ ] Allow students to change their passwords after verifying their current credentials.
- [ ] Allow students to set their preferred IANA timezone.
- [ ] Implement account deletion, deactivation and anonymisation procedures.
- [ ] Define how historical lessons, payments, reviews and audit records behave when an account is deactivated or
  anonymised.

## *Student dashboard*

- [ ] Create student dashboard.
- [ ] Display upcoming lessons.
- [ ] Display previous lessons.
- [ ] Display lesson package information.
- [ ] Display remaining lesson credits.
- [ ] Display payment and package-purchase history.
- [ ] Provide access to booking functionality.
- [ ] Provide access to reviews when eligible.
- [ ] Display relevant notifications.

**Phase completion:** Students can securely register, verify their accounts, log in, recover access and manage their
profiles.

# *5. Phase 3: Administrator dashboard*

Create a private area for managing the tutoring business. The database already has role fields and audit-log structures,
but the administrative interface and authorisation rules still need to be implemented.

## *Administrator authentication and permissions*

- [~] User model includes an administrator role.
- [x] AuditLog model exists for recording administrative and system actions.
- [ ] Implement administrator role checks and reusable authorisation helpers/decorators.
- [ ] Restrict administrator pages and actions to authorised accounts.
- [ ] Prevent students from accessing administrative functionality, including through direct HTTP requests.
- [ ] Record important administrator actions in the audit log.
- [ ] Ensure the acting administrator, timestamp, target record and reason are captured for sensitive operations.

## *Student management*

- [ ] Display all registered students.
- [ ] Search and filter students.
- [ ] View individual student profiles.
- [ ] View student booking history.
- [ ] View student lesson credits and credit transactions.
- [ ] View student payment and package-purchase history.
- [ ] Manually adjust lesson credits with an audit trail.
- [ ] Grant or revoke review-submission eligibility for students who have not yet completed a lesson.
- [ ] Record the administrator, timestamp and optional reason for manual review-eligibility grants/revocations.
- [ ] Deactivate student accounts where necessary.

## *Lesson management*

- [ ] Display all upcoming lessons.
- [ ] Display completed lessons.
- [ ] Display cancelled and no-show lessons.
- [ ] View individual lesson details and lesson history.
- [ ] Create lessons manually.
- [ ] Reschedule lessons.
- [ ] Cancel lessons.
- [ ] Mark lessons as completed.
- [ ] Record no-shows.
- [ ] Handle lesson credit deductions and refunds through the credit service.
- [ ] Prevent administrators from accidentally bypassing booking, credit or calendar consistency rules.

## *Package and payment management*

- [ ] Create, edit, activate and deactivate lesson packages.
- [ ] Display package purchases and their payment statuses.
- [ ] View payment-provider references and webhook-processing status.
- [ ] Initiate and monitor refunds.
- [ ] Provide a safe manual payment-record workflow for approved offline payments, with an audit trail.
- [ ] Resolve failed or disputed payment and package-activation cases.

## *Dashboard overview*

- [ ] Display upcoming appointments.
- [ ] Display the number of active students.
- [ ] Display lessons completed.
- [ ] Display lessons awaiting completion.
- [ ] Display outstanding payments or refunds requiring attention.
- [ ] Display calendar synchronisation failures.
- [ ] Display notification and background-job failures.
- [ ] Display outstanding administrative tasks.

**Phase completion:** The tutor can manage students, lessons, packages and operational issues through the application
without manually editing database records.

# *6. Phase 4: Google Calendar integration*

This is one of the most important phases.

The website should use Google Calendar as its external calendar, while Tutor Tim controls the actual booking logic and
remains the authoritative record of Tutor Tim bookings.

## *Google Cloud configuration*

- [ ] Create or configure a Google Cloud project.
- [ ] Enable the Google Calendar API.
- [ ] Configure the OAuth consent screen.
- [ ] Configure OAuth credentials.
- [ ] Determine the minimum required OAuth scopes.
- [ ] Configure authorised redirect URLs for development and production.
- [ ] Plan for Google's OAuth verification requirements, where applicable.
- [ ] Document credential ownership, rotation and recovery procedures.

## *OAuth integration*

- [~] CalendarConnection model exists and includes encrypted-refresh-token storage, scopes, connection status and sync
  metadata.
- [ ] Implement Google account connection.
- [ ] Implement the OAuth authorisation flow, including state validation and callback error handling.
- [ ] Encrypt refresh tokens before storing them; manage encryption keys outside the database and source control.
- [ ] Refresh expired access tokens.
- [ ] Handle revoked or expired authorisation.
- [ ] Allow the administrator to disconnect Google Calendar.
- [ ] Revoke tokens with Google where appropriate during disconnection.
- [ ] Provide clear connection status and last-sync information in the admin dashboard.
- [ ] Ensure Google credentials and tokens are never exposed to frontend JavaScript or ordinary application logs.

## *Calendar functionality*

- [ ] Retrieve existing Google Calendar events.
- [ ] Retrieve busy periods using the FreeBusy API.
- [ ] Create Google Calendar events for Tutor Tim bookings.
- [ ] Update existing events when lessons are rescheduled.
- [ ] Delete or cancel corresponding events when lessons are cancelled, according to the chosen policy.
- [ ] Store Google Calendar event IDs and calendar connection IDs in the database.
- [ ] Handle Google API errors.
- [ ] Handle API rate limits and temporary outages.
- [ ] Avoid exposing private calendar event titles, descriptions or attendee details to students.

## *Synchronisation and recovery*

- [ ] Ensure confirmed website bookings appear in Google Calendar.
- [ ] Detect relevant changes made directly in Google Calendar.
- [ ] Define which Google Calendar changes Tutor Tim will accept and which it will reject or overwrite.
- [ ] Handle manually deleted calendar events.
- [ ] Handle manually rescheduled calendar events.
- [ ] Investigate and implement Google Calendar push notifications where useful.
- [ ] Implement incremental synchronisation using sync tokens.
- [ ] Handle expired or invalid sync tokens by performing a full reconciliation.
- [ ] Add a mechanism to recover from failed synchronisation.
- [ ] Make calendar operations idempotent so retries do not create duplicate events.
- [ ] Monitor and surface persistent synchronisation failures.

## *Important considerations*

- [ ] Use a dedicated tutoring calendar if appropriate.
- [ ] Decide how multiple calendars affect tutor availability.
- [ ] Decide how private, all-day and out-of-office events affect availability.
- [ ] Store event timestamps consistently in UTC and retain the relevant IANA timezone for interpretation/display.
- [ ] Ensure the tutor's timezone is used when interpreting weekly availability rules.
- [ ] Ensure student-facing lesson times are displayed in the student's preferred timezone.
- [ ] Account for daylight-saving changes in timezones that observe them.
- [ ] Never assume that a successful availability query guarantees a slot remains available at confirmation time.
- [ ] Treat Google Calendar as an external synchronisation target, not the authoritative booking database.

**Phase completion:** Tutor Tim can securely connect to Google Calendar, read relevant busy periods and reliably create,
update and reconcile lesson events.

# *7. Phase 5: Availability and scheduling system*

This is the core of the Calendly replacement. The website must independently determine which dates and times students
can book.

## *Availability configuration*

- [x] AvailabilityRule and AvailabilityException models exist, with database constraints against overlapping configured
  periods.
- [x] TutorSetting model contains configuration fields for timezone, minimum notice, maximum advance period and
  credit-refund notice policy.
- [ ] Create an administrator availability settings page.
- [ ] Configure regular weekly teaching hours.
- [ ] Support different hours on different weekdays.
- [ ] Allow multiple availability periods per day.
- [ ] Allow specific dates to be blocked.
- [ ] Support holidays and vacations.
- [ ] Support temporary changes to regular availability.
- [ ] Configure minimum booking notice.
- [ ] Configure maximum advance booking period.
- [ ] Configure buffers between lessons.
- [ ] Configure lesson durations and slot intervals.
- [ ] Configure booking cancellation deadlines.
- [ ] Define how overlapping or conflicting availability exceptions are resolved.

## *Availability calculation*

- [~] Database constraints prevent overlapping active lessons and conflicting availability periods.
- [~] Booking service contains conflict-detection and booking-persistence helpers.
- [ ] Retrieve configured teaching hours and tutor settings.
- [ ] Retrieve relevant Google Calendar busy periods.
- [ ] Retrieve existing database bookings.
- [ ] Account for lesson durations and slot intervals.
- [ ] Account for buffers before and after lessons.
- [ ] Exclude unavailable dates and periods.
- [ ] Apply minimum-notice and maximum-advance rules.
- [ ] Generate available booking slots for each lesson type.
- [ ] Ensure different lesson durations are supported.
- [ ] Recalculate availability when relevant bookings, settings or calendar events change.
- [ ] Ensure the calculation handles timezone and daylight-saving transitions correctly.

## *Booking calendar interface*

- [ ] Create a custom calendar component.
- [ ] Display available dates.
- [ ] Display partially available dates.
- [ ] Display fully booked dates.
- [ ] Display unavailable dates.
- [ ] Allow navigation between months.
- [ ] Allow students to select a date.
- [ ] Display available times for the selected date.
- [ ] Allow students to select a lesson type.
- [ ] Clearly indicate the selected date and time.
- [ ] Display the lesson duration and relevant booking information.
- [ ] Display times in the student's preferred timezone.
- [ ] Make the calendar responsive on mobile devices.
- [ ] Ensure the interface never treats client-side availability as final confirmation.

## *Booking confirmation*

- [ ] Require student authentication where appropriate.
- [ ] Confirm that the student has an eligible, active package with sufficient credits, where prepaid credits are
  required.
- [ ] Recheck availability immediately before confirming.
- [ ] Prevent simultaneous bookings of the same slot using database-enforced constraints and transaction handling.
- [ ] Reserve the selected slot transactionally.
- [ ] Create the database lesson record.
- [ ] Deduct the appropriate credit through the credit service in the same database transaction as the booking.
- [ ] Record the required outbox event in the same transaction.
- [ ] Create the corresponding Google Calendar event asynchronously and recoverably.
- [ ] Store the Google event ID and synchronisation status.
- [ ] Display a booking confirmation only after the database booking has been committed.
- [ ] Send a confirmation notification without blocking the booking transaction.
- [ ] Handle failed Google Calendar event creation without losing the valid database booking.
- [ ] Ensure failed database bookings do not leave misleading reservations or credit deductions.
- [ ] Make booking requests idempotent to protect against repeated submissions.

**Phase completion:** Students can book available lessons through Tutor Tim, with database-enforced conflict prevention
and recoverable calendar synchronisation.

# *8. Phase 6: Student lesson management*

Connect bookings to individual student accounts and implement the complete lesson lifecycle.

## *Upcoming lessons*

- [ ] Display upcoming lessons.
- [ ] Display date and time in the student's preferred timezone.
- [ ] Display lesson duration.
- [ ] Display lesson type.
- [ ] Display booking status.
- [ ] Display relevant cancellation information.
- [ ] Provide access to rescheduling and cancellation actions when permitted.

## *Lesson history*

- [ ] Display completed lessons.
- [ ] Display cancelled lessons.
- [ ] Display no-show lessons.
- [ ] Display rescheduled lessons or relevant lesson-history events.
- [ ] Maintain historical lesson records and prevent inappropriate deletion.

## *Rescheduling and cancellations*

- [ ] Allow students to request or perform rescheduling, according to the chosen policy.
- [ ] Check availability before accepting a new time.
- [ ] Recheck and reserve the new time transactionally.
- [ ] Update the database booking and lesson history.
- [ ] Update the Google Calendar event through recoverable background processing.
- [ ] Implement cancellation policies.
- [ ] Handle cancellation deadlines.
- [ ] Notify the student and tutor of changes.
- [ ] Apply lesson-credit adjustments according to the configured policy.
- [ ] Record cancellation refund eligibility and the decision timestamp.
- [ ] Prevent duplicate credit refunds when cancellation requests are repeated.

## *Lesson credits and packages*

- [x] StudentPackage and CreditTransaction models exist.
- [~] Credit service supports ledger-based changes, balance reconciliation, actor validation and idempotency.
- [ ] Allow administrators to assign packages or grant approved free packages.
- [ ] Support the existing 5, 10 and 20 lesson packages.
- [ ] Track purchased credits.
- [ ] Track credits consumed.
- [ ] Display remaining credits.
- [ ] Deduct credits at the defined booking/status transition.
- [ ] Restore credits when applicable under the cancellation policy.
- [ ] Support manual credit adjustments with mandatory audit details.
- [ ] Keep an auditable credit transaction history.
- [ ] Prevent negative balances unless explicitly permitted by a documented business rule.
- [ ] Provide an administrative reconciliation view for package balances and their ledger transactions.

**Phase completion:** Students and administrators can manage the complete lesson lifecycle, and all credit changes are
recorded through the auditable ledger.

# *9. Phase 7: Package purchasing and payment integration*

The repository already contains substantial payment and package-purchase foundations. This phase completes the
customer-facing purchase flow and integrates actual payment providers.

## *Package catalogue and purchase flow*

- [x] Select PayPal as the initial hosted payment provider.
- [x] Select EUR as the initial payment currency.
- [x] Include PayPal, Paystack, PayFast, bank transfer and other/manual methods in the payment-provider model.
- [x] Add separate provider_order_reference and provider_reference fields to the Payment model.
- [x] Enforce provider-scoped uniqueness for external order and transaction references.
- [x] Add an Alembic migration for the provider order reference and its database constraints.
- [~] Generic payment-processing and webhook-persistence services exist; provider-specific adapters and routes remain to
  be implemented.
- [ ] Verify PayPal's current API, webhook-signature and reconciliation requirements before implementation.
- [ ] Implement PayPal checkout creation.
- [ ] Implement PayPal payment capture and status verification.
- [ ] Implement cryptographic webhook signature verification.
- [ ] Validate merchant/account identity, provider references, amount, currency and purchase association.
- [ ] Persist only verified webhook events.
- [ ] Handle duplicate webhook delivery idempotently.
- [ ] Handle delayed, out-of-order and conflicting webhook events.
- [ ] Implement payment reconciliation against PayPal.
- [ ] Handle provider outages, API rate limits and retryable errors.

## *Payment provider integration*

- [~] Payment models contain provider values for PayPal, Paystack, PayFast, bank transfer and other/manual methods.
- [~] Generic payment-processing and webhook-persistence services exist; provider-specific adapters and routes remain to
  be implemented.
- [ ] Select and document the initial payment provider(s).
- [ ] Verify the provider's current API, webhook-signature and reconciliation requirements before implementation.
- [ ] Implement provider-specific checkout creation.
- [ ] Implement provider-specific payment status verification.
- [ ] Implement cryptographic webhook signature verification using the original request body where required.
- [ ] Validate merchant/account identity, provider reference, amount, currency and purchase association.
- [ ] Persist only verified webhook events.
- [ ] Handle duplicate webhook delivery idempotently.
- [ ] Handle delayed, out-of-order and conflicting webhook events.
- [ ] Implement payment success processing.
- [ ] Implement payment failure and cancellation processing.
- [ ] Implement payment reconciliation against the provider.
- [ ] Handle provider outages, API rate limits and retryable errors.

## *Credit activation and refunds*

- [x] Credit ledger supports package purchase and refund transaction types.
- [x] Payment models include refund records and idempotency fields.
- [~] Payment success processing grants credits through the credit service after the caller has verified the provider
  event; complete and test the provider adapters and end-to-end flow.
- [ ] Ensure credits are granted exactly once after verified payment success.
- [ ] Ensure failed, pending or cancelled payments do not grant credits.
- [ ] Support full refunds.
- [ ] Support partial refunds where supported by the provider and business policy.
- [ ] Ensure package-credit reversals follow the refund policy and account for lessons already booked or consumed.
- [ ] Prevent refunds from creating inconsistent or negative package balances.
- [ ] Handle refunds that are pending, rejected or later confirmed by the provider.
- [ ] Provide an auditable manual process for approved offline payments and refunds.

## *Student and administrator payment interfaces*

- [ ] Display student payment history.
- [ ] Display package purchase status.
- [ ] Display provider references and payment dates where appropriate.
- [ ] Provide administrator payment search and filtering.
- [ ] Provide administrator refund controls with confirmation and audit logging.
- [ ] Display failed payments, unprocessed webhook events and reconciliation issues.

## *Payment tests*

- [ ] Test successful package purchase end to end.
- [ ] Test failed and cancelled payment attempts.
- [ ] Test duplicate checkout submissions and idempotency-key reuse.
- [ ] Test duplicate and out-of-order webhooks.
- [ ] Test invalid webhook signatures and payload tampering.
- [ ] Test incorrect amount, currency, merchant identity and provider reference.
- [ ] Test full and partial refunds.
- [ ] Test provider timeout and retry scenarios.
- [ ] Test that credits are never granted from an unverified browser redirect.
- [ ] Test that a payment or refund is not processed twice.

**Phase completion:** Students can purchase packages through the selected payment provider, and verified payment events
reliably activate or refund credits with an auditable history.

# *10. Phase 8: Service reviews*

Replace static testimonials with database-driven reviews. Reviews describe the student's overall experience with Tutor
Tim and the tutoring service; they are not reviews of individual lessons.

A student may submit one review only if they have completed at least one lesson or an administrator has explicitly
approved their review eligibility.

## *Review eligibility and submission*

- [x] Review model exists with student ownership, a one-review-per-student uniqueness constraint, rating, body and
  moderation fields.
- [x] ReviewEligibilityEvent model exists to record eligibility grants and revocations.
- [~] Database structures support review eligibility and audit history; eligibility service, administrator controls and
  submission routes remain to be implemented.
- [ ] Create a service-review submission page or form.
- [ ] Allow a student to submit a review only when at least one of these conditions is met:
    - The student has at least one lesson with a status of `COMPLETED`.
    - An administrator has explicitly granted the student permission to submit a review.
- [ ] Do not treat booked, cancelled or no-show lessons as proof that the student has completed a lesson.
- [ ] Provide administrators with a way to grant and revoke review-submission eligibility for students who have not
  completed a lesson.
- [ ] Record who granted or revoked manual eligibility, when the action occurred and an optional reason; retain the
  audit trail.
- [ ] Require an authorised administrator actor for manual eligibility actions; do not trust a client-supplied actor ID.
- [ ] Enforce eligibility on the server when a review is submitted. Hiding or disabling the review form in the frontend
  is not sufficient.
- [ ] Allow eligible students to submit an overall rating out of five.
- [ ] Allow students to write feedback about their overall tutoring experience.
- [ ] Associate each review with the student account that submitted it; do not associate reviews with individual lesson
  records.
- [ ] Prevent duplicate service reviews from the same student account.
- [ ] Decide whether students may edit or update their existing service review.
- [ ] Add submission and update timestamps.

## *Review moderation*

Review-submission eligibility and review moderation are separate decisions. Being eligible to submit a review does not
automatically make it publicly visible.

- [ ] Create administrator review-moderation page.
- [ ] Display pending reviews.
- [ ] Allow reviews to be approved.
- [ ] Allow reviews to be rejected.
- [ ] Allow approved reviews to be removed or unpublished.
- [ ] Record the moderator and moderation timestamp.
- [ ] Prevent unapproved reviews from appearing publicly.

## *Homepage integration*

- [ ] Retrieve approved reviews from the database.
- [ ] Display approved reviews dynamically.
- [ ] Calculate the average rating using approved reviews only.
- [ ] Display the number of approved reviews.
- [ ] Retain existing testimonials where possible.
- [ ] Migrate existing testimonials into the database if appropriate and permitted.

**Phase completion:** Students who have completed at least one lesson, or have received manual administrator approval,
can submit reviews of the overall tutoring service; the tutor separately controls which reviews appear publicly.

# *11. Phase 9: Email notifications and background processing*

Calendly currently handles some booking communication. Tutor Tim needs to replace that functionality. The repository
already contains notification, outbox and queue-worker foundations, but delivery providers, event handlers and
production worker operation remain to be completed.

## *Transactional notifications*

- [x] Notification model exists with status, scheduling, retry and idempotency fields.
- [x] OutboxEvent model and enqueue service exist.
- [x] Queue lease and worker foundations exist for notifications and outbox events.
- [ ] Select and configure a transactional email provider.
- [ ] Implement the email-delivery adapter.
- [ ] Implement notification template rendering.
- [ ] Send account verification emails.
- [ ] Send password-reset emails.
- [ ] Send booking confirmations.
- [ ] Send cancellation confirmations.
- [ ] Send rescheduling notifications.
- [ ] Notify the tutor of new bookings.
- [ ] Send lesson reminders.
- [ ] Send package-purchase and payment-status notifications.
- [ ] Notify students of relevant booking or account changes.
- [ ] Handle failed email delivery.
- [ ] Avoid duplicate notifications through idempotency keys.
- [ ] Respect notification preferences and applicable privacy requirements.

## *Background workers and operations*

- [~] Queue worker and lease-management foundations exist.
- [ ] Implement and document production worker entry points.
- [ ] Register handlers for all required outbox event types.
- [ ] Register verified payment-webhook event handlers.
- [ ] Configure scheduled jobs for lesson reminders and periodic reconciliation.
- [ ] Configure a process supervisor or managed worker service.
- [ ] Implement graceful worker shutdown.
- [ ] Configure retry delays and maximum-attempt policies.
- [ ] Monitor and alert on dead-lettered events and expired leases.
- [ ] Ensure multiple workers can safely process jobs concurrently.
- [ ] Ensure queue processing is observable through structured logs and operational metrics.
- [ ] Document how to replay or manually recover failed jobs safely.

**Phase completion:** Required notifications are delivered reliably, background jobs run under production supervision,
and failed work can be diagnosed and recovered.

# *12. Phase 10: Security, testing and deployment*

## *Security*

- [ ] Review authentication and authorisation.
- [ ] Protect administrator functionality with server-side role checks.
- [ ] Validate all booking, package, payment and review requests server-side.
- [ ] Enable and test CSRF protection for browser form submissions and state-changing requests.
- [ ] Use parameterised SQL/SQLAlchemy queries and review any raw SQL.
- [ ] Apply appropriate global and endpoint-specific rate limits.
- [ ] Secure Google OAuth credentials and refresh tokens.
- [ ] Secure payment-provider secrets and webhook verification.
- [ ] Secure session cookies using appropriate `Secure`, `HttpOnly` and `SameSite` settings.
- [ ] Set appropriate session lifetime and renewal rules.
- [ ] Prevent session fixation by rotating session identifiers after authentication and privilege changes.
- [ ] Avoid exposing personal student information or private calendar details.
- [ ] Avoid logging passwords, tokens, full payment details or sensitive personal information.
- [ ] Implement appropriate data retention, deletion and anonymisation policies.
- [ ] Review POPIA requirements for handling personal information in South Africa.
- [ ] Review backup access, encryption and restoration procedures.
- [ ] Conduct dependency and configuration security reviews before production deployment.

## *Booking tests*

- [ ] Test booking an available slot.
- [ ] Test booking an unavailable slot.
- [ ] Test simultaneous booking attempts from separate database sessions.
- [ ] Test booking different lesson durations and slot intervals.
- [ ] Test buffers and minimum-notice rules.
- [ ] Test maximum advance booking limits.
- [ ] Test cancellation and refund eligibility.
- [ ] Test rescheduling.
- [ ] Test manual Google Calendar changes.
- [ ] Test Google API outages and recovery.
- [ ] Test expired and revoked OAuth tokens.
- [ ] Test timezone differences.
- [ ] Test daylight-saving transitions.
- [ ] Test month boundaries and year boundaries.
- [ ] Test database booking success when calendar synchronisation is temporarily unavailable.

## *General tests*

- [ ] Test student registration, verification and account activation.
- [ ] Test login, logout and session expiration.
- [ ] Test password reset and token single-use behaviour.
- [ ] Test administrator permissions and direct-request access attempts.
- [ ] Test lesson credit calculations and ledger reconciliation.
- [ ] Test package purchasing and payment processing.
- [ ] Test duplicate payment webhook delivery and provider verification.
- [ ] Test payment refunds and credit reversals.
- [ ] Test review eligibility when a student has at least one completed lesson.
- [ ] Test that booked, cancelled and no-show lessons alone do not grant review eligibility.
- [ ] Test manual administrator approval and revocation of review eligibility, including audit records.
- [ ] Test that ineligible students cannot submit reviews through direct server requests.
- [ ] Test review moderation independently of review-submission eligibility.
- [ ] Test email delivery and duplicate-notification prevention.
- [ ] Test background-job retries, expired leases and dead-letter handling.
- [ ] Test mobile layouts and accessibility of key workflows.
- [ ] Test production database migrations independently of `db.create_all()`.
- [ ] Test backups and recovery.

## *Test-environment requirements*

- [x] Configure tests to require the TEST_DATABASE_URI environment variable.
- [x] Ensure the test database name ends in `_test` to reduce the risk of running tests against development or
  production databases.
- [x] Use PostgreSQL for tests that depend on PostgreSQL-specific constraints and locking behaviour.
- [x] Keep the test database separate from the migration-verification database.
- [x] Retain database schema creation and cleanup through test fixtures using `db.create_all()` and `db.drop_all()`.
- [x] Create a dedicated migration-verification database in GitHub Actions.
- [x] Execute `flask db upgrade` against a fresh PostgreSQL database in CI.
- [x] Execute `flask db current` to verify the current migration revision.
- [x] Execute `flask db check` to detect schema differences after migration.
- [x] Configure automated GitHub Actions testing on pushes, pull requests and manual workflow dispatches.
- [x] Run the full automated test suite against PostgreSQL in GitHub Actions.
- [x] Record a baseline of 211 passing tests and 92% statement coverage on Python 3.14.3.
- [x] Pin the CI runner to Ubuntu 24.04 to support the selected Python version.
- [x] Install the PostgreSQL and Python dependencies required by the CI workflow.
- [~] Test migration detection for changed CHECK expressions while preserving existing constraint names.
- [~] Add dedicated tests for schema changes not automatically detected by the configured Alembic plugins.
- [ ] Add migration downgrade and rollback verification.
- [ ] Add integration tests for complete student journeys, including registration, purchase, booking, cancellation and
  review submission.
- [ ] Ensure tests never point at development or production databases.

## *Continuous integration*

- [x] Create `.github/workflows/tests.yml`.
- [x] Run CI on pushes and pull requests.
- [x] Support manual workflow dispatch.
- [x] Use Ubuntu 24.04 and Python 3.14.3.
- [x] Start PostgreSQL 16 as a GitHub Actions service.
- [x] Create separate databases for automated testing and migration verification.
- [x] Verify database migrations independently of the test suite.
- [x] Execute pytest with coverage reporting.
- [x] Verify that migrations produce no outstanding schema differences.
- [ ] Add automated migration downgrade verification.
- [ ] Add dedicated CHECK-expression change-detection regression tests.
- [ ] Consider adding branch-coverage reporting and thresholds after establishing a baseline.

## *Deployment*

- [ ] Configure production environment variables and secret management.
- [ ] Configure production PostgreSQL database.
- [ ] Confirm required PostgreSQL extensions and database permissions.
- [ ] Configure HTTPS.
- [ ] Configure production OAuth redirect URLs.
- [ ] Configure payment-provider production credentials and webhook URLs.
- [ ] Configure transactional email delivery and sender-domain authentication.
- [ ] Configure production background workers and scheduled jobs.
- [ ] Configure structured logging and error monitoring.
- [ ] Configure automated database backups.
- [ ] Test database restoration from backup.
- [ ] Configure monitoring for worker queues, payment webhooks and Google Calendar synchronisation.
- [ ] Deploy the new features.
- [ ] Monitor the system after deployment.
- [ ] Document rollback and incident-recovery procedures.

**Phase completion:** The application has passed its security and integration tests, can be deployed repeatably, and has
operational monitoring, backups and recovery procedures.

# *13. Phase 11: Retire Calendly*

Only do this once the replacement system is fully operational.

- [ ] Verify all existing Calendly appointments.
- [ ] Import or reconcile future appointments with the Tutor Tim database.
- [ ] Ensure existing appointments appear in Google Calendar.
- [ ] Verify that existing bookings block availability.
- [ ] Test the new booking process from start to finish.
- [ ] Test purchase, cancellation and rescheduling workflows.
- [ ] Confirm student and tutor notifications are functioning.
- [ ] Remove Calendly embedding from the homepage.
- [ ] Remove unnecessary Calendly-related code.
- [ ] Remove Calendly configuration and environment variables.
- [ ] Cancel the Calendly subscription when appropriate.
- [ ] Monitor booking activity closely after the transition.

**Final completion:** Tutor Tim operates its own booking and student-management platform without relying on Calendly.

---

# *14. Technical decisions and considerations*

Use this section to record decisions so future development remains consistent.

| Topic                  | Current decision / recommendation                                                                                               |
|------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| Backend                | Retain Flask.                                                                                                                   |
| Database ORM           | Retain SQLAlchemy.                                                                                                              |
| Migrations             | Retain Flask-Migrate / Alembic.                                                                                                 |
| Production database    | Use PostgreSQL; the schema relies on PostgreSQL-specific exclusion constraints and row-locking behaviour.                       |
| Frontend               | Retain existing server-rendered HTML, CSS and JavaScript initially.                                                             |
| Authentication         | Implement Flask-compatible, secure session authentication and server-side role checks.                                          |
| Password storage       | Store only secure password hashes; never plaintext or reversible passwords.                                                     |
| Calendar provider      | Google Calendar API.                                                                                                            |
| Calendar availability  | Google FreeBusy API plus database bookings and configured availability.                                                         |
| Booking authority      | Tutor Tim database is the authoritative record of Tutor Tim bookings.                                                           |
| Booking logic          | Managed by Tutor Tim, not delegated to Google Calendar or the frontend.                                                         |
| Calendar interface     | Custom frontend calendar.                                                                                                       |
| Student accounts       | Required.                                                                                                                       |
| Administrator accounts | Required; administrator provisioning must not be publicly self-service.                                                         |
| Packages and credits   | StudentPackage records plus an auditable CreditTransaction ledger.                                                              |
| Payments | PayPal is the initial hosted payment provider, with EUR as the initial payment currency. Other providers may be added through provider-specific adapters. |
| Payment identifiers | Store provider order/session references separately from provider transaction/capture references. Enforce uniqueness within each provider. |
| Database migrations | Use Flask-Migrate/Alembic with named CHECK-constraint detection and PostgreSQL-specific autogeneration plugins. Review generated migrations before applying them. |
| Automated testing | Use PostgreSQL for integration tests and a separate disposable PostgreSQL database for migration verification. |
| Continuous integration | Use GitHub Actions with PostgreSQL 16, Ubuntu 24.04 and Python 3.14.3. |
| Payment crediting      | Grant or reverse credits only through verified, idempotent server-side payment/refund workflows.                                |
| Reviews                | Service-level, one per student, eligible after a completed lesson or explicit administrator approval, and separately moderated. |
| Notifications          | Persist notifications and outbox events; deliver through recoverable background workers.                                        |
| Time storage           | UTC timestamps, with explicit IANA timezone handling for tutor and student display.                                             |
| Documentation          | Markdown in the repository.                                                                                                     |

## *Important architectural rules*

1. The database must be the authoritative record of Tutor Tim bookings and lesson credits.
2. Google Calendar must not be treated as the only source of booking information.
3. All booking operations must be validated server-side.
4. Booking confirmation must account for simultaneous requests and enforce conflicts at the database level.
5. Calendar synchronisation failures must be recoverable and must not silently erase valid database bookings.
6. Students must never be able to see another student's private information.
7. Lesson credits must have an auditable transaction history; balance changes must go through the credit service.
8. Payment success must be established by verified provider data, not by a browser redirect.
9. Payment webhooks, credit changes and notifications must be idempotent.
10. External API calls and email delivery should not be performed inside long-running database transactions.
11. Use a transactional outbox or equivalent durable mechanism for external side effects that must be retried.
12. All services that lock multiple records must follow a documented lock order to reduce deadlocks.
13. Use PostgreSQL for production and for tests that depend on PostgreSQL-specific constraints or locking semantics.
14. Store timestamps in UTC; use explicit IANA timezones for availability rules and user-facing display.
15. Features should be implemented in small, independently testable stages.
16. Do not mark a feature complete solely because its database model or service function exists; verify the full
    workflow and tests.

# *15. Decision log*

Record significant decisions here so future development does not become inconsistent.

| Date       | Decision                                                                                                      | Reason                                                                                                                                              |
|------------|---------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|
| 1 Dec 2026 | Use Markdown for project documentation.                                                                       | Easy to maintain in GitHub.                                                                                                                         |
| 1 Dec 2026 | Retain Flask and SQLAlchemy.                                                                                  | Existing application foundation.                                                                                                                    |
| 1 Dec 2026 | Investigate Google Calendar as Calendly replacement.                                                          | Greater control over booking functionality.                                                                                                         |
| 1 Dec 2026 | Build student accounts and database-driven reviews.                                                           | Centralise student management.                                                                                                                      |
| 2 Dec 2026 | Make reviews service-level rather than lesson-specific.                                                       | Collect feedback on the overall tutoring experience and associate each review with a student account.                                               |
| 2 Dec 2026 | Restrict review submission to students with at least one completed lesson or explicit administrator approval. | Ensure reviews come from people with a genuine tutoring-service connection while allowing administrator-approved exceptions.                        |
| 6 Dec 2026 | Use a transactional outbox and recoverable workers for external side effects.                                 | The repository already contains outbox and queue-worker foundations; this avoids making external API availability part of the database transaction. |
| 6 Dec 2026 | Add a dedicated package-purchasing and payment-integration phase.                                             | Payment and credit-processing foundations now exist and require a complete provider-to-student workflow.                                            |
| 6 Dec 2026 | Treat provider-verified payment events, not browser redirects, as the basis for activating purchased credits. | Prevent forged or premature credit grants and make payment processing auditable.                                                                    |
| 6 Dec 2026 | Use PayPal as the initial hosted payment provider. | Establish the initial payment integration target while retaining the ability to add other providers later. |
| 6 Dec 2026 | Use EUR as the initial payment currency. | Establish a consistent currency for initial package pricing and checkout. |
| 6 Dec 2026 | Store provider order references separately from provider transaction references. | Providers may expose different identifiers for checkout orders and actual financial transactions. |
| 6 Dec 2026 | Enforce uniqueness of external payment references within each provider. | Different providers can legitimately issue identical reference strings. |
| 6 Dec 2026 | Use Alembic autogeneration plugins for named CHECK-constraint detection and PostgreSQL-specific schema comparisons. | Improve automatic detection of schema changes that native Alembic does not fully detect. |
| 6 Dec 2026 | Verify migrations against a fresh PostgreSQL database in GitHub Actions, separately from the automated test database. | Ensure the real migration chain works independently of SQLAlchemy test-schema creation. |

Add new decisions below. Distinguish confirmed decisions from proposals that still need approval.

# *16. Progress tracking*

The statuses below reflect repository structure, implementation evidence and the latest successful CI run on 6 December 2026. The current automated test baseline is 211 passing tests with 92% statement coverage. These results do not indicate that the complete application is production-ready.

| Phase                                         | Status        | Current assessment                                                                                                                                 |
|-----------------------------------------------|---------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Existing infrastructure                       | [x] Inspected | Core Flask application, templates, helpers and extensions exist.                                                                                   |
| Database and application foundations          | [~]           | 	Initial and subsequent migrations apply successfully to a fresh PostgreSQL database in CI; flask db check reports no outstanding changes. Further rollback and PostgreSQL-specific comparator testing remains.|
| Student accounts and authentication           | [~]           | User roles, password-hash storage and token model exist; complete authentication workflows and routes remain.                                      |
| Administrator dashboard                       | [~]           | Role and audit-log foundations exist; administrative routes and interfaces remain.                                                                 |
| Google Calendar integration                   | [~]           | Calendar connection model exists; OAuth and Google API adapters remain.                                                                            |
| Availability and scheduling                   | [~]           | Availability models and booking conflict helpers exist; availability calculation, UI and complete booking flow remain.                             |
| Student lesson management                     | [~]           | Lesson/history models and credit services exist; student-facing lifecycle workflows remain.                                                        |
| Package purchasing and payments               | [~]           | PayPal and EUR selected. Payment references, constraints and migrations implemented. Provider integration and end-to-end purchasing remain.                         |
| Student reviews                               | [~]           | Review and eligibility models exist; eligibility enforcement, moderation routes and homepage integration remain.                                   |
| Email notifications and background processing | [~]           | Notification/outbox models and worker foundations exist; delivery adapters, handlers and production worker configuration remain.                   |
| Security, testing and deployment              | [~]           | GitHub Actions successfully verifies migrations and executes 211 PostgreSQL tests with 92% statement coverage. Security review, additional integration tests and production deployment remain.|
| Calendly removal                              | [ ]           | Wait until the replacement booking system is fully operational.                                                                                    |

**Development principle:** Update this document as work progresses. Mark tasks complete only after implementation and
appropriate testing. Add new tasks whenever additional requirements are discovered. This document is the central
reference for the development of the Tutor Tim platform.
