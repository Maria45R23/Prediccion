"""Aísla la configuración de áreas en cada prueba: nunca se lee ni se escribe la
carpeta configuracion/ real del equipo, y al terminar se restauran las áreas
iniciales."""
import pytest

import config as cfg


@pytest.fixture(autouse=True)
def _areas_aisladas(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "CONFIG_DIR", tmp_path / "configuracion")
    cfg.AREAS[:] = list(cfg.AREAS_BASE)
    yield
    cfg.AREAS[:] = list(cfg.AREAS_BASE)
