# DL-KK-LED-002 — Ledger System Description & MVP Readiness Assessment

**Project:** Dmitry Lab Home Operating System  
**Architecture:** VER-004 — Knowledge Kernel Architecture  
**Domain:** Ledger  
**Version:** 0.1  
**Document status:** Engineering Baseline — Draft  
**Architecture baseline:** PostgreSQL Central Kernel  
**Prepared by:** Dmitry Lab  
**Technical assessment basis:** Database extraction and function review, 3 December 2026  
**Target Home OS completion:** 31 May 2027, 24:00 (Asia/Almaty, Kazakhstan)

---

## 1. Purpose and Scope

### 1.1. Purpose

This document describes the current implementation of the Dmitry Lab Ledger domain, its database architecture, operational workflows, integrity mechanisms, known limitations, and the engineering changes required to prepare it for integration into the Dmitry Lab Home Operating System.

The document has two objectives:

1. Establish an implementation-level description of the existing Ledger system.
2. Define a practical stabilization and development path toward an MVP compatible with the VER-004 Knowledge Kernel Architecture.

This document complements:

- **DL-KK-LED-001 — Ledger Domain Model & BFO Alignment**, which defines the conceptual model and preliminary semantic alignment.
- **VER-004 — Knowledge Kernel Architecture**, which defines the wider Home OS project and its architectural requirements.

It does not replace the conceptual model, prescribe a complete formal ontology, or claim that the current implementation already satisfies all future Home OS requirements.

### 1.2. Scope

The assessment covers the following implementation areas:

- Transaction registration and staging.
- Transaction review and posting.
- Transaction sequence assignment.
- Ledger reconstruction.
- Account balance reconstruction.
- Snapshot registration.
- Account and system verification.
- Data protection and historical integrity.
- Correction procedures.
- Backup procedures.
- Secondary reporting and legacy mechanisms.
- Requirements for integration into Knowledge Kernel.

The assessment is based on the inspected SQL definitions and database metadata available on 3 December 2026.

Where implementation details have not been inspected or verified, they are explicitly identified as unresolved.

---

## 2. System Overview

### 2.1. Domain Responsibility

Ledger is the financial accounting domain of Dmitry Lab.

Its responsibility is to record, reconstruct, and verify financial changes associated with household and operational activity.

Ledger maintains information about:

- Financial transactions.
- Accounts.
- Transaction types and categories.
- Monetary amounts and currencies.
- Responsible parties and counterparties.
- Activity directions and contextual references.
- Operational and registration dates.
- Account balance history.
- Historical balance snapshots.
- Verification results.

Ledger represents the financial dimension of activity. It does not attempt to model the complete operational reality of other domains.

For example, a purchase of textile material may be represented by:

1. A real-world purchasing activity.
2. The acquisition of a physical material.
3. A financial balance change.
4. A Ledger transaction record describing that financial change.

These are related but distinct concepts.

### 2.2. Architectural Position

Ledger is an independently defined domain within the wider Dmitry Lab information architecture.

Its internal terminology, business rules, data structures, and calculations remain domain-specific.

The intended Home OS architecture does not require other domains to adopt Ledger's internal model.

Instead, domain integration is expected to use common identity, relationship, provenance, and semantic mapping mechanisms provided by the Knowledge Kernel.

The preliminary BFO alignment is defined separately in DL-KK-LED-001.

### 2.3. Current Implementation Characteristics

The current implementation has the following characteristics:

| Area | Current implementation |
|---|---|
| Database | PostgreSQL |
| Domain schemas | `public`, `audit`, `dicts`, `reports`, `archive` |
| Transaction identity | UUID |
| Transaction sequence | Integer `code` |
| Registration workflow | Staging and posting |
| Balance reconstruction | SQL window functions |
| Historical balance control | Snapshot register |
| Verification | Account state report and verification log |
| Data protection | Database triggers and restricted operations |
| Backup | SQL procedure creating archive table copies |
| Application interface | Not fully specified by the inspected database extraction |
| Cross-domain integration | Conceptual direction defined; implementation contract remains to be specified |

The current system is a functioning financial register with a set of derived calculations and verification procedures. It should not yet be treated as a finalized, independently recoverable accounting platform.

---

## 3. Data Architecture

### 3.1. Main Data Structures

The current implementation uses several principal tables.

#### `public.transactions`

The principal registered transaction table.

Important attributes include:

- `id` — UUID transaction identity.
- `code` — integer Ledger sequence.
- `parent_id` — potential relationship to another transaction; semantics remain unresolved.
- `transaction_name` — transaction description.
- `amount` — monetary amount.
- `currency_id` — currency reference.
- `operation_date` and `operation_time` — operational date and time.
- `registration_date` — registration date.
- `type_id` — transaction type.
- `entity_id` — activity direction or contextual reference.
- `category_id` — transaction category.
- `responsible_id` — responsible party.
- `contragent_from_id` and `contragent_to_id` — counterparties.
- `account_id` — affected account.
- `source_extraction_id` — source extraction reference.
- `tx_hash` — transaction hash field.
- `created_at` — record creation timestamp.
- `status_id` — transaction lifecycle status.

The table distinguishes transaction identity from its sequential position.

The UUID identifies the record. The integer code provides the current ordering axis used by the Ledger reconstruction logic.

#### `audit.staging_transactions`

The staging table contains imported or prepared transaction records before posting.

It includes transaction attributes and workflow fields such as:

- `id`;
- `source_extraction_id`;
- `status_id`;
- `created_at`;
- `transaction_name`;
- `entity_id`;
- `registration_date`;
- `operation_date`;
- `category_id`;
- `responsible_id`;
- counterparty references;
- `account_id`;
- `type_id`;
- `amount`;
- `currency_id`;
- `operation_time`;
- `code`.

The staging table is the preparation area for transaction registration.

The inspected workflow assigns codes to staging records before they are posted to `public.transactions`.

