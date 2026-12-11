# AGENTS.md

Inventory, cart, and invoicing app: Flask JSON API + React/Tailwind frontend, backed by PostgreSQL through SQLAlchemy 2 async and `asyncpg`. UI text, comments, and most identifiers are in Spanish — keep new user-facing strings in Spanish.

## Run

- PostgreSQL 14+ must be running. Create the database once: `createdb -U postgres venture`.
- Database config lives in `.env` at the repo root (gitignored). Copy `.env.example` to `.env` and set `DATABASE_URL`, for example `postgresql+asyncpg://postgres:TU_CLAVE@localhost:5432/venture`. `database.py` calls `load_dotenv(..., override=False)`, so real environment variables win; default when unset is `postgresql+asyncpg://postgres:postgres@localhost:5432/venture`.
- Install Python deps: `py -m pip install -r requirements.txt` (Flask, Flask-CORS, Marshmallow, zxcvbn, SQLAlchemy async, asyncpg, python-dotenv). `requirements.txt` exists now.
- Backend: `py app.py` → http://localhost:5000. On this Windows setup `python` is a Store stub; use `py` (Python 3.14).
- Frontend dev: `cd frontend && npm install && npm run dev` → http://localhost:5173. Vite proxies `/api` and `/uploads` to Flask on port 5000.
- Production-ish: `cd frontend && npm run build`, then `py app.py`. Flask serves `frontend/dist` at `/` and the API at `/api/*`.
- Migrate legacy JSON data: `py migrar_json.py` (only when the database is empty) or `py migrar_json.py --forzar` (truncates and reimports). Run it before starting the app on a fresh database, otherwise startup seeds the four sample products and the importer refuses to run without `--forzar`.
- Seed test data: `py migrar_json.py --ejemplo --forzar` imports the tracked `data/ejemplo_*.json` (5 accounts, 11 products, 69 invoices, 35 shipments). Log in as `admin` / `Admin123!`, `empleado` / `Empleado123!`, or any client (`ana.gomez`, `carlos.perez`, `luisa.martin`) / `Cliente123!`.
- Lint the frontend with `cd frontend && npm run lint` (oxlint). There is no backend linter, test suite, or CI.

## Layout

- `app.py` — Flask API and static server for `frontend/dist`. Views stay synchronous and call the async services through `database.ejecutar()`.
- `database.py` — async engine, `async_sessionmaker`, the dedicated event-loop thread, `sesion_bd()` and `inicializar_base()` (schema + config + sample products).
- `servicios.py` — all async business/data operations. Each function opens its own session; errors raise `ErrorServicio(mensaje, estado)` and are converted to JSON by Flask.
- `autenticacion.py` — password hashing/verification (scrypt via Werkzeug), zxcvbn strength checks and role normalization. No persistence.
- `validaciones/` — Marshmallow schemas per endpoint (`auth`, `productos`, `facturas`, `envios`, `usuarios`, `configuracion`), `paginacion.py` (`pagina`/`por_pagina` y `sin_vacios`) and `comun.py` (text field, error flattening, `ErrorValidacion`). `app.py` solo llama a `validar_*`; un `ErrorValidacion` se responde como `400` con `{error, campos}`.
- `limitador.py` — in-memory login rate limit (per process).
- `texto.py` — `sin_etiquetas()`: quita etiquetas HTML del texto libre antes de persistirlo.
- `slug.py` — `generar_slug()`/`posibles_slugs()`: slugs ASCII y variantes numeradas para los productos.
- `models/` — SQLAlchemy ORM models, re-exported from `models/__init__.py`:
  - `Usuario.py` — `usuarios` (unique `lower(usuario)`, role check, timestamps).
  - `Producto.py` — `categorias`, `unidades`, `productos`, `producto_fotos`, `producto_descuentos`.
  - `Factura.py` — `facturas`, `factura_items`, invoice states, shipping normalization, QR text.
  - `Envio.py` — `envios`, `envio_facturas` (shipment line references with order).
  - `Configuracion.py` — single-row `configuracion` (`id = 1`, `costo_envio`).
  - `Carrito.py` — plain domain helper used for cart totals; it is not a persisted model.
