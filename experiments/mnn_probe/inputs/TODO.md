# Inputs TODO: article text for the MNN extraction probe

The curated file `ledger_seed/curation_vessel_attack_vessel_seizure.yaml`
stores a headline, date, sources and labels for each row, but **not the article
body**. This probe does not scrape. It therefore runs on the stored headline
unless a human pastes the source article into `inputs/articles/<id>.txt`.

- Rows in the curated file: **14**
- Article text available now: **0**
- Rows currently runnable on a headline: **14**

To strengthen the probe:

1. Paste the full article text (UTF-8, plain text) into
   `inputs/articles/<id>.txt`, one file per row.
2. Run `python experiments/mnn_probe/build_inputs.py` to refresh the manifest.
3. Re-run `python experiments/mnn_probe/run_all.py`.

`run_probe.py` records `input_kind` as `article` or `headline` for every run, so
headline-only and article-backed results are never mixed silently.

---

### `galaxy_leader_seizure_2023`

**Stored headline:** Galaxy Leader seized by Houthi forces

**Full article text:** NOT PASTED

Paste into `inputs/articles/galaxy_leader_seizure_2023.txt`

<details><summary>Source URLs</summary>

  - https://www.ukmto.org/-/media/ukmto/warnings/indian-ocean/2023/nov/ukmto-warning-002-nov-23.pdf
  - https://www.reuters.com/world/middle-east/israel-says-houthis-seize-ship-red-sea-no-israelis-among-owners-or-crew-2023-11-19/
  - https://gcaptain.com/red-sea-crisis-a-timeline-of-maritime-chaos-over-the-past-year/
  - https://www.voiceofemirates.com/en/politics/2026/08/20/exclusive-the-houthis-who-do-not-own-a-sea-how-did-a-land-group-transform-into-a-force-that-threatens-the-worlds-fleet/

</details>

### `rubymar_attack_2024`

**Stored headline:** Rubymar struck in the Bab el-Mandeb and later sinks

**Full article text:** NOT PASTED

Paste into `inputs/articles/rubymar_attack_2024.txt`

<details><summary>Source URLs</summary>

  - https://www.ukmto.org/-/media/ukmto/warnings/indian-ocean/2024/feb/20240218-ukmto-warning-incident-032-update-001.pdf
  - https://www.reuters.com/world/yemens-houthis-say-ship-attacked-gulf-aden-may-sink-2024-02-19/
  - https://gcaptain.com/list-notable-houthi-attacks-on-merchant-ships-in-the-red-sea/
  - https://www.voiceofemirates.com/en/politics/2026/08/20/exclusive-the-houthis-who-do-not-own-a-sea-how-did-a-land-group-transform-into-a-force-that-threatens-the-worlds-fleet/

</details>

### `tutor_attack_2024`

**Stored headline:** Tutor attacked with an explosive boat in the Red Sea

**Full article text:** NOT PASTED

Paste into `inputs/articles/tutor_attack_2024.txt`

<details><summary>Source URLs</summary>

  - https://www.reuters.com/world/middle-east/merchant-ship-hit-by-small-vessel-red-sea-ukmto-says-2024-06-12/
  - https://gcaptain.com/red-sea-crisis-a-timeline-of-maritime-chaos-over-the-past-year/
  - https://www.bairdmaritime.com/security/incidents/piracy/factbox-summary-of-houthi-terror-attacks-on-merchant-ships-in-the-red-sea

</details>

### `sounion_attack_2024`

**Stored headline:** Sounion attacked and set ablaze in the Red Sea

**Full article text:** NOT PASTED

Paste into `inputs/articles/sounion_attack_2024.txt`

<details><summary>Source URLs</summary>

  - https://www.ukmto.org/-/media/ukmto/warnings/indian-ocean/2024/aug/20240821-incident-110-warning---attack---update-001.pdf
  - https://www.reuters.com/world/middle-east/tanker-reports-attack-off-yemens-hodeidah-ukmto-says-2024-08-21/
  - https://gcaptain.com/list-notable-houthi-attacks-on-merchant-ships-in-the-red-sea/
  - https://www.bairdmaritime.com/security/incidents/piracy/factbox-summary-of-houthi-terror-attacks-on-merchant-ships-in-the-red-sea

</details>

### `magic_seas_attack_2025`

**Stored headline:** Magic Seas attacked by small craft off Yemen

**Full article text:** NOT PASTED

Paste into `inputs/articles/magic_seas_attack_2025.txt`

<details><summary>Source URLs</summary>

  - https://www.ukmto.org/-/media/ukmto/products/20250706-ukmto_warning_incident_026-25-oshmg-uo.pdf
  - https://www.reuters.com/world/middle-east/ukmto-reports-small-vessels-opened-fire-another-vessel-off-yemens-hodeidah-2025-07-06/
  - https://www.hrw.org/news/2025/07/23/yemen-houthis-attacks-on-cargo-ships-apparent-war-crimes
  - https://www.dhakatribune.com/world/middle-east/386094/the-houthi%E2%80%99s-most-dangerous-red-sea-attacks-on

</details>

### `eternity_c_attack_2025`

**Stored headline:** Eternity C attacked in the Red Sea; crew killed

**Full article text:** NOT PASTED

Paste into `inputs/articles/eternity_c_attack_2025.txt`