No active trigger on `audit.staging_transactions` was present in the inspected trigger inventory. This does not establish that the table has no application-level controls or other constraints.

#### `public.ledger`

A derived financial register reconstructed from `public.transactions`.

Important attributes:

- `transaction_id` — transaction sequence code.
- `transaction_uuid` — original transaction UUID.
- `name`;
- `operation_date`;
- `category_id`;
- `amount`;
- `type_id`;
- counterparty references;
- `account_id`;
- `acc_balance`;
- `system_balance`;
- `prev_acc_tr_id`;
- `prev_acc_tr_balance`;
- `check_sum`.

The primary key is `transaction_id`.

The table contains calculated balances and references to preceding account transactions.

It is not the primary source of transaction identity or transaction lifecycle status. It is a materialized representation of the financial history derived from `public.transactions`.

#### `public.acc_balance_snapshot_register`

Stores historical balance control points.

Important attributes:

- `code` — snapshot sequence number.
- `account_id` — account reference.
- `tr_id` — Ledger sequence position represented by the snapshot.
- `balance` — recorded balance.
- `registration_date`;
- `created_at`;
- `id` — UUID.

The table permits insertion but has a trigger preventing ordinary `UPDATE` and `DELETE` operations.

#### `reports.account_state_report`

Contains the latest calculated account state and snapshot comparison.

Important attributes:

- `account_id`;
- `account_name`;
- `entity`;
- `balance`;
- `account_balance_status`;
- `last_updated`;
- `account_state`;
- `snapshot_tr_id`;
- `acc_last_tr_id`;
- `acc_balance_snapshot_balance`.

The table has a primary key on `account_id`.

#### `reports.system_verification_log`

Stores successful system verification results.

Important attributes:

- verification timestamp;
- verification status;
- number of processed accounts;
- number of verified accounts;
- total verified balance;
- verified account identifiers;
- last transaction UUID;
- verification hash.

The verification hash has a unique constraint.

The inspected implementation records successful complete verification results. It does not create an equivalent persistent record for every failed verification attempt.

### 3.2. Dictionary Structures

The inspected dictionary structures include:

- `dicts.accounts`;
- `dicts.dict_categories`;
- `dicts.dict_statuses`;
- `dicts.dict_types`;
- `dicts.contragents`;
- `dicts.entities`;
- `dicts.responsibles`;
- currency dictionary references.

The dictionaries provide domain classifications and references used by transaction registration and financial calculations.

The `dicts.accounts` table has a UUID primary key and a unique `code`. The inspected constraints do not establish uniqueness of its `account_id` field.

This is important because several reporting and verification functions join records using `account_id`, rather than the account UUID.

For a stable domain model, account identity must be unambiguous.

---

## 4. Transaction Registration and Posting

### 4.1. Registration Workflow

The inspected implementation follows a staging-based workflow:

1. Imported or prepared data enters `audit.staging_transactions`.
2. A transaction receives a lifecycle status.
3. The system assigns a provisional Ledger sequence code.
4. Transactions are reviewed.
5. Reviewed records are posted to `public.transactions`.
6. The derived Ledger can subsequently be reconstructed from the registered transactions.

The workflow separates preparation from the registered transaction history.

### 4.2. Transaction Lifecycle

The current status vocabulary includes:

| Status | Preliminary meaning |
|---|---|
| `IMPORTED` | Imported transaction awaiting further processing |
| `IMPORT_ERROR` | Import or processing error |
| `NEED_REVIEW` | Requires review |
| `REVIEWED` | Marked as reviewed |
| `POSTED` | Posted into the registered transaction table |

These statuses describe transaction workflow.

They are not equivalent to account balance verification statuses.

### 4.3. Sequence Assignment

`audit.assign_transaction_codes()` assigns sequential codes to staging transactions.

The function:

- Determines a starting code from the staging table, falling back to the maximum code in `public.transactions` when the staging maximum is null or zero.
- Checks that unassigned staging records have an operational date and time.
- Orders records by:
  1. `operation_date`;
  2. `operation_time`;
  3. `created_at`;
  4. `id`.
- Assigns incrementing integer codes.

The code is the canonical ordering axis used by the current balance reconstruction process.

It must not be interpreted as proof of the chronological order of the underlying real-world activities.

**Known limitations:**

- The starting value is not calculated from the combined maximum of staging and registered transactions.
- Concurrent executions may allocate conflicting codes unless protected by external serialization or an appropriate database constraint.
- The inspected definitions do not establish a complete global uniqueness and concurrency contract.
- Code assignment is provisional while a transaction remains in staging.

### 4.4. Review and Posting

`audit.mass_review_transactions()` changes eligible staging records to `REVIEWED`.

The inspected implementation updates all staging records not already marked `REVIEWED` or `POSTED`.

It does not perform comprehensive financial or semantic validation of each transaction.

It also does not record an individual reviewer identity or a separate approval event for each record.

`audit.post_reviewed_transactions()` transfers reviewed staging records into `public.transactions`.

The function:

- Inserts records with their existing UUID.
- Transfers the assigned code, using zero when the staging code is null.
- Sets `parent_id` and `tx_hash` to null.
- Fills missing registration dates and creation timestamps with current values.
- Assigns `POSTED` when the corresponding status is available.
- Updates staging records to `POSTED` when their UUID is present in the registered table.

The function has important operational limitations:

- A missing staging code can become code `0`.
- A missing `POSTED` status definition may leave the target record in `REVIEWED`.
- The insertion does not use an explicit `ON CONFLICT` strategy.
- Staging fields that are nullable may violate non-null constraints in the target table.
- The exception handler attempts to mark reviewed staging records as `IMPORT_ERROR`, but the effect of that update depends on the surrounding transaction and exception boundary.

The posting procedure requires stronger validation and explicit idempotency before it can be treated as a reliable integration interface.

### 4.5. Retrieval of Unposted Transactions

