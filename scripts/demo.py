"""Modo de demonstração descartável, isolado dos ficheiros da empresa."""

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def seed(db):
    with db.get_connection() as conn:
        if conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]:
            raise ValueError("A demonstração requer uma base nova.")
    for i, name in enumerate(("Condensador", "Relé", "Fusível", "Conector", "Resistência", "Regulador")):
        db.add_component(
            f"DEMO-{i + 1:02}",
            name,
            5 + i,
            8 + i,
            supplier="Fornecedor de teste",
            preco_compra=round((5 + i) * 0.65, 2),
        )
    for i in range(32):
        part = i % 6 + 1
        rid = db.add_repair_with_stock_update(
            f"Cliente fictício {i + 1:02}",
            f"00000{i:04}",
            "",
            "",
            "Inspeção e teste em bancada",
            f"{part}:1",
            0,
            [(part, 1)],
            hours_worked=(i % 5) / 2,
            payment_status="Pago" if i % 3 == 0 else "Pendente",
            repair_status=("Entregue", "Em Análise", "Aguardar Componentes", "Pronto a Entregar")[i % 4],
            problem_summary=("Fonte de alimentação", "Placa de controlo")[i % 2],
            device_imei=f"EXEMPLO-{0 if i in (8, 20) else i:03}",
            due_date=str(date.today() + timedelta(days=i % 8 - 2)),
            warranty_until=str(date.today() + timedelta(days=90)),
        )
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE repairs SET date=?, paid_at=CASE WHEN payment_status='Pago' THEN ? END WHERE id=?",
                (str(date.today() - timedelta(days=i)), str(date.today() - timedelta(days=i // 2)), rid),
            )
            if i == 8:
                conn.execute("UPDATE repairs SET technical_notes=? WHERE id=?", ("Substituição do fusível. Teste em carga concluído.", rid))
            conn.commit()


def main():
    from database.db_manager import DatabaseManager
    from ui.app import IndutechproApp

    with (
        TemporaryDirectory(prefix="Indutechpro-demo-") as tmp,
        patch("database.db_manager.get_base_path", return_value=tmp),
        patch("ui.utils.get_base_path", return_value=tmp),
    ):
        if DatabaseManager._instance is not None:
            raise RuntimeError("Abra a demonstração num processo separado.")
        db = DatabaseManager(str(Path(tmp) / "database" / "indutechpro.db"))
        try:
            seed(db)
            app = IndutechproApp()
            app.testing = True
            app.root.title("DEMONSTRAÇÃO · dados fictícios apagados ao fechar")
            app.run()
        finally:
            db.close_connection()


if __name__ == "__main__":
    main()
