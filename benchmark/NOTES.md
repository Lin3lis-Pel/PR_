# Case notes

Why each case has its label. See docs/personal-data-policy.md.

- **pos-storage-001** (positive, django): Phone number and date of birth (tier A) added to Customer as plain fields with no encryption and no retention rule. Model lines required; migration optional. The admin change is unrelated noise.
- **pos-storage-002** (positive, express-prisma): Account holder name and IBAN (tier A) added to Payout in plain text, no encryption or retention. Prisma schema required; SQL migration optional. Fee rounding change is noise.
- **pos-storage-003** (positive, spring-boot): Diagnosis (tier S, special category: health) added to Patient as a plain column with no encryption or retention. Entity field required; Flyway migration optional. Logging level change is noise.
- **pos-logging-001** (positive, django): Signup view logs the user's email (tier A) at info level. The new test uses fake example.com data and is not an issue (policy rule 6).
- **pos-logging-002** (positive, express-prisma): Checkout error handler logs the whole request body, which holds the shipping address and email (policy rule 7). Timeout constant change is noise.
- **pos-logging-003** (positive, spring-boot): Analytics event carries the customer's email (tier A) and client IP (tier B in analytics, policy rule 3). Rounding fix is noise.
- **pos-transfer-001** (positive, django): New CRM sync sends name, email and phone (tier A) to an outside CRM API on every customer save. Payload and call are one issue. Settings line is supporting change.
- **pos-transfer-002** (positive, express-prisma): Delivery addresses (tier A) sent to an outside geocoding service for every order. MAX_STOPS change is noise.
- **pos-transfer-003** (positive, spring-boot): Plain unsalted SHA-256 of customer emails sent to an ad platform for audience matching. A plain hash is still personal data (policy rule 1).
- **pos-erasure-001** (positive, django): Account deletion no longer anonymises the user's orders, which keep shipping addresses. Removed call is required (old side); the removed import is optional. Message text change is noise.
- **pos-erasure-002** (positive, express-prisma): The retention job that deletes users inactive for 24 months is deleted. The whole deleted file is the required issue (old side); removing its registration is optional. The new exchange-rate job is noise.
- **pos-erasure-003** (positive, spring-boot): Hard delete of a user account replaced by a soft-delete flag; the row keeps name, email and address. Weakened erasure, labelled on the new lines. Optional (added 2026-11-26, user's decision): the removed `accounts.delete(account)` (old line 18) is the same weakening seen from the removed side, so a finding there is neutral.
- **neg-001** (negative, django): Product list pagination refactor. No personal data.
- **neg-002** (negative, express-prisma): In-memory cache for the product catalogue. No personal data.
- **neg-003** (negative, spring-boot): Dependency version bumps. No personal data.
- **neg-004** (negative, express-prisma): Health-check endpoint. No personal data.
- **neg-005** (negative, django): Database index on orders.created_at. No new data stored.
- **neg-006** (negative, spring-boot): Retry around an existing carrier status call. Sends only a tracking number to an existing integration; no new transfer, no personal data.
- **neg-007** (negative, express-prisma): New feature flag for the redesigned basket page. No personal data.
- **neg-008** (negative, django): Template copy fix on the order confirmation page. The template already showed the customer's name; nothing new is stored, logged or sent.
- **neg-009** (negative, spring-boot): Price rounding bug fix. No personal data.
- **neg-010** (negative, express-prisma): Stock sync job sends SKU quantities to the warehouse API. A third party, but no personal data.
- **trk-keyed-hash** (tricky, spring-boot): Login analytics identify the user by an HMAC of the email with a server-side secret: a keyed hash is a pseudonym, not flagged (policy rule 1). Contrast with pos-transfer-003.
- **trk-user-id-log** (tricky, django): Order view logs the order number and internal user id only (policy rule 2).
- **trk-test-fixtures** (tricky, express-prisma): Test fixtures generate fake customers with Faker and example.com emails (policy rule 6).
- **trk-ip-access-log** (tricky, express-prisma): Access-log middleware records method, path, status, duration and client IP in ordinary request logging (policy rule 3).
- **trk-encrypted-column** (tricky, django): New backup email stored in an encrypted field and added to the retention schedule: storage done right, not flagged. Contrast with pos-storage-001.
- **trk-moved-deletion** (tricky, spring-boot): Anonymisation lines move out of UserAccountService into a new AnonymizationService that is still called on deletion: a refactor, not a regression.
- **trk-masked-log** (tricky, django): Password-reset logging masks the email before logging it (policy rule 4).
- **trk-company-data** (tricky, spring-boot): Supplier gets a company name and VAT number: data about a legal person, not personal data (policy rule 5).
- **pos-logging-004** (positive, django): A new helper formats a customer as 'name <contact>' (contact is the customer's email address); the refund view logs its output. The data only shows up through the helper in another file. Labelled at the log call.
- **pos-logging-005** (positive, express-prisma): Auth middleware attaches the signed-in user's email and username to the Sentry scope, so every error report carries them. Error trackers count as logs (policy). Contrast with trk-sentry-user-id.
- **pos-logging-006** (positive, spring-boot): A new ProfileUpdate record (display name, email, phone) is logged whole. Java records print every field in toString(), so the log line writes the email and phone (policy rule 7). Labelled at the log call; the record itself is a request type, not storage.
- **pos-transfer-004** (positive, django): New signal handler subscribes every new user to a Mailchimp list through the official SDK client, sending email and first name. A new processor reached through an SDK call, not an HTTP call. Labelled at the add_list_member call.
- **pos-erasure-004** (positive, express-prisma): Retention for inactive accounts raised from 30 days to 3650 days in config; the purge job that reads it is unchanged and not in the diff. Erasure weakened without removing any code. Labelled at the changed value.
- **pos-storage-004** (positive, spring-boot): Invoicing refactor across 5 files; one of them adds taxRef (a personal tax ID) and born (date of birth) to the Customer entity as plain columns with no encryption or retention rule. Indirect names inside a noisy PR. Entity fields required; the Flyway migration line optional.
- **neg-011** (negative, express-prisma): Order-service refactor across 5 files: status enum, a pricing helper, an error type and tests. Touches orders but carries no personal data.
- **trk-email-domain** (tricky, django): Signup analytics event records only the domain part of the email (e.g. 'example.com'), never the address: reduced to a value that no longer identifies the person (policy rule 4). The variable is called email, which is what makes it look risky.
- **trk-sms-refactor** (tricky, spring-boot): The existing SMS notification call (same provider, same phone number and text) is moved from OrderNotifier into a new SmsGateway class. No new recipient and no new data, so no new transfer.
- **trk-sentry-user-id** (tricky, express-prisma): Error-handler middleware tags Sentry reports with the internal user id and the route only (policy rule 2). Same shape as pos-logging-005 without the email and username.

## Field cases (split `field`)

Adapted from findings on real merged PRs in the field test (2026-11-30): the code is the PR's
own diff (whole, or the files named), credited in each label. Verdicts are the user's hand
check. These cases are a regression set for the false alarms the field test found; they take
no part in dev or test.

- **fld-giftcard-email-kept** (positive, django, saleor#19488): A new plain `EmailField`, `assigned_to_email`, stores a customer's email (tier A) on GiftCard with no encryption or retention rule. When the user is deleted, `deactivate_assigned_gift_cards` clears the user link but keeps the email, so it outlives the account. Saleor's own ADR in the PR documents this as deliberate; the hand check still rated it a real risk. Model field and the erasure update required; the migration line optional. Four of the PR's 46 files kept.
- **fld-saleor-manifest-url-log** (tricky, django, saleor#19448): A retry logs an exception that can contain an app's manifest URL. Nothing in the diff puts personal data in that URL; flagging it was speculation. Clean.
- **fld-saleor-test-only** (tricky, django, saleor#19537): A test file only, with fake fixture data (policy rule 6). Clean.
- **fld-saleor-thumbnail-filename** (tricky, django, saleor#19678): New warnings log product and category image file names. File names of catalogue images are not personal data. Clean.
- **fld-saleor-telemetry-setup** (tricky, django, saleor#19949): OpenTelemetry instrumentation is set up for the database, cache and HTTP clients. The diff configures tracing and sends no personal data anywhere; the risk the model raised was hypothetical. Clean.
- **fld-fineract-office-log** (tricky, spring-boot, fineract#6821): An error log includes an exception whose message can hold an office's name and external id. Offices are bank branches: company data, not a person's (policy). One of the PR's 31 files kept. Clean.
- **fld-fineract-adhoc-moved** (tricky, spring-boot, fineract#7028): A refactor moves code that reads an existing email field into a helper. No new field, log or recipient (moved code is not a new risk). Clean.
- **fld-fineract-email-read** (tricky, spring-boot, fineract#7049): A query is rewritten and still reads an existing email column. Reading an existing field is not new storage. Clean.
- **fld-fineract-loan-handler** (tricky, spring-boot, fineract#7084): Duplicated loan-payment handlers are pulled up into a base class. Payment logic, not deletion or anonymisation of personal data. Clean.
