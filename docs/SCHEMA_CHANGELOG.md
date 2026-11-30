# Shadow Forecast Schema Changelog

## Version 2 (2026-11-30)
- Added explicit `"schema_version": 2` on all new rows in `shadow/forecasts.jsonl`.
- Added goal-market probabilities derived from the existing Dixon-Coles scoreline matrix:
  - `p_over_2_5`: $P(\text{home\_goals} + \text{away\_goals} \ge 3)$
  - `p_under_2_5`: $1 - \text{p\_over\_2\_5}$
  - `p_btts`: $P(\text{home\_goals} \ge 1 \text{ and } \text{away\_goals} \ge 1)$
- Added component logging (`p_elo`, `p_dc`, `blend_weights`), `hours_to_kickoff`, and `kickoff_confidence` (`DATE_ONLY` for OpenFootball domestic feeds; `MEDIUM` for single-source `football-data.org` UCL).
- **Backward compatibility:** Earlier rows without `schema_version` are immutable and treated as `schema_version: 1` (`rec.get("schema_version", 1)`). Primary 1X2 probabilities remain unchanged.

## Version 1 (2026-11-29)
- Initial shadow forecast schema: `match_id`, `fixture_version_id`, `forecast_stage`, `competition`, `match_date`, `home_team`, `away_team`, `model_version`, `p_home`, `p_draw`, `p_away`, `lambda_home`, `lambda_away`, `manual_review_required`, FPL availability flags, `publish_enabled`, `created_utc`.
