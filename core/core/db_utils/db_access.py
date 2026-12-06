import logging
import os
import time

try:
    import psycopg
except ImportError:
    psycopg = None

try:
    import psycopg2
except ImportError:
    psycopg2 = None

_DB_OPERATIONAL_ERRORS = tuple(
    err for err in (
        getattr(psycopg, "OperationalError", None),
        getattr(psycopg2, "OperationalError", None),
    )
    if err is not None
)


class QueryRegistry:
    _queries = {}

    @classmethod
    def register(cls, queries: dict):
        cls._queries.update(queries)

    @classmethod
    def get(cls, key: str):
        if key not in cls._queries:
            raise KeyError(f"Запрос '{key}' не найден в реестре!")
        return cls._queries[key]


_STATUS_CACHE = {}


def _is_conn_closed(conn) -> bool:
    if conn is None:
        return True
    # psycopg (v3): conn.closed -> bool; psycopg2: conn.closed -> int (0 = open)
    closed = getattr(conn, "closed", True)
    return bool(closed) if isinstance(closed, bool) else (closed != 0)


def _in_managed_transaction(conn) -> bool:
    """Проверяет, открыта ли уже транзакция (в т.ч. через with conn.transaction())."""
    # psycopg (v3): conn.info.transaction_status != 0 (0 == IDLE)
    info = getattr(conn, "info", None)
    if info is not None and hasattr(info, "transaction_status"):
        return info.transaction_status != 0
    # psycopg2: conn.get_transaction_status() != 0
    if hasattr(conn, "get_transaction_status"):
        return conn.get_transaction_status() != 0
    return False



def _validate_connection(conn):
    """Проверяет состояние соединения с паузой при ошибке (psycopg v3 и psycopg2)."""
    if _is_conn_closed(conn):
        logging.error("Соединение с БД потеряно! Ожидание перед попыткой доступа...")
        time.sleep(5)
        err_cls = getattr(psycopg, "OperationalError", None) or getattr(psycopg2, "OperationalError", RuntimeError)
        raise err_cls("Database connection is closed.")
    return conn


def db_get_stats(conn, query_key, params=()):
    """Возвращает данные как словарь для удобного доступа по именам."""
    conn = _validate_connection(conn)
    query = QueryRegistry.get(query_key)
    with conn.cursor() as cur:
        cur.execute(query, params)
        colnames = [desc[0] for desc in cur.description]
        row = cur.fetchone()
        return dict(zip(colnames, row)) if row else {}


def load_status_cache(conn):
    """Строго наполняет кэш из БД. Вызывается только внутри функций с живым conn."""
    conn = _validate_connection(conn)
    global _STATUS_CACHE
    query = "SELECT code, id FROM dicts.dict_statuses WHERE entity_type = 'api_requests'"
    with conn.cursor() as cur:
        cur.execute(query)
        _STATUS_CACHE = {row[0]: row[1] for row in cur.fetchall()}


def get_status_id(conn, entity_type, code):
    conn = _validate_connection(conn)
    cache_key = (entity_type, code)
    if cache_key in _STATUS_CACHE:
        return _STATUS_CACHE[cache_key]

    query = "SELECT id FROM dicts.dict_statuses WHERE entity_type = %s AND code = %s"
    with conn.cursor() as cur:
        cur.execute(query, (entity_type, code))
        row = cur.fetchone()

    if not row:
        raise RuntimeError(f"Статус '{code}' для '{entity_type}' не найден!")

    _STATUS_CACHE[cache_key] = row[0]
    return row[0]


def db_execute_update(conn, query_key, params=()):
    """Выполняет UPDATE/DELETE."""
    conn = _validate_connection(conn)
    query = QueryRegistry.get(query_key)
    managed = _in_managed_transaction(conn)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
        if not managed:
            conn.commit()
    except Exception as e:
        if not managed:
            conn.rollback()
        logging.error(f"DB Update Error: {e}")
        raise


def db_execute(conn, query_key, params=()):
    """Выполняет запрос INSERT или сложный INSERT/UPDATE, возвращая результат."""
    conn = _validate_connection(conn)
    query = QueryRegistry.get(query_key)
    managed = _in_managed_transaction(conn)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            if cur.description:
                result = cur.fetchone()
                val = result[0] if result else None
            else:
                val = True
        if not managed:
            conn.commit()
        return val
    except Exception as e:
        if not managed:
            conn.rollback()
        logging.error(f"DB Execute Error: {e}")
        raise


def db_fetch_val(conn, query_key, params=None, default=None):
    """Выполняет запрос и возвращает единственное значение."""
    conn = _validate_connection(conn)
    query = QueryRegistry.get(query_key)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            result = cur.fetchone()
            return result[0] if result else default
    except Exception as e:
        logging.error(f"DB Error: {e}")
        return default


def db_fetch_row(conn, query_key, params=None, key=None):
    """Выполняет запрос и возвращает значение колонки или словарь всей строки."""
    conn = _validate_connection(conn)
    query = QueryRegistry.get(query_key)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            if not cur.description:
                return None

            row = cur.fetchone()
            if not row:
                return None

            columns = [desc[0] for desc in cur.description]
            row_dict = dict(zip(columns, row))

            if key is not None:
                return row_dict.get(key)
            return row_dict
    except Exception as e:
        logging.error(f"DB Error (fetch_row): {e}")
        raise
