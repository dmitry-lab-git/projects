# Dmitry Lab
## Ledger Domain Model & BFO Alignment

**Document ID:** DL-KK-LED-001  
**Architecture:** VER-004  
**Domain:** Ledger  
**Foundational Ontology:** Basic Formal Ontology (BFO-2020)  
**Status:** Preliminary Architecture Document  
**Version:** 0.1

---

## 1. Purpose

This document establishes the initial conceptual and architectural description of the Dmitry Lab Ledger domain and defines its preliminary alignment with Basic Formal Ontology (BFO-2020).

Ledger is the foundational domain of the Dmitry Lab information system. The development of the wider system originated from the need to maintain a consistent transaction register and reconstruct the financial state of the household over time.

The purpose of this document is to:

- Define the purpose and conceptual boundaries of Ledger.
- Describe its fundamental entities, processes, information structures, and operating principles.
- Establish a preliminary semantic connection between Ledger and BFO.
- Define how Ledger can interoperate with other Dmitry Lab domains.
- Establish a documentation pattern for subsequent domain models.

BFO is adopted provisionally as the foundational ontology for Dmitry Lab. Its applicability will be evaluated during the development of domain documentation and semantic mappings.

## 2. Architectural Principle

Dmitry Lab consists of independent domain models that represent different areas of activity.

Each domain retains its own:

- terminology;
- conceptual definitions;
- internal logic;
- operational rules;
- data structures;
- implementation.

The domains are not required to share identical internal models.

Instead, their fundamental concepts are described and connected through a common foundational ontology.

BFO provides the shared semantic framework through which independent domain models can be interpreted and related.

This architecture has two objectives:

1. **Internal semantic integration:** establishing meaningful connections between independent Dmitry Lab domains.
2. **External semantic interoperability:** enabling mappings between Dmitry Lab domain models and external ontologies or information systems that use BFO or provide compatible semantic mappings.

The foundational ontology does not replace domain models and does not prescribe their database structures.

## 3. Ledger Domain Definition

Ledger is the domain responsible for recording, reconstructing, and verifying financial changes within the Dmitry Lab system.

Its central operational principle is that a transaction originates from a change in financial balance. Once registered, this change becomes part of the historical sequence maintained by Ledger.

Ledger maintains:

- transaction records;
- account references;
- financial amounts and currencies;
- transaction types and categories;
- responsible parties and counterparties;
- activity-direction references (`Entity`);
- transaction registration and operational dates;
- account balance reconstruction;
- system-wide balance reconstruction;
- historical balance snapshots;
- consistency verification and reporting.

Ledger is not intended to represent the complete economic or operational reality of Dmitry Lab.

It records the financial dimension of that reality and provides references through which financial records can be connected to other domains.

## 4. Fundamental Concepts

### 4.1 Transaction

A Transaction is a Ledger record representing a registered financial balance change.

A transaction includes information about:

- the affected account;
- the financial amount;
- the currency;
- the transaction type;
- the operational date;
- the registration date;
- the responsible party;
- counterparties, where applicable;
- the associated activity direction;
- its registration and review status.

The transaction record must be distinguished from the real-world activity associated with it.

For example, purchasing fabric is an economic activity. The acquisition of fabric is a real-world occurrence. The corresponding financial balance change is a financial consequence. The Ledger transaction is the information record representing that change.

These concepts may be related, but they are not necessarily identical.

### 4.2 Account

An Account is a financial accounting entity whose balance is maintained by Ledger.

Its balance is reconstructed from the ordered sequence of transactions associated with that account.

The precise ontological classification of an Account will be established during further semantic analysis. BFO does not provide a ready-made financial-account concept.

### 4.3 Entity — Activity Direction

`Entity` defines the activity direction or conceptual context associated with a transaction.

It is assigned when an operation is created and may refer to an arbitrary domain concept, including an entity, process, or event.

Examples include:

- Repair;
- Purchase;
- Equipment;
- Creation.

An Entity reference connects a financial transaction with the relevant activity domain.

It is not restricted to physical objects and must not be interpreted as a direct equivalent of a single BFO class.

### 4.4 Transaction Type

Transaction Type defines the financial interpretation of a transaction and determines its effect on account balance.

The current type model includes:

| Type | AccountEffect |
|---|---:|
| Income | +1 |
| Expense | -1 |
| Revision | 0 |
| Transfer | +1 |
| Adjustment | -1 |

The AccountEffect coefficient is a domain-specific computational rule.

It is not a BFO category.

### 4.5 Transaction Category

Transaction Category provides an additional classification of transactions for accounting, analytical, and reporting purposes.

### 4.6 Transaction Status

Transaction Status describes the lifecycle status of a transaction.

Current statuses:

