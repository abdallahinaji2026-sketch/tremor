# Prior art and engineering references

Reference reading only. **Nothing here is a dependency, a vendored copy, or a code
source.** They are listed so that anyone working on Tremor can see how other people
have approached overlapping problems. Star counts are from a GitHub API search on
2026-10-11 (domain projects) and 2026-10-26 (engineering reference) and will drift.

Tremor's own scope is narrow — one event type (maritime chokepoint disruption),
~20 instruments, impersonal research output. Most of these projects are wider
(dashboards, live monitoring, LLM scoring) or narrower (a single event study).

| Project | Stars | Overlaps with |
|---|---|---|
| [mdesoky-ai-dev/market-efficiency-event-study](https://github.com/mdesoky-ai-dev/market-efficiency-event-study) | 0 | Closest match: an event study of tanker equities, oil futures and energy ETFs around shipping/geopolitical disruptions. Compare its windows and instrument set with `src/tremor/study/`. |
| [veen-does-code/Supply-chain-resilience](https://github.com/veen-does-code/Supply-chain-resilience) | 0 | Energy-supply-chain risk dashboard built on live GDELT signals across maritime chokepoints. Tremor also uses GDELT, but only for candidate generation. |
| [mboumezou/chokepoints-radar](https://github.com/mboumezou/chokepoints-radar) | 0 | Streamlit chokepoint monitor combining news, weather, market context and LLM scoring. Useful as a contrast to Tremor's "LLM extracts, code scores" split. |
| [matthias-duflos/le-phare](https://github.com/matthias-duflos/le-phare) | 0 | Maritime risk observatory: incidents, chokepoint transits, AIS integrity, open sources, with a static site + weekly pipeline. Compare its publishing layer with `src/tremor/site/`. |
| [S1rlvk/IODarkWatch](https://github.com/S1rlvk/IODarkWatch) | 2 | Open-source maritime domain awareness for the Indian Ocean (Gulf of Oman / Red Sea geography). |
| [SupplyMaven-SCR/supplymaven-mcp-server](https://github.com/SupplyMaven-SCR/supplymaven-mcp-server) | 1 | MCP server exposing a Global Disruption Index, commodity prices and port congestion. An external signal source, if a live-monitoring layer is ever added. |

## Engineering references (no domain overlap)

| Project | Stars | What to study |
|---|---|---|
| [alibaba/MNN](https://github.com/alibaba/MNN) | 16.3k | Alibaba's on-device inference engine (C++, Apache-2.0) for edge AI and local LLMs. Nothing in common with maritime risk; kept as an **engineering** reference. Three properties worth copying: a very small dependency surface (Tremor: no backend and no browser framework), one explicit backend boundary so the core engine does not know what it runs on (Tremor: `GraphPort`, `PriceAdapter`), and a benchmark + parity harness that makes the same numbers reproducible on every target (Tremor: the Python/JS chart parity harness in `tests/test_charts_js_parity.py`). `MNN-Converter` also models the discipline of a single normalization boundary at ingest. |

## What was deliberately not done

- No code was copied and no dependency was added. These repositories are small
  (0–2 stars) research/hobby projects; none is mature enough to depend on.
- MNN is reference reading only: **not** a dependency, not vendored. It is a C++/edge
  inference engine; Tremor is a Python + static-HTML research pipeline. It is also
  **not** the LLM extraction layer — `CLAUDE.md` allows an LLM to extract and draft,
  but `CUT.md` records that pipeline as unbuilt in M1–M6, and adding a runtime or
  dependency is a separate decision.
- The MCP server is **not** wired up. Adding it would be a new network dependency
  and is a separate decision.
