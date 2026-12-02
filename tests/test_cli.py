import pytest

from observatorio.cli import main


def test_demo_y_comandos(tmp_path, capsys):
    db = str(tmp_path / "demo.db")
    main(["--db", db, "demo", "--dias", "6"])
    assert "Base de demostración" in capsys.readouterr().out

    main(["--db", db, "resumen", "--por", "marca"])
    salida = capsys.readouterr().out
    assert "asombrometro-lab" in salida and "Costo: $" in salida

    main(["--db", db, "prompts", "guionista"])
    salida = capsys.readouterr().out
    assert "v1" in salida and "v2" in salida

    main(["--db", db, "traza", "--limite", "3"])
    assert "publicar" in capsys.readouterr().out

    destino = tmp_path / "t.html"
    main(["--db", db, "tablero", "--salida", str(destino)])
    assert destino.read_text(encoding="utf-8").startswith("<!doctype html>")


def test_base_inexistente(tmp_path):
    with pytest.raises(SystemExit):
        main(["--db", str(tmp_path / "no.db"), "resumen"])