- `IMPORTED`
- `IMPORT_ERROR`
- `NEED_REVIEW`
- `REVIEWED`
- `POSTED`

Transaction Status belongs to the Ledger domain model and refers directly to the transaction record.

It is distinct from account balance verification status.

## 5. Ledger Sequence and Balance Reconstruction

### 5.1 Ledger Sequence

Ledger uses an incremental transaction code (`code`) as its canonical ordering axis.

The sequence is:

\[
i \in \{1,2,\ldots,n\}
\]

This sequence defines the order in which registered transactions are processed and financial states are reconstructed.

The transaction code is a Ledger sequence identifier. It must not automatically be interpreted as proof of the chronological order of real-world activities.

Operational dates and registration dates retain their independent meanings.

The database is designed to validate transactions for:

- financial consistency;
- chronological consistency;
- semantic consistency.

The balance reconstruction mechanism uses the Ledger sequence rather than relying directly on operation date or operation time.

### 5.2 Account Balance

The account balance is reconstructed using the previous account balance and the effect of the current transaction.

\[
B_a(i+1)=B_a(i)+A(i)\times E(T_i)
\]

Where:

- \(B_a(i)\) is the previous balance of account \(a\);
- \(A(i)\) is the transaction amount;
- \(E(T_i)\) is the AccountEffect coefficient associated with the transaction type.

The sign of the transaction amount and the transaction type jointly determine the balance change.

### 5.3 System Balance

The system balance represents the sum of the balances of all relevant accounts at a given Ledger sequence position.

\[
B_{\mathrm{system}}(i)=\sum_{a=1}^{k}B_a(i)
\]

Where \(k\) is the number of accounts included in the calculation.

### 5.4 Historical Account State

Ledger maintains the ability to reconstruct account balances at specific points in its transaction sequence.

This provides a historical representation of financial state and allows subsequent verification against registered snapshots.

## 6. Snapshot and Verification Model

### 6.1 Account Balance Snapshot Register

`acc_balance_snapshot_register` stores historical control points for account balances.

Its principal attributes include:

- `code` — snapshot sequence number;
- `account_id` — account reference;
- `tr_id` — transaction sequence position at which the balance was recorded;
- `balance` — recorded balance;
- `registration_date` — registration date;
- `created_at` — record creation timestamp;
- `id` — unique identifier.

A snapshot is an informational representation of an account balance at a particular Ledger sequence position.

It is not the account itself and is not the underlying financial history.

### 6.2 Account State Report

`account_state_report` provides a calculated representation of account state and snapshot verification.

Current account balance statuses:

| Status | Meaning |
|---|---|
| `no_transactions` | No transactions exist for the account |
| `no_snapshot` | No snapshot exists for the account |
| `outdated` | The latest snapshot precedes the latest transaction |
| `balance_mismatch` | The snapshot is current in sequence but its balance differs |
| `verified` | The snapshot sequence and balance are consistent |

These statuses describe the result of Ledger verification procedures.

They must not be confused with the lifecycle status of an individual transaction.

## 7. Current Functional Architecture

The current Ledger functional interface consists of the following database functions and views.

| Function / View | Preliminary responsibility |
|---|---|
| `audit.post_reviewed_transactions()` | Posting reviewed transactions |
| `public.refresh_ledger()` | Refreshing Ledger-derived data or state |
| `public.refresh_account_state_report()` | Reconstructing the account state report |
| `reports.v_active_account_report` | Providing an active account report |
| `public.log_system_verification()` | Recording system verification results |
| `audit.assign_transaction_codes()` | Assigning transaction sequence codes |
| `audit.rollback_assigned_codes()` | Reverting assigned transaction codes |
| `audit.get_unposted_transactions()` | Retrieving transactions not yet posted |
| `audit.mass_review_transactions()` | Performing bulk transaction review |

The descriptions above are preliminary interpretations based on function names and current architectural context. Exact input/output contracts, side effects, execution order, and transactional guarantees must be documented from their actual SQL definitions.

The functional interface is documented separately from the conceptual model. Database functions implement domain rules but are not themselves ontological entities.

## 8. BFO Alignment

### 8.1 Purpose of the Alignment

BFO is used to provide a common formal basis for describing the fundamental nature of concepts represented in Ledger.

The objective is not to translate Ledger terminology into BFO terminology or replace existing domain definitions.

The objective is to establish explicit semantic relationships between Ledger concepts and the foundational categories of BFO.

This enables Ledger to remain an independent domain while participating in the wider Dmitry Lab semantic architecture.

### 8.2 Preliminary Mapping

