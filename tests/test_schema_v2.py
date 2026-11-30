from src.models.poisson import OnlinePoissonModel


def test_dixon_coles_outputs_valid_ou25_and_btts():
    model = OnlinePoissonModel()
    pred = model.predict("Arsenal", "Chelsea")

    assert 0.0 < pred.p_over_2_5 < 1.0
    assert 0.0 < pred.p_btts < 1.0
    assert abs((pred.p_home + pred.p_draw + pred.p_away) - 1.0) < 1e-6
