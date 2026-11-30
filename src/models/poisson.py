import math
from dataclasses import dataclass
from typing import Dict


@dataclass
class PoissonPrediction:
    p_home: float
    p_draw: float
    p_away: float
    lambda_home: float
    lambda_away: float
    manual_review_required: bool
    p_over_2_5: float = 0.0
    p_btts: float = 0.0


def _poisson_pmf(k: int, lam: float) -> float:
    return (math.exp(-lam) * (lam ** k)) / math.factorial(k)


class OnlinePoissonModel:
    def __init__(
        self,
        avg_home_goals: float = 1.50,
        avg_away_goals: float = 1.15,
        learning_rate: float = 0.12,
        rho: float = -0.06,
        summer_shrink: float = 0.25,
        lambda_threshold: float = 4.5,
        max_goals: int = 8,
    ):
        self.avg_home = avg_home_goals
        self.avg_away = avg_away_goals
        self.lr = learning_rate
        self.rho = rho
        self.summer_shrink = summer_shrink
        self.lambda_threshold = lambda_threshold
        self.max_goals = max_goals
        self.attack: Dict[str, float] = {}
        self.defense: Dict[str, float] = {}

    def _get(self, table: Dict[str, float], team: str) -> float:
        return table.get(team, 1.0)

    def apply_summer_shrink(self) -> None:
        for team in list(self.attack.keys()):
            self.attack[team] += self.summer_shrink * (1.0 - self.attack[team])
        for team in list(self.defense.keys()):
            self.defense[team] += self.summer_shrink * (1.0 - self.defense[team])

    def expected_goals(self, home_team: str, away_team: str) -> tuple[float, float]:
        lam_h = self.avg_home * self._get(self.attack, home_team) * self._get(self.defense, away_team)
        lam_a = self.avg_away * self._get(self.attack, away_team) * self._get(self.defense, home_team)
        return max(0.15, lam_h), max(0.15, lam_a)

    def predict(self, home_team: str, away_team: str) -> PoissonPrediction:
        lam_h, lam_a = self.expected_goals(home_team, away_team)
        manual_review = (lam_h > self.lambda_threshold) or (lam_a > self.lambda_threshold)

        p_home = p_draw = p_away = p_over_2_5 = p_btts = 0.0
        for hg in range(self.max_goals + 1):
            ph = _poisson_pmf(hg, lam_h)
            for ag in range(self.max_goals + 1):
                prob = ph * _poisson_pmf(ag, lam_a)
                # Dixon-Coles low-score correlation adjustment
                if hg == 0 and ag == 0:
                    prob *= max(0.0, 1.0 - lam_h * lam_a * self.rho)
                elif hg == 0 and ag == 1:
                    prob *= max(0.0, 1.0 + lam_h * self.rho)
                elif hg == 1 and ag == 0:
                    prob *= max(0.0, 1.0 + lam_a * self.rho)
                elif hg == 1 and ag == 1:
                    prob *= max(0.0, 1.0 - self.rho)

                if hg + ag >= 3:
                    p_over_2_5 += prob
                if hg >= 1 and ag >= 1:
                    p_btts += prob
                if hg > ag:
                    p_home += prob
                elif hg == ag:
                    p_draw += prob
                else:
                    p_away += prob

        total = p_home + p_draw + p_away
        return PoissonPrediction(
            p_home=p_home / total,
            p_draw=p_draw / total,
            p_away=p_away / total,
            lambda_home=lam_h,
            lambda_away=lam_a,
            manual_review_required=manual_review,
            p_over_2_5=p_over_2_5 / total,
            p_btts=p_btts / total,
        )

    def update(self, home_team: str, away_team: str, home_goals: int, away_goals: int) -> None:
        lam_h, lam_a = self.expected_goals(home_team, away_team)
        att_h, def_h = self._get(self.attack, home_team), self._get(self.defense, home_team)
        att_a, def_a = self._get(self.attack, away_team), self._get(self.defense, away_team)

        # Bounded ratio update to prevent single-match blowups
        err_h = max(-1.5, min(1.5, (home_goals - lam_h) / max(lam_h, 0.5)))
        err_a = max(-1.5, min(1.5, (away_goals - lam_a) / max(lam_a, 0.5)))

        self.attack[home_team] = max(0.35, min(2.5, att_h * (1.0 + self.lr * err_h)))
        self.defense[away_team] = max(0.35, min(2.5, def_a * (1.0 + self.lr * err_h)))
        self.attack[away_team] = max(0.35, min(2.5, att_a * (1.0 + self.lr * err_a)))
        self.defense[home_team] = max(0.35, min(2.5, def_h * (1.0 + self.lr * err_a)))