`audit.get_unposted_transactions()` retrieves staging records that are not recognized as posted.

The inspected filter is broader than a simple `NEED_REVIEW` filter: it includes statuses other than `POSTED`.

This is useful for retrieving pending records, but the exact meaning of the result should be documented as “not posted” rather than “requires review”.

The implementation also relies on dictionary joins. Missing dictionary references may affect which rows are returned.

---

## 5. Ledger Reconstruction

### 5.1. Reconstruction Principle

The principal calculation is based on the transaction sequence.

For account \(a\), the balance is reconstructed as:

\[
B_a(i+1)=B_a(i)+A(i)\times E(T_i)
\]

Where:

- \(B_a(i)\) is the previous account balance;
- \(A(i)\) is the transaction amount;
- \(E(T_i)\) is the AccountEffect coefficient associated with the transaction type.

The current transaction type model includes:

| Type | AccountEffect |
|---|---:|
| Income | +1 |
| Expense | -1 |
| Revision | 0 |
| Transfer | +1 |
| Adjustment | -1 |

The coefficient is a Ledger domain rule, not a foundational ontology category.

### 5.2. `public.refresh_ledger()`

The function reconstructs the entire `public.ledger` table from `public.transactions`.

Its principal operations are:

1. Disable all triggers on `public.ledger`.
2. Truncate the existing derived Ledger.
3. Join registered transactions with relevant dictionaries.
4. Calculate running account balances.
5. Calculate previous transaction references and previous account balances.
6. Calculate the running system balance.
7. Insert the reconstructed rows.
8. Enable all triggers on the table.

The account balance is calculated with a window function partitioned by account UUID and ordered by transaction code.

The system balance is calculated using the transaction sequence.

The `check_sum` field is populated with the literal value `CALCULATED`. It is not currently a cryptographic digest or a transaction-level integrity checksum.

### 5.3. Reconstruction Characteristics

The current implementation has several useful properties:

- The derived Ledger can be rebuilt from the registered transaction table.
- Account balances are calculated from the transaction sequence rather than stored as the sole source of truth.
- Previous account transaction references are retained.
- System-level cumulative calculations are available.

However, the implementation also has limitations:

**Sequence uniqueness**

`public.ledger.transaction_id` is a primary key and receives `transactions.code`.

This means the reconstruction requires unique transaction codes. A corresponding unique constraint on `public.transactions.code` was not established by the inspected metadata.

**Ordering ambiguity**

The window functions use `ORDER BY code` without a secondary tie-breaker. Duplicate codes would make ordering ambiguous and may affect cumulative calculations.

**Dictionary dependencies**

The function uses `LEFT JOIN` for several dictionaries. Missing dictionary values can produce null calculation inputs. In particular, a missing `account_effect` can result in null calculated balances and a failed insertion into non-null balance columns.

**Trigger state**

The function disables all triggers and subsequently enables all triggers.

This bypasses the current `trg_lock_ledger` protection during reconstruction. It also means that the function does not preserve the previous enabled/disabled state of each trigger.

**Concurrency and availability**

`TRUNCATE` requires an exclusive table lock. The rebuild is a full-table operation and should be treated as a controlled maintenance or recalculation operation rather than a lightweight incremental update.

### 5.4. Currency Limitation

Transactions contain a `currency_id`, and accounts contain a currency reference.

However, the inspected reconstruction function calculates the system balance by summing raw transaction amounts multiplied by AccountEffect.

It does not perform currency conversion or demonstrate that all included accounts share a common currency.

Consequently, the calculated `system_balance` cannot yet be treated as a generally valid consolidated monetary total unless a single-currency invariant or a conversion model is established.

This is a high-priority domain-model issue.

---

## 6. Snapshot and Verification Architecture

### 6.1. Snapshot Register

`public.acc_balance_snapshot_register` provides historical balance control points.

The trigger `trg_prevent_snapshot_modification` prevents ordinary updates and deletes.

The intended behavior is therefore append-oriented:

- Existing snapshots remain unchanged through normal DML.
- New snapshots can be inserted.
- A later snapshot can represent a more recent control point.

This is a useful foundation for historical integrity.

It is not yet a complete append-only guarantee because privileged operations or trigger disabling can bypass the trigger, and the inspected structure does not establish complete provenance or operator attribution.

### 6.2. Account State Report

`public.refresh_account_state_report()` rebuilds `reports.account_state_report`.

The function:

1. Clears the previous report.
2. Finds the latest Ledger transaction and balance for each account.
3. Finds the latest snapshot for each account by snapshot `code`.
4. Compares snapshot position and balance with the reconstructed Ledger state.
5. Determines an account activity state.
6. Inserts the calculated report.
7. Calls `public.log_system_verification()`.

The account balance statuses are:

| Status | Meaning |
|---|---|
| `no_snapshot` | No snapshot is available |
| `outdated` | Snapshot sequence precedes the latest transaction |
| `balance_mismatch` | Snapshot balance differs from the reconstructed balance |
| `verified` | Snapshot position and balance satisfy the current comparison |

The conceptual model also describes `no_transactions`, but the inspected implementation does not generate that status for accounts with no Ledger transactions.

### 6.3. Account Activity State

The current report classifies an account as `active` when:

- It has a Ledger transaction dated within the preceding three months; or
- Its current balance is non-zero.

Otherwise, it is classified as `inactive`.

This is an operational classification, not a financial verification result.

### 6.4. Verification Log

`public.log_system_verification()` aggregates the account report.

It records a successful verification when:

- At least one account is present in the report; and
- Every account in the report has status `verified`.

The function calculates a hash from the verified account identifiers and balances and uses it to prevent duplicate successful verification entries.

Important limitations:

