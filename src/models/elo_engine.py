import math
from typing import Dict, Tuple


class EloEngine:
    def __init__(
        self,
        base_rating: float = 1500.0,
        k_factor: float = 20.0,
        home_advantage: float = 65.0,
        draw_param: float = 0.65,
        summer_shrink: float = 0.25,
    ):
        self.base_rating = base_rating
        self.k_factor = k_factor
        self.home_advantage = home_advantage
        self.draw_param = draw_param
        self.summer_shrink = summer_shrink
        self.ratings: Dict[str, float] = {}

    def get_rating(self, team: str) -> float:
        return self.ratings.get(team, self.base_rating)

    def apply_summer_shrink(self) -> None:
        for team, rating in self.ratings.items():
            self.ratings[team] = rating + self.summer_shrink * (self.base_rating - rating)

    def predict_1x2(self, home_team: str, away_team: str) -> Tuple[float, float, float]:
        r_home = self.get_rating(home_team) + self.home_advantage
        r_away = self.get_rating(away_team)
        gamma_h = 10.0 ** (r_home / 400.0)
        gamma_a = 10.0 ** (r_away / 400.0)
        draw_term = self.draw_param * math.sqrt(gamma_h * gamma_a)
        denom = gamma_h + gamma_a + draw_term
        return (gamma_h / denom, draw_term / denom, gamma_a / denom)

    def update(self, home_team: str, away_team: str, home_goals: int, away_goals: int) -> None:
        r_home = self.get_rating(home_team)
        r_away = self.get_rating(away_team)
        exp_home = 1.0 / (1.0 + 10.0 ** ((r_away - (r_home + self.home_advantage)) / 400.0))

        if home_goals > away_goals:
            actual_home = 1.0
        elif home_goals < away_goals:
            actual_home = 0.0
        else:
            actual_home = 0.5

        goal_diff = abs(home_goals - away_goals)
        mov_mult = math.log(goal_diff + 1.0) if goal_diff > 1 else 1.0
        delta = self.k_factor * mov_mult * (actual_home - exp_home)

        self.ratings[home_team] = r_home + delta
        self.ratings[away_team] = r_away - delta
