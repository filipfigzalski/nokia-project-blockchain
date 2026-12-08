# Personal Data Registry

## Key Idea: Records vs. Transactions

The registry separates **transactions** (the immutable ledger) from **records** (the derived current state):

- **Transactions:** Signed, append-only instructions from an `Authority` (e.g., `registerBirth`, `registerDeath`) that map to `LifeEvent` entries. Once committed, they are never modified or deleted.
- **Records:** The local World State (`Person`, `Relationship`, `Authority`) built by executing transactions in order, enabling fast queries and rule validation.

Updates only mutate the local record view; the underlying transaction chain stays intact and can deterministically rebuild any historical or current record from the genesis block.

## Records (World State)

### `Person`

Created once at birth. Holds both the immutable identity fields and the citizen's current mutable attributes in the World State. Full historical states are preserved in the transaction ledger.

| Attribute        | Type                 | Constraints                                | Description                                          |
| :--------------- | :------------------- | :----------------------------------------- | :--------------------------------------------------- |
| `person_id`      | `UUID` / National ID | **PK**, Immutable                          | Permanent unique citizen identifier                  |
| `status`         | `Enum`               | `ACTIVE`, `DECEASED`                       | Controls whether updates are still permitted         |
| `birth_date`     | `Date`               | Immutable, Not Null                        | Official date of birth                               |
| `birth_place`    | `String`             | Immutable, Not Null                        | Municipality and country of birth                    |
| `death_date`     | `Date`               | Nullable                                   | Set once when death is registered                    |
| `created_at`     | `Timestamp`          | Immutable                                  | Timestamp when the record was first registered       |
| `version_number` | `Integer`            | Not Null, Sequential                       | Starts at `1` at birth; increments by `1` per update |
| `first_name`     | `String`             | Not Null                                   | Current legal given name(s)                          |
| `last_name`      | `String`             | Not Null                                   | Current legal family name                            |
| `sex`            | `Enum`               | `MALE`, `FEMALE`, `OTHER`                  | Recorded legal sex                                   |
| `citizenship`    | `List<String>`       | Not Null                                   | ISO country code(s)                                  |
| `marital_status` | `Enum`               | `SINGLE`, `MARRIED`, `DIVORCED`, `WIDOWED` | Current legal marital status                         |
| `address`        | `Object`             | Not Null                                   | Current street, city, postal code, country           |
| `last_event_id`  | `UUID`               | **FK** → `LifeEvent`                       | Most recent official event that updated this record  |

### `Relationship`

Tracks legal family ties across time without deleting ended relationships (such as a divorce).

| Attribute         | Type   | Constraints                    | Description                                           |
| :---------------- | :----- | :----------------------------- | :---------------------------------------------------- |
| `relationship_id` | `UUID` | **PK**                         | Unique relationship identifier                        |
| `person_a_id`     | `UUID` | **FK** → `Person`              | Primary subject (e.g., parent or spouse A)            |
| `person_b_id`     | `UUID` | **FK** → `Person`              | Related subject (e.g., child or spouse B)             |
| `relation_type`   | `Enum` | Not Null                       | `PARENT_CHILD`, `SPOUSE`, `LEGAL_GUARDIAN`            |
| `start_date`      | `Date` | Not Null                       | Date relationship began                               |
| `end_date`        | `Date` | Nullable                       | Date relationship ended (e.g., divorce, emancipation) |
| `status`          | `Enum` | `ACTIVE`, `ENDED`              | Current state of the tie                              |
| `start_event_id`  | `UUID` | **FK** → `LifeEvent`           | Event establishing the relationship                   |
| `end_event_id`    | `UUID` | **FK** → `LifeEvent`, Nullable | Event terminating the relationship                    |

### `Authority`

Defines which government offices hold write or audit privileges in the registry.

| Attribute      | Type      | Constraints | Description                                                     |
| :------------- | :-------- | :---------- | :-------------------------------------------------------------- |
| `authority_id` | `UUID`    | **PK**      | Unique office or registrar ID                                   |
| `name`         | `String`  | Not Null    | Official name (e.g., _"Civil Registry Office"_)                 |
| `role`         | `Enum`    | Not Null    | `HOSPITAL_REGISTRAR`, `CIVIL_OFFICE`, `COURT`, `CENSUS_AUDITOR` |
| `jurisdiction` | `String`  | Not Null    | Geographic or administrative scope                              |
| `public_key`   | `String`  | Not Null    | Cryptographic public key used to verify transaction signatures  |
| `is_active`    | `Boolean` | Not Null    | Whether the authority currently holds active privileges         |

## Transactions

Validated transactions are not stored as loose rows; they are packaged into cryptographically linked **blocks** that form an append-only ledger replicated across all participating government nodes.

### Transaction Structure

Each committed transaction stores:

