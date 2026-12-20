from datetime import date, datetime
from typing import Annotated, Literal

import re
from pydantic import field_validator, BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
State = Literal["want_to_watch", "watching", "watched"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    username: str = Field(min_length=1, max_length=64, pattern=r"^\S+$")
    password: str = Field(min_length=8, max_length=128, repr=False)


PASSWORD_RULE = "密码需不少于8位，且同时包含字母和数字。"


class Registration(Credentials):
    nickname: Name

    @field_validator("password")
    @classmethod
    def mixed_password(cls, value: str) -> str:
        if not re.search("[A-Za-z]", value) or not re.search("[0-9]", value):
            raise ValueError(PASSWORD_RULE)
        return value


class Profile(BaseModel):
    id: int
    nickname: str
    created_at: datetime


class Account(Profile):
    username: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class RatingInput(Input):
    stars: int = Field(strict=True, ge=1, le=5)


class Rating(BaseModel):
    movie_id: int
    stars: int
    created_at: datetime
    updated_at: datetime


class StatusInput(Input):
    status: State


class Status(BaseModel):
    movie_id: int
    status: State
    updated_at: datetime


class ReviewInput(Input):
    content: Body


class Review(BaseModel):
    id: int
    movie_id: int
    user_id: int
    content: str
    created_at: datetime
    updated_at: datetime
    like_count: int


class ExternalReview(BaseModel):
    published_raw: str | None = None
    id: int
    source_review_id: str | None
    author_name: str | None
    content: str
    published_at: datetime | None
    source_url: str | None


class LikeCount(BaseModel):
    review_id: int
    like_count: int


class ListInput(Input):
    title: Name
    description: str | None = Field(default=None, max_length=2000)


class MovieList(BaseModel):
    id: int
    user_id: int
    title: str
    description: str | None
    created_at: datetime


class Note(Input):
    recommendation: str | None = Field(max_length=2000)


class AddMovie(Input):
    movie_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    recommendation: str | None = Field(default=None, max_length=2000)


class Item(BaseModel):
    list_id: int
    movie_id: int
    recommendation: str | None
    added_at: datetime


class ListPreview(BaseModel):
    id: int
    title: str
    release_year: int
    source_id: str | None
    poster_url: str | None


class PublicList(MovieList):
    nickname: str
    item_count: int
    preview: ListPreview | None


class NamedItem(Item):
    title: str
    avg_rating: float | None
    rating_count: int


class ListDetail(MovieList):
    items: list[NamedItem]


class Activity(BaseModel):
    actor_id: int
    movie_id: int
    activity_type: Literal["rating", "review"]
    activity_at: datetime
    stars: int | None
    review_id: int | None
    content: str | None


class PublicActivity(Activity):
    nickname: str


class Tag(BaseModel):
    id: int
    name: str


class CatalogTag(Tag):
    movie_count: int


class Credit(Tag):
    credit_role: Literal["director", "actor"]
    billing_order: int | None


class Movie(BaseModel):
    id: int
    title: str
    original_title: str | None
    release_year: int
    poster_url: str | None


class CatalogItem(Movie):
    source_id: str | None
    genres: list[str]
    source_score: float | None


class CatalogPage(BaseModel):
    items: list[CatalogItem]
    total: int
    page: int
    page_size: int
    pages: int


class Stats(BaseModel):
    movie_id: int
    avg_rating: float | None
    rating_count: int
    star_1_count: int
    star_2_count: int
    star_3_count: int
    star_4_count: int
    star_5_count: int


class Ranked(Stats):
    title: str


class Source(BaseModel):
    source_score: float | None
    vote_count: int
    captured_at: datetime | None
    capture_precision: Literal["instant", "date", "year", "range", "unknown"]
    capture_date: date | None
    capture_end: date | None
    capture_year: int | None


class Detail(Movie):
    region: str | None = None
    runtime: str | None = None
    source_id: str | None
    synopsis: str
    tags: list[Tag]
    credits: list[Credit]
    source_stats: Source | None
    local_stats: Stats
    external_reviews: list[ExternalReview]
    reviews: list[Review]


class Records(BaseModel):
    ratings: list[Rating]
    statuses: list[Status]
    reviews: list[Review]
    lists: list[MovieList]


class StatisticGroup(BaseModel):
    name: str
    n: int


class Favorite(BaseModel):
    id: int
    title: str
    stars: int


class PersonalStatistics(BaseModel):
    watched: int
    watching: int
    wanted: int
    rated: int
    reviewed: int
    lists: int
    mean: float | None
    stars: dict[str, int] | None
    genres: list[StatisticGroup] | None
    months: list[StatisticGroup] | None
    favorites: list[Favorite] | None


class SimilarMovie(BaseModel):
    id: int
    source_id: str | None
    title: str
    poster_url: str | None
    release_year: int
    source_score: float | None
    reason: str