<details><summary>Source URLs</summary>

  - https://www.ukmto.org/-/media/ukmto/products/20250707-ukmto_warning_incident_027-25-oshmg-uo.pdf
  - https://www.reuters.com/world/two-crew-dead-after-attack-greek-vessel-red-sea-liberian-shipping-delegation-2025-07-08/
  - https://gcaptain.com/list-notable-houthi-attacks-on-merchant-ships-in-the-red-sea/
  - https://www.hrw.org/news/2025/07/23/yemen-houthis-attacks-on-cargo-ships-apparent-war-crimes

</details>

### `advantage_sweet_seizure_2023`

**Stored headline:** Advantage Sweet seized by Iran in the Gulf of Oman

**Full article text:** NOT PASTED

Paste into `inputs/articles/advantage_sweet_seizure_2023.txt`

<details><summary>Source URLs</summary>

  - https://www.thenationalnews.com/mena/2023/04/27/irans-irgc-seizes-marshall-islands-flagged-tanker-in-gulf-of-oman/
  - https://www.aljazeera.com/news/2023/4/27/iran-seizes-oil-tanker-trying-to-flee-in-gulf-waters

</details>

### `niovi_seizure_2023`

**Stored headline:** Niovi seized by Iran in the Strait of Hormuz

**Full article text:** NOT PASTED

Paste into `inputs/articles/niovi_seizure_2023.txt`

<details><summary>Source URLs</summary>

  - https://www.reuters.com/world/second-oil-tanker-week-seized-by-iran-gulf-us-navy-2023-05-03/
  - https://gulfnews.com/world/mena/us-navy-iran-seizes-oil-tanker-in-strait-of-hormuz-1.95508999
  - https://www.globalsecurity.org/wmd/library/news/iran/2023/iran-230503-irna01.htm

</details>

### `st_nikolas_seizure_2024`

**Stored headline:** St Nikolas seized by Iran in the Gulf of Oman

**Full article text:** NOT PASTED

Paste into `inputs/articles/st_nikolas_seizure_2024.txt`

<details><summary>Source URLs</summary>

  - https://www.bbc.com/news/world-middle-east-67948119
  - https://www.theguardian.com/world/2024/jan/11/iran-seizes-oil-tanker-with-links-to-us-in-gulf-of-oman

</details>

### `msc_aries_seizure_2024`

**Stored headline:** MSC Aries seized by Iran in the Strait of Hormuz

**Full article text:** NOT PASTED

Paste into `inputs/articles/msc_aries_seizure_2024.txt`

<details><summary>Source URLs</summary>

  - https://www.ukmto.org/-/media/ukmto/warnings/indian-ocean/2024/apr/ukmto-warning-incident-063-boarding.pdf
  - https://www.reuters.com/world/middle-east/irans-state-news-agency-says-guards-have-seized-msc-aries-vessel-linked-israel-2024-04-13/
  - https://www.reuters.com/world/middle-east/iran-says-msc-aries-vessel-seized-violating-maritime-laws-2024-04-15
  - https://www.nytimes.com/2024/04/13/world/middleeast/iran-seizes-ship-israel-hormuz.html

</details>

### `talara_seizure_2025`

**Stored headline:** Talara seized by Iran near the Strait of Hormuz

**Full article text:** NOT PASTED

Paste into `inputs/articles/talara_seizure_2025.txt`

<details><summary>Source URLs</summary>

  - https://www.aljazeera.com/news/2025/11/15/irgc-says-tanker-seized-near-irans-waters-based-on-judicial-order
  - https://www.bbc.com/news/articles/cze6zxjw3g3o

</details>

### `fujairah_sabotage_2019`

**Stored headline:** Four vessels sabotaged off Fujairah

**Full article text:** NOT PASTED

Paste into `inputs/articles/fujairah_sabotage_2019.txt`

<details><summary>Source URLs</summary>

  - https://www.mofa.gov.ae/en/MediaHub/News/2019/2019/5/13/13-05-2019-UAE-territorial-waters
  - https://www.bbc.com/news/world-middle-east-48245204

</details>

### `gulf_of_oman_attacks_2019`

**Stored headline:** Front Altair and Kokuka Courageous attacked in the Gulf of Oman

**Full article text:** NOT PASTED

Paste into `inputs/articles/gulf_of_oman_attacks_2019.txt`

<details><summary>Source URLs</summary>

  - https://www.maritime.dot.gov/msci/2019-003a-gulf-oman-vessel-attacks
  - https://www.bbc.com/news/world-middle-east-48619771
  - https://www.theguardian.com/world/2019/jun/13/oil-tankers-blasts-reports-gulf-of-oman-us-navy

</details>

### `stena_impero_seizure_2019`

**Stored headline:** Stena Impero seized in the Strait of Hormuz

**Full article text:** NOT PASTED

Paste into `inputs/articles/stena_impero_seizure_2019.txt`

<details><summary>Source URLs</summary>

  - https://www.gov.uk/government/publications/strait-of-hormuz-incident-uk-government-letter-to-un-security-council-president/letter-to-the-united-nations-security-council-president-about-the-strait-of-hormuz-incident
  - https://www.bbc.com/news/uk-49053383
  - https://www.aljazeera.com/news/2019/7/19/iran-seizes-british-oil-tanker-in-strait-of-hormuz

</details>