| Ledger concept | Preliminary BFO connection | Notes |
|---|---|---|
| Financial activity | `Occurrent` / `Process` | Represents real-world activities associated with financial changes |
| Balance change | `Occurrent` | A change occurring over time; precise process or process-boundary representation requires further analysis |
| Account | To be determined | A financial-domain concept requiring explicit definition |
| Transaction record | Information content / generically dependent continuant | Must be distinguished from the real-world activity it describes |
| Transaction amount | Information value describing a monetary quantity | Requires a domain model for monetary values and currencies |
| Responsible party | `Continuant` participating in a process under a role | The participant and its role must remain distinct |
| Counterparty | `Continuant` participating in a relevant process | Specific roles depend on the transaction context |
| Entity reference | Domain concept mapped to the relevant BFO category | May refer to different kinds of domain concepts |
| Transaction status | Domain-specific information classification | Not a universal BFO state |
| Snapshot | Information representation | Describes an account balance at a defined sequence position |

The mapping is provisional. Exact class and relation assignments must be checked against the BFO-2020 specification.

Where additional information artifact concepts are required, compatible domain ontologies such as Information Artifact Ontology (IAO) may be evaluated without extending the BFO upper-level structure.

### 8.3 Fundamental Distinctions

The Ledger/BFO alignment must preserve the following distinctions:

1. A real-world activity is not identical to its financial consequence.
2. A financial balance change is not identical to the database record describing it.
3. An account is not identical to its balance.
4. A snapshot is not identical to the state it represents.
5. A transaction status is not identical to the state of an account.
6. A domain-specific Entity reference is not necessarily a physical object.
7. A Ledger sequence is not automatically equivalent to real-world chronology.

These distinctions are essential for maintaining semantic consistency across domains.

## 9. Cross-Domain Integration

Ledger provides financial references that can be connected to other Dmitry Lab domains.

Examples:

| Ledger reference | Related domain | Potential connection |
|---|---|---|
| Purchase transaction | Textile | Acquisition of fabric or textile supplies |
| Purchase transaction | Repair | Acquisition of tools or spare parts |
| Purchase transaction | Gardening | Acquisition of seeds, soil, or equipment |
| Expense transaction | Construction | Materials and construction activities |
| Income transaction | Any relevant domain | Financial result associated with an activity |

The connection does not require other domains to adopt Ledger's internal terminology or data structures.

Each domain maintains its own conceptual model. The common foundational ontology provides the semantic basis for connecting their concepts.

Cross-domain identity, relationships, provenance, and mapping rules will be specified within Knowledge Kernel.

## 10. Data Integrity and Historical Evolution

Ledger currently uses database-level validation, transaction statuses, account balance reconstruction, and verification snapshots.

The current architecture is not yet fully Append Only.

The planned architectural direction is to transition to an Append Only model by 2027.

This transition is expected to preserve historical records and represent subsequent corrections or references through new records rather than arbitrary modification of previously registered history.

The future semantics of `parent_id` and the broader reference mechanism remain to be specified.

Append Only is an implementation and historical integrity principle. It is not a requirement imposed by BFO.

## 11. Architectural Boundaries

The following responsibilities remain outside the scope of BFO:

- financial calculation rules;
- account balance reconstruction;
- transaction posting;
- transaction review;
- account verification;
- database constraints and triggers;
- transaction code assignment;
- snapshot generation;
- reporting;
- PostgreSQL schema design;
- application-level workflows.

BFO provides the foundational semantic framework. Ledger defines its own financial concepts and operational rules.

## 12. Validation Objectives

The suitability of BFO for Ledger will be evaluated through the following criteria:

1. **Foundational consistency:** Ledger concepts can be connected to BFO without modifying the BFO upper-level structure.
2. **Semantic precision:** Real-world activities, financial changes, accounts, records, and snapshots remain distinguishable.
3. **Domain autonomy:** Ledger retains its own definitions and computational rules.
4. **Cross-domain interoperability:** Ledger concepts can be related to concepts from other Dmitry Lab domains.
5. **External interoperability:** Ledger concepts can be mapped to external BFO-based ontologies and compatible information models.
6. **Implementation independence:** Ontological descriptions do not impose unnecessary constraints on PostgreSQL or application architecture.

Failure to satisfy these criteria will require revisiting the relevant mappings or, if necessary, the foundational ontology choice.

## 13. Foundational References

**Basic Formal Ontology — BFO-2020**

- ISO/IEC 21838-2:2021 — Basic Formal Ontology (BFO): <https://www.iso.org/standard/74572.html>
- Official BFO-2020 repository: <https://github.com/BFO-ontology/BFO-2020>
- BFO-2020 specification: <https://bfo-ontology.github.io/bfo-2020.html>

---

**Document status:** Preliminary.

This document establishes the initial conceptual foundation for the Ledger domain. It does not constitute a complete formal ontology or a finalized database specification.

Subsequent revisions will refine definitions, formal relations, BFO mappings, and cross-domain integration rules as the Dmitry Lab Knowledge Kernel develops.