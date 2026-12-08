# <nokia-project-blockchain>

# Personal Data Registry – Mapping onto the Generic Blockchain

Backlog item 3 (Sprint 2). This document maps the personal data registry onto the generic blockchain defined in [Generic Blockchain – Data Model Design](Generic%20Blockchain%20–%20Data%20Model%20Design.md). The engine's transaction and block formats stay as they are. One rule, T5, needs an extension (sections 3 and 4).

## 1. Records

The registry uses two kinds of record.

| record_id | Current value (world state) |
| --- | --- |
| `person/<uuid>` | name, birth date, birth place, parents, address, person_pubkey, death date |
| `marriage/<uuid>` | the two person ids, marriage date, status (married / divorced), divorce date |

Marital status lives in a separate `marriage` record, so a marriage is one transaction instead of two updates that could land in different blocks.

## 2. Events as transactions

Each registry event is one transaction. The `payload` holds an `event` field and only the fields that change.

| Event | op | record_id | payload |
| --- | --- | --- | --- |
| Birth | CREATE | `person/<uuid>` | `event: birth`, name, birth date, place, parents, person_pubkey |
| Name change | UPDATE | `person/<uuid>` | `event: name_change`, name |
| Address change | UPDATE | `person/<uuid>` | `event: address_change`, address |
| Death | UPDATE | `person/<uuid>` | `event: death`, death date |
| Correction | UPDATE | `person/<uuid>` | `event: correction`, corrected fields |
| Marriage | CREATE | `marriage/<uuid>` | spouses, date |
| Divorce | UPDATE | `marriage/<uuid>` | `status: divorced`, date |

DELETE and TRANSFER are not used. Registry records are never removed; a death closes the record instead.

## 3. Who may sign

The current T5 lets only the record owner change a record. That does not fit a registry: a person cannot register their own birth or death. Instead, each event has its allowed signers.

| Event | Allowed signer |
| --- | --- |
| Birth, death | hospital or registry office |
| Address change | the person (`person_pubkey`) |
| Name change, correction, marriage | registry office |
| Divorce | court |

Authorities are records too: `authority/<pubkey>` with a role (hospital, registry office, court). Only the root key, placed in the genesis block, may create or remove them. A lost `person_pubkey` is replaced by the registry office with a correction.

## 4. Validation rules

The generic rules T1–T7 still apply, except T5, which becomes:

- **T5'** The signer is allowed for this event (section 3), and the record exists and is not closed.

Registry-specific rules on top:

- **R1** `event` is one of the events in section 2.
- **R2** After a death, only a correction is accepted.
- **R3** Marriage: both persons exist, are alive, are different, and have no active marriage.
- **R4** Dates are not in the future, and the death date is not before the birth date.

## 5. Example

| Block | op | Event | Signed by |
| --- | --- | --- | --- |
| 12 | CREATE `person/a1` | birth of Anna | hospital |
| 40 | UPDATE `person/a1` | address: Kraków | Anna |
| 95 | CREATE `marriage/m7` | Anna and Piotr | registry office |
| 96 | UPDATE `person/a1` | name: Anna Nowak | registry office |
| 210 | UPDATE `person/a1` | death | hospital |

## 6. Changes to the generic design and open questions

- **T5:** make authorization a pluggable rule, so the registry can use roles instead of a single owner.
- **UPDATE payload:** the registry sends only changed fields, so the world state must merge them into the current value.
- **Consensus:** the current design uses Proof of Work. A registry run by known institutions could use Proof of Authority instead. To decide.
- **Privacy (GDPR):** store only hashes or encrypted payloads on-chain, as already listed in the generic design's limitations?