- The hash represents the verified account state, not the complete transaction history.
- Different transaction histories can produce identical account balances and therefore the same state hash.
- The last transaction UUID is selected by `created_at`, not by Ledger code.
- The log requires a non-null last transaction UUID.
- Failed verification attempts are returned as text but are not stored as equivalent failure records.
- The join to `dicts.accounts` uses `account_id`, which is not unique in the inspected constraints.

The verification log is therefore a record of successful account-state verification, not a complete audit trail of all verification attempts.

### 6.5. Verification Limitations

The current verification logic requires further correction.

1. A snapshot sequence greater than the latest Ledger sequence is not explicitly rejected. If its balance matches, it may be classified as `verified`.
2. Snapshot `balance` is stored as an integer, while reconstructed balances are numeric. Fractional precision may be lost.
3. `tr_id` is cast to integer in the report function. Invalid text values may cause the report refresh to fail.
4. Accounts without Ledger transactions are omitted from the report.
5. The report uses `account_id` as its primary key, while the dictionary constraints do not establish that this value is unique.
6. The latest snapshot is selected by snapshot code, not by a documented timestamp or a formally defined snapshot sequence contract.

These limitations must be addressed before verification can serve as a general Home OS integrity mechanism.

---

## 7. Integrity and Protection Mechanisms

### 7.1. Transaction Protection

The trigger `trg_protect_transactions` is attached to `public.transactions` for `UPDATE` and `DELETE`.

It invokes `public.protect_existing_transactions()`.

The function unconditionally rejects both operations.

This means that ordinary updates and deletes of registered transactions are blocked by the database trigger.

Inserts remain permitted by this trigger.

This is a useful historical protection mechanism, but it creates a conflict with the current correction procedure, which attempts to update registered transactions.

### 7.2. Ledger Protection

The trigger `trg_lock_ledger` is attached to `public.ledger` for `INSERT`, `UPDATE`, and `DELETE`.

It invokes `public.check_aive_lock()`.

The current function unconditionally raises an exception stating that the Ledger is read-only and must be updated through `refresh_ledger()`.

This function was originally designed for managed data protection when connecting an agent.

It is currently a residual mechanism and should not be considered the target security architecture.

It does not implement a meaningful agent permission model, granular authorization, or controlled access policy.

The protection function is also bypassed during `refresh_ledger()` because that function disables all triggers before rebuilding the table.

**Target decision:** remove or replace this obsolete mechanism as part of the security refactoring. Do not build future Home OS authorization around `check_aive_lock()`.

### 7.3. Historical Protection Functions

The database contains additional protection functions:

- `public.protect_verified_ledger()`;
- `public.fn_protect_core_ledger_columns()`.

`protect_verified_ledger()` contains a hard-coded protection boundary at transaction code `1821`.

`fn_protect_core_ledger_columns()` checks a trigger-control mechanism and protects selected fields for records with code less than or equal to `1821`.

However, these functions were not attached to the four inspected core tables in the trigger inventory.

The inspected `public.transactions` table structure also differs from the legacy fields referenced by `fn_protect_core_ledger_columns()`.

Their presence in the database does not establish that they currently protect the registered transaction history.

They should be classified as legacy or unverified protection logic until their intended table, trigger attachment, and compatibility are established.

### 7.4. Snapshot Protection

The snapshot trigger rejects `UPDATE` and `DELETE`.

This is consistent with an append-oriented historical register.

For the MVP, this mechanism should be retained in principle but strengthened through:

- Explicit ownership and role permissions.
- Provenance fields.
- Validation of snapshot account identity.
- Validation of the referenced Ledger sequence.
- Defined numeric precision.
- A controlled correction or supersession mechanism rather than direct mutation.

### 7.5. Protection Architecture Assessment

The current database contains several protection mechanisms developed at different stages.

They do not yet form one coherent security model.

The MVP should replace fragmented and partly obsolete trigger-based protection with a documented policy covering:

- Who can read domain data.
- Who can create staging records.
- Who can review and post transactions.
- Who can create snapshots.
- Who can initiate corrections.
- Who can execute reconstruction and maintenance procedures.
- Which operations are permitted for an application service or an LLM agent.
- Which operations require explicit human approval.

Authorization should be based on database roles, controlled procedures, and auditable actions—not on an unconditional trigger exception.

---

## 8. Correction and Backup Mechanisms

### 8.1. Correction Procedure

`audit.apply_correction_log(p_correction_id)` is a procedure that reads a correction request from `audit.transactions_corrections`.

It extracts:

- Target transaction UUID.
- Target field.
- New value.
- Correction status.

If the correction status is `ready`, it constructs a dynamic `UPDATE` statement for `public.transactions`.

On success, it updates the correction record to `applied`.

On error, it records `rejected` and stores the error message.

### 8.2. Correction Procedure Conflict

The current correction procedure conflicts with `trg_protect_transactions`.

The trigger rejects every update to an existing transaction.

Therefore, the correction procedure cannot successfully modify an existing registered transaction through the currently inspected protection path.

The procedure catches the exception and records the correction as rejected.

This means the existence of a correction log and procedure does not establish that a working historical correction workflow is available.

### 8.3. Correction Security Limitations

The procedure uses `format('%I', v_field)` for the target column identifier and a bound parameter for the new value.

This avoids direct interpolation of the value into SQL text.

However, it does not establish a safe business-level whitelist of fields.

The MVP should explicitly define:

- Which fields may be corrected.
- Which fields are immutable.
- Which correction types are permitted.
- Whether a correction changes the original record or creates a new compensating record.
- Who requested and approved the correction.
- How the correction is linked to the original transaction.
- How the resulting financial state is reconstructed.

The target architecture should preserve historical records and represent corrections as new, traceable events.

### 8.4. Backup Procedure

`archive.make_mass_backup()` creates timestamp-suffixed table copies in the `archive` schema.

The inspected lists include selected tables from:

- `dicts`;
- `public`.

The backup is implemented through dynamic `CREATE TABLE ... AS SELECT *`.

It is a logical table-copy procedure.

