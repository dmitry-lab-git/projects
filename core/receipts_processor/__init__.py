from core.db_utils.db_access import QueryRegistry
from receipts_processor.db_utils.db_queries import QUERIES

QueryRegistry.register(QUERIES)
