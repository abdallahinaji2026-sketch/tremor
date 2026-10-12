# Analog coverage summary

A re-run of the analog/confound coverage over `ledger_seed/events.yaml` after the
backlog landing (the three 2023-2025 Hormuz seizures added). Seventeen gated
events. The numbers come from the same modules the report build uses, so the
analog pool here is the pool the report sees: candidates that are strictly prior,
with same-cluster and confounded candidates excluded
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
| advantage_sweet_seizure_2023 | vessel_seizure | hormuz_seizures_2023_24 | 4 | 4 | insufficient_data | 2 | 0 |
| niovi_seizure_2023 | vessel_seizure | hormuz_seizures_2023_24 | 5 | 4 | insufficient_data | 2 | 0 |
| galaxy_leader_seizure_2023 | vessel_seizure | red_sea_2023_24 | 6 | 6 | ok | 3 | 0 |
| red_sea_carrier_suspension_2023_12 | carrier_route_suspension | red_sea_2023_24 | 7 | 6 | ok | 3 | 0 |
| st_nikolas_seizure_2024 | vessel_seizure | hormuz_seizures_2023_24 | 8 | 6 | ok | 3 | 0 |
| us_uk_strikes_houthis_2024_01 | military_strike_near_route | red_sea_2023_24 | 9 | 6 | ok | 3 | 1 |
| rubymar_attack_2024 | vessel_attack | red_sea_2023_24 | 10 | 6 | ok | 3 | 1 |
| msc_aries_seizure_2024 | vessel_seizure | hormuz_seizures_2023_24 | 11 | 8 | ok | 3 | 0 |
| tutor_attack_2024 | vessel_attack | red_sea_2023_24 | 12 | 6 | ok | 3 | 2 |
| sounion_attack_2024 | vessel_attack | red_sea_2023_24 | 13 | 6 | ok | 3 | 2 |
| magic_seas_attack_2025 | vessel_attack | red_sea_2025_resumption | 14 | 12 | ok | 4 | 2 |
| eternity_c_attack_2025 | vessel_attack | red_sea_2025_resumption | 15 | 12 | ok | 4 | 2 |
| talara_seizure_2025 | vessel_seizure | hormuz_seizures_2023_24 | 16 | 10 | ok | 3 | 2 |

## Summary

- **events per subtype** — vessel_attack 7, vessel_seizure 7, blockage_accident 1,
  carrier_route_suspension 1, military_strike_near_route 1.
- **distinct cluster_ids** — 4: `gulf_of_oman_2019`, `hormuz_seizures_2023_24`,
  `red_sea_2023_24`, `red_sea_2025_resumption`.
- **events reaching MIN_ANALOGS (5+)** — 11.
- **insufficient_data events** — 6: fujairah_sabotage_2019,
  gulf_of_oman_attacks_2019, stena_impero_seizure_2019, ever_given_2021,
  advantage_sweet_seizure_2023, niovi_seizure_2023.
- **total excluded as confounded** — 12 across 7 targets: us_uk_strikes_houthis_2024_01
  and rubymar_attack_2024 (1 each), then tutor_attack_2024, sounion_attack_2024,
  magic_seas_attack_2025, eternity_c_attack_2025 and talara_seizure_2025 (2 each).

The six `insufficient_data` events are all early in the ledger. The three 2019
Gulf of Oman rows land at the very start and have 0–2 strictly-earlier events, so
they cannot reach five analogs; `ever_given_2021` draws only three, and the two
2023 Hormuz seizures (`advantage_sweet_seizure_2023`, `niovi_seizure_2023`) each
draw four. That is a property of the ledger's shape, not a defect in the new
rows: they become usable as *analogs* for later targets (they appear in later
events' pools) while remaining without enough analogs of their own.

The 12 confounded exclusions are the candidates the analog engine drops by default
because they are flagged `confounded`. `us_uk_strikes_houthis_2024_01` and
`rubymar_attack_2024` each lose one; the five later targets lose two. The one new
flag is `st_nikolas_seizure_2024`, which sits one day before the US/UK Houthi
strikes (`us_uk_strikes_houthis_2024_01`): within the ±2-session confound radius,
so it is excluded from later targets' pools. `msc_aries_seizure_2024` (same day as
Iran's strike on Israel) and the two 2025 Red Sea rows keep their earlier flags.