It does not constitute a complete PostgreSQL backup strategy.

In particular, the inspected implementation does not establish preservation of:

- Primary keys and foreign keys.
- Indexes.
- Triggers.
- Defaults and generated definitions.
- Permissions and ownership.
- Sequences.
- Views and functions.
- Full database configuration.
- A tested restoration procedure.

The procedure also does not include all relevant operational tables. For example, the inspected table lists do not include the staging workflow, correction log, or verification history.

The timestamp suffix has second-level precision, so repeated executions within the same second may encounter name collisions.

### 8.5. Backup Architecture Required for MVP

The Home OS MVP requires at least two distinct mechanisms:

**Database recovery backup**

A PostgreSQL-native backup and restore process that preserves the database structure and data.

**Logical historical archive**

Controlled exports or immutable copies of selected domain records for inspection, migration, and long-term reference.

The two mechanisms have different purposes and must not be treated as interchangeable.

A backup process is not considered operationally complete until restoration has been tested.

---

## 9. Secondary Reporting and Legacy Components

### 9.1. `public.refresh_system_ledger_report()`

This function:

1. Calls `public.refresh_ledger()`.
2. Calls `public.refresh_account_state_report()`.
3. Calculates an MD5 checksum from the account report.
4. Inserts the checksum and timestamp into `reports.account_report_history`.
5. Returns the checksum.

The account report refresh itself calls `public.log_system_verification()`.

The checksum is therefore a checksum of the current account report representation, not a complete integrity digest of the transaction history.

The function's repeated reconstruction behavior should be simplified. Its current call to `refresh_ledger()` is redundant when invoked from a workflow that has already rebuilt the Ledger.

The schema and constraints of `reports.account_report_history` were not included in the inspected extraction and require separate review.

### 9.2. `reports.refresh_ledger_by_accounts()`

This function builds a separate report in `reports.ledger_by_accounts`.

It creates a matrix of transactions and accounts using a cross join and then derives:

- Account balances.
- System balances.
- Account verification status.
- System verification status.

The implementation contains historical rules based on:

- A hard-coded sequence boundary at transaction `1363`.
- Transaction names containing the word `Ревизия` for earlier records.
- Snapshot presence for later records.

This indicates a specialized reporting model that reflects historical stages of Ledger development.

It should not be treated as the authoritative balance reconstruction mechanism without further validation.

Specific concerns:

- The hard-coded sequence boundary will become increasingly difficult to maintain.
- Historical verification is partly inferred from transaction names.
- The function uses `COALESCE(account_effect, 1)`, while `refresh_ledger()` does not.
- It joins accounts through `account_id`, whose uniqueness is not established.
- The cross join produces a transaction-by-account matrix and can grow significantly as the system expands.
- Its verification semantics differ from those of `refresh_account_state_report()`.

For the MVP, this function should either be explicitly classified as a legacy analytical view or redesigned around a common verification contract.

### 9.3. `audit.trg_refresh_system_after_change()`

The inspected trigger function contains logic to:

- Check a trigger-control table.
- Prevent recursive execution.
- Refresh the Ledger.
- Refresh the system report.
- Call `audit.sync_fullfields()`.

The trigger inventory shows it attached to an archive table named:

`archive.transactions_backup_20260630_0903`

It is not shown as attached to the current `public.transactions` table.

There is also a critical issue in its recursion guard.

The function checks whether `pg_trigger_depth() > 0` and returns immediately when true.

When a PostgreSQL trigger function is invoked by a trigger, the trigger depth is already at least one. Consequently, this condition causes the function to exit before reaching its refresh operations during ordinary trigger invocation.

The trigger should therefore be considered ineffective in its inspected configuration.

The function also contains redundant refresh calls: `refresh_system_ledger_report()` itself invokes `refresh_ledger()`.

This entire automation path requires redesign before it can be used as a reliable production mechanism.

---

## 10. Current Functional Architecture

The current implementation can be organized into five functional layers.

### 10.1. Registration Layer

Responsible for preparing and registering transactions.

Principal components:

- `audit.staging_transactions`;
- `audit.assign_transaction_codes()`;
- `audit.get_unposted_transactions()`;
- `audit.mass_review_transactions()`;
- `audit.post_reviewed_transactions()`;
- `audit.rollback_assigned_codes()`.

### 10.2. Reconstruction Layer

Responsible for deriving financial state from registered transactions.

Principal component:

- `public.refresh_ledger()`.

Derived data:

- Account balances.
- System balance.
- Previous account transaction references.
- Transaction sequence representation.

### 10.3. Verification Layer

Responsible for comparing reconstructed balances with registered snapshots.

Principal components:

- `public.acc_balance_snapshot_register`;
- `public.refresh_account_state_report()`;
- `public.log_system_verification()`;
- `reports.account_state_report`;
- `reports.system_verification_log`.

### 10.4. Integrity and Control Layer

Responsible for restricting modifications and preserving historical information.

Inspected components:

- `trg_protect_transactions`;
- `protect_existing_transactions()`;
- `trg_prevent_snapshot_modification`;
- `prevent_snapshot_modification()`;
- `trg_lock_ledger`;
- `check_aive_lock()`.

Some additional protection functions exist but are not confirmed as active protections of the inspected core tables.

### 10.5. Operational and Maintenance Layer

Responsible for backup, correction, reporting, and maintenance.

Inspected components:

- `archive.make_mass_backup()`;
- `audit.apply_correction_log()`;
- `public.refresh_system_ledger_report()`;
- `reports.refresh_ledger_by_accounts()`;
- `audit.trg_refresh_system_after_change()`.

This layer contains the most significant inconsistencies between the intended architecture and the inspected implementation.

---

## 11. Current System Weaknesses

The following weaknesses are prioritized by their impact on data integrity, reliability, and future integration.

### 11.1. Critical: Historical Immutability Is Incomplete

