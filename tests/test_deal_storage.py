from datetime import date
from decimal import Decimal

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import Deal, PayComponent, create_db
from core.deal_storage import save_reviewed_deal


def test_reviewed_deal_uses_configured_calculations_and_persists_components(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "saved.db")))
    create_db(engine)

    deal_id = save_reviewed_deal(
        engine,
        deal_date=date(2026, 3, 5),
        stock_number="S-201",
        year=2026,
        model="Equinox",
        deal_type="Used",
        sale_price=45000,
        cost=42000,
        trade_allowance=10000,
        trade_acv=8000,
        back_gross=1500,
    )

    with Session(engine) as session:
        saved = session.get(Deal, deal_id)
        components = {
            component.component_name: component.amount
            for component in session.query(PayComponent).filter_by(deal_id=deal_id)
        }

    assert saved is not None
    assert saved.stock_number == "S-201"
    assert saved.year == 2026
    assert saved.deal_type == "Used"
    assert saved.front_gross == Decimal("500.00")
    assert saved.total_gross == Decimal("3260.00")
    assert components == {
        "flat_per_unit": Decimal("200.00"),
        "back_spiff": Decimal("45.00"),
        "onstar_activation_bonus": Decimal("0.00"),
        "onstar_retention_bonus": Decimal("0.00"),
        "units": Decimal("1.00"),
    }
    engine.dispose()
