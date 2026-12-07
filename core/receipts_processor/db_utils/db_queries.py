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
    """,
        # Работа с pre_staging_transactions и справочниками для LLM-обогащения
    "GET_NEXT_IMPORTED_PRE_STAGING": """
        SELECT 
            pst.id,
            pst.source_extraction_id,
            pst.source_type,
            pst.source_id,
            pst.operation_date,
            pst.operation_time,
            pst.amount,
            pst.currency_id,
            pst.contragent_to_id,
            pst.raw_notes,
            r.raw_payload AS receipt_payload,
            r.description AS receipt_description,
            le.legal_name AS receipt_legal_name,
            le.tax_number AS receipt_tax_number,
            c.currency_id AS currency_code
        FROM processing.pre_staging_transactions pst
        LEFT JOIN processing.receipts r ON pst.source_type = 'receipt' AND pst.source_id = r.id
        LEFT JOIN dicts.legal_entities le ON r.legal_entity_id = le.id
        LEFT JOIN dicts.dicts_currencies c ON pst.currency_id = c.id
        WHERE pst.status_id = (
            SELECT id FROM dicts.dict_statuses 
            WHERE code = 'IMPORTED' AND entity_type = 'TRANSACTION'
        )
        ORDER BY pst.created_at ASC, pst.id ASC
        LIMIT 1
    """,
    "UPDATE_PRE_STAGING_ENRICHED": """
        UPDATE processing.pre_staging_transactions
        SET 
            status_id = %s,
            updated_at = CURRENT_TIMESTAMP,
            transaction_name = %s,
            entity_id = %s,
            registration_date = COALESCE(%s, operation_date, CURRENT_DATE),
            operation_date = COALESCE(%s, operation_date),
            operation_time = COALESCE(%s, operation_time),
            category_id = %s,
            responsible_id = %s,
            contragent_from_id = %s,
            contragent_to_id = COALESCE(%s, contragent_to_id),
            account_id = %s,
            type_id = %s,
            amount = COALESCE(%s, amount),
            raw_notes = %s,
            ai_suggestions = %s::jsonb,
            missing_fields = %s
        WHERE id = %s
    """,
    "UPDATE_PRE_STAGING_STATUS": """
        UPDATE processing.pre_staging_transactions
        SET status_id = %s, updated_at = CURRENT_TIMESTAMP
        WHERE id = %s
    """,
    "PROMOTE_PRE_STAGING_TO_STAGING": """
        INSERT INTO audit.staging_transactions (
            source_extraction_id,
            status_id,
            transaction_name,
            entity_id,
            registration_date,
            operation_date,
            operation_time,
            category_id,
            responsible_id,
            contragent_from_id,
            contragent_to_id,
            account_id,
            type_id,
            amount,
            currency_id,
            code
        )
        SELECT 
            source_extraction_id,
            %s, -- status_id ('TRANSACTION', 'REVIEWED')
            transaction_name,
            entity_id,
            COALESCE(registration_date, operation_date, CURRENT_DATE),
            operation_date,
            operation_time,
            category_id,
            responsible_id,
            contragent_from_id,
            contragent_to_id,
            account_id,
            type_id,
            amount,
            currency_id,
            code
        FROM processing.pre_staging_transactions
        WHERE id = %s
        RETURNING id
    """

}
