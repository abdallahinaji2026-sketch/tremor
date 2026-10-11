# Analog coverage summary

A re-run of the analog/confound coverage over `ledger_seed/events.yaml` after the
step-4 landing. Fourteen gated events. The numbers come from the same modules the
report build uses, so the analog pool here is the pool the report sees: candidates
that are strictly prior, with same-cluster and confounded candidates excluded
(`tremor.report.pipeline._match_all_analogs` / `_confounded_exclusions`,
`tremor.analog.matching.independent_analog_count`). `MIN_ANALOGS = 5`.

Column meanings:

- **earlier** — strictly-earlier gated events: the whole candidate pool.
- **analogs** — matched analogs that survive the same-cluster and confounded exclusions.
- **status** — `ok` when `analogs >= MIN_ANALOGS`, else `insufficient_data`.
- **indep** — distinct `cluster_id`s among the matched analogs (`n/a` = none has one).
- **excl_conf** — candidates dropped from this target's pool *only* because they are
  flagged confounded (the number the report's Limits box shows).

| event_id | subtype | cluster_id | earlier | analogs | status | indep | excl_conf |
|---|---|---:|---:|---:|---|---:|---:|
| fujairah_sabotage_2019 | vessel_attack | gulf_of_oman_2019 | 0 | 0 | insufficient_data | n/a | 0 |
| gulf_of_oman_attacks_2019 | vessel_attack | gulf_of_oman_2019 | 1 | 0 | insufficient_data | n/a | 0 |
| stena_impero_seizure_2019 | vessel_seizure | gulf_of_oman_2019 | 2 | 0 | insufficient_data | n/a | 0 |
| ever_given_2021 | blockage_accident | — | 3 | 3 | insufficient_data | 1 | 0 |
| niovi_seizure_2023 | vessel_seizure | hormuz_seizures_2023_24 | 4 | 4 | insufficient_data | 2 | 0 |
| galaxy_leader_seizure_2023 | vessel_seizure | red_sea_2023_24 | 5 | 5 | ok | 3 | 0 |
| red_sea_carrier_suspension_2023_12 | carrier_route_suspension | red_sea_2023_24 | 6 | 5 | ok | 3 | 0 |
| us_uk_strikes_houthis_2024_01 | military_strike_near_route | red_sea_2023_24 | 7 | 5 | ok | 3 | 0 |
| rubymar_attack_2024 | vessel_attack | red_sea_2023_24 | 8 | 5 | ok | 3 | 0 |
| msc_aries_seizure_2024 | vessel_seizure | hormuz_seizures_2023_24 | 9 | 8 | ok | 3 | 0 |
| tutor_attack_2024 | vessel_attack | red_sea_2023_24 | 10 | 5 | ok | 3 | 1 |
| sounion_attack_2024 | vessel_attack | red_sea_2023_24 | 11 | 5 | ok | 3 | 1 |
| magic_seas_attack_2025 | vessel_attack | red_sea_2025_resumption | 12 | 11 | ok | 4 | 1 |
| eternity_c_attack_2025 | vessel_attack | red_sea_2025_resumption | 13 | 11 | ok | 4 | 1 |

## Summary

- **events per subtype** — vessel_attack 7, vessel_seizure 4, blockage_accident 1,
  carrier_route_suspension 1, military_strike_near_route 1.
- **distinct cluster_ids** — 4: `gulf_of_oman_2019`, `hormuz_seizures_2023_24`,
  `red_sea_2023_24`, `red_sea_2025_resumption`.
- **events reaching MIN_ANALOGS (5+)** — 9.
- **insufficient_data events** — 5: fujairah_sabotage_2019,
  gulf_of_oman_attacks_2019, stena_impero_seizure_2019, ever_given_2021,
  niovi_seizure_2023.
- **total excluded as confounded** — 4: tutor_attack_2024, sounion_attack_2024,
  magic_seas_attack_2025, eternity_c_attack_2025 (one each).

The five `insufficient_data` events are all early in the ledger. The three 2019
Gulf of Oman rows land at the very start and have 0–2 strictly-earlier events, so
they cannot reach five analogs. That is a property of a 14-event ledger, not a
defect in the new rows: they become usable as *analogs* for later targets (they
appear in later events' pools) while remaining without analogs of their own.
