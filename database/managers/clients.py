"""Client-related database operations."""

from typing import Dict, List


class ClientOperationsMixin:
    """CRUD and lookup operations for clients."""

    def add_client(self, name: str, phone: str, nif: str = "", address: str = "") -> int:
        """Create a record without changing another client's details."""
        with self.get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO clients (name, phone, nif, address) VALUES (?, ?, ?, ?) ON CONFLICT(phone) DO NOTHING",
                (name, phone, nif, address),
            )
            if not cursor.rowcount:
                raise ValueError("Já existe um cliente com este telefone. Abra a ficha existente para a editar.")
            conn.commit()
            return cursor.lastrowid

    def add_or_update_client(self, name: str, phone: str, nif: str = "", address: str = "") -> int:
        """
        Add a new client or update an existing one matched by phone.

        Returns the existing or newly created client ID.
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("SELECT id FROM clients WHERE phone = ?", (phone,))
            existing = cursor.fetchone()

            if existing:
                client_id = existing["id"] if isinstance(existing, dict) else existing[0]
                cursor.execute(
                    "UPDATE clients SET name = ?, nif = ?, address = ? WHERE id = ?",
                    (name, nif, address, client_id),
                )
                conn.commit()
                return client_id

            cursor.execute(
                "INSERT INTO clients (name, phone, nif, address) VALUES (?, ?, ?, ?)",
                (name, phone, nif, address),
            )
            client_id = cursor.lastrowid
            conn.commit()
            return client_id

    @staticmethod
    def _check_client(conn, client_id, expected):
        if expected is None:
            return
        current = conn.execute("SELECT name,phone,nif,address FROM clients WHERE id=?", (client_id,)).fetchone()
        if current is None or any(current[key] != expected.get(key) for key in current.keys()):
            raise ValueError("A ficha do cliente mudou ou foi eliminada. Volte a abrir a lista de clientes.")

    def update_client(
        self, client_id: int, name: str, phone: str, nif: str = "", address: str = "", *, expected=None
    ) -> int:
        """Check the editor snapshot and save under the same write lock."""
        with self.get_connection() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            self._check_client(conn, client_id, expected)
            if conn.execute("SELECT 1 FROM clients WHERE phone=? AND id<>?", (phone, client_id)).fetchone():
                raise ValueError("Já existe outro cliente com este telefone.")
            cursor = conn.execute(
                "UPDATE clients SET name=?, phone=?, nif=?, address=? WHERE id=?",
                (name, phone, nif, address, client_id),
            )
            if not cursor.rowcount:
                raise ValueError("Este cliente já não existe. Volte a abrir a lista de clientes.")
            return client_id

    def get_client_repair_count(self, client_id: int) -> int:
        """Count repairs associated with a client."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM repairs WHERE client_id = ?", (client_id,))
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def delete_client(self, client_id: int, *, expected=None) -> bool:
        """Keep customer links intact even if a repair was added while confirming."""
        with self.get_connection() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            self._check_client(conn, client_id, expected)
            if conn.execute("SELECT 1 FROM repairs WHERE client_id=? LIMIT 1", (client_id,)).fetchone():
                raise ValueError("Não pode eliminar um cliente com reparações associadas.")
            return conn.execute("DELETE FROM clients WHERE id=?", (client_id,)).rowcount == 1

    def search_client(self, query: str) -> List[Dict]:
        """Search clients by name or phone."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            search_pattern = f"%{query}%"
            cursor.execute(
                "SELECT * FROM clients WHERE name LIKE ? OR phone LIKE ? ORDER BY name LIMIT 20",
                (search_pattern, search_pattern),
            )
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def search_clients_smart(self, query: str, limit: int = 10, offset: int = 0) -> List[Dict]:
        """
        Optimized lookup for the client list.

        Empty query returns the most recent clients; otherwise it searches name,
        NIF and phone.
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()

            if not query:
                cursor.execute(
                    "SELECT * FROM clients ORDER BY id DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            else:
                pattern = f"%{query}%"
                cursor.execute(
                    """
                    SELECT * FROM clients
                    WHERE name LIKE ? OR nif LIKE ? OR phone LIKE ?
                    ORDER BY name, id
                    LIMIT ? OFFSET ?
                    """,
                    (pattern, pattern, pattern, limit, offset),
                )

            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def get_client_by_id(self, client_id: int) -> Dict:
        """Get a client by ID, or None if it does not exist."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM clients WHERE id = ?", (client_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

