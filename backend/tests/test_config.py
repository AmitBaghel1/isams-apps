import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import ConfigError, load_config
from app.main import app
from app.settings import settings

CONFIG_DIR = Path(settings.config_dir)
PROGRAMMES = ["G78", "IGCSE_A", "IGCSE_B", "FC", "IBDP"]


@pytest.fixture(scope="module")
def config():
    return load_config(CONFIG_DIR)


# ---------------------------------------------------------------- the real curriculum files


def test_loads_all_five_programmes(config):
    assert list(config.curriculum.programmes) == PROGRAMMES


@pytest.mark.parametrize("code", PROGRAMMES)
def test_every_programme_totals_50_lessons(config, code):
    assert config.curriculum.programmes[code].total_lessons == 50


def test_ib_total_uses_the_three_hl_three_sl_split_plus_core_block(config):
    ibdp = config.curriculum.programmes["IBDP"]
    assert ibdp.ib is not None
    assert (ibdp.ib.hl, ibdp.ib.sl) == (3, 3)
    assert ibdp.total_lessons == 3 * 8 + 3 * 5 + 11


def test_ess_counts_for_groups_3_and_4(config):
    ess = next(c for c in config.ib.courses if c.name == "Environmental Systems & Societies")
    assert ess.groups == [3, 4]


def test_ab_initio_courses_are_sl_only(config):
    ab_initio = [c for c in config.ib.courses if c.ab_initio]
    assert ab_initio
    assert all(c.levels == ["SL"] for c in ab_initio)


def test_every_rule_has_a_known_severity(config):
    assert config.rules.rules["LANG_FEE_FLAG"].severity == "info"
    assert config.rules.rules["IB_AB_INITIO_PRIOR"].severity == "soft"
    assert config.rules.rules["ROOM_FREE"].severity == "hard"


def test_mtl_lists(config):
    assert config.languages.mtl == ["Chinese", "Malay", "Tamil"]
    assert "Hindi" in config.languages.mtl_in_lieu


def test_day_4b_structure(config):
    p = config.curriculum.programmes
    assert p["G78"].structure and p["G78"].structure.bands_per_block == 5
    assert p["G78"].eal and p["G78"].eal.replaces == ["English", "History"]
    assert p["IGCSE_A"].eal == p["IGCSE_B"].eal
    assert p["IGCSE_B"].support[0].name == "Core Skills"
    assert config.languages.offered["Chinese"] == ["L1", "L2", "FL"]
    assert {"EAL_REPLACES", "BAND_INTACT"} <= set(config.rules.rules)


# ---------------------------------------------------------------- broken files fail fast


@pytest.fixture
def broken_dir(tmp_path):
    for f in CONFIG_DIR.glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def test_malformed_yaml_names_the_file_and_line(broken_dir):
    (broken_dir / "languages.yaml").write_text("mtl: [Chinese, Malay\n", encoding="utf-8")
    with pytest.raises(ConfigError) as err:
        load_config(broken_dir)
    assert "languages.yaml" in str(err.value)
    assert "line" in str(err.value)


def test_invalid_value_names_the_file_and_key(broken_dir):
    rules = (broken_dir / "rules.yaml").read_text(encoding="utf-8")
    (broken_dir / "rules.yaml").write_text(
        rules.replace("ROOM_FREE: { severity: hard", "ROOM_FREE: { severity: blocking"),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError) as err:
        load_config(broken_dir)
    assert "rules.yaml" in str(err.value)
    assert "ROOM_FREE" in str(err.value)


def test_missing_file_is_reported(broken_dir):
    (broken_dir / "ib_groups.yaml").unlink()
    with pytest.raises(ConfigError, match="ib_groups.yaml"):
        load_config(broken_dir)


# ---------------------------------------------------------------- GET /curriculum/{programme}


@pytest.fixture
def client():
    return TestClient(app)


def test_curriculum_endpoint_returns_programme_with_total(client, db_status):
    response = client.get("/curriculum/IGCSE_A", headers={"X-Demo-User": "teacher01"})
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "IGCSE_A"
    assert body["total_lessons"] == 50
    assert body["option_rules"]["first_from"] == [
        "Economics",
        "Geography",
        "History",
        "Religious Studies",
    ]


def test_curriculum_endpoint_unknown_programme_is_404(client, db_status):
    response = client.get("/curriculum/NOPE", headers={"X-Demo-User": "teacher01"})
    assert response.status_code == 404


def test_curriculum_endpoint_needs_a_demo_user(client):
    assert client.get("/curriculum/G78").status_code == 401
