QUERIES = {
    # Работа с source_files
    "MARK_FILE_UNREADABLE": """
        UPDATE processing.source_files 
        SET status_id = (SELECT id FROM dicts.dict_statuses WHERE code = 'UNREADABLE' AND entity_type = 'source_files')
        WHERE file_hash = %s
    """,
    "GET_FILE_ID_BY_PATH": """
        SELECT id FROM processing.source_files WHERE file_path = %s
    """,
    "GET_FILE_AND_BLOB_STATUS_BY_HASH": """
        SELECT 
            sf.id,
            EXISTS(
                SELECT 1 FROM processing.source_file_blobs b WHERE b.source_file_id = sf.id
            ) AS has_blob
        FROM processing.source_files sf
        WHERE sf.file_hash = %s
        LIMIT 1;
    """,
    "INSERT_SOURCE_FILE": """
        INSERT INTO processing.source_files 
        (
            id, file_name, file_path, file_size, file_hash, status_id,
            reject_reason, created_at, upload_date, ingress_zone, is_important,
            doc_type, doc_title
        ) 
        VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s, %s, %s, 'RECEIPT', %s)
        ON CONFLICT (file_hash) DO NOTHING
        RETURNING id
    """,
    "INSERT_SOURCE_FILE_BLOB": """
        INSERT INTO processing.source_file_blobs (
            source_file_id,
            compressed_data,
            mime_type,
            original_size,
            compressed_size,
            compression_ratio,
            is_protected
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (source_file_id) DO NOTHING;
    """,
    "GET_NEXT_UNPROCESSED_FILE": """
        SELECT id, file_path 
        FROM processing.source_files
        WHERE status_id = (
            SELECT id FROM dicts.dict_statuses 
            WHERE code = 'READY_TO_SEND' AND entity_type = 'source_files'
        )
        ORDER BY created_at ASC, id ASC LIMIT 1
    """,
    "UPDATE_FILE_STATUS": """
        UPDATE processing.source_files
        SET status_id = %s
        WHERE id = %s
    """,
    "UPDATE_FILE_STATUS_AND_PATH": """
        UPDATE processing.source_files
        SET status_id = %s, file_path = %s
        WHERE id = %s
    """,
    "UPDATE_FILE_COMPLETED": """
        UPDATE processing.source_files
        SET status_id = %s,
            file_path = %s,
            doc_type = 'RECEIPT',
            doc_title = %s
        WHERE id = %s
    """,
    "CHECK_FINISHED_BY_HASH": """
        SELECT id FROM processing.source_files 
        WHERE file_hash = %s
        LIMIT 1
    """,
    "GET_STATUS_ID": """
        SELECT id FROM dicts.dict_statuses 
        WHERE code = %s AND entity_type = %s
    """,
    "INSERT_LEGAL_ENTITY": """
        INSERT INTO dicts.legal_entities (id, legal_name, tax_number, legal_address, status_id)
        VALUES (%s, %s, %s, %s, %s)
    """,
    "INSERT_RECEIPT": """
        INSERT INTO processing.receipts
        (
            id, source_file_id, receipt_index_on_file, status_id, created_at, 
            raw_payload, legal_entity_id, amount, currency_id, operation_date, 
            operation_time, description
        )
        VALUES 
        (%s, %s, %s, %s, CURRENT_TIMESTAMP, %s, %s, %s, %s, %s, %s, %s)
    """,
    "GET_CURRENCY_BY_CODE": """
        SELECT id FROM dicts.dicts_currencies WHERE currency_id = %s
    """,
    "GET_LEGAL_ENTITY_BY_TAX": """
        SELECT id FROM dicts.legal_entities WHERE tax_number = %s
    """
}