The registered transaction table blocks ordinary updates and deletes, but the system has no fully implemented correction model compatible with that restriction.

The correction procedure attempts to update protected records.

The intended historical protection functions are not confirmed as active.

The system is therefore not yet a coherent Append Only implementation.

**Required result:** a single, explicit historical integrity policy in which original records are preserved and corrections are represented by new linked records or events.

### 11.2. Critical: Transaction Sequence Integrity

The code assignment function does not establish a complete global concurrency and uniqueness guarantee.

The derived Ledger depends on transaction code uniqueness.

A collision can cause reconstruction failure or ambiguous ordering.

**Required result:** a database-enforced unique sequence contract and serialized or otherwise concurrency-safe code allocation.

### 11.3. Critical: Currency Semantics

The current system balance aggregates amounts without demonstrating a common currency or conversion model.

This may produce a numerically valid but semantically invalid consolidated balance.

**Required result:** explicitly define account currency, transaction currency, conversion policy, and the meaning of system-level totals.

### 11.4. High: Multiple Verification Models

The main account report and `refresh_ledger_by_accounts()` use different verification rules.

The latter contains hard-coded historical thresholds and name-based revision detection.

**Required result:** one authoritative verification model, with historical exceptions explicitly represented as data or migration rules rather than embedded sequence thresholds.

### 11.5. High: Snapshot Precision and Validity

Snapshot balance precision is inconsistent with numeric reconstructed balances.

The report does not reject future snapshot positions.

Snapshot provenance and validation are incomplete.

**Required result:** consistent numeric precision, explicit sequence validation, and traceable snapshot creation.

### 11.6. High: Account Identity

The inspected constraints do not establish uniqueness of `dicts.accounts.account_id`.

Reports and verification functions use this field for joins and primary report identity.

**Required result:** use the account UUID as the canonical internal identity and enforce any required external/domain identifier uniqueness separately.

### 11.7. High: Rebuild Procedure and Trigger State

`refresh_ledger()` disables all triggers and subsequently enables all triggers.

This bypasses the current Ledger trigger protection and does not preserve the previous trigger configuration.

The function is a full-table rebuild and requires controlled execution.

**Required result:** explicit maintenance permissions, predictable transaction boundaries, controlled concurrency, and a reconstruction process that does not silently alter trigger configuration.

### 11.8. High: Backup and Recovery

The current archive procedure creates table copies but does not establish a complete database recovery process.

No tested restoration procedure was identified.

**Required result:** PostgreSQL-native backup, documented retention, off-database backup storage, restoration tests, and a separate logical archive strategy.

### 11.9. Medium: Correction Audit

Correction requests do not yet form a complete event-based correction history.

The current procedure does not establish a strict field whitelist, full approval workflow, or reliable application against protected historical records.

**Required result:** correction request, approval, application, and resulting event must be separately identifiable and auditable.

### 11.10. Medium: Incomplete Failure Logging

The verification process records successful complete verification but does not persist an equivalent structured record for failed attempts.

**Required result:** record both successful and failed verification executions, including discrepancies and the data version or sequence position examined.

### 11.11. Medium: Legacy Mechanism Accumulation

The database contains functions and triggers from different development stages.

Their existence does not establish current operational relevance.

Some are attached to archive tables, some reference legacy columns, and some have contradictory behavior.

**Required result:** a documented inventory of active, deprecated, experimental, and retained historical database objects.

---

## 12. Target Ledger Architecture for Home OS MVP

### 12.1. Architectural Objective

The MVP should preserve the existing Ledger domain and make it a reliable, independently understandable module of the Home OS.

The objective is not to maximize the number of features.

The objective is to establish a stable domain with:

- Predictable transaction registration.
- Unambiguous identity.
- Consistent financial calculations.
- Historical integrity.
- Verifiable derived state.
- Recoverable data.
- A documented interface for other domains and applications.

### 12.2. Target Logical Structure

The recommended logical structure is:

**A. Transaction Input**

Receives data from manual interfaces, imports, and authorized application services.

**B. Staging and Validation**

Validates required attributes, references, amounts, currencies, and transaction semantics before posting.

**C. Registered Transaction History**

Stores the authoritative transaction events and their relationships.

**D. Ledger Reconstruction**

Calculates account state from the registered history.

**E. Verification**

Compares reconstructed state with independent control points and records verification outcomes.

**F. Reporting and Read Models**

Provides application-ready views and reports without becoming an alternative source of financial truth.

**G. Integration Interface**

Exposes documented commands and queries to other domains, the Home OS interface, and authorized intelligent agents.

### 12.3. Source of Truth

For the MVP, the registered transaction history should be the authoritative source for financial events.

`public.ledger` should remain a derived representation.

Reports should remain derived read models.

Snapshots should remain independent control records, not replacements for the transaction history.

This separation must be reflected in permissions, procedures, and documentation.

### 12.4. Append Only Direction

The existing transaction protection and snapshot protection provide a partial foundation.

The target model should use append-oriented operations:

- Create a transaction.
- Review and post a transaction.
- Create a correction or reversal event.
- Link the new event to the original event.
- Reconstruct the financial state.
- Verify the reconstructed state.

An already posted transaction should not be silently rewritten.

The semantics of `parent_id` must be defined before it becomes the basis of correction or reversal logic.

A correction event and a financial reversal are not necessarily the same operation and should not be conflated.

### 12.5. Domain Boundaries

Ledger should expose stable domain-level operations rather than requiring other domains to manipulate its tables directly.

Other domains should be able to:

- Reference a Ledger transaction.
- Submit a transaction request.
- Query relevant financial information.
- Associate a financial record with a domain activity.
- Receive a transaction processing result.

They should not need to understand Ledger's internal staging tables, calculation functions, or report reconstruction procedures.

---

## 13. Knowledge Kernel Integration Requirements

### 13.1. Domain Independence

Ledger retains its own financial concepts and operational rules.

