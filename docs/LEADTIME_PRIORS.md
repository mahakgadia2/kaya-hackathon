# Market lead-time priors (T6)

`data/leadtime_priors.json` holds what public reports say about typical lead times, by equipment category. Equiva
uses it in two places:
- **MCP tool `leadtime_prior(category, target_weeks?)`**: P10/P50/P90 weeks from order and the chance of delivery
  within a target.
- **`forecast_readiness(..., equipment_category=...)`**, optional:
  - it reports the prior next to the quote-based forecast;
  - it flags a quote shorter than the market P10 ("ask for stock or a factory slot in writing");
  - when the quote states no lead time, it draws delivery from the prior, says so, and asks the supplier for a lead
    time.

  Without a category nothing changes. The demo case passes none, so its numbers (d20, d41, about 20 % by day 21) are
  unchanged.

| Category | P10 / P50 / P90 (weeks) | Sourced figure | Source |
|---|---|---|---|
| switchgear (also `lv_switchgear`) | 31.4 / **44** / 61.6 | P50: "while switchgear edged down to an average of 44 weeks." | [Wood Mackenzie, 15 Oct 2025](https://www.woodmac.com/news/opinion/mind-the-gap-tackling-supply-chain-challenges-in-the-electric-td-sector/) |
| power_transformer | 91.4 / **128** / 179.2 | P50: "...falling by 10 weeks to an average of 128 weeks," | Wood Mackenzie, as above |
| gsu_transformer | 102.1 / **143** / 200.2 | P50: "...easing to 143 weeks on average," | Wood Mackenzie, as above |
| distribution_transformer | 53.1 / 74.3 / **104** | P90: "...lead times for transformers of up to 2 years..." | [NREL/TP-6A40-87653, Feb 2024 (OSTI)](https://www.osti.gov/biblio/2309697) |
| ups | none | none found | Unknown: the quote's own lead time is required |
| centrifugal_pump | none | none found | Unknown: the quote's own lead time is required |

Provenance, stated in the data and in every tool response:
- The bold figure is REAL_SOURCE, quoted word for word. The quotes were retrieved on 2026-12-08 and are recorded, not
  re-fetched.
- The other two figures are an ENGINEERING_ASSUMPTION: a lognormal spread with P90/P50 = P50/P10 = 1.4.
- A reported average is read as the median. "Up to 2 years" is read as P90.

Limits, stated, not hidden:
- The Wood Mackenzie switchgear figure covers the electric T&D sector. For low-voltage building switchboards it is a
  proxy.
- Wood Mackenzie reports "Q2" without naming the year; the article is dated 15 Oct 2025. The NREL figure is from 2024.
- No public survey was found for pumps or UPS, so those categories have no prior and are never guessed. Searches
  turned up only manufacturer quick-ship claims.
- These are market-wide figures, not a promise for any supplier or project.

Tests: `tests/engineering/test_leadtime_priors.py`. Its expected values are worked by hand from the quoted figures.
