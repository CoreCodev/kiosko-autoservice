# Requiere un Postgres desechable: TEST_DATABASE_URL se borra y se recrea en cada prueba.
import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.index import app

ESQUEMA = (Path(__file__).parent.parent / "base-datos-autoservice.sql").read_text()
URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def client(monkeypatch):
    if not URL:
        pytest.skip("TEST_DATABASE_URL no definido")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        conn.execute(ESQUEMA)
    monkeypatch.setenv("DATABASE_URL", URL)
    return TestClient(app)


def contar(tabla):
    with psycopg.connect(URL) as conn:
        return conn.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0]


def test_productos(client):
    r = client.get("/api/productos")
    assert r.status_code == 200
    assert [p["id"] for p in r.json()] == [1, 2, 3]
    assert r.json()[0] == {"id": 1, "nombre": "Hamburguesa Clásica", "precio": 15.0}


def test_modificadores(client):
    r = client.get("/api/modificadores/1")
    assert r.status_code == 200
    data = r.json()
    assert list(data) == ["Cremas", "Extras"]
    assert data["Extras"][0] == {"id": 4, "nombre": "Porción de papas extra", "precio": 4.0}
    assert client.get("/api/modificadores/99").status_code == 404


def test_comprar_ok(client):
    pedido = {
        "metodo_pago": "yape",
        "total": 29.5,  # 15 + papas 4 + queso 2.5 + café 6 + almendras 2 (cremas gratis)
        "detalle_pedido": [
            {"id_producto": 1, "opciones": [1, 2, 4, 5], "nombre": "ignorado", "subtotal": 0},
            {"id_producto": 3, "opciones": [8]},
        ],
    }
    r = client.post("/api/comprar", json=pedido)
    assert r.status_code == 200, r.text
    assert r.json() == {"id_venta": 1, "total": 29.5}
    assert contar("Ventas") == 1
    assert contar("Detalle_Ventas") == 2
    assert contar("Seleccion_Modificadores") == 5
    assert contar("Comprobante_Voucher") == 1
    assert contar("VerVentasCompletas") == 1


@pytest.mark.parametrize(
    "pedido",
    [
        {"metodo_pago": "yape", "total": 1.0, "detalle_pedido": [{"id_producto": 1, "opciones": [4]}]},  # total falso
        {"metodo_pago": "yape", "total": 1e30, "detalle_pedido": [{"id_producto": 1}]},
        {"metodo_pago": "bitcoin", "total": 15.0, "detalle_pedido": [{"id_producto": 1}]},
        {"metodo_pago": "yape", "total": 15.0, "detalle_pedido": [{"id_producto": 99}]},
        {"metodo_pago": "yape", "total": 17.0, "detalle_pedido": [{"id_producto": 1, "opciones": [8]}]},  # leche en hamburguesa
        {"metodo_pago": "yape", "total": 23.0, "detalle_pedido": [{"id_producto": 1, "opciones": [4, 4]}]},
        {"metodo_pago": "yape", "total": 0, "detalle_pedido": []},
    ],
)
def test_comprar_rechaza(client, pedido):
    r = client.post("/api/comprar", json=pedido)
    assert r.status_code == 400, r.text
    assert contar("Ventas") == 0