- `migrar_json.py` — one-off importer for the old `data/*.json` files; `--ejemplo` reads the tracked `data/ejemplo_*.json` seed instead.
- `frontend/` — Vite + React 19 + Tailwind CSS v4. Entrypoint `src/main.jsx`; `src/App.jsx` owns products, cart, config and the invoice counters/version used by the paginated views.
- `frontend/src/components/` — UI pieces; `ProductsView`, `CartPanel`, `InvoicesView`, `ProductForm`, `Pagination`, auth pieces `AuthShell`, `PasswordStrength`, `AppLoader`; admin charts are `AccountingCharts` (Recharts).
- `frontend/src/pages/` — `LoginPage`, `RegisterPage`, `ProductsPage`, `InvoicesPage`, `UsersPage` (admin), `AccountingPage` (admin), `EnviosPage` (empleado/admin), `NotFoundPage` (404 dentro del layout, con variante `standalone` para el fallback del router).
- `frontend/src/routes/` — file-based TanStack Router routes; `_app.jsx` is the authenticated layout and enforces admin-only and staff-only routes, `login.jsx` and `registro.jsx` are public, `_app/usuarios.jsx` and `_app/contabilidad.jsx` are admin-only, `_app/envios.jsx` is staff-only, `_app/$.jsx` es el splat que muestra `NotFoundPage` dentro del layout para cualquier ruta desconocida.
- `frontend/src/auth-context.jsx` — session state (`user`, `loading`, `login`, `register`, `logout`, `refreshUser`).
- `frontend/src/lib/roles.js` — role labels and permission helpers (`esAdmin`, `puedeGestionarProductos`, `puedeCambiarEstadoFactura`, …).
- `frontend/src/lib/validaciones/` — esquemas Zod por formulario (`auth`, `productos`, `facturas`, `configuracion`) y `comun.js` (`validar`, `erroresDeZod`, `primerError`, conversión numérica). Las vistas validan con `validar(esquema, datos)` antes de llamar a la API.
- `frontend/src/api.js` — all API calls (`/api` relative). `frontend/src/lib/format.js` — currency/date/unit formatting.
- `frontend/src/index.css` — Tailwind import, `@theme` design tokens, and base styles.
- `data/` — only legacy JSON plus `uploads/` and `secret_key`; runtime state lives in PostgreSQL. `data/*.json` is gitignored except the tracked `data/ejemplo_*.json` seed.

## Database schema

Normalized around independent entities and relationship tables:

- `usuarios` — accounts and roles (`cliente`, `empleado`, `admin`).
- `categorias` — one row per category; `productos.categoria_id` is a nullable FK. Unique case-insensitive name.
- `unidades` — one row per unit of measure; `productos.unidad_id` is a nullable FK. Unique case-insensitive name. `productos` no longer stores `unidad_medida` as text.
- `productos` — unique URL `slug`, price, description, stock, restock flag, `categoria_id` and `unidad_id`.
- `producto_fotos` — one row per photo, ordered; the first is the cover.
- `producto_descuentos` — one-to-one discount per product (`porcentaje`, `desde`, `hasta`).
- `facturas` — invoice header, per-user `numero`, public `codigo`, delivery data, totals, state. `usuario_id` is a nullable FK; `usuario_legado` keeps the original name only for imported invoices whose account no longer exists.
- `factura_items` — invoice lines with `producto_id` (nullable FK), historical `producto_nombre`, `unidad_medida`, `precio_unitario` and `cantidad`. The snapshot keeps invoices readable after a product is renamed or deleted.
- `envios` — shipment header and creator.
- `envio_facturas` — shipment ↔ invoice relation with `orden`; `factura_id` is not unique so a cancelled shipment keeps its historical links and the invoice can be regrouped into a new shipment.
- `configuracion` — single row (`id = 1`) with `costo_envio`.

Money uses `Numeric(12, 2)` (Decimal in Python, float only in JSON responses). Case-insensitive uniqueness is enforced with unique indexes on `lower(...)`.

## API

