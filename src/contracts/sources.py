from typing import List, Optional, Union
from pydantic import BaseModel, Field, field_validator


class OpenFootballMatch(BaseModel):
    round: str
    date: str
    team1: str
    team2: str
    score: Optional[Union[dict, List[int]]] = None


class OpenFootballPayload(BaseModel):
    name: str
    matches: List[OpenFootballMatch] = Field(min_length=1)


class ClubEloRow(BaseModel):
    Rank: Optional[str] = None
    Club: str
    Country: str
    Level: int
    Elo: float

    @field_validator("Elo")
    @classmethod
    def elo_must_be_reasonable(cls, v: float) -> float:
        if not (500.0 <= v <= 2600.0):
            raise ValueError(f"Suspicious Elo value: {v}")
        return v


class FplElement(BaseModel):
    id: int
    web_name: str
    team: int
    minutes: int = Field(ge=0)
    chance_of_playing_next_round: Optional[int] = None
    news: str = ""


class FplBootstrapPayload(BaseModel):
    elements: List[FplElement] = Field(min_length=100)