The Knowledge Kernel should not replace the Ledger domain model with a universal transaction model.

### 13.2. Shared Identity

The Kernel should provide or coordinate stable identity mechanisms for entities that need to be referenced across domains.

For Ledger, the transaction UUID and account UUID should remain stable internal identities.

Human-readable codes and names should not be used as substitutes for stable identity.

### 13.3. Semantic Relationships

The Kernel should support explicit relationships between:

- A financial transaction and an operational activity.
- A financial transaction and a physical resource.
- A financial transaction and a project.
- A financial transaction and a responsible party.
- A financial transaction and another domain record.

These relationships should not require Ledger to absorb the complete models of the connected domains.

### 13.4. Provenance

Cross-domain records should be traceable to their source.

The MVP should establish a common minimum provenance contract:

- Source domain.
- Source record identifier.
- Originating application or process.
- Creation timestamp.
- Actor or service identity.
- Processing status.
- Related event or request identifier.

The exact implementation can be centralized or domain-specific, but the contract should be consistent.

### 13.5. Intelligent Input Channel

VER-004 includes an alternative intelligent input channel based on interactive LLM.

For Ledger, an LLM should initially operate as an input and interpretation assistant, not as an unrestricted database operator.

A safe workflow is:

1. Receive a natural-language request.
2. Interpret the intended financial operation.
3. Produce a structured transaction proposal.
4. Validate required fields and references.
5. Present the proposal for confirmation.
6. Submit the approved request through the controlled Ledger interface.
7. Return the resulting transaction identity and status.

The LLM should not directly update registered transaction records, modify snapshots, or execute unrestricted SQL.

The same controlled interface can later serve a conventional application, an automated agent, or another domain.

---

## 14. MVP Implementation Plan

The following sequence is recommended to minimize risk and avoid unnecessary redesign.

### Phase 1 — Stabilize the Existing Ledger

**Priority: Critical**

1. Confirm the canonical transaction and account identifiers.
2. Establish a unique constraint for registered transaction sequence codes.
3. Make code allocation concurrency-safe.
4. Prevent posting of records with missing or invalid required fields.
5. Define idempotent posting behavior.
6. Remove the possibility of silently assigning code `0`.
7. Establish one authoritative calculation rule for account balances.
8. Define the currency model and system balance semantics.
9. Verify all relevant dictionary references before posting.

**Completion criterion:** repeated and concurrent registration attempts cannot silently produce duplicate or invalid transaction sequence positions.

### Phase 2 — Establish Historical Integrity

**Priority: Critical**

1. Define the meaning of `parent_id`.
2. Define correction and reversal event types.
3. Replace direct transaction modification with append-oriented correction operations.
4. Reconcile `audit.apply_correction_log()` with transaction protection.
5. Define the immutable fields of a posted transaction.
6. Record actor, reason, timestamp, and source for correction events.
7. Review all active and legacy protection triggers.
8. Retire the obsolete `check_aive_lock()` mechanism or replace it with an explicit authorization design.

**Completion criterion:** a posted transaction cannot be silently changed, while legitimate corrections remain possible and traceable.

### Phase 3 — Unify Reconstruction and Verification

**Priority: High**

1. Make `public.refresh_ledger()` deterministic.
2. Define how duplicate or invalid sequence positions are handled.
3. Define controlled reconstruction permissions and locking.
4. Preserve the previous trigger configuration or remove the need for broad trigger disabling.
5. Unify the account verification rules.
6. Remove hard-coded historical sequence boundaries where possible.
7. Correct future-snapshot validation.
8. Standardize snapshot numeric precision.
9. Establish canonical account UUID references.
10. Record failed as well as successful verification executions.

**Completion criterion:** the same registered transaction history always produces the same account state, and verification reports identify inconsistencies without silently classifying invalid states as verified.

### Phase 4 — Establish Backup and Recovery

**Priority: High**

1. Implement a PostgreSQL-native backup procedure.
2. Define backup frequency and retention.
3. Store backups outside the primary database environment.
4. Include schema, data, and required database objects in the recovery process.
5. Document restoration procedures.
6. Perform a restoration test.
7. Retain logical archives for selected historical data where useful.
8. Define backup verification and recovery responsibility.

**Completion criterion:** the database can be restored into a separate environment and the resulting Ledger can be reconstructed and verified.

### Phase 5 — Stabilize Domain Interfaces

**Priority: High**

1. Define controlled transaction creation operations.
2. Define transaction review and posting contracts.
3. Define correction and reversal contracts.
4. Define read-only query interfaces.
5. Define account and transaction identity contracts.
6. Define cross-domain reference and provenance fields.
7. Document errors and expected responses.
8. Ensure application services cannot bypass the controlled interfaces.

**Completion criterion:** another Home OS domain can submit and reference Ledger data without direct dependence on internal table structures.

### Phase 6 — Minimal User Interface and Intelligent Input

**Priority: Medium**

1. Provide a reliable manual transaction input interface.
2. Provide staging review and confirmation.
3. Provide account balance and transaction history views.
4. Provide verification status and discrepancy views.
5. Provide an interactive LLM input channel using the same controlled operations.
6. Record the origin of manually entered, imported, and AI-assisted requests.

**Completion criterion:** routine financial activity can be registered and reviewed without direct database administration.

---

## 15. MVP Acceptance Criteria

The Ledger domain should be considered ready for Home OS MVP integration when the following conditions are satisfied.

| Area | Acceptance criterion |
|---|---|
| Identity | Transactions and accounts have stable canonical identifiers |
| Sequence | Registered transaction codes are unique and safely allocated |
| Registration | Invalid transactions cannot be posted |
| Idempotency | Repeated posting requests do not create duplicate records |
| Calculation | Account balances are deterministic and reproducible |
| Currency | System-level monetary totals have explicitly defined semantics |
| History | Posted records cannot be silently modified or deleted |
| Corrections | Corrections are traceable and preserve the original history |
| Snapshots | Snapshot records are append-oriented, attributable, and validated |
| Verification | Both successful and failed verification outcomes are recorded |
| Recovery | Backup restoration has been tested |
| Security | Roles and permissions are documented and enforceable |
| Integration | Other domains use stable documented interfaces |
| LLM input | Intelligent input uses controlled operations and confirmation |
| Documentation | Data model, workflows, interfaces, and operations are documented |

