# Personal Data Registry

## Key Idea: Records vs. Transactions

The registry separates **transactions** (the immutable ledger) from **records** (the derived current state):

- **Transactions:** Signed, append-only instructions from an `Authority` (e.g., `registerBirth`, `registerDeath`). Once committed, they are never modified or deleted.
- **Records:** The local World State (`Person`, `Relationship`, `Authority`) built by executing transactions in order, enabling fast queries and rule validation.

Updates only mutate the local record view; the underlying transaction chain stays intact and can deterministically rebuild any historical or current record from the genesis block.

## Records (World State)

### `Person`

Created once at birth. Holds both the immutable identity fields and the citizen's current mutable attributes in the World State. Full historical states are preserved in the transaction ledger.

| Attribute        | Type      | Constraints          | Description                                          |
| :--------------- | :-------- | :------------------- | :--------------------------------------------------- |
| `person_id`      | `UUID`    | **PK**, Immutable    | Permanent unique citizen identifier                  |
| `first_name`     | `String`  | Not Null             | Current legal given name(s)                          |
| `last_name`      | `String`  | Not Null             | Current legal family name                            |
| `birth_date`     | `Date`    | Immutable, Not Null  | Official date of birth                               |
| `death_date`     | `Date`    | Nullable             | Set when death is registered                         |
| `address`        | `Object`  | Not Null             | Current street, city, postal code, country           |
| `version_number` | `Integer` | Not Null, Sequential | Starts at `1` at birth; increments by `1` per update |

Lifecycle state is derived from `death_date`: `null` means active; a date means deceased. Current marriage information is derived from an active `SPOUSE` `Relationship`, rather than stored on `Person`. The model does not maintain separate single, divorced, or widowed classifications.

### `Relationship`

Tracks legal family ties across time without deleting ended relationships (such as a divorce).

| Attribute         | Type   | Constraints       | Description                                          |
| :---------------- | :----- | :---------------- | :--------------------------------------------------- |
| `relationship_id` | `UUID` | **PK**            | Unique identifier for this relationship              |
| `person_a_id`     | `UUID` | **FK** → `Person` | Parent for `PARENT_CHILD`; either spouse otherwise   |
| `person_b_id`     | `UUID` | **FK** → `Person` | Child for `PARENT_CHILD`; the other spouse otherwise |
| `relation_type`   | `Enum` | Not Null          | `PARENT_CHILD`, `SPOUSE`                             |
| `start_date`      | `Date` | Not Null          | Date relationship began                              |
| `end_date`        | `Date` | Nullable          | Date marriage ended through divorce or death         |

Relationship state is derived from `end_date`: `null` means active; a date means ended. Parent–child links are directional and permanent in this project, so their `end_date` remains `null`, including after either person's death. Spouse links are symmetric: swapping the two people does not represent a different marriage.

Ended relationships are never reopened; remarriage creates a new `relationship_id`, even between the same people. Guardianship is outside the project's scope. Establishing and ending transactions are retrieved from the ledger by `relationship_id`.

### `Authority`

Identifies government offices allowed to submit registry transactions.

| Attribute      | Type     | Constraints      | Description                                                                   |
| :------------- | :------- | :--------------- | :---------------------------------------------------------------------------- |
| `authority_id` | `UUID`   | **PK**           | Unique office or registrar ID                                                 |
| `name`         | `String` | Not Null         | Official name (e.g., _"Civil Registry Office"_)                               |
| `public_key`   | `String` | Not Null, Unique | Cryptographic public key used to identify the authority and verify signatures |

The fixed set of authorities is defined in the genesis state. Each authority has one public key and may invoke any write operation; authority records remain unchanged throughout the chain. Role-based permissions, authority registration, revocation, key rotation, and geographic permission checks are outside the project's scope. Private keys stay outside the registry.

Historical transaction verification uses the same authority configuration from genesis.

## Transactions

Validated transactions are not stored as loose rows; they are packaged into cryptographically linked **blocks** that form an append-only ledger replicated across all participating government nodes.

### Transaction Structure

| Attribute    | Description                                              |
| :----------- | :------------------------------------------------------- |
| `tx_id`      | Hash identifying the transaction.                        |
| `payload`    | Opaque string, interpreted as JSON by the registry only. |
| `public_key` | Signer's public key; identifies a known authority.       |
| `signature`  | Signature over `tx_id`.                                  |

The parsed payload contains:

| Attribute           | Description                                                     |
| :------------------ | :-------------------------------------------------------------- |
| `operation`         | Write operation to execute.                                     |
| `data`              | Operation-specific arguments.                                   |
| `expected_versions` | Expected version of each affected person; `0` for a new person. |
| `recorded_at`       | Authority-supplied recording timestamp.                         |

Notation such as `payload.data` refers to the parsed JSON.

```text
tx_id = hash(encode_pair(payload, public_key))
signature = sign(private_key, tx_id)
```

