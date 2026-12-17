import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from apve.bootstrap.api import app
from apve.modules.analytics.public import DatasetError, import_dataset


def test_csv_keeps_authorized_units_and_leading_zero_categories() -> None:
    data = import_dataset(
        b"Mes,Trabajos [unidades],Sede\nEnero,12,001\nFebrero,18,009\n",
        "tabla.csv",
        "Trabajos",
        "Estadísticas internas",
    )
    assert data.source and data.source.name == "Estadísticas internas"
    assert data.columns[1].unit == "unidades"
    assert data.rows == [
        {"mes": "Enero", "trabajos": 12, "sede": "001"},
        {"mes": "Febrero", "trabajos": 18, "sede": "009"},
    ]


def test_excel_requires_values_and_refuses_formulas() -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Zona", "Carga [kWh]"])
    sheet.append(["Norte", 2.5])
    data = io.BytesIO()
    book.save(data)
    assert import_dataset(data.getvalue(), "carga.xlsx", "Carga", "Registro").rows == [
        {"zona": "Norte", "carga": 2.5}
    ]
    sheet["B2"] = "=2+3"
    data = io.BytesIO()
    book.save(data)
    with pytest.raises(DatasetError, match="fórmulas"):
        import_dataset(data.getvalue(), "carga.xlsx", "Carga", "Registro")


def test_dataset_upload_from_form_uses_the_canonical_contract() -> None:
    response = TestClient(app).post(
        "/api/v1/analytics/datasets/import",
        data={"title": "Carga", "source": "Registro de operaciones"},
        files={"file": ("carga.csv", b"Zona,Carga [kWh]\nNorte,20\n", "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["rows"] == [{"zona": "Norte", "carga": 20}]
