from datetime import datetime, timezone
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

EventType = Literal[
    "INJURY",
    "SUSPENSION",
    "TRANSFER_IN",
    "TRANSFER_OUT",
    "LOAN_IN",
    "LOAN_OUT",
    "COACH_CHANGE",
    "COACH_UNDER_PRESSURE",
    "LINEUP_NEWS",
    "INTERNAL_DISPUTE",
    "OFFICIAL_SANCTION",
    "OTHER",
]

EventStatus = Literal["confirmed", "reported", "rumor", "denied"]
CompetitionKey = Literal["epl", "laliga", "ucl"]
HypotheticalAction = Literal["NONE", "NEWS_FLAG", "BASELINE_SHRINKAGE", "BLOCK"]

# Deterministic domain-to-level map (assigned in code, never by LLM).
# Level 1 = official club/league/governing body; Level 2-3 = tier-1/major non-paywalled;
# Level 5 = rumor/unverified/unknown (default).
DOMAIN_SOURCE_LEVELS: dict[str, int] = {
    "premierleague.com": 1,
    "laliga.com": 1,
    "uefa.com": 1,
    "thefa.com": 1,
    "rfef.es": 1,
    "bbc.co.uk": 2,
    "bbc.com": 2,
    "reuters.com": 2,
    "apnews.com": 2,
    "theguardian.com": 3,
    "skysports.com": 3,
}

# Paywalled or unverified/tolerated domains stay blocked from automated confirmation.
DISABLED_DOMAINS: set[str] = {
    "theathletic.com",
    "nytimes.com",
    "physioroom.com",
    "premierinjuries.com",
}


def assign_source_level(domain: str) -> int:
    clean = domain.strip().lower().removeprefix("www.")
    if clean in DISABLED_DOMAINS:
        return 5
    return DOMAIN_SOURCE_LEVELS.get(clean, 5)


class TeamNewsEvent(BaseModel):
    event_id: str = Field(min_length=1)
    competition: CompetitionKey
    team_as_written: str = Field(min_length=1)
    person_as_written: Optional[str] = None
    event_type: EventType
    status: EventStatus
    source_domain: str = Field(min_length=1)
    source_level: int = Field(ge=1, le=5)
    quote: str = Field(min_length=1)
    expires_at_utc: datetime
    news_flag: bool = False
    created_utc: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("quote")
    @classmethod
    def quote_max_25_words(cls, v: str) -> str:
        words = v.split()
        if len(words) > 25:
            raise ValueError(f"quote exceeds 25 words ({len(words)} words)")
        return v

    @model_validator(mode="after")
    def enforce_domain_level_and_expiry(self) -> "TeamNewsEvent":
        expected_level = assign_source_level(self.source_domain)
        if self.source_level < expected_level:
            raise ValueError(
                f"source_level {self.source_level} cannot exceed domain tier {expected_level} for {self.source_domain}"
            )
        if self.expires_at_utc <= self.created_utc:
            raise ValueError("expires_at_utc must be after created_utc")
        return self

    def is_active(self, now_utc: Optional[datetime] = None) -> bool:
        now = now_utc or datetime.now(timezone.utc)
        return now < self.expires_at_utc


class EventApplication(BaseModel):
    event_id: str = Field(min_length=1)
    match_id: str = Field(min_length=1)
    forecast_stage: str = Field(default="daily_0615_utc", min_length=1)
    applied: bool = False  # Strictly False during observe-only shadow soak
    event_uncertainty: Optional[Literal["LOW", "MEDIUM", "HIGH"]] = None
    hypothetical_action: HypotheticalAction = "NONE"
    created_utc: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def can_reach_model(
    event: TeamNewsEvent,
    action: HypotheticalAction = "BASELINE_SHRINKAGE",
    now_utc: Optional[datetime] = None,
    observe_only: bool = True,
) -> bool:
    """Hard guardrail: Level 5 rumors, expired events, non-official BLOCKs,
    and anything during observe-only soak can never modify the model."""
    if observe_only:
        return False
    if event.source_level >= 5 or event.status in {"rumor", "denied"}:
        return False
    if not event.is_active(now_utc=now_utc):
        return False
    if action == "BLOCK" and event.source_level != 1:
        return False
    return True