- **`tx_id`:** Unique cryptographic hash of the canonical transaction bytes.
- **`operation` & `payload`:** The invoked write operation and its structured `LifeEvent` arguments (e.g., `person_id`, `event_type`, updated fields, `event_date`).
- **`expected_versions`:** Map of each affected `person_id` to its expected current `version_number` (`0` for `registerBirth`), used to prevent conflicting concurrent updates.
- **`authority_id` & `signature`:** The submitting registrar's identifier and digital signature proving authenticity and role authorization.
- **`timestamp`:** Official time the transaction was recorded (`recorded_at`).

### `LifeEvent` (Transaction Payload Schema)

Records _why_, _when_, and _by whom_ a person's record was created, updated, or closed.

| Attribute      | Type        | Constraints          | Description                                                                                                  |
| :------------- | :---------- | :------------------- | :----------------------------------------------------------------------------------------------------------- |
| `event_id`     | `UUID`      | **PK**               | Unique event identifier                                                                                      |
| `person_id`    | `UUID`      | **FK** → `Person`    | Subject of the event                                                                                         |
| `event_type`   | `Enum`      | Not Null             | `BIRTH`, `NAME_CHANGE`, `ADDRESS_CHANGE`, `MARRIAGE`, `DIVORCE`, `CITIZENSHIP_CHANGE`, `CORRECTION`, `DEATH` |
| `event_date`   | `Date`      | Not Null             | Actual date the life event occurred                                                                          |
| `recorded_at`  | `Timestamp` | Not Null             | System timestamp when the authority logged it                                                                |
| `authority_id` | `UUID`      | **FK** → `Authority` | Government body/officer that authorized the event                                                            |
| `notes`        | `String`    | Nullable             | Optional administrative remarks                                                                              |

## Operations

### Write Operations

#### `registerBirth(personData, parents)`

- **Authorized Roles:** `HOSPITAL_REGISTRAR`, `CIVIL_OFFICE`
- **Preconditions:** `person_id` does not exist; `parents` exist (if known).
- **Effect on Data Model:** Records `BIRTH` `LifeEvent`; creates `Person` (`status = ACTIVE`, `version_number = 1`, `last_event_id`) and `PARENT_CHILD` `Relationship` rows.

#### `updatePersonalData(personId, newFields, eventType)`

- **Authorized Roles:** `CIVIL_OFFICE`, `COURT`
- **Preconditions:** `Person.status == ACTIVE`
- **Effect on Data Model:** Records `LifeEvent`; updates the changed fields on `Person`, increments `version_number`, and updates `last_event_id`.

#### `recordMarriage(personA, personB, date)`

- **Authorized Roles:** `CIVIL_OFFICE`
- **Preconditions:** Both `ACTIVE` and not currently `MARRIED`.
- **Effect on Data Model:** Records `MARRIAGE` `LifeEvent` for both; inserts `SPOUSE` `Relationship` (`ACTIVE`); updates both `Person` records (`marital_status = MARRIED`, increments `version_number`, updates `last_event_id`).

#### `recordDivorce(relationshipId, date)`

- **Authorized Roles:** `COURT`, `CIVIL_OFFICE`
- **Preconditions:** `Relationship.status == ACTIVE`
- **Effect on Data Model:** Sets `Relationship.status = ENDED`, `end_date = date`, and `end_event_id`; records `DIVORCE` `LifeEvent` and updates both `Person` records (`marital_status = DIVORCED`, increments `version_number`, updates `last_event_id`).

#### `registerDeath(personId, deathDate)`

- **Authorized Roles:** `HOSPITAL_REGISTRAR`, `CIVIL_OFFICE`
- **Preconditions:** `Person.status == ACTIVE`
- **Effect on Data Model:** Records `DEATH` `LifeEvent`; sets `Person.status = DECEASED`, `death_date = deathDate`, increments `version_number`, and updates `last_event_id`; if married, ends the active `SPOUSE` `Relationship` (`status = ENDED`, `end_date = deathDate`, `end_event_id`) and updates the surviving spouse's `Person` record (`marital_status = WIDOWED`, increments `version_number`, updates `last_event_id`).

#### `logCorrection(personId, correctedFields)`

- **Authorized Roles:** `COURT`, `CIVIL_OFFICE`
- **Preconditions:** `Person` exists.
- **Effect on Data Model:** Records a `CORRECTION` `LifeEvent` and updates the corrected fields on `Person` (incrementing `version_number` and updating `last_event_id`) without erasing the erroneous past transaction from the ledger.

### Read Operations

#### `getCurrentProfile(personId)`

- **Authorized Roles:** `CIVIL_OFFICE`, `COURT`, `HOSPITAL_REGISTRAR`
- **Purpose:** Returns the current `Person` record directly from the World State.

#### `getFullHistory(personId)`

- **Authorized Roles:** `CIVIL_OFFICE`, `COURT`
- **Purpose:** Returns all committed `LifeEvent` transactions for `personId` ordered chronologically by chain order / `recorded_at`.

#### `getProfileAsOf(personId, targetDate)`

- **Authorized Roles:** `CIVIL_OFFICE`, `COURT`
- **Purpose:** Point-in-time query that reconstructs the `Person` state on `targetDate` by replaying all `LifeEvent` transactions for `personId` with `event_date <= targetDate`.

