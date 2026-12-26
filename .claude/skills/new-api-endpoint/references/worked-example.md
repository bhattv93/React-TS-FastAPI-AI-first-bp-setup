# Worked example: an `item` resource with a database, not-found and conflict

`health.py` shows routing and schemas, but no service, session or domain error. This is the full pattern for a
resource backed by a table. Adapt the names; keep the shape. Read it before writing the service.

## Contents

- [Migration and model](#migration-and-model)
- [Schemas](#schemas)
- [Service](#service)
- [Router](#router)
- [Tests](#tests)
- [Why it is shaped this way](#why-it-is-shaped-this-way)

## Migration and model

`backend/db/migrations/V<timestamp>__create_item.sql` (from `just db-new create_item`; see the
`new-db-migration` skill):

```sql
CREATE TABLE item (
    id         BIGINT       GENERATED ALWAYS AS IDENTITY,
    sku        VARCHAR(40)  NOT NULL,
    name       VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_item PRIMARY KEY (id),
    CONSTRAINT uq_item_sku UNIQUE (sku)
);
```

`backend/src/app/models/item.py` (export it from `models/__init__.py`):

```python
class Item(TimestampMixin, Base):
    """A catalogue item."""

    __tablename__ = "item"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
```

## Schemas

`backend/src/app/schemas/item.py`:

```python
class ItemCreate(BaseModel):
    """Request body for creating an item."""

    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)


class ItemRead(BaseModel):
    """An item as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
```

## Service

`backend/src/app/services/items.py`. Plain arguments in, ORM objects out, no FastAPI import, owns the
transaction, raises domain errors (numpy docstrings with `Raises` omitted here for brevity; the gate requires
them):

```python
async def get_item(session: AsyncSession, item_id: int) -> Item:
    async with session.begin():
        item = await session.get(Item, item_id)
    if item is None:
        raise NotFoundError(f"Item {item_id} does not exist", details={"id": item_id})
    return item


async def create_item(session: AsyncSession, *, sku: str, name: str) -> Item:
    item = Item(sku=sku, name=name)
    try:
        async with session.begin():
            session.add(item)
    except IntegrityError as exc:
        raise ConflictError(f"SKU {sku} is already used", details={"sku": sku}) from exc
    await session.refresh(item)
    return item
```

## Router

`backend/src/app/api/router/items.py`, registered in `api/routes.py` with
`api_router.include_router(items.router)` (served under `/api/v1`):

```python
router = APIRouter(prefix="/items", tags=["items"])


@router.get("/{item_id}", response_model=ItemRead)
async def read_item(
    item_id: Annotated[int, Path(gt=0)], session: SessionDep, _user: CurrentUserDep
) -> ItemRead:
    return ItemRead.model_validate(await items_service.get_item(session, item_id))


@router.post("", response_model=ItemRead, status_code=status.HTTP_201_CREATED)
async def create_item(body: ItemCreate, session: SessionDep, _user: CurrentUserDep) -> ItemRead:
    item = await items_service.create_item(session, sku=body.sku, name=body.name)
    return ItemRead.model_validate(item)
```

Import the service as a module (`from app.services import items as items_service`) so tests can replace one
function with `monkeypatch`.

## Tests

Unit (`backend/tests/unit/test_items.py`): the route in isolation, the service replaced.

```python
@pytest.mark.ac("AIFS-0123", "AC-2")
async def test_unknown_item_is_a_404_envelope(app, client, monkeypatch) -> None:
    async def missing(_session, item_id):
        raise NotFoundError(f"Item {item_id} does not exist")

    monkeypatch.setattr(items_service, "get_item", missing)
    app.dependency_overrides[get_session] = lambda: FakeSession()
    response = await client.get("/api/v1/items/7")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_non_positive_id_is_rejected(app, client) -> None:
    app.dependency_overrides[get_session] = lambda: FakeSession()
    response = await client.get("/api/v1/items/0")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "request_validation_error"
```

Add the success case the same way (the fake returns `Item(id=7, sku="A-1", name="Anvil")`) and a 409 case for
`create_item`. Integration (`backend/tests/integration/test_items.py`): the service against real Postgres,
where the unique constraint actually fires.

```python
async def test_duplicate_sku_is_a_conflict(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await items_service.create_item(session, sku="DUP-1", name="first")
    async with factory() as session:
        with pytest.raises(ConflictError):
            await items_service.create_item(session, sku="DUP-1", name="second")
```

## Why it is shaped this way

- **Domain errors, not `HTTPException`:** the service stays HTTP-free, and the handler in `core/errors.py`
  turns every error into the one envelope the frontend's `toApiError` understands.
- **Catch `IntegrityError` at commit:** checking "does the SKU exist?" first is a race; the database
  constraint is the only reliable guard, and the service translates it.
- **`Path(gt=0)` and `Field` limits:** invalid input never reaches the service, and the limits mirror the
  column sizes so a 500 from the database cannot happen.
- **`CurrentUserDep` on every route:** authentication arrives later without changing route signatures.
- **Unit for HTTP behaviour, integration for queries:** fast tests cover the envelope and status codes; only
  database rules (uniqueness, defaults) need Docker.
