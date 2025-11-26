from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


# ---------- Operator ----------

class OperatorBase(BaseModel):
    name: str
    is_active: bool = True
    load_limit: int = 10


class OperatorCreate(OperatorBase):
    pass


class OperatorUpdate(BaseModel):
    name: Optional[str] = None
    is_active: Optional[bool] = None
    load_limit: Optional[int] = None


class OperatorRead(OperatorBase):
    id: int

    class Config:
        from_attributes = True


# ---------- Source ----------

class SourceBase(BaseModel):
    name: str
    code: str


class SourceCreate(SourceBase):
    pass


class SourceRead(SourceBase):
    id: int

    class Config:
        from_attributes = True


# ---------- SourceOperatorConfig ----------

class SourceOperatorConfigBase(BaseModel):
    operator_id: int
    weight: int


class SourceOperatorConfigCreate(SourceOperatorConfigBase):
    pass


class SourceOperatorConfigRead(SourceOperatorConfigBase):
    id: int
    source_id: int

    class Config:
        from_attributes = True


# ---------- Lead & Contact ----------

class ContactBase(BaseModel):
    message: Optional[str] = None
    is_active: bool = True


class ContactCreate(BaseModel):
    lead_external_id: str
    lead_name: Optional[str] = None
    source_code: str
    message: Optional[str] = None


class ContactRead(BaseModel):
    id: int
    lead_id: int
    source_id: int
    operator_id: Optional[int]
    message: Optional[str]
    created_at: datetime
    is_active: bool

    class Config:
        from_attributes = True


class LeadBase(BaseModel):
    external_id: str
    name: Optional[str] = None


class LeadCreate(LeadBase):
    pass


class LeadRead(LeadBase):
    id: int
    contacts: List[ContactRead] = []

    class Config:
        from_attributes = True


# ---------- Stats ----------

class OperatorStatsBySource(BaseModel):
    source_id: int
    source_code: str
    count: int


class OperatorStats(BaseModel):
    operator_id: int
    operator_name: str
    total_contacts: int
    by_source: List[OperatorStatsBySource]
