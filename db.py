import os
import asyncpg

pool: asyncpg.Pool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS gifts (
    name TEXT NOT NULL,
    num INT NOT NULL,
    model TEXT, backdrop TEXT, symbol TEXT,
    owner_username TEXT, owner_name TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (name, num)
);
CREATE INDEX IF NOT EXISTS gifts_filter_idx ON gifts (name, model, backdrop, symbol);
CREATE INDEX IF NOT EXISTS gifts_upd_idx ON gifts (updated_at);
CREATE TABLE IF NOT EXISTS tracked (
    name TEXT PRIMARY KEY,
    next_num INT NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS hidden (username TEXT PRIMARY KEY);
"""

COLUMNS = {"model", "backdrop", "symbol"}
VISIBLE = (
    "owner_username IS NOT NULL "
    "AND owner_username NOT IN (SELECT username FROM hidden)"
)


async def init():
    global pool
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=5)
    await pool.execute(SCHEMA)


# ---------- отслеживаемые подарки ----------
async def add_tracked(name: str):
    await pool.execute(
        "INSERT INTO tracked(name) VALUES($1) ON CONFLICT DO NOTHING", name
    )


async def get_tracked():
    rows = await pool.fetch("SELECT name, next_num FROM tracked ORDER BY name")
    return [(r["name"], r["next_num"]) for r in rows]


async def set_next(name: str, n: int):
    await pool.execute("UPDATE tracked SET next_num=$2 WHERE name=$1", name, n)


async def list_gifts():
    rows = await pool.fetch(
        f"""SELECT t.name, count(g.num) FILTER (WHERE {VISIBLE.replace('owner_username','g.owner_username')}) AS c
            FROM tracked t LEFT JOIN gifts g ON g.name=t.name
            GROUP BY t.name ORDER BY t.name"""
    )
    return [(r["name"], r["c"]) for r in rows]


# ---------- гифты ----------
async def upsert_gift(name, num, d):
    await pool.execute(
        """INSERT INTO gifts(name,num,model,backdrop,symbol,owner_username,owner_name,updated_at)
           VALUES($1,$2,$3,$4,$5,$6,$7,now())
           ON CONFLICT (name,num) DO UPDATE SET
             model=$3, backdrop=$4, symbol=$5,
             owner_username=$6, owner_name=$7, updated_at=now()""",
        name, num, d["model"], d["backdrop"], d["symbol"],
        d["owner_username"], d["owner_name"],
    )


async def oldest(limit: int):
    rows = await pool.fetch(
        "SELECT name, num FROM gifts ORDER BY updated_at LIMIT $1", limit
    )
    return [(r["name"], r["num"]) for r in rows]


def _where(name, filters):
    args = [name]
    sql = f"name=$1 AND {VISIBLE}"
    for col in ("model", "backdrop", "symbol"):
        v = filters.get(col)
        if v:
            args.append(v)
            sql += f" AND {col}=${len(args)}"
    return sql, args


async def distinct(name, col, filters, limit, offset):
    assert col in COLUMNS
    where, args = _where(name, filters)
    rows = await pool.fetch(
        f"""SELECT {col} AS v, count(*) AS c FROM gifts
            WHERE {where} AND {col} IS NOT NULL
            GROUP BY {col} ORDER BY c DESC, {col}
            LIMIT {int(limit)} OFFSET {int(offset)}""",
        *args,
    )
    total = await pool.fetchval(
        f"SELECT count(DISTINCT {col}) FROM gifts WHERE {where} AND {col} IS NOT NULL",
        *args,
    )
    return [(r["v"], r["c"]) for r in rows], total


async def search(name, filters, limit, offset):
    where, args = _where(name, filters)
    rows = await pool.fetch(
        f"""SELECT num, model, backdrop, symbol, owner_username FROM gifts
            WHERE {where} ORDER BY num LIMIT {int(limit)} OFFSET {int(offset)}""",
        *args,
    )
    total = await pool.fetchval(f"SELECT count(*) FROM gifts WHERE {where}", *args)
    return rows, total


async def stats():
    return await pool.fetchrow(
        "SELECT count(*) AS total, count(owner_username) AS with_owner FROM gifts"
    )


# ---------- скрытие ----------
async def hide(username: str):
    await pool.execute(
        "INSERT INTO hidden(username) VALUES($1) ON CONFLICT DO NOTHING", username.lower()
    )


async def unhide(username: str):
    await pool.execute("DELETE FROM hidden WHERE username=$1", username.lower())
