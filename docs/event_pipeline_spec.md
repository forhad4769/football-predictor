# Football Predictor v9.1 — Observe-Only Team-News Event Spec

## 1. Operating Mode & Shadow-Soak Isolation
- **Observe-only during soak:** The event pipeline extracts and logs team-news events and hypothetical `event_applications` records (`applied: false`), but **zero** probabilities, Elo ratings, or Poisson $\lambda$ values are modified until the 30-match shadow soak completes.
- **No invented constants:** All numeric adjustments (injury $\lambda$ cuts, shrinkage rates, impact caps) are treated as **untested hypotheses**, not rules. Injuries remain an observational flag (`fpl_availability_warning` / `news_flag`) until shadow data exists to estimate real impact.
- **No manual Elo edits for signings:** Club Elo belongs to the club, not individual players, and manual bumps double-count with Elo's own updates. Squad and transfer effects wait for the Phase 2.5 minutes ablation.
- **Immutable earlier predictions:** Earlier forecast rows are never overwritten; every event carries an explicit expiry (`expires_at_utc`).

## 2. Data Sources, Coverage & Corroboration
- **Explicit coverage limits:** Automated squad/arrival detection currently covers **EPL only (via FPL)**. La Liga and UCL have no verified free-tier squad feed (`OpenFootball` squad files are unverified; `football-data.org` squads are paid-tier) and are explicitly out-of-scope for automated arrival detection.
- **Domain-assigned source levels (in code, never by LLM):** Source tiers are mapped deterministically by domain/feed in Python, never by Gemini's judgment.
  - **Level 1 (Official):** Club, league, governing body, or police statements. Club injury statements can be strategic, so Level 1 means *officially stated*, not *guaranteed true*.
  - **Level 5 (Rumor / Unverified):** May log or trigger `news_flag`, but **never** reaches the model (enforced by unit tests).
  - **Paywalled / Tolerated sources:** Paywalled outlets (e.g., The Athletic) cannot be verified from headlines alone. Tolerated/scraped injury sites (PhysioRoom, Premier Injuries) remain disabled until terms are verified.
- **Independence rule:** Two outlets syndicating the same wire story count as **one** source.
- **Integrity blocks (`BLOCK`):** Blocking a match on integrity grounds requires an **official source** (governing body, league, or police statement)—never a single media outlet—to prevent story-planting manipulation.
- **Ethics & privacy:** No insider information is used, and no claims about individuals based on rumor are published.

## 3. Schema & Pipeline Integration (2 Tables Only)
All event records live in two append-only JSONL files under `football-predictor-data/events/`:
1. **`events.jsonl`:** `event_id`, `competition`, `team_as_written`, `person_as_written`, `event_type`, `status`, `source_domain`, `source_level`, `quote` (exact contiguous substring, $\le 25$ words), `expires_at_utc`, `news_flag`, `created_utc`.
2. **`event_applications.jsonl`:** `event_id`, `match_id`, `forecast_stage`, `applied` (`false` during soak), `event_uncertainty`, `hypothetical_action` (e.g., baseline shrinkage or `BLOCK`), `created_utc`.

### Concept Separation
- **`DEGRADED` vs. `event_uncertainty`:** `DEGRADED` is strictly for pipeline/data health failures (triggers `baseline_elo` fallback and counts against safety metrics). Real-world uncertainty (e.g., a coaching change) uses `event_uncertainty`, implemented later as **shrinkage toward baseline** (since v9.1 outputs point probabilities, not intervals).
- **`fixture_version_id` vs. `forecast_stage`:** `fixture_version_id` is strictly for postponements and schedule changes. Post-event re-forecasts use a new `forecast_stage` row (v9.1 currently runs daily only, with no `T-2h` stage yet).
- **No unproven clash proxies:** Card-rate spikes and xG-underperformance morale heuristics are excluded. Use a generic `news_flag` reviewed monthly.

## 4. Model Governance, Lead Time & Kickoff Verification
- **Primary forecast & frozen blend:** The primary published/graded forecast is the ensemble blend defined in `config.yaml` (EPL: `0.8` Elo / `0.2` Dixon-Coles; La Liga & UCL: `1.0` Elo / `0.0` Dixon-Coles). Component probabilities (`p_elo`, `p_dc`) are logged alongside the primary forecast, and **blend weights are strictly frozen for the duration of the soak**.
- **Explicit lead-time logging:** Every forecast row must record `hours_to_kickoff` alongside `forecast_stage`, so lead-time analysis never depends on stage labels.
- **Single-source UCL kickoff verification:** Because `football-data.org` is the sole live source for 2026–27 UCL kickoffs (OpenFootball covers historical results), the two-source disagreement guard cannot run. UCL `kickoff_confidence` is capped at `MEDIUM` until a second live source is added, and postponements are detected solely via API status changes.
- **Gemini-extracted events:** All Gemini-extracted team-news events remain strictly **observe-only** (`applied: false`) throughout the soak, identically to all other event sources.

## 5. Soak Checkpoints & Statistical Power (2026–27 Season)
- **Checkpoint 1 (~100 graded matches):** Pooled across EPL and La Liga (target: early February 2027).
- **Checkpoint 2 (~300 graded matches):** Pooled across EPL and La Liga (target: March–April 2027), with per-league breakdowns treated as secondary only.
- **UCL reporting:** Descriptive reporting only (reliability bins and error summaries; no formal model comparison) until a second season of shadow data exists.
- **Power & decision rule at 300 matches:** A paired log-loss comparison at $N \approx 300$ has a standard error of roughly $0.005\text{–}0.01$, meaning it can reliably detect differences of $\ge 0.01\text{–}0.02$ (catching broken or badly calibrated models) but will likely be inconclusive for small improvements. **`"inconclusive, keep in shadow"` is a valid Checkpoint 2 outcome**; fine-grained model decisions remain governed by multi-season historical walk-forward backtests.
