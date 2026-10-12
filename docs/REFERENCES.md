# Prior art / related projects

Reference reading only. **Nothing here is a dependency, a vendored copy, or a code
source.** They are listed so that anyone working on Tremor can see how other people
have approached overlapping problems. Star counts are from a GitHub API search on
2026-10-11 and will drift.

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

## What was deliberately not done

- No code was copied and no dependency was added. These repositories are small
  (0–2 stars) research/hobby projects; none is mature enough to depend on.
- The MCP server is **not** wired up. Adding it would be a new network dependency
  and is a separate decision.
