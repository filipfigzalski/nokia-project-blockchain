# nokia-project-blockchain

## Personal Data Registry on a Blockchain – Specification

Backlog item 3 (Sprint 2). This document defines how a registry of personal data (births, address changes, marriages, deaths) is stored and changed in a blockchain database. It is a concept-level specification, not an implementation.

## 1. Principles

- **Events, not records.** The chain stores only changes. The current data of a person is rebuilt by replaying all events in chain order.
- **Append-only.** Nothing is overwritten or deleted. Mistakes are fixed by a new correction event.
- **Signer per event type.** Each event type has a fixed set of allowed signers, so, for example, only a hospital or registry office can record a death.
- **Payload-agnostic engine.** Hashing, signatures, blocks and chain links do not depend on the payload. Registry rules are a separate validation layer.

## 2. Records

| record_id | Current value |
| --- | --- |
| `person/<uuid>` | name, birth date, birth place, parents, address, person_pubkey, death date, closed |
| `marriage/<uuid>` | spouse ids, marriage date, status (married / divorced), divorce date |
| `authority/<pubkey>` | role (hospital, registry_office, court), active |

A marriage is its own record, so it is written in one transaction instead of two updates that could land in different blocks.

## 3. Transaction

| Field | Meaning |
| --- | --- |
| `tx_id` | SHA-256 (hex) of the canonical bytes of all fields except `signature` |
| `type` | event type (section 4) |
| `record_id` | the record the event applies to |
| `prev_tx` | `tx_id` of the last event on this record; `null` when the record is created |
| `payload` | JSON object with only the fields that change |
| `signer_pubkey` | public key of the signer |
| `timestamp` | Unix time |
| `nonce` | integer, so two identical events get different ids |
| `signature` | Ed25519 signature over the canonical bytes |

- Canonical bytes: JSON, UTF-8, keys sorted, no spaces.
- A whole transaction must be at most 4 KB. Large documents (scans, certificates) stay off-chain and are referenced by their hash.

## 4. Event types

| type | Creates / changes | payload | Allowed signer |
| --- | --- | --- | --- |
| `BIRTH` | creates `person/<uuid>` | name, birth date, place, parents, person_pubkey, birth_certificate_hash | a parent |
| `ADDRESS_CHANGE` | person | address | the person (`person_pubkey`) |
| `NAME_CHANGE` | person | name | registry_office |
| `DEATH` | person, sets closed | death date | hospital, registry_office |
| `CORRECTION` | person | corrected fields, id of the corrected tx | registry_office |
| `MARRIAGE` | creates `marriage/<uuid>` | spouse ids, date | registry_office |
| `DIVORCE` | marriage | date | court |
| `ADD_AUTHORITY` | creates `authority/<pubkey>` | role | root |
| `REMOVE_AUTHORITY` | authority, sets inactive | none | root |

The root public key is written in the genesis block. A lost `person_pubkey` is replaced with a `CORRECTION`.

**Birth and the child's key.** As in a Korean birth registration, a parent registers the birth. The parent creates the child's key pair, signs `BIRTH` with their own key, and attaches the hash of the hospital's birth certificate. The parent keeps the child's private key until the child is an adult, then hands it over.

## 5. Block

| Field | Meaning |
| --- | --- |
| `height` | 0 for the genesis block, then +1 |
| `prev_hash` | SHA-256 of the previous block header |
| `merkle_root` | Merkle root over the `tx_id`s of the block |
| `timestamp` | Unix time |
| `producer_pubkey` | the authority that produced the block |
| `signature` | producer's signature over the header |

The body is the ordered list of transactions. Changing any old event changes its block's Merkle root and every later `prev_hash`, so tampering is visible.

## 6. Consensus: Proof of Authority

- Only active `registry_office` authorities produce blocks.
- They take turns: the producer for height `h` is entry `h mod n` of the authority list sorted by public key.
- On a fork, nodes follow the longest valid chain. Transactions from the dropped block go back to the pending pool.

## 7. World state

Each node starts from an empty state and applies the blocks in order. For every record it keeps the current value, `head` (the last `tx_id`), and the history (all `tx_id`s, oldest first). On a chain switch the node replays the new chain.

## 8. Validation rules

**Transaction**

1. **V1** All fields are present with the right types; size is at most 4 KB.
2. **V2** `tx_id` equals the hash of the canonical bytes.
3. **V3** `signature` is valid for `signer_pubkey`.
4. **V4** `tx_id` is not already in the chain.
5. **V5** `prev_tx` equals the record's current `head` (`null` for a new record).
6. **V6** The signer is allowed for this `type` (section 4) and, if an authority, is active.
7. **V7** The event makes sense for the record:
    - a birth is signed by one of the listed parents; a creating event needs a new `record_id`;
    - a closed person accepts only `CORRECTION`;
    - `MARRIAGE`: both persons exist, are alive, are different, and have no active marriage;
    - `DIVORCE`: the marriage is active;
    - dates are not in the future, and a death date is not before the birth date.

**Block**

1. **B1** `prev_hash` matches the previous header.
2. **B2** `merkle_root` matches the transactions.
3. **B3** `producer_pubkey` is the scheduled producer and `signature` is valid.
4. **B4** `timestamp` is later than the previous block's.
5. **B5** Every transaction passes V1–V7, applied in order.

V1–V5 and B1–B4 are generic. V6–V7 are the registry layer.

## 9. Example

| Block | type | record_id | Signed by |
| --- | --- | --- | --- |
| 12 | `BIRTH` Anna | `person/a1` | Anna's mother |
| 40 | `ADDRESS_CHANGE` Kraków | `person/a1` | Anna |
| 95 | `MARRIAGE` Anna and Piotr | `marriage/m7` | registry office |
| 96 | `NAME_CHANGE` Anna Nowak | `person/a1` | registry office |
| 210 | `DEATH` | `person/a1` | hospital |

## 10. Open questions

- **Read access:** can everyone read the registry, or only authority nodes?
