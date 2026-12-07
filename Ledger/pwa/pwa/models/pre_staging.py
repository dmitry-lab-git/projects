from datetime import datetime, date, time
from decimal import Decimal
from typing import Optional
import uuid

from pydantic import BaseModel, Field as PydanticField
from sqlmodel import SQLModel, Field, Column
from sqlalchemy import DateTime, Date, Time, String, Integer, Numeric, Text, ForeignKey, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB, ARRAY


class PreStagingTransaction(SQLModel, table=True):
    __tablename__ = "pre_staging_transactions"
    __table_args__ = {"schema": "processing", "extend_existing": True}

    id: uuid.UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            primary_key=True,
            server_default=text("gen_random_uuid()"),
            nullable=False,
        )
    )
    source_extraction_id: uuid.UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("dicts.source_extractions.id"),
            nullable=False,
        )
    )
    source_type: str = Field(sa_column=Column(String(50), nullable=False))
    source_id: Optional[uuid.UUID] = Field(
        default=None,
        sa_column=Column(PG_UUID(as_uuid=True), nullable=True),
    )
    status_id: uuid.UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("dicts.dict_statuses.id"),
            nullable=False,
        )
    )
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            server_default=text("CURRENT_TIMESTAMP"),
            nullable=False,
        )
    )
    updated_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            server_default=text("CURRENT_TIMESTAMP"),
            nullable=False,
        )
    )

    transaction_name: Optional[str] = Field(default=None, sa_column=Column(String(512), nullable=True))
    entity_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    registration_date: Optional[date] = Field(default=None, sa_column=Column(Date, nullable=True))
    operation_date: Optional[date] = Field(default=None, sa_column=Column(Date, nullable=True))
    operation_time: Optional[time] = Field(default=None, sa_column=Column(Time, nullable=True))
    category_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    responsible_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    contragent_from_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    contragent_to_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    account_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    type_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    amount: Optional[Decimal] = Field(default=None, sa_column=Column(Numeric(19, 4), nullable=True))
    currency_id: Optional[uuid.UUID] = Field(default=None, sa_column=Column(PG_UUID(as_uuid=True), nullable=True))
    code: Optional[int] = Field(default=None, sa_column=Column(Integer, nullable=True))
    raw_notes: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    ai_suggestions: Optional[dict] = Field(default=None, sa_column=Column(JSONB, nullable=True))
    missing_fields: Optional[list[str]] = Field(default=None, sa_column=Column(ARRAY(Text), nullable=True))


class AiSuggestionOption(BaseModel):
    """Типизированная подсказка AI для одного поля."""
    id: str
    code: str = ""
    name: str = ""
    reason: str = ""
    confidence_pct: int = 0


class PreStagingItemDTO(BaseModel):
    """Типизированная карточка элемента очереди для отображения в UI Reflex."""
    id: str
    source_extraction_id: str
    source_type: str
    source_id: str = ""
    transaction_name: str = ""
    amount: str = ""
    operation_date: str = ""
    operation_time: str = ""
    currency_id: str = ""
    type_id: str = ""
    entity_id: str = ""
    category_id: str = ""
    responsible_id: str = ""
    contragent_from_id: str = ""
    contragent_to_id: str = ""
    account_id: str = ""
    raw_notes: str = ""
    missing_fields: list[str] = PydanticField(default_factory=list)
    missing_count: int = 0