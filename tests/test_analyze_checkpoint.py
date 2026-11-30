from scripts.analyze_checkpoint import (
    decide_checkpoint,
    paired_bootstrap,
    reliability_bins,
    summarize_group,
)


def test_paired_bootstrap_detects_clear_improvement():
    better = [0.80] * 100
    worse = [1.10] * 100
    res = paired_bootstrap(better, worse, n_resamples=500, seed=42)
    assert res["mean_diff"] < -0.25
    assert res["ci_high"] < 0.0


def test_decision_rule_respects_checkpoints_and_inconclusive():
    assert decide_checkpoint({"n": 40}) == "PENDING_CHECKPOINT_1"
    assert decide_checkpoint({"n": 150}) == "CHECKPOINT_1_MONITOR"

    inconclusive = {
        "n": 300,
        "primary_logloss": 0.98,
        "primary_brier": 0.58,
        "bootstrap_vs_uniform_ll": {"ci_high": -0.05},
        "bootstrap_vs_elo_only_ll": {"ci_low": -0.01, "ci_high": 0.01},
    }
    assert decide_checkpoint(inconclusive) == "INCONCLUSIVE_KEEP_IN_SHADOW"


def test_summarize_group_and_v2_goal_markets():
    rows = [
        {
            "p_home": 0.6, "p_draw": 0.25, "p_away": 0.15,
            "p_elo": {"home": 0.55, "draw": 0.25, "away": 0.20},
            "p_over_2_5": 0.6, "p_btts": 0.55,
            "home_goals": 2, "away_goals": 1,
        }
    ] * 10
    s = summarize_group(rows, formal_compare=True)
    assert s["n"] == 10
    assert s["goal_markets_v2"]["n_v2"] == 10
    assert len(reliability_bins(rows)) == 5
