"""Loads the curriculum config (config/*.yaml) into validated models.

The YAML files are the school's rules as data and are protected (AGENTS.md). A bad file
stops the API at startup with a ConfigError naming the file and key.
"""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, PositiveInt, ValidationError, computed_field


class ConfigError(Exception):
    """A config file is missing, isn't valid YAML, or doesn't match the expected shape."""


class Model(BaseModel, extra="forbid"):  # unknown keys are typos, not silently ignored
    pass


# ---------------------------------------------------------------- curriculum_2027.yaml


class Component(Model):
    name: str
    lessons: PositiveInt
    picks: PositiveInt = 1
    options: list[str] | None = None  # None: every student takes it
    examined: bool = True


class OptionRules(Model):
    first_from: list[str]
    later_from: list[str]
    no_duplicates: bool = True


class IBSplit(Model):
    subjects: PositiveInt
    hl: PositiveInt
    sl: PositiveInt
    hl_lessons: PositiveInt
    sl_lessons: PositiveInt
    four_hl_allowed_with_override: bool = False


class Structure(Model):
    """G7-8 banding: bands are teaching groups; forms are pastoral."""

    blocks: PositiveInt
    bands_per_block: PositiveInt
    banded: list[str]


class EAL(Model):
    replaces: list[str] = Field(min_length=1)
    lessons: PositiveInt


class SupportCourse(Model):
    """Taught alongside the curriculum (e.g. Core Skills); not part of the 50-lesson total."""

    name: str
    lessons: PositiveInt | None = None  # None: unconfirmed


class Programme(Model):
    name: str
    grades: list[int]
    components: list[Component]
    option_rules: OptionRules | None = None
    ib: IBSplit | None = None
    structure: Structure | None = None
    eal: EAL | None = None
    support: list[SupportCourse] = []

    @computed_field
    @property
    def total_lessons(self) -> int:
        total = sum(c.lessons * c.picks for c in self.components)
        if self.ib:
            total += self.ib.hl * self.ib.hl_lessons + self.ib.sl * self.ib.sl_lessons
        return total


class Curriculum(Model):
    cycle_lessons: PositiveInt
    programmes: dict[str, Programme]


# ---------------------------------------------------------------- ib_groups.yaml


class IBCourse(Model):
    name: str
    groups: list[int] = Field(min_length=1)
    levels: list[Literal["HL", "SL"]] = Field(min_length=1)
    language: str | None = None
    ab_initio: bool = False


class IBCombination(Model):
    required_groups: list[int]
    sixth_subject_from_groups: list[int]


class IBGroups(Model):
    groups: dict[int, str]
    courses: list[IBCourse]
    combination: IBCombination


# ---------------------------------------------------------------- languages.yaml


class HomeLanguageProgramme(Model):
    fee_applies: bool


class Languages(Model):
    tiers: list[str]
    offered: dict[str, list[str]]  # language -> tiers taught in G7-10
    mtl: list[str]
    mtl_counts_any_tier: bool
    mtl_in_lieu: list[str]
    school_languages: list[str]
    home_languages: list[str]
    home_language_programme: HomeLanguageProgramme


# ---------------------------------------------------------------- rules.yaml


class RuleSetting(Model):
    severity: Literal["hard", "soft", "info"]
    enabled: bool


class Thresholds(Model):
    set_min_size: PositiveInt
    set_balance_max_difference: PositiveInt
    same_day_set_limit: PositiveInt
    teacher_max_per_day: PositiveInt
    teacher_max_per_cycle: PositiveInt
    specialist_rooms: dict[str, list[str]]


class Rules(Model):
    rules: dict[str, RuleSetting]
    thresholds: Thresholds


# ---------------------------------------------------------------- loading


class Config(Model):
    curriculum: Curriculum
    ib: IBGroups
    languages: Languages
    rules: Rules


def _load[T: BaseModel](directory: Path, filename: str, model: type[T]) -> T:
    path = directory / filename
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"{filename}: file not found in {directory}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{filename}: invalid YAML: {exc}") from exc
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise ConfigError(f"{filename}: {problems}") from exc


def load_config(directory: Path) -> Config:
    return Config(
        curriculum=_load(directory, "curriculum_2027.yaml", Curriculum),
        ib=_load(directory, "ib_groups.yaml", IBGroups),
        languages=_load(directory, "languages.yaml", Languages),
        rules=_load(directory, "rules.yaml", Rules),
    )