`encode_pair` deterministically encodes the exact payload string and public key without ambiguity (not plain concatenation). Serialize once; never re-serialize JSON before hashing. Execution and replay follow ledger order, not `recorded_at`.

## Operations

### Write Operations

Each accepted write commits one transaction, identified by `tx_id`, containing the operation and its arguments. Its data identifies every relationship created or ended: new IDs for parent–child links and marriages, or the existing marriage ID for divorce or death.

Supplied dates (`birth_date`, `date`, or `deathDate`) are recorded facts, not instructions to reorder state changes. Every operation updates the World State in ledger order.

- `registerBirth(personData, parents)` -> Creates a person and links known parents.
- `updatePersonalData(personId, newFields)` -> Updates a living person's name or address.
- `recordMarriage(personA, personB, date)` -> Creates a spouse relationship.
- `recordDivorce(relationshipId, date)` -> Ends an active marriage.
- `registerDeath(personId, deathDate)` -> Records death and ends any active marriage.
- `logCorrection(personId, correctedFields)` -> Corrects names or addresses, including after death, without erasing history.

For version checks, version increments, and person history, birth affects only the newborn; updates and corrections affect their subject; marriage and divorce affect both spouses; death affects the deceased and any surviving spouse. Creating parent–child links does not change parent records or versions.

### Read Operations

- `getCurrentProfile(personId)` -> Returns the current person record.
- `getFullHistory(personId)` -> Returns all transactions affecting a person in chain order.
- `getProfileAsOf(personId, targetDate)` -> Reconstructs a profile from transactions recorded on or before the given date.
- `getCensusSnapshot(targetDate, region)` -> Aggregates people alive in a region on the given date, using the state recorded by that date.

Historical queries replay transactions in chain order, including only those whose `payload.recorded_at` is on or before the target date. Later registrations or corrections do not retroactively change earlier snapshots. The cutoff uses the authority-supplied timestamp, not an independently trusted clock.

## Validation Rules

Before commitment, transactions pass all three layers' checks and are applied sequentially against the state produced by preceding transactions, including those in the same block. Failed transactions are rejected without changing state.

### Blockchain Layer

These checks treat `payload` as an opaque string and do not depend on the registry's JSON schema or World State.

- **B1 -> Envelope Schema & Size Limit:** The four required transaction fields (`tx_id`, `payload`, `public_key`, `signature`) are present with valid envelope types, including a string `payload`; total encoded transaction size is at most 4 KB, measured in bytes.
- **B2 -> Exact-String Hash Integrity:** `tx_id == hash(encode_pair(payload, public_key))`, using the exact stored payload string without JSON parsing or re-serialization; `tx_id` and `signature` are excluded from the hash input.
- **B3 -> Valid Signature:** `signature` is a valid signature over `tx_id` under the transaction's `public_key`. Authority recognition is enforced by R2.
- **B4 -> Replay Protection:** `tx_id` is not already present in the ledger. This does not detect semantically equivalent payload strings with different transaction IDs.

### Registry Layer

These rules govern payload interpretation, trusted writers, and consistent World State updates.

- **R1 -> Payload Schema:** The payload must parse as a JSON object with valid required fields (`operation`, `data`, `expected_versions`, `recorded_at`) and valid operation-specific arguments. Malformed JSON and invalid schemas are rejected before version checks or execution.
- **R2 -> Known Authority:** The verified signing key must match a unique authority in the genesis state.
- **R3 -> Optimistic Concurrency Control:** `payload.expected_versions` covers every affected person, and each entry matches the record's current `version_number` (`0` for a newly created record).
- **R4 -> Sequential Versions:** A person's `version_number` starts at `1` and increments by `1` for each subsequent accepted transaction affecting them.
- **R5 -> Atomic Updates:** All person and relationship changes made by a transaction succeed or fail together.

### Domain Layer

These rules define valid identity, lifecycle, and family relationships.

- **D1 -> Unique, Immutable Identity:** Only `registerBirth` creates a person. The `person_id` must be unique; neither it nor `birth_date` can change afterward.
- **D2 -> Death Lifecycle:** `death_date` starts as `null` and can be set once via `registerDeath`. After death, only `logCorrection` may change the person's record.
- **D3 -> Limited Updates and Corrections:** `updatePersonalData` and `logCorrection` may change only `first_name`, `last_name`, and `address` on an existing person. Corrections cannot change identity, lifecycle dates, or relationships.
- **D4 -> Valid Parents:** Referenced parents must already exist and cannot be the newborn. Links run from parent to child, start on the child's birth date, and remain permanent.
- **D5 -> Valid Marriage:** Marriage requires two distinct, living people, neither of whom has an active spouse relationship in either participant position.
- **D6 -> Valid Divorce:** Divorce requires an existing `SPOUSE` relationship with `end_date == null`.
- **D7 -> Date Ordering:** Death cannot precede birth, and relationship end cannot precede start. Supplied operation dates cannot precede an affected person's birth; updates and corrections use the date of `payload.recorded_at` for this check.
