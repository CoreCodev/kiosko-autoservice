# Kiosko Auto-Service

Kiosko de autoservicio para un restaurante, hecho como proyecto de portafolio. El cliente elige productos, los personaliza (cremas, extras, tipo de leche), elige método de pago (Yape, Plin o efectivo) y recibe un número de operación.

Demo: https://proyecto-auto-service.vercel.app/

![Kiosko con un pedido en curso](images/captura-kiosko.png)

## Stack

- **Frontend:** HTML, CSS y JavaScript sin frameworks.
- **Backend:** FastAPI (Python) como función de Vercel en `api/index.py`, en el mismo dominio que el frontend.
- **Base de datos:** PostgreSQL en Neon, con `psycopg` y SQL directo (sin ORM).

El servidor recalcula el total con los precios guardados en la base de datos y rechaza el pedido si no coincide con el que envía el navegador. La venta, su detalle, los modificadores y el comprobante se guardan en una sola transacción.

## Base de datos

`base-datos-autoservice.sql` crea las tablas, la vista `VerVentasCompletas` (fechas en hora de Lima) y los datos iniciales. Se ejecuta una vez sobre una base vacía:

```bash
psql "$DATABASE_URL" -f base-datos-autoservice.sql
```

## Correr en local

Requiere Python 3.12+ y una base PostgreSQL con el esquema cargado.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL="postgresql://usuario:clave@host/base"
```

- **Sitio completo (frontend + API):** `vercel dev` con la [CLI de Vercel](https://vercel.com/docs/cli).
- **Solo la API:** `uvicorn api.index:app --reload` y abre http://localhost:8000/docs.

## Pruebas

Las pruebas usan un PostgreSQL desechable: **borran y recrean** la base indicada en `TEST_DATABASE_URL`.

```bash
docker run --rm -d --name kiosko-pg -e POSTGRES_PASSWORD=pg -p 55432:5432 postgres:17
TEST_DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres python -m pytest
docker stop kiosko-pg
```

## API

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/productos` | Lista de productos con su precio base. |
| GET | `/api/modificadores/{id_producto}` | Opciones del producto agrupadas por categoría: `{"Extras": [{"id", "nombre", "precio"}]}`. |
| POST | `/api/comprar` | Registra la venta. Cuerpo: `{"metodo_pago": "yape", "total": 17.5, "detalle_pedido": [{"id_producto": 1, "opciones": [2, 5]}]}`. Responde `{"id_venta", "total"}` o `400` si el total, el producto, una opción o el método de pago no son válidos. |

## Despliegue

En Vercel, `vercel.json` envía todas las rutas `/api/*` a `api/index.py`; el resto se sirve como archivos estáticos. La única configuración necesaria es la variable de entorno `DATABASE_URL` con la cadena de conexión de Neon.
