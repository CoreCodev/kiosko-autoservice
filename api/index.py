import os
from decimal import Decimal

import psycopg
from fastapi import FastAPI, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

app = FastAPI()


class ItemPedido(BaseModel):
    id_producto: int
    opciones: list[int] = Field(default=[], max_length=20)


class Pedido(BaseModel):
    metodo_pago: str
    total: Decimal
    detalle_pedido: list[ItemPedido] = Field(max_length=50)  # demo pública: limita filas por pedido


def conectar():
    # prepare_threshold=None: el pooler de Neon (PgBouncer, modo transacción) no comparte prepared statements entre conexiones.
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, prepare_threshold=None)


@app.get("/api/productos")
def productos():
    with conectar() as conn:
        filas = conn.execute("SELECT id_producto, nombre, precio_base FROM Productos_Base ORDER BY id_producto").fetchall()
    return [{"id": f["id_producto"], "nombre": f["nombre"], "precio": float(f["precio_base"])} for f in filas]


@app.get("/api/modificadores/{id_producto}")
def modificadores(id_producto: int):
    with conectar() as conn:
        if not conn.execute("SELECT 1 FROM Productos_Base WHERE id_producto = %s", (id_producto,)).fetchone():
            raise HTTPException(404, "Producto no encontrado")
        filas = conn.execute(
            """SELECT c.nombre_categoria, o.id_opcion, o.nombre_opcion, o.precio_adicional
               FROM Producto_Categoria pc
               JOIN Categorias_Modificador c ON c.id_categoria = pc.id_categoria
               JOIN Opciones_Modificador o ON o.id_categoria = pc.id_categoria
               WHERE pc.id_producto = %s
               ORDER BY c.id_categoria, o.id_opcion""",
            (id_producto,),
        ).fetchall()
    categorias = {}
    for f in filas:
        categorias.setdefault(f["nombre_categoria"], []).append(
            {"id": f["id_opcion"], "nombre": f["nombre_opcion"], "precio": float(f["precio_adicional"])}
        )
    return categorias


@app.post("/api/comprar")
def comprar(pedido: Pedido):
    if not pedido.detalle_pedido:
        raise HTTPException(400, "El pedido está vacío")

    with conectar() as conn:  # un solo commit al salir; cualquier excepción hace rollback
        metodo = conn.execute(
            "SELECT id_metodo FROM Metodo_Pago WHERE lower(nombre_metodo) = lower(%s)", (pedido.metodo_pago,)
        ).fetchone()
        if not metodo:
            raise HTTPException(400, "Método de pago no válido")

        # El total se recalcula con los precios de la base; el del cliente solo se compara.
        lineas = []
        total = Decimal("0")
        for item in pedido.detalle_pedido:
            producto = conn.execute(
                "SELECT precio_base FROM Productos_Base WHERE id_producto = %s", (item.id_producto,)
            ).fetchone()
            if not producto:
                raise HTTPException(400, f"Producto {item.id_producto} no existe")
            if len(set(item.opciones)) != len(item.opciones):
                raise HTTPException(400, "Opciones repetidas")
            # Solo cuentan opciones de categorías asignadas a este producto.
            opciones = conn.execute(
                """SELECT o.id_opcion, o.precio_adicional
                   FROM Opciones_Modificador o
                   JOIN Producto_Categoria pc ON pc.id_categoria = o.id_categoria
                   WHERE pc.id_producto = %s AND o.id_opcion = ANY(%s)""",
                (item.id_producto, item.opciones),
            ).fetchall()
            if len(opciones) != len(item.opciones):
                raise HTTPException(400, f"Opción no válida para el producto {item.id_producto}")
            total += producto["precio_base"] + sum(o["precio_adicional"] for o in opciones)
            lineas.append((item.id_producto, producto["precio_base"], item.opciones))

        if abs(pedido.total - total) >= Decimal("0.005"):  # tolera el redondeo de floats en JS
            raise HTTPException(400, "El total no coincide con los precios actuales")

        id_venta = conn.execute(
            "INSERT INTO Ventas (id_metodo, total_pagado) VALUES (%s, %s) RETURNING id_venta",
            (metodo["id_metodo"], total),
        ).fetchone()["id_venta"]
        for id_producto, precio_base, id_opciones in lineas:
            id_detalle = conn.execute(
                "INSERT INTO Detalle_Ventas (id_venta, id_producto, subtotal_base) VALUES (%s, %s, %s) RETURNING id_detalle",
                (id_venta, id_producto, precio_base),
            ).fetchone()["id_detalle"]
            for id_opcion in id_opciones:
                conn.execute(
                    "INSERT INTO Seleccion_Modificadores (id_detalle, id_opcion) VALUES (%s, %s)", (id_detalle, id_opcion)
                )
        # El correlativo reutiliza id_venta: es único y evita carreras al calcular "el siguiente número".
        conn.execute(
            "INSERT INTO Comprobante_Voucher (id_venta, serie, numero_correlativo) VALUES (%s, 'B001', %s)",
            (id_venta, id_venta),
        )

    return {"id_venta": id_venta, "total": float(total)}
