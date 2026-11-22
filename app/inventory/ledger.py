from sqlalchemy import insert


def movement(unit, amount, reference_type, reference_id, **fields):
    if not amount:
        return
    unit.connection.execute(
        insert(unit.service.tables["stock_movements"])
        .inline()
        .values(
            quantity_delta=amount,
            reason=unit.reason,
            reference_type=reference_type,
            reference_id=reference_id,
            **fields,
        )
    )
