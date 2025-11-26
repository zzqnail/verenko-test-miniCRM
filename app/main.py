import random
from collections import defaultdict
from typing import List

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from . import models, schemas
from .database import Base, engine, get_db

# Создание таблиц
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Mini CRM Lead Distribution")


# ---------- service helpers ----------

def get_or_create_lead(
    db: Session, external_id: str, name: str | None = None
) -> models.Lead:
    lead = (
        db.query(models.Lead)
        .filter(models.Lead.external_id == external_id)
        .first()
    )
    if lead:
        # можно обновить имя, если раньше было пустое
        if name and not lead.name:
            lead.name = name
            db.add(lead)
            db.commit()
            db.refresh(lead)
        return lead

    lead = models.Lead(external_id=external_id, name=name)
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead


def choose_operator_for_source(
    db: Session, source: models.Source
) -> models.Operator | None:
    """
    Алгоритм распределения:
    1) Берём все конфигурации source_operator_configs для источника.
    2) Отбираем операторов, которые:
       - активны;
       - их текущий load (кол-во активных контактов) < load_limit.
    3) Делаем random.choices по весам среди кандидатов.
    4) Если кандидатов нет — возвращаем None.
    """

    configs = (
        db.query(models.SourceOperatorConfig)
        .filter(models.SourceOperatorConfig.source_id == source.id)
        .all()
    )

    if not configs:
        return None

    candidates = []
    weights = []

    for cfg in configs:
        op = cfg.operator
        if not op.is_active:
            continue

        active_count = (
            db.query(models.Contact)
            .filter(
                models.Contact.operator_id == op.id,
                models.Contact.is_active.is_(True),
            )
            .count()
        )

        if active_count >= op.load_limit:
            continue

        candidates.append(op)
        weights.append(cfg.weight)

    if not candidates:
        return None

    chosen = random.choices(candidates, weights=weights, k=1)[0]
    return chosen


# ---------- Operators endpoints ----------

@app.post("/operators", response_model=schemas.OperatorRead)
def create_operator(
    operator_in: schemas.OperatorCreate, db: Session = Depends(get_db)
):
    op = models.Operator(
        name=operator_in.name,
        is_active=operator_in.is_active,
        load_limit=operator_in.load_limit,
    )
    db.add(op)
    db.commit()
    db.refresh(op)
    return op


@app.get("/operators", response_model=List[schemas.OperatorRead])
def list_operators(db: Session = Depends(get_db)):
    return db.query(models.Operator).all()


@app.patch("/operators/{operator_id}", response_model=schemas.OperatorRead)
def update_operator(
    operator_id: int,
    operator_in: schemas.OperatorUpdate,
    db: Session = Depends(get_db),
):
    op = db.query(models.Operator).get(operator_id)
    if not op:
        raise HTTPException(status_code=404, detail="Operator not found")

    if operator_in.name is not None:
        op.name = operator_in.name
    if operator_in.is_active is not None:
        op.is_active = operator_in.is_active
    if operator_in.load_limit is not None:
        op.load_limit = operator_in.load_limit

    db.add(op)
    db.commit()
    db.refresh(op)
    return op


# ---------- Sources & configs ----------

@app.post("/sources", response_model=schemas.SourceRead)
def create_source(
    source_in: schemas.SourceCreate, db: Session = Depends(get_db)
):
    src = models.Source(name=source_in.name, code=source_in.code)
    db.add(src)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=400, detail="Source code must be unique")
    db.refresh(src)
    return src


@app.get("/sources", response_model=List[schemas.SourceRead])
def list_sources(db: Session = Depends(get_db)):
    return db.query(models.Source).all()


@app.post(
    "/sources/{source_id}/operators",
    response_model=schemas.SourceOperatorConfigRead,
)
def attach_operator_to_source(
    source_id: int,
    cfg_in: schemas.SourceOperatorConfigCreate,
    db: Session = Depends(get_db),
):
    source = db.query(models.Source).get(source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")

    op = db.query(models.Operator).get(cfg_in.operator_id)
    if not op:
        raise HTTPException(status_code=404, detail="Operator not found")

    cfg = models.SourceOperatorConfig(
        source_id=source.id,
        operator_id=op.id,
        weight=cfg_in.weight,
    )
    db.add(cfg)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400, detail="Config for this operator and source already exists"
        )
    db.refresh(cfg)
    return cfg


@app.get(
    "/sources/{source_id}/operators",
    response_model=List[schemas.SourceOperatorConfigRead],
)
def list_source_configs(source_id: int, db: Session = Depends(get_db)):
    return (
        db.query(models.SourceOperatorConfig)
        .filter(models.SourceOperatorConfig.source_id == source_id)
        .all()
    )


# ---------- Leads & contacts ----------

@app.get("/leads", response_model=List[schemas.LeadRead])
def list_leads(db: Session = Depends(get_db)):
    return db.query(models.Lead).all()


@app.post("/contacts", response_model=schemas.ContactRead)
def create_contact(
    contact_in: schemas.ContactCreate, db: Session = Depends(get_db)
):
    # 1. Источник
    source = (
        db.query(models.Source)
        .filter(models.Source.code == contact_in.source_code)
        .first()
    )
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")

    # 2. Лид
    lead = get_or_create_lead(
        db=db,
        external_id=contact_in.lead_external_id,
        name=contact_in.lead_name,
    )

    # 3. Выбор оператора по весам и лимиту
    operator = choose_operator_for_source(db, source)

    # Вариант, который я выбираю: создаём обращение даже без оператора.
    # operator_id может быть None.
    contact = models.Contact(
        lead_id=lead.id,
        source_id=source.id,
        operator_id=operator.id if operator else None,
        message=contact_in.message,
        is_active=True,
    )

    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


@app.get("/contacts", response_model=List[schemas.ContactRead])
def list_contacts(db: Session = Depends(get_db)):
    return db.query(models.Contact).all()


# ---------- Stats ----------

@app.get("/stats/operators", response_model=List[schemas.OperatorStats])
def operator_stats(db: Session = Depends(get_db)):
    contacts = db.query(models.Contact).all()

    # словари для агрегации
    ops = {op.id: op for op in db.query(models.Operator).all()}
    srcs = {s.id: s for s in db.query(models.Source).all()}

    total_by_op = defaultdict(int)
    by_op_src = defaultdict(lambda: defaultdict(int))

    for c in contacts:
        if c.operator_id is None:
            continue
        total_by_op[c.operator_id] += 1
        by_op_src[c.operator_id][c.source_id] += 1

    result: list[schemas.OperatorStats] = []

    for op_id, op in ops.items():
        total = total_by_op.get(op_id, 0)
        src_stats = []
        for src_id, cnt in by_op_src[op_id].items():
            src = srcs.get(src_id)
            if not src:
                continue
            src_stats.append(
                schemas.OperatorStatsBySource(
                    source_id=src.id,
                    source_code=src.code,
                    count=cnt,
                )
            )

        result.append(
            schemas.OperatorStats(
                operator_id=op.id,
                operator_name=op.name,
                total_contacts=total,
                by_source=src_stats,
            )
        )

    return result