`GET/POST /api/products`, `PUT/DELETE /api/products/<slug>`, `GET /api/catalogos`, `POST /api/uploads`, `GET/PUT /api/config`, `GET/POST /api/invoices`, `PATCH /api/invoices/<numero>`, `GET/POST /api/envios`, `PATCH /api/envios/<id>`, `GET /api/contabilidad`, `GET /api/admin/usuarios`, `PATCH /api/admin/usuarios/<nombre>/rol`, `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `GET /api/auth/estado`, `PATCH /api/auth/perfil`, `POST /api/auth/password`.

Los listados paginados leen la URL: `GET /api/invoices`, `GET /api/admin/usuarios` y `GET /api/envios` aceptan `pagina`, `por_pagina` (máx. 50) y `busqueda`; facturas añade `desde`, `hasta`, `subtotal_min`, `alcance` (`todas`/`mias`) y `codigo`; envíos añade `disponibles_pagina` y `disponibles_por_pagina` para su segundo listado. `validar_consulta_*` descarta parámetros vacíos y responde `400` con `{error, campos}` si algún valor no es válido.

## Gotchas

- Async bridge: Flask is WSGI. Do not call `asyncio.run()` in views; use `database.ejecutar(coroutine)` or add an async function to `servicios.py`. The engine is bound to one dedicated event-loop thread.
- `sesion_bd()` commits on success and rolls back on exceptions. Do not return ORM objects from it: serialize with `to_dict()` / `usuario_publico()` inside the session and return plain dicts.
- Lazy loading is async and fails outside the session. Models use `lazy="selectin"`/`joined` for relationships that are serialized; keep it that way and use `.with_for_update(of=Model)` when locking rows that have eager relationships.
- `inicializar_base()` runs at import time in `app.py`: it creates missing tables, ensures the `configuracion` row and, only when `productos` is empty, seeds four sample products. If PostgreSQL is unreachable the app fails fast with a clear `RuntimeError`.
- `data/*.json` is local legacy state (only `ejemplo_*.json` is tracked and used as the `--ejemplo` seed). The runtime no longer reads or writes it; only `migrar_json.py` does.
- Uploaded photos still live under `data/uploads/`; the database stores only their URLs.
- Auth: users live in `usuarios` with `scrypt` password hashes (never plaintext). Registration asks for nombres, apellidos, usuario, optional email, and a zxcvbn-strong password.
- Roles live on each user as `rol`: `cliente`, `empleado` or `admin`. `guest` is the unauthenticated visitor and is never stored. The first account in an empty table becomes `admin`; later accounts default to `cliente`.
- Permission guards use `@requiere_roles(...)` in `app.py` and return `403` for a session without the needed role: product writes, uploads, invoice state changes and `/api/envios` require `empleado`/`admin`, while `PUT /api/config`, `/api/admin/*` and `/api/contabilidad` require `admin`. Demoting the last admin returns `409`.
- `GET /api/invoices` returns all invoices for `empleado`/`admin` and only the caller's invoices for `cliente`. Invoice numbers restart per user, so `PATCH /api/invoices/<numero>` accepts an optional `usuario` and returns `409` when the number is ambiguous. The invoices UI lets staff switch between «Todas» y «Mías»; clients see the state read-only. La respuesta es `{facturas, total, pagina, por_pagina, total_paginas, desde, hasta, conteos: {todas, mias}, resumen: {total, canceladas}}`; `conteos` es global y `resumen` respeta los filtros.
- Invoice numbers are assigned inside the same transaction as the stock decrement, with the user row locked (`SELECT … FOR UPDATE`) so multi-process deployments do not reuse a number. Unique `(usuario_id, numero)` backs this up.
- El detalle de una factura usa siempre `factura_items.precio_unitario`, congelado al emitirla (ya con el descuento de ese momento). `FacturaItem.to_dict()` expone `precio_unitario`; la UI no debe recalcular líneas con el precio o descuento actuales del producto. El `subtotal` y `total` del encabezado también son históricos.
- `PATCH /api/invoices/<numero>` rejects `en_envio` with `400` unless the invoice has `a_domicilio`; the invoice UI hides that option for pickup invoices.
- Cancelling an invoice restores its products' stock; cancelling again is idempotent. Reactivating a cancelled invoice deducts stock again and returns `409` if a product is missing or insufficient. Lines whose product was deleted (`producto_id IS NULL`) are skipped when restoring and block reactivation.
- Stock is decremented with row locks on `productos`; invoice creation, cancellation and reactivation run in one transaction. There is no global `threading.Lock` anymore.
- Shipments live in `envios`/`envio_facturas`. A shipment stores invoice references by `codigo` (stable across per-user renumbering) through the relation table. Grouping only accepts home-delivery invoices in `pendiente`/`en_envio` that are not already in another non-cancelled shipment; it sets them to `en_envio`. PATCH `entregado` sets them `pagada`, PATCH `cancelado` returns them to `pendiente`. The shipments UI only exposes cancel; invoice states are changed from Facturas. A cancelled shipment keeps its invoice links, so the same invoice can appear in a new shipment; `inicializar_base()` drops the old unique constraint on `envio_facturas.factura_id` for databases created before this rule.
- Shipment invoice links navigate to `/facturas?factura=<codigo>`; `InvoicesPage` selects the matching invoice and clears the query param.
- `GET /api/invoices` returns invoices newest-first (`fecha DESC, creado_en DESC, id DESC`); the date and creation order are resolved in SQL, not in the frontend. `/api/admin/usuarios` devuelve `{usuarios, total, pagina, por_pagina, total_paginas, desde, hasta, conteo, total_cuentas}` y `/api/envios` devuelve `{envios, facturas_disponibles, …}` con metadatos para ambos listados y un `resumen` global (`activos`, `completados`, `facturas_en_envio`, `por_agrupar`, `total_por_enviar`).
- La paginación y los filtros de facturas, usuarios, envíos y facturas disponibles se resuelven en PostgreSQL (`_paginar`, `_rango`, `_columna_texto` en `servicios.py`). La búsqueda ignora acentos y mayúsculas mediante `lower(translate(...))` y normalización NFD; `InvoicesView`, `UsersPage` y `EnviosPage` solo guardan la página actual y los filtros aplicados. La selección de facturas disponibles guarda objetos completos para conservar la selección entre páginas.
- Invoices show 9 per page in a 3×3 card grid; users, available shipment invoices and shipments use 8 per page, with controls at the top (`frontend/src/components/Pagination.jsx`). El servidor limita la página al rango válido y devuelve `desde`/`hasta` para la etiqueta.
- The shipment badge is derived from its invoices: `Completada` when every invoice is `pagada` or `cancelada`, otherwise `En progreso`; `cancelado` shipments stay `Cancelado`.
- Selecting an invoice in the invoices grid replaces the grid with the detail; the back button is always visible.
- `GET /api/auth/estado` is public and reports `hay_usuarios`, `total_usuarios` and `primer_usuario_admin`; login and registration use it to show the first-admin banner.
- Every `/api/*` and `/uploads/*` request except the `/api/auth` routes and `GET /api/products` requires the session cookie; the SPA redirects to `/login` when `GET /api/auth/me` returns 401.
- `SECRET_KEY` and `SESSION_COOKIE_SECURE` are read from the environment; without `SECRET_KEY`, a stable key is generated at `data/secret_key`. Set `SESSION_COOKIE_SECURE=1` behind HTTPS.
- Session state is a signed Flask cookie (`session['usuario']`), not a database table. Logout only clears that cookie. Renaming a user updates the cookie and invoices follow through `usuario_id`.
- Login rate limit lives in `limitador.py` and is per-process: 5 failures per IP+usuario and 10 per IP in 15 minutes, blocked for 15 minutes, then a successful login clears both counters. Configure with `LOGIN_MAX_INTENTOS`, `LOGIN_MAX_INTENTOS_IP`, `LOGIN_VENTANA_SEGUNDOS`, `LOGIN_BLOQUEO_SEGUNDOS`. It returns `429` with `Retry-After`.
- Frontend cart state is `{ producto, cantidad }` and JSON field names are Spanish (`nombre`, `precio`, `unidad_medida`, `cantidad`). Keep the React components and `app.py` in sync.
- `Carrito.addChart` is spelled that way (not `addToCart`).
- Tailwind v4: add colors/fonts in the `@theme` block in `frontend/src/index.css`; there is no `tailwind.config.js`.
- UI copy uses neutral Spanish (tuteo, not voseo). Branding is **Venture** and prices are formatted in CUP with `es-ES` locale.
- Los filtros donde se escribe (productos, facturas, usuarios, envíos) filtran con `useDebouncedValue` (`frontend/src/lib/useDebounce.js`, 300 ms) para no recalcular en cada pulsación. El `value` del campo sigue siendo el estado inmediato; solo el filtrado usa el valor diferido. Los valores vacíos se aplican al instante para que limpiar un filtro se sienta inmediato.
- The Flask static route is disabled (`static_folder=None`): its GET-only catch-all used to answer `405` for non-GET requests on unknown paths. `app.py` serves `/assets/<path:filename>` and `/favicon.svg` explicitly and keeps the SPA fallback in the 404 handler.
- Product update/delete routes and the product detail page use the unique `slug` column (`<slug>` / `/productos/$slug`), never the name. `slug.py` generates it from the sanitized name, adding `-2`, `-3` … when taken; renaming a product regenerates its slug and the response carries the new one. Update/delete endpoints return `404` for an unknown slug.
- Todo texto libre del usuario pasa por `texto.sin_etiquetas()` antes de guardarse (productos, cuentas, dirección y motivo de facturas, notas de envíos y el importador). Aplícalo en cualquier ruta de escritura nueva; conserva el texto interior (`<b>Hola</b>` → `Hola`) y no toca comparaciones como `3 < 4`.
- Categorías y unidades se reutilizan por nombre normalizado (sin acentos, minúsculas y espacios simples) con `texto.normalizar_nombre()`: `obtener_categoria()` y `obtener_unidad()` en `servicios.py` crean el registro solo si no existe. Los índices `uq_categorias_nombre_lower` y `uq_unidades_nombre_lower` respaldan la unicidad. `eliminar_producto()` borra las categorías y unidades que quedan sin productos.
- `GET /api/catalogos` devuelve `{categorias, unidades}` desde la BD; `ProductForm` lo carga al abrirse y usa `CatalogAutocomplete` para ambos campos. El campo que se escribe libre se envía como texto y el backend lo registra o reutiliza. `crear_tablas()` migra la antigua columna `productos.unidad_medida` a `unidades` y la elimina; `factura_items.unidad_medida` sigue siendo el snapshot histórico de cada línea.
- `README.md` is UTF-8. Older copies were UTF-16LE with a BOM; if you see a BOM, normalize the file to UTF-8.