A successful MVP does not require every planned automation or reporting function to be implemented.

It requires the core financial data lifecycle to be reliable, understandable, and recoverable.

---

## 16. Out of Scope for the Initial MVP

The following capabilities may be developed later and should not delay the stabilization of the core:

- Fully automated financial classification.
- Unrestricted autonomous LLM transaction execution.
- Advanced forecasting.
- Complex financial planning.
- Universal accounting integration.
- Automatic reconciliation with external financial institutions.
- Comprehensive multi-currency conversion and historical exchange-rate accounting, unless required by the initial operating environment.
- Advanced analytics across all Home OS domains.
- Complete event-driven automation for every database change.

These capabilities should be added only after the underlying domain contracts are stable.

---

## 17. Risks and Architectural Decisions

The following decisions remain necessary.

| Decision | Current state | Required action |
|---|---|---|
| `parent_id` semantics | Undefined | Define correction, reversal, and relationship semantics |
| Transaction code | Used as reconstruction order | Establish uniqueness and concurrency guarantees |
| Account identity | UUID and `account_id` both present | Make UUID canonical |
| Currency | Transaction and account currency references exist | Define currency consistency and conversion policy |
| System balance | Raw amounts are aggregated | Define whether the total is meaningful across currencies |
| Snapshot precision | Integer balance | Align with monetary precision |
| Verification scope | Accounts with Ledger history | Define treatment of accounts without transactions |
| Verification hash | Hash of verified account state | Define required integrity coverage |
| Trigger protection | Multiple mechanisms from different stages | Consolidate and document |
| Agent access | Earlier managed-lock mechanism is obsolete | Define role-based controlled access |
| Corrections | Procedure conflicts with transaction protection | Replace with append-oriented correction workflow |
| Backup | Table-copy procedure | Implement and test database recovery |
| Secondary reports | Different historical verification logic | Retire or unify under one verification contract |
| Automation | Trigger function attached to archive table and has an ineffective depth guard | Redesign or remove |

These decisions should be resolved through implementation and tests rather than by extending the conceptual model prematurely.

---

## 18. Development Strategy

The existing Ledger should be treated as a working domain implementation with a meaningful development history.

The MVP should not discard that history or replace the current system with an unrelated generic architecture.

The recommended strategy is:

1. Preserve the current registered transaction data.
2. Document the actual behavior of the existing implementation.
3. Identify and classify legacy database objects.
4. Stabilize the transaction lifecycle.
5. Establish append-oriented historical integrity.
6. Unify reconstruction and verification.
7. Implement reliable recovery.
8. Introduce stable domain interfaces.
9. Connect Ledger to Knowledge Kernel.
10. Add the minimal application and intelligent input channels.

The transition should be incremental and reversible where practical.

Existing historical records must remain interpretable throughout the transition.

---

## 19. Relationship to VER-004

VER-004 defines the broader objective of Dmitry Lab Home Operating System.

Ledger contributes an established financial domain and provides a practical implementation baseline for the Knowledge Kernel architecture.

The Ledger MVP directly supports the following VER-004 objectives:

- Structured and normalized data within a mandatory domain.
- A sufficiently developed and documented PostgreSQL architecture.
- A stable database structure suitable for modular expansion.
- A minimal interface for routine data input.
- An alternative intelligent input channel.
- Documented procedures for developing and connecting modules.
- Defined and tested infrastructure reliability, security, backup, and archival processes.
- An architecture understandable to independent technical observers.

Ledger should not be considered the Knowledge Kernel itself.

It is one domain integrated through the Kernel.

The Kernel is responsible for cross-domain semantic and integration mechanisms; Ledger remains responsible for its own financial model and rules.

---

## 20. Conclusion

The current Ledger implementation already contains the principal components of a financial accounting domain:

- Transaction staging and registration.
- Sequential transaction ordering.
- Account balance reconstruction.
- Derived Ledger representation.
- Historical balance snapshots.
- Account state reporting.
- System verification logging.
- Transaction and snapshot protection.
- Correction and archive mechanisms.

The system has evolved beyond a simple transaction table into a structured domain with distinct registration, reconstruction, verification, and maintenance responsibilities.

However, several mechanisms remain inconsistent or incomplete.

The most important gaps are:

1. Incomplete Append Only implementation.
2. Lack of a fully defined correction model.
3. Incomplete sequence concurrency guarantees.
4. Unresolved currency semantics.
5. Divergent verification mechanisms.
6. Incomplete backup and recovery architecture.
7. Fragmented and partly obsolete protection logic.
8. Lack of stable documented domain interfaces.

These are engineering and operational problems, not reasons to abandon the existing domain model.

The recommended next step is to stabilize the current Ledger implementation and establish a reliable transaction lifecycle before expanding its integration with other Home OS domains.

**The target is not a larger Ledger. The target is a dependable Ledger domain that can become a stable component of Dmitry Lab Home Operating System.**

---

**Document status:** Engineering Baseline — Draft 0.1.

**Relationship to other documents:**

- `VER-004` — Knowledge Kernel Architecture.
- `DL-KK-LED-001` — Ledger Domain Model & BFO Alignment.
- `DL-KK-LED-002` — Ledger System Description & MVP Readiness Assessment.

**Future documentation:**

- Ledger Technical Reference — complete database objects, DDL, function contracts, triggers, and dependencies.
- Ledger Operations Manual — registration, review, posting, verification, backup, restoration, and maintenance procedures.

