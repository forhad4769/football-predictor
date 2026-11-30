from scripts.backtest_football_data import devig_1x2, parse_matches, run_walk_forward


def test_devig_normalizes_to_one():
    probs = devig_1x2(2.0, 3.5, 4.0)
    assert probs is not None
    assert abs(sum(probs) - 1.0) < 1e-9
    assert devig_1x2(0.9, 3.0, 4.0) is None


def test_walk_forward_backtest_runs_with_burn_in_and_odds():
    sample_csv = (
        "Date,HomeTeam,AwayTeam,FTHG,FTAG,PSCH,PSCD,PSCA\n"
        "01/08/2023,Arsenal,Chelsea,2,1,1.90,3.60,4.20\n"
        "02/08/2023,Liverpool,Everton,3,0,1.50,4.50,6.50\n"
    )
    m1 = parse_matches(sample_csv)
    m2 = parse_matches(sample_csv)

    res = run_walk_forward({"2223": m1, "2324": m2}, w_elo=0.8, burn_in_seasons=1)
    assert res["n_evaluated"] == 2
    assert res["closing_odds_benchmark"]["n_with_odds"] == 2
    assert "ou25_logloss" in res["goal_markets"]