#### `getCensusSnapshot(targetDate, region)`

- **Authorized Roles:** `CENSUS_AUDITOR`, `CIVIL_OFFICE`
- **Purpose:** Aggregates all `Person` records alive on `targetDate` (born on/before, not deceased before) filtered by their reconstructed historical `address` on that date (via ledger replay or a local analytical index).

## Validation Rules

### Domain Rules

These rules define the legal, lifecycle, and data-integrity invariants of the Personal Data Registry. They are enforced by the registry's smart-contract logic independently of the underlying blockchain mechanics.

#### Identity & Lifecycle

- **D1 — Unique Birth Registration:** A `Person` record is created exclusively via `registerBirth` with a globally unique, immutable `person_id`. Duplicate `person_id` registrations are rejected.
- **D2 — Immutable Core Identity:** `person_id`, `birth_date`, `birth_place`, and `created_at` cannot be altered by standard updates once registered.
- **D3 — One-Way Lifecycle Transition:** `Person.status` starts as `ACTIVE` and can only transition to `DECEASED` via `registerDeath`. A `DECEASED` person cannot return to `ACTIVE`.
- **D4 — Post-Death Freeze:** Once `Person.status == DECEASED`, all standard state-changing operations (`updatePersonalData`, `recordMarriage`, `recordDivorce`, `registerDeath`) are rejected. Only `logCorrection` is permitted to rectify documented clerical errors.

#### Versioning & History

- **D5 — Strict Append-Only History:** Committed `LifeEvent` transactions and ended `Relationship` records are never overwritten or deleted; complete historical profiles are preserved by the immutable transaction log.
- **D6 — Sequential Versioning:** A `Person` record starts with `version_number = 1` at `BIRTH`. Every subsequent accepted transaction affecting that person increments `version_number` by `1` and updates `last_event_id`.
- **D7 — Corrections Preserve Errors:** `logCorrection` never erases or edits an erroneous past transaction; it appends a new `CORRECTION` `LifeEvent` to the ledger and updates the current `Person` World State so the full audit trail remains intact.

#### Relationships & Marital Status

- **D8 — Valid Parent Links:** Any parent `person_id` referenced during `registerBirth` must already exist in `Person` (and cannot reference the newborn itself).
- **D9 — Monogamous Active Marriage:** `recordMarriage` requires two distinct `Person` records that are both `ACTIVE` and have no existing `ACTIVE` `SPOUSE` `Relationship`.
- **D10 — Active Marriage Required for Divorce:** `recordDivorce` is valid only if the referenced `relationship_id` exists, has `relation_type == SPOUSE`, and has `status == ACTIVE`.
- **D11 — Synchronized Marital State:** Every `MARRIAGE`, `DIVORCE`, or `DEATH` affecting a married citizen must atomically update both the `SPOUSE` `Relationship` (`ACTIVE` ↔ `ENDED`) and the affected citizens' `Person.marital_status` (`MARRIED`, `DIVORCED`, or `WIDOWED` for a surviving spouse).

#### Temporal Consistency

- **D12 — No Future Events:** `event_date` cannot be later than `recorded_at` (no future-dated births, marriages, divorces, or deaths).
- **D13 — Chronological Life Bounds:** `death_date` must be on or after `birth_date` (`death_date >= Person.birth_date`). Similarly, a relationship's `end_date` must be on or after its `start_date`, and no `LifeEvent` for a person may predate their `birth_date`.

#### Authorization & Access Control

- **D14 — Registered & Active Authority:** `authority_id` must exist in `Authority` with `is_active == true`. Revoked or unknown authorities cannot submit transactions.
- **D15 — Role-Scoped Permissions:** An `Authority` may invoke only the `operation` / `event_type` permitted for its `role` per the Write and Read Operations rules (e.g., `HOSPITAL_REGISTRAR` can invoke `registerBirth` and `registerDeath`, `COURT` can invoke `recordDivorce` and `logCorrection`, and `CENSUS_AUDITOR` is restricted to read-only statistical queries such as `getCensusSnapshot`).

### Transaction Validation Rules

- **T1 — Schema & Size Limit:** All required transaction and `LifeEvent` payload fields are present with valid types; total transaction size is at most 4 KB.
- **T2 — Canonical Hash Integrity:** `tx_id` equals the cryptographic hash of the canonical transaction bytes.
- **T3 — Valid Signature:** `signature` is valid for the `public_key` registered to `authority_id`.
- **T4 — Replay Protection:** `tx_id` is not already present in the ledger.
- **T5 — Optimistic Concurrency Control:** Every entry in `expected_versions` matches the affected record's current `version_number` (`0` for a newly created record), preventing conflicting concurrent updates.
- **T6 — Domain Compliance:** The operation satisfies all Domain Rules (**D1–D15**).

**T1–T5** are generic blockchain-layer rules; **T6** and **D1–D15** enforce the Personal Data Registry's business logic.
