from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, func


def serialize(row):
    return jsonable_encoder(
        {c.name: getattr(row, c.name) for c in row.__table__.columns}
    )


def page(db, model, filters, page_number, page_size, order, descending=False):
    count = db.scalar(select(func.count()).select_from(model).where(*filters))
    column = getattr(model, order)
    rows = db.scalars(
        select(model)
        .where(*filters)
        .order_by(column.desc() if descending else column.asc(), model.id)
        .offset((page_number - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [serialize(row) for row in rows],
        "total": count,
        "page": page_number,
        "page_size": page_size,
    }
