"""
Gestor de Base de Dados SQLite para Indutechpro
Gerencia conexões, tabelas e operações CRUD com pool de conexões
"""

import sqlite3
import os
from database import pricing, recovery
import threading
import re
import sys
from datetime import datetime
from typing import List, Optional, Dict, Any
from contextlib import contextmanager

from database.managers.clients import ClientOperationsMixin


def get_base_path():
    """
    Determines the root directory correctly in both scenarios:
    - When running as a frozen executable (PyInstaller)
    - When running as a raw Python script
    
    Returns:
        str: Absolute path to the base directory
    """
    # Check if running as compiled exe (PyInstaller)
    if getattr(sys, 'frozen', False):
        # Use the directory where the .exe is located
        return os.path.dirname(sys.executable)
    else:
        # Use the directory where this script is running
        # This file is in database/db_manager.py, so we go up 1 level to get project root
        current_file = os.path.abspath(__file__)
        database_dir = os.path.dirname(current_file)
        project_root = os.path.dirname(database_dir)
        return project_root

# ========== MAPEAMENTO DE COLUNAS PARA EXPORTAÇÃO (DB -> Excel Português) ==========

REPAIRS_MAP = {
    'id': 'ID',
    'date': 'Data',
    'client': 'Cliente',
    'description': 'Descrição',
    'used_parts': 'Componentes Utilizados',
    'total': 'Total s/ IVA',
    'payment_status': 'Estado Pagamento',
    'hours_worked': 'Horas Trabalho',
    'client_id': 'ID Cliente',
    'device_imei': 'IMEI',
    'electricity_hours': 'Horas Eletricidade',
    'package_weight': 'Peso Pacote',
    'transport_cost': 'Custo Transporte',
    'labor_type': 'Tipo Mão de Obra',
    'warranty_number': 'Nº Garantia',
    'horas_teste': 'Horas Teste',
    'preco_hora_teste': 'Preço Hora Teste',
    'problem_summary': 'Tipo de equipamento'
}

class DatabaseManager(ClientOperationsMixin):
    """Classe para gerenciar a base de dados SQLite com pool de conexões"""
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls, db_path: str = "database/indutechpro.db"):
        """Singleton pattern para garantir uma única instância"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(DatabaseManager, cls).__new__(cls)
        return cls._instance
    
    def __init__(self, db_path: str = "database/indutechpro.db"):
        """
        Inicializa o gestor de base de dados
        
        Args:
            db_path: Caminho para o ficheiro da base de dados (relativo ou absoluto)
        """
        # Evitar reinicialização se já foi inicializado
        if hasattr(self, '_initialized'):
            return
        
        # Se db_path é relativo, converter para absoluto usando get_base_path()
        if not os.path.isabs(db_path):
            base_path = get_base_path()
            db_path = os.path.join(base_path, db_path)
        
        # Garantir que o diretório existe
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self._connection = None
        self._connection_lock = threading.RLock()
        if os.path.isfile(db_path) and os.path.getsize(db_path):
            with self.get_connection() as conn:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version > 1:
                    raise ValueError("Base de dados de uma versão mais recente.")
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='repairs'").fetchone() and (
                    version == 0 or not {"technical_notes", "invoice_ref"}.issubset(
                        r[1] for r in conn.execute("PRAGMA table_info(repairs)")
                    )
                ):
                    recovery.backup(self)
        self.init_database()
        self._initialized = True
    
    @contextmanager
    def get_connection(self):
        """
        Context manager para obter conexão com a base de dados
        Garante que a conexão é fechada corretamente
        """
        with self._connection_lock:
            if self._connection is None:
                self._connection = sqlite3.connect(
                    self.db_path,
                    check_same_thread=False,  # Permitir uso em múltiplas threads
                    timeout=10.0
                )
                self._connection.row_factory = sqlite3.Row
                # Otimizações SQLite
                self._connection.execute("PRAGMA journal_mode=WAL")  # Write-Ahead Logging
                self._connection.execute("PRAGMA synchronous=NORMAL")  # Balance performance/safety
                self._connection.execute("PRAGMA cache_size=-10240")  # 10 MiB em KiB, em vez de 10 000 páginas
                self._connection.execute("PRAGMA temp_store=MEMORY")
            conn = self._connection
            try:
                yield conn
            except Exception:
                conn.rollback()
                raise

    def close_connection(self):
        """Fecha a conexão persistente"""
        with self._connection_lock:
            if self._connection:
                self._connection.close()
                self._connection = None
    
    def init_database(self):
        """Inicializa as tabelas da base de dados"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabela de componentes (stock)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS components (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    price REAL NOT NULL,
                    qty INTEGER NOT NULL DEFAULT 0
                )
            """)
            
            # Migração: Adicionar colunas de imagem e datasheet
            try:
                cursor.execute("ALTER TABLE components ADD COLUMN image_path TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            try:
                cursor.execute("ALTER TABLE components ADD COLUMN datasheet_path TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            # Migração: Renomear datasheet_url para datasheet_path se existir
            try:
                cursor.execute("ALTER TABLE components RENAME COLUMN datasheet_url TO datasheet_path")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            # Migração: Adicionar coluna family (categoria)
            try:
                cursor.execute("ALTER TABLE components ADD COLUMN family TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                pass  # Coluna já existe
            
            # Migração: Adicionar colunas de fornecedor
            try:
                cursor.execute("ALTER TABLE components ADD COLUMN supplier TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                pass  # Coluna já existe
            
            try:
                cursor.execute("ALTER TABLE components ADD COLUMN supplier_ref TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                pass  # Coluna já existe

            # Migração: renomear coluna custo -> preco_compra (ou criar se não existir nenhuma)
            self._rename_custo_to_preco_compra(conn)
            
            # Criar índices para melhor performance
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_components_code ON components(code)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_components_name ON components(name)
            """)
            
            # Tabela de configurações
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            
            # Tabela de clientes (CRM)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT UNIQUE NOT NULL,
                    nif TEXT,
                    address TEXT
                )
            """)
            
            # Índices para clientes
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_clients_phone ON clients(phone)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_clients_name ON clients(name)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_clients_nif ON clients(nif)
            """)
            
            # Tabela de reparações
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS repairs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client TEXT NOT NULL,
                    description TEXT NOT NULL,
                    used_parts TEXT,
                    total REAL NOT NULL,
                    date TEXT NOT NULL,
                    payment_status TEXT NOT NULL DEFAULT 'Pendente'
                )
            """)
            
            # Migração: Adicionar coluna payment_status se não existir (para tabelas antigas)
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'Pendente'")
                conn.commit()
            except sqlite3.OperationalError:
                # Coluna já existe, ignorar erro
                pass
            
            # Migração: Adicionar coluna hours_worked se não existir
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN hours_worked REAL DEFAULT 1.0")
                conn.commit()
            except sqlite3.OperationalError:
                # Coluna já existe, ignorar erro
                pass
            
            # Migração: Adicionar coluna problem_summary se não existir
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN problem_summary TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                # Coluna já existe, ignorar erro
                pass
            
            # Migração: Adicionar coluna client_id se não existir
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN client_id INTEGER")
                conn.commit()
            except sqlite3.OperationalError:
                # Coluna já existe, ignorar erro
                pass
            
            # Migração: Adicionar coluna device_imei se não existir
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN device_imei TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                # Coluna já existe, ignorar erro
                pass
            
            # Preservar a coluna histórica para compatibilidade com versões anteriores.
            if not any(row[1] == "repair_status" for row in cursor.execute("PRAGMA table_info(repairs)")):
                cursor.execute("ALTER TABLE repairs ADD COLUMN repair_status TEXT")
                conn.commit()

            # Migração: Adicionar colunas de custos adicionais
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN electricity_hours REAL DEFAULT 0.0")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN package_weight REAL DEFAULT 0.0")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN transport_cost REAL DEFAULT 0.0")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            # Migração: Adicionar coluna labor_type se não existir
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN labor_type TEXT DEFAULT 'labor1'")
                conn.commit()
                # Atualizar registos existentes para terem o valor padrão
                cursor.execute("UPDATE repairs SET labor_type = 'labor1' WHERE labor_type IS NULL")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            # Migração: Adicionar coluna warranty_number se não existir
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN warranty_number TEXT")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            # Migração: Adicionar colunas de testes/diagnóstico
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN horas_teste REAL DEFAULT 0.0")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            
            try:
                cursor.execute("ALTER TABLE repairs ADD COLUMN preco_hora_teste REAL DEFAULT 0.0")
                conn.commit()
            except sqlite3.OperationalError:
                pass

            # Índices para reparações (melhorar pesquisas e filtros)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_client_id ON repairs(client_id)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_client ON repairs(client)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_device_imei ON repairs(device_imei)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_payment_status ON repairs(payment_status)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_date ON repairs(date)
            """)
            
            # Migração: Converter hourly_labor_rate para os 3 novos campos
            # Verificar se já existe hourly_labor_rate (formato antigo)
            cursor.execute("SELECT value FROM settings WHERE key = 'hourly_labor_rate'")
            old_rate_row = cursor.fetchone()
            
            if old_rate_row:
                # Migrar valor antigo para labor_rate_1
                old_rate = old_rate_row[0] if isinstance(old_rate_row, tuple) else old_rate_row["value"]
                try:
                    old_rate_float = float(old_rate)
                except:
                    old_rate_float = 30.0
                
                # Verificar se os novos campos já existem
                cursor.execute("SELECT value FROM settings WHERE key = 'labor_rate_1'")
                if not cursor.fetchone():
                    # Criar os 3 novos campos com valores padrão
                    cursor.execute("INSERT INTO settings (key, value) VALUES ('labor_rate_1', ?)", (str(old_rate_float),))
                    cursor.execute("INSERT INTO settings (key, value) VALUES ('labor_rate_2', '45.0')")
                    cursor.execute("INSERT INTO settings (key, value) VALUES ('placas_price', '50.0')")
                    conn.commit()
            else:
                # Inicializar taxas padrão se não existirem
                cursor.execute("SELECT value FROM settings WHERE key = 'labor_rate_1'")
                if not cursor.fetchone():
                    cursor.execute("INSERT INTO settings (key, value) VALUES ('labor_rate_1', '30.0')")
                    cursor.execute("INSERT INTO settings (key, value) VALUES ('labor_rate_2', '45.0')")
                    cursor.execute("INSERT INTO settings (key, value) VALUES ('placas_price', '50.0')")
                    conn.commit()
            
            cursor.execute("SELECT value FROM settings WHERE key = 'electricity_rate'")
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO settings (key, value) VALUES ('electricity_rate', '0.50')"
                )
                conn.commit()

            cursor.execute("SELECT value FROM settings WHERE key = 'transport_rules'")
            if not cursor.fetchone():
                # Regras padrão: até 2kg = 5€, até 5kg = 10€
                default_rules = [{"max_weight": 2.0, "price": 5.0}, {"max_weight": 5.0, "price": 10.0}]
                import json
                cursor.execute(
                    "INSERT INTO settings (key, value) VALUES ('transport_rules', ?)",
                    (json.dumps(default_rules),)
                )
                conn.commit()
            
            # Criar índices para melhor performance
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_client ON repairs(client)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_repairs_date ON repairs(date)
            """)
            
            conn.commit()

            for table, name, kind in [
                ("repairs", "technical_notes", "TEXT"), ("repairs", "pricing", "TEXT"), ("repairs", "paid_at", "TEXT"),
                ("repairs", "due_date", "TEXT"), ("repairs", "warranty_until", "TEXT"),
                ("repairs", "invoice_ref", "TEXT"),
                ("components", "location", "TEXT"), ("components", "minimum", "INTEGER DEFAULT 5"),
            ]:
                if name not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS movements(
                    id INTEGER PRIMARY KEY, code TEXT, delta INTEGER, balance INTEGER,
                    reason TEXT, created TEXT DEFAULT (datetime('now','localtime')));
                CREATE INDEX IF NOT EXISTS idx_movements_code_id ON movements(code, id);
                CREATE INDEX IF NOT EXISTS idx_repairs_client_date ON repairs(client_id, date, id);
                CREATE INDEX IF NOT EXISTS idx_components_name_nocase ON components(name COLLATE NOCASE, id);
                CREATE INDEX IF NOT EXISTS idx_equipment_history ON repairs(upper(trim(device_imei)), date DESC, id DESC);
                CREATE INDEX IF NOT EXISTS idx_repairs_paid_at ON repairs(paid_at);
                CREATE TRIGGER IF NOT EXISTS stock_change AFTER UPDATE OF qty ON components
                WHEN NEW.qty != OLD.qty BEGIN
                    SELECT CASE WHEN NEW.qty < 0 THEN RAISE(ABORT,'Stock negativo') END;
                    INSERT INTO movements(code,delta,balance,reason)
                    VALUES(NEW.code, NEW.qty-OLD.qty,NEW.qty,'Alteração');
                END;
                CREATE TRIGGER IF NOT EXISTS stock_initial AFTER INSERT ON components BEGIN
                    SELECT CASE WHEN NEW.qty < 0 THEN RAISE(ABORT,'Stock negativo') END;
                    INSERT INTO movements(code,delta,balance,reason) VALUES(NEW.code,NEW.qty,NEW.qty,'Inicial');
                END;
                CREATE TRIGGER IF NOT EXISTS payment_time AFTER UPDATE OF payment_status ON repairs
                WHEN NEW.payment_status != OLD.payment_status BEGIN
                    UPDATE repairs SET paid_at=CASE WHEN NEW.payment_status='Pago'
                    THEN datetime('now','localtime') END WHERE id=NEW.id;
                END;
                CREATE TRIGGER IF NOT EXISTS payment_initial AFTER INSERT ON repairs
                WHEN NEW.payment_status='Pago' BEGIN
                    UPDATE repairs SET paid_at=datetime('now','localtime') WHERE id=NEW.id;
                END;
                PRAGMA user_version=1;
            """)

    def _rename_custo_to_preco_compra(self, conn: sqlite3.Connection) -> None:
        """
        Migra a coluna 'custo' para 'preco_compra' na tabela components.
        - Se existir 'custo' e não existir 'preco_compra', faz RENAME COLUMN.
        - Se nenhuma das duas existir (bases novas), cria 'preco_compra'.
        """
        try:
            cursor = conn.cursor()
            cursor.execute("PRAGMA table_info(components)")
            cols = [row[1] for row in cursor.fetchall()]

            has_custo = 'custo' in cols
            has_preco_compra = 'preco_compra' in cols

            if has_custo and not has_preco_compra:
                cursor.execute("ALTER TABLE components RENAME COLUMN custo TO preco_compra")
                conn.commit()
            elif not has_custo and not has_preco_compra:
                cursor.execute("ALTER TABLE components ADD COLUMN preco_compra REAL DEFAULT 0.0")
                conn.commit()
        except Exception as e:
            # Não falhar a inicialização da BD por causa da migração
            print(f"Aviso migração custo->preco_compra: {e}")
    
    # ========== OPERAÇÕES COM COMPONENTES ==========
    
    def add_component(
        self,
        code: str,
        name: str,
        price: float,
        qty: int,
        image_path: Optional[str] = None,
        datasheet_path: Optional[str] = None,
        family: Optional[str] = None,
        supplier: Optional[str] = None,
        supplier_ref: Optional[str] = None,
        preco_compra: Optional[float] = None,
    ) -> bool:
        """
        Adiciona um novo componente ao stock
        
        Args:
            code: Código do componente
            name: Nome do componente
            price: Preço de venda
            qty: Quantidade em stock
            image_path: Caminho relativo para a imagem (opcional)
            datasheet_path: Caminho relativo para o PDF do datasheet (opcional)
            family: Família/Categoria do componente (opcional)
            supplier: Fornecedor do componente (opcional)
            supplier_ref: Referência do fornecedor (opcional)
        
        Returns:
            True se sucesso, False se código já existe
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO components (
                        code,
                        name,
                        price,
                        qty,
                        image_path,
                        datasheet_path,
                        family,
                        supplier,
                        supplier_ref,
                        preco_compra
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        code,
                        name,
                        price,
                        qty,
                        image_path,
                        datasheet_path,
                        family,
                        supplier,
                        supplier_ref,
                        preco_compra if preco_compra is not None else 0.0,
                    ),
                )
                conn.commit()
                return True
        except sqlite3.IntegrityError:
            return False
    
    def get_all_components(self) -> List[Dict]:
        """Retorna todos os componentes"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM components ORDER BY name")
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def get_components_paginated(self, limit: int = 50, offset: int = 0) -> List[Dict]:
        """
        Retorna uma página de componentes para paginação no ecrã de stock.
        
        Args:
            limit: Número máximo de registos a devolver.
            offset: Número de registos a saltar (para a página atual).
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM components ORDER BY name LIMIT ? OFFSET ?",
                (limit, offset)
            )
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def get_components_count(self) -> int:
        """
        Retorna o número total de componentes (para calcular o nº de páginas).
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM components")
            row = cursor.fetchone()
            return row[0] if row else 0
    
    def search_components(self, search_term: str) -> List[Dict]:
        """
        Pesquisa componentes por código, nome ou família
        
        Args:
            search_term: Termo de pesquisa
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            search_pattern = f"%{search_term}%"
            cursor.execute(
                "SELECT * FROM components WHERE code LIKE ? OR name LIKE ? OR family LIKE ? ORDER BY name",
                (search_pattern, search_pattern, search_pattern)
            )
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def search_stock_smart(self, query, limit=10, offset=0, low=False):
        pattern = f"%{query}%"
        with self.get_connection() as conn:
            return [dict(row) for row in conn.execute("""
                SELECT * FROM components WHERE (code LIKE ? OR name LIKE ? OR supplier LIKE ?
                OR supplier_ref LIKE ? OR location LIKE ?) AND (?=0 OR qty < minimum)
                ORDER BY code = ? DESC, name, id LIMIT ? OFFSET ?
            """, (pattern, pattern, pattern, pattern, pattern, low, query, limit, offset))]

    def get_component_by_id(self, component_id: int) -> Optional[Dict]:
        """Retorna um componente pelo ID"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM components WHERE id = ?", (component_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_component_by_code(self, code: str) -> Optional[Dict]:
        """Retorna um componente pelo código"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM components WHERE code = ?", (code,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def repair_parts(self, text):
        """Resolve only the references on this repair, preserving legacy codes and order."""
        with self.get_connection() as conn:
            codes = None
            if text and "(" in text:
                codes = [r[0] for r in conn.execute("SELECT code FROM components")]
            parts = self._parse_used_parts(text, valid_codes=codes)
            found = {}
            for column, kind in (("id", int), ("code", str)):
                keys = list({ref for ref, _ in parts if isinstance(ref, kind)})
                for start in range(0, len(keys), 500):
                    batch = keys[start:start + 500]
                    marks = ",".join("?" for _ in batch)
                    rows = conn.execute(
                        f"SELECT id, code, name, price, qty FROM components WHERE {column} IN ({marks})", batch
                    )
                    found.update((row[column], dict(row)) for row in rows)
            return [(ref, qty, found.get(ref)) for ref, qty in parts]

    def _parse_used_parts(self, used_parts_str: str, valid_codes: Optional[List[str]] = None) -> List[tuple]:
        """
        Parse used_parts string para extrair (id, qty) tuples ou (code, qty) para compatibilidade
        
        Suporta dois formatos:
        - Novo formato: "ID:QTY,ID:QTY" (preferido, evita problemas com caracteres especiais)
        - Formato antigo: "Code (Qty), Code (Qty)" (para compatibilidade com dados existentes)
        
        Args:
            used_parts_str: String no formato "ID:QTY,ID:QTY" ou "Code (Qty), Code (Qty)"
            valid_codes: Lista opcional de códigos válidos para greedy matching (formato antigo)
        
        Returns:
            Lista de tuplas (id_or_code, qty) onde:
            - Se formato novo: id_or_code é int (component ID)
            - Se formato antigo: id_or_code é str (component code)
            - qty é sempre int
        """
        if not used_parts_str or str(used_parts_str).strip() == "" or str(used_parts_str).strip() == "Nenhum":
            return []
        
        components = []
        parts_str = str(used_parts_str).strip()
        
        # Detectar formato: novo (ID:QTY) ou antigo (Code (Qty))
        # Se contém ":" e não contém "(", assume formato novo
        if ":" in parts_str and "(" not in parts_str:
            # Novo formato: "ID:QTY,ID:QTY"
            parts_list = parts_str.split(",")
            for part_str in parts_list:
                part_str = part_str.strip()
                if not part_str:
                    continue
                
                # Formato: "ID:QTY"
                if ":" in part_str:
                    try:
                        comp_id_str, qty_str = part_str.split(":", 1)
                        comp_id = int(comp_id_str.strip())
                        qty = int(qty_str.strip())
                        components.append((comp_id, qty))
                    except (ValueError, AttributeError):
                        # Se não conseguir converter, ignorar
                        continue
                else:
                    # Formato inválido, ignorar
                    continue
        else:
            # Formato antigo: "Code (Qty), Code (Qty)" - para compatibilidade
            # Usar greedy matching se valid_codes for fornecido
            if valid_codes:
                # Greedy matching: tentar encontrar o código mais longo que corresponde
                # Ordenar códigos por tamanho (mais longo primeiro) para greedy matching
                sorted_codes = sorted(valid_codes, key=len, reverse=True)
                
                # Processar string caractere por caractere, tentando encontrar matches
                remaining = parts_str
                while remaining:
                    remaining = remaining.strip()
                    if not remaining:
                        break
                    
                    # Tentar encontrar um padrão "Code (Qty)" começando do início
                    best_match = None
                    best_code = None
                    best_qty = 1
                    
                    # Tentar cada código válido (do mais longo para o mais curto)
                    for code in sorted_codes:
                        # Escapar caracteres especiais do código para regex
                        escaped_code = re.escape(code)
                        # Padrão: código seguido de espaços opcionais, depois (Qty)
                        pattern = rf"^{escaped_code}\s*\((\d+)x?\)"
                        match = re.match(pattern, remaining)
                        if match:
                            # Encontrou match, usar este (é o mais longo devido à ordenação)
                            best_match = match
                            best_code = code
                            try:
                                best_qty = int(match.group(1).strip())
                            except ValueError:
                                best_qty = 1
                            break
                    
                    if best_match and best_code:
                        # Adicionar componente encontrado
                        components.append((best_code, best_qty))
                        # Remover parte processada (código + (Qty))
                        match_end = best_match.end()
                        remaining = remaining[match_end:]
                        # Remover vírgula e espaços seguintes se existirem
                        remaining = remaining.lstrip(", ").lstrip()
                    else:
                        # Não encontrou match, tentar padrão genérico como fallback
                        match = re.match(r"^(.+?)\s*\((\d+)x?\)", remaining)
                        if match:
                            code = match.group(1).strip()
                            try:
                                qty = int(match.group(2).strip())
                                components.append((code, qty))
                            except ValueError:
                                components.append((code, 1))
                            # Remover parte processada
                            match_end = match.end()
                            remaining = remaining[match_end:].lstrip(", ").lstrip()
                        else:
                            # Não conseguiu fazer match, parar para evitar loop infinito
                            break
            else:
                # Fallback: método antigo (pode falhar com códigos contendo vírgulas)
                # Split by comma (pode ter espaço após vírgula)
                parts_list = parts_str.split(",")
                for part_str in parts_list:
                    part_str = part_str.strip()
                    if not part_str:
                        continue
                    
                    # Try to match pattern: "Code (Qty)" or "Code (Qty)x"
                    match = re.match(r"(.+?)\s*\((\d+)x?\)", part_str)
                    if match:
                        code = match.group(1).strip()
                        try:
                            qty = int(match.group(2).strip())
                            components.append((code, qty))
                        except ValueError:
                            # Se não conseguir converter qty, tratar como 1
                            components.append((code, 1))
                    else:
                        # If no pattern match, treat entire string as code with qty=1
                        components.append((part_str, 1))
        
        return components
    
    def get_component_name_by_code(self, code: str) -> str:
        """
        Retorna o nome de um componente pelo código
        
        Args:
            code: Código do componente
        
        Returns:
            Nome do componente ou "Desconhecido" se não encontrado
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM components WHERE code = ?", (code,))
            row = cursor.fetchone()
            if row:
                return row["name"] if isinstance(row, dict) else row[0]
            return "Desconhecido"
    
    def update_all_sale_prices(self, margin_percentage: float) -> bool:
        """
        Atualiza em massa todos os preços de venda dos componentes baseado na nova margem.
        
        Args:
            margin_percentage: Percentagem de margem (ex: 30.0 para 30%)
        
        Returns:
            True se sucesso, False caso contrário
        """
        try:
            # Calcular multiplicador: 1 + (margem / 100)
            multiplier = 1 + (margin_percentage / 100)
            
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # Atualizar todos os componentes: preço_venda = preço_compra * multiplicador
                # Apenas atualiza componentes que têm preço_compra > 0
                cursor.execute(
                    """
                    UPDATE components 
                    SET price = preco_compra * ?
                    WHERE preco_compra IS NOT NULL 
                    AND preco_compra > 0
                    """,
                    (multiplier,)
                )
                conn.commit()
                return cursor.rowcount >= 0  # rowcount pode ser 0 se não houver componentes
        except Exception as e:
            print(f"Erro ao atualizar preços de venda em massa: {str(e)}")
            return False
    
    def get_components_by_ids(self, component_ids: List[int]) -> Dict[int, Dict]:
        """
        Retorna múltiplos componentes pelos IDs (mais eficiente que múltiplas consultas)
        
        Returns:
            Dicionário com {id: component_dict}
        """
        if not component_ids:
            return {}
        
        with self.get_connection() as conn:
            cursor = conn.cursor()
            placeholders = ",".join("?" * len(component_ids))
            cursor.execute(f"SELECT * FROM components WHERE id IN ({placeholders})", component_ids)
            rows = cursor.fetchall()
            return {row["id"]: dict(row) for row in rows}
    
    def update_component_qty(self, component_id: int, new_qty: int) -> bool:
        """
        Atualiza a quantidade de um componente
        
        Args:
            component_id: ID do componente
            new_qty: Nova quantidade (deve ser >= 0)
        """
        if new_qty < 0:
            return False
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE components SET qty = ? WHERE id = ?",
                (new_qty, component_id)
            )
            conn.commit()
            return cursor.rowcount > 0
    
    def add_stock_quantity(self, component_id: int, quantity_to_add: int) -> Optional[int]:
        """
        Adiciona quantidade ao stock existente de um componente
        
        Args:
            component_id: ID do componente
            quantity_to_add: Quantidade a adicionar (pode ser negativa para subtrair)
        
        Returns:
            Nova quantidade total após adição, ou None se erro
        """
        if quantity_to_add == 0:
            # Se quantidade a adicionar é 0, apenas retornar quantidade atual
            component = self.get_component_by_id(component_id)
            return component.get("qty", 0) if component else None
        
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # Adicionar à quantidade existente
                cursor.execute(
                    "UPDATE components SET qty = qty + ? WHERE id = ? AND qty + ? >= 0",
                    (quantity_to_add, component_id, quantity_to_add)
                )
                conn.commit()
                
                if cursor.rowcount > 0:
                    # Retornar a nova quantidade
                    cursor.execute("SELECT qty FROM components WHERE id = ?", (component_id,))
                    row = cursor.fetchone()
                    if row:
                        return row["qty"] if isinstance(row, dict) else row[0]
                return None
        except Exception as e:
            print(f"Erro ao adicionar stock: {str(e)}")
            return None
    
    def update_component(
        self,
        component_id: int,
        code: str,
        name: str,
        price: float,
        qty: int,
        image_path: Optional[str] = None,
        datasheet_path: Optional[str] = None,
        family: Optional[str] = None,
        supplier: Optional[str] = None,
        supplier_ref: Optional[str] = None,
        preco_compra: Optional[float] = None,
    ) -> bool:
        """
        Atualiza todos os dados de um componente
        
        Args:
            component_id: ID do componente
            code: Código do componente
            name: Nome do componente
            price: Preço de venda
            qty: Quantidade em stock
            image_path: Caminho relativo para a imagem (opcional)
            datasheet_path: Caminho relativo para o PDF do datasheet (opcional)
            family: Família/Categoria do componente (opcional)
            supplier: Fornecedor do componente (opcional)
            supplier_ref: Referência do fornecedor (opcional)
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE components
                    SET
                        code = ?,
                        name = ?,
                        price = ?,
                        qty = ?,
                        image_path = ?,
                        datasheet_path = ?,
                        family = ?,
                        supplier = ?,
                        supplier_ref = ?,
                        preco_compra = ?
                    WHERE id = ?
                    """,
                    (
                        code,
                        name,
                        price,
                        qty,
                        image_path,
                        datasheet_path,
                        family,
                        supplier,
                        supplier_ref,
                        preco_compra if preco_compra is not None else 0.0,
                        component_id,
                    ),
                )
                conn.commit()
                return cursor.rowcount > 0
        except sqlite3.IntegrityError:
            return False
    
    def delete_component(self, component_id: int) -> bool:
        """Remove um componente"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM components WHERE id = ?", (component_id,))
            conn.commit()
            return cursor.rowcount > 0
    
    # ========== OPERAÇÕES COM REPARAÇÕES ==========
    
    # Operações de clientes vivem em database/managers/clients.py.

    
    def add_repair(self, client: str, description: str, used_parts: str, total: float, payment_status: str = "Pendente", hours_worked: float = 1.0, client_id: int = None, problem_summary: str = "", device_imei: str = "", electricity_hours: float = 0.0, package_weight: float = 0.0, transport_cost: float = 0.0, labor_type: str = "labor1", warranty_number: str = "", horas_teste: float = 0.0, preco_hora_teste: float = 0.0) -> int:
        """
        Adiciona uma nova reparação
        
        Args:
            client: Nome do cliente (mantido para compatibilidade)
            description: Descrição da reparação
            used_parts: Componentes utilizados
            total: Custo total
            payment_status: Estado do pagamento (padrão: "Pendente")
            hours_worked: Horas de trabalho ou unidades (padrão: 1.0) - agora genérico (Qty)
            client_id: ID do cliente (opcional, para ligação com tabela clients)
            problem_summary: Tipo de equipamento (opcional)
            device_imei: IMEI ou Número de Série do dispositivo (opcional)
            electricity_hours: Horas de eletricidade utilizadas (padrão: 0.0)
            package_weight: Peso da encomenda em kg (padrão: 0.0)
            transport_cost: Custo de transporte calculado (padrão: 0.0)
            labor_type: Tipo de mão de obra ('labor1', 'labor2', ou 'placas') (padrão: 'labor1')
            warranty_number: Número de garantia ou seguradora (opcional)
            horas_teste: Horas gastas em testes/diagnóstico (padrão: 0.0)
            preco_hora_teste: Preço por hora de teste (padrão: 0.0)
        
        Returns:
            ID da reparação criada
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                "INSERT INTO repairs (client, description, used_parts, total, date, payment_status, hours_worked, client_id, problem_summary, device_imei, electricity_hours, package_weight, transport_cost, labor_type, warranty_number, horas_teste, preco_hora_teste) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (client, description, used_parts, total, date_str, payment_status, hours_worked, client_id, problem_summary, device_imei, electricity_hours, package_weight, transport_cost, labor_type, warranty_number, horas_teste, preco_hora_teste)
            )
            repair_id = cursor.lastrowid
            conn.commit()
            return repair_id

    def add_repair_with_stock_update(
        self,
        client: str,
        phone: str,
        nif: str,
        address: str,
        description: str,
        used_parts: str,
        total: float,
        components_to_consume: List[tuple],
        payment_status: str = "Pendente",
        hours_worked: float = 1.0,
        problem_summary: str = "",
        device_imei: str = "",
        electricity_hours: float = 0.0,
        package_weight: float = 0.0,
        transport_cost: float = 0.0,
        labor_type: str = "labor1",
        warranty_number: str = "",
        horas_teste: float = 0.0,
        preco_hora_teste: float = 0.0,
        selected_client_id=None, due_date=None, warranty_until=None, clear_draft=False, expected_vat=None,
    ) -> int:
        """
        Cria/atualiza o cliente, regista a reparacao e abate stock numa unica transacao.
        Mantem compatibilidade com o schema existente e evita reparacoes sem stock abatido.
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM clients WHERE phone = ?", (phone,))
            existing_client = cursor.fetchone()
            if selected_client_id is not None and (not existing_client or existing_client["id"] != selected_client_id):
                raise ValueError("O telefone mudou. Confirme a ficha em Clientes.")
            if existing_client:
                client_id = existing_client["id"]
                if any(value and value.strip().casefold() != (existing_client[key] or "").strip().casefold()
                       for key, value in (("name", client), ("nif", nif), ("address", address))):
                    raise ValueError("Este telefone pertence a outra ficha ou os dados diferem. Confirme em Clientes.")
            else:
                cursor.execute(
                    "INSERT INTO clients (name, phone, nif, address) VALUES (?, ?, ?, ?)",
                    (client, phone, nif, address)
                )
                client_id = cursor.lastrowid

            consumed_by_component = {}
            for comp_id, qty in components_to_consume or []:
                qty = int(qty)
                if qty <= 0:
                    raise ValueError("Quantidade de componente invalida.")
                consumed_by_component[int(comp_id)] = consumed_by_component.get(int(comp_id), 0) + qty

            listed = {}
            for ref, qty in self._parse_used_parts(used_parts):
                if not isinstance(ref, int):
                    part = self.get_component_by_code(ref)
                    if not part:
                        raise ValueError(f"Componente desconhecido: {ref}")
                    ref = part["id"]
                listed[ref] = listed.get(ref, 0) + qty
            if listed != consumed_by_component:
                raise ValueError("Os componentes da reparação não coincidem com o movimento de stock.")
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            start_movement = conn.execute("SELECT coalesce(max(id),0) FROM movements").fetchone()[0]
            for comp_id, qty in consumed_by_component.items():
                cursor.execute(
                    """
                    UPDATE components
                    SET qty = qty - ?
                    WHERE id = ? AND qty >= ?
                    """,
                    (qty, comp_id, qty)
                )
                if cursor.rowcount == 0:
                    cursor.execute("SELECT code, name, qty FROM components WHERE id = ?", (comp_id,))
                    component = cursor.fetchone()
                    if component:
                        raise ValueError(
                            f"Stock insuficiente para {component['code']} - {component['name']}. "
                            f"Disponivel: {component['qty']}, necessario: {qty}."
                        )
                    raise ValueError(f"Componente ID {comp_id} nao encontrado.")

            date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                "INSERT INTO repairs (client, description, used_parts, total, date, payment_status, hours_worked, client_id, problem_summary, device_imei, electricity_hours, package_weight, transport_cost, labor_type, warranty_number, horas_teste, preco_hora_teste) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (client, description, used_parts, total, date_str, payment_status, hours_worked, client_id, problem_summary, device_imei, electricity_hours, package_weight, transport_cost, labor_type, warranty_number, horas_teste, preco_hora_teste)
            )
            repair_id = cursor.lastrowid
            conn.execute("UPDATE repairs SET due_date=?, warranty_until=? WHERE id=?", (due_date, warranty_until, repair_id))
            conn.execute("UPDATE movements SET reason=? WHERE id>?", (f"Reparação #{repair_id}", start_movement))
            net = pricing.freeze(self, conn, repair_id, expected_vat)
            if clear_draft and net != pricing.money(total):
                raise ValueError("Os preços mudaram. Atualize os componentes antes de guardar.")
            if clear_draft:
                conn.execute("DELETE FROM settings WHERE key='draft'")
            conn.commit()
            return repair_id
    
    def update_repair_payment_status(self, repair_id: int, payment_status: str, expected=None) -> bool:
        """Only apply a payment confirmed against the current job and amount."""
        if payment_status not in ("Pago", "Pendente"):
            raise ValueError("Estado de pagamento inválido.")
        sql = "UPDATE repairs SET payment_status=? WHERE id=?"
        args = [payment_status, repair_id]
        if expected is not None:
            sql += " AND client_id IS ? AND payment_status IS ? AND paid_at IS ? AND total IS ?"
            args.extend(expected[key] for key in ("client_id", "payment_status", "paid_at", "total"))
        with self.get_connection() as conn, conn:
            return conn.execute(sql, args).rowcount == 1

    def toggle_payment_status(self, repair_id: int) -> str:
        """
        Alterna o estado de pagamento de uma reparação
        
        Args:
            repair_id: ID da reparação
        
        Returns:
            Novo estado ("Pago" ou "Pendente")
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Obter estado atual
            cursor.execute("SELECT payment_status FROM repairs WHERE id = ?", (repair_id,))
            row = cursor.fetchone()
            if row:
                current_status = row["payment_status"] if isinstance(row, dict) else row[0]
                new_status = "Pago" if current_status != "Pago" else "Pendente"
                # Atualizar
                cursor.execute(
                    "UPDATE repairs SET payment_status = ? WHERE id = ?",
                    (new_status, repair_id)
                )
                conn.commit()
                return new_status
            return "Pendente"
    
    def update_repair_with_stock_validation(self, repair_id: int, new_data_dict: Dict[str, Any], *, original=None, confirmed_net=None, expected_vat=None) -> bool:
        """
        Atualiza dados de uma reparação com validação de stock
        
        Valida se há stock suficiente antes de atualizar e ajusta o stock automaticamente.
        
        Args:
            repair_id: ID da reparação
            new_data_dict: Dicionário com campos a atualizar (deve incluir 'used_parts')
        
        Returns:
            True se sucesso
        
        Raises:
            ValueError: Se stock insuficiente para algum componente
        """
        if not new_data_dict:
            return False
        
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                current = self.get_repair_by_id(repair_id)
                if not current:
                    raise ValueError(f"Reparação {repair_id} não encontrada")
                if original is not None and current != original:
                    raise ValueError("Esta reparação foi alterada. Volte a abrir a ficha antes de guardar.")

                old_components_normalized = new_components_normalized = []
                if "used_parts" in new_data_dict:
                    old_components_normalized = self._checked_stock(current["used_parts"], current["pricing"])
                    new_components_normalized = self._checked_stock(new_data_dict["used_parts"])

                # 4. Criar dicionários para facilitar lookup (usando IDs)
                old_dict = {}
                for comp_id, qty in old_components_normalized:
                    old_dict[comp_id] = old_dict.get(comp_id, 0) + qty
                new_dict = {}
                for comp_id, qty in new_components_normalized:
                    if qty <= 0:
                        raise ValueError("Quantidade inválida.")
                    new_dict[comp_id] = new_dict.get(comp_id, 0) + qty
                
                # 5. Calcular delta e validar stock
                all_ids = set(old_dict.keys()) | set(new_dict.keys())
                components_by_id = {}
                
                for comp_id in all_ids:
                    old_qty = old_dict.get(comp_id, 0)
                    new_qty = new_dict.get(comp_id, 0)
                    qty_needed = new_qty - old_qty
                    
                    # Se precisa de mais stock
                    cursor.execute("SELECT id, name, qty FROM components WHERE id = ?", (comp_id,))
                    component = cursor.fetchone()
                    if not component:
                        if new_qty > 0:
                            raise ValueError(f"Componente ID {comp_id} nao encontrado na base de dados")
                        continue

                    components_by_id[comp_id] = component
                    if qty_needed > component["qty"]:
                        raise ValueError(
                            f"Stock insuficiente para {component['name']}. "
                            f"Disponível {component['qty']} un. · necessário {qty_needed} un."
                        )

                # 6. Se validação passou, atualizar stock
                for comp_id in all_ids:
                    old_qty = old_dict.get(comp_id, 0)
                    new_qty = new_dict.get(comp_id, 0)
                    qty_needed = new_qty - old_qty
                    
                    # Se não há mudança, pular
                    if qty_needed == 0:
                        continue
                    
                    if comp_id not in components_by_id:
                        continue

                    cursor.execute(
                        "UPDATE components SET qty = qty - ? WHERE id = ?",
                        (qty_needed, comp_id)
                    )
                    if cursor.rowcount == 0:
                        raise ValueError(f"Componente ID {comp_id} nao encontrado na base de dados")
                
                    conn.execute("UPDATE movements SET reason=? WHERE id=(SELECT max(id) FROM movements)",
                                 (f"Edição da reparação #{repair_id}",))

                # 6. Atualizar reparação
                set_clauses = []
                values = []
                
                allowed_fields = [
                    'device_imei', 'problem_summary', 'description', 
                    'hours_worked', 'used_parts',
                    'electricity_hours', 'package_weight', 'transport_cost',
                    'labor_type', 'warranty_number', 'horas_teste', 'preco_hora_teste'
                ]
                
                for field, value in new_data_dict.items():
                    if field in allowed_fields:
                        set_clauses.append(f"{field} = ?")
                        values.append(value)
                
                if not set_clauses:
                    conn.rollback()
                    return False
                
                values.append(repair_id)
                sql = f"UPDATE repairs SET {', '.join(set_clauses)} WHERE id = ?"
                cursor.execute(sql, values)
                if {"used_parts","hours_worked","labor_type","electricity_hours","transport_cost",
                    "horas_teste","preco_hora_teste"} & new_data_dict.keys():
                    net = pricing.freeze(self, conn, repair_id, expected_vat)
                    if confirmed_net is not None and net != confirmed_net:
                        raise ValueError("O preço mudou. Reabra a reparação para rever o orçamento.")
                conn.commit()
                
                return cursor.rowcount > 0
        except ValueError:
            # Re-raise ValueError (stock validation errors)
            raise
        except Exception as e:
            print(f"Erro ao atualizar reparação com validação de stock: {str(e)}")
            raise ValueError(f"Erro ao atualizar reparação: {str(e)}")
    
    def update_repair_data(self, repair_id: int, new_data_dict: Dict[str, Any]) -> bool:
        """Compatibilidade com os chamadores antigos, sem contornar as regras de stock."""
        return self.update_repair_with_stock_validation(repair_id, new_data_dict)

    def _checked_stock(self, used, pricing_snapshot=None):
        """Refuse partial matches from the tolerant parser used for displaying old jobs."""
        remaining = (used or "").strip()
        if remaining == "Nenhum":
            remaining = ""
        error = "Não foi possível confirmar todos os componentes. Verifique a reparação e o stock."
        parts = self.repair_parts(remaining)
        stock = []
        for index, (ref, qty, component) in enumerate(parts):
            if not component or qty <= 0:
                raise ValueError(error)
            pattern = rf"{ref}\s*:\s*{qty}" if isinstance(ref, int) else rf"{re.escape(ref)}\s*\({qty}x?\)"
            separator = r"\s*,\s*" if index + 1 < len(parts) else r"\s*$"
            match = re.match(pattern + separator, remaining)
            if not match:
                raise ValueError(error)
            remaining = remaining[match.end():]
            stock.append((component["id"], qty))
        if remaining:
            raise ValueError(error)
        if pricing_snapshot:
            import json

            try:
                frozen = [(item["id"], item["qty"]) for item in json.loads(pricing_snapshot)["parts"]]
            except (TypeError, KeyError, ValueError) as exc:
                raise ValueError(error) from exc
            if sorted(frozen) != sorted(stock):
                raise ValueError(error)
        return stock

    def delete_repair(self, repair_id: int, expected=None) -> bool:
        """Restore all stock and delete the job in a single transaction."""
        with self.get_connection() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM repairs WHERE id=?", (repair_id,)).fetchone()
            if row is None:
                return False
            if expected is not None and any(
                row[key] != expected[key] for key in ("client_id", "payment_status", "paid_at", "total", "used_parts")
            ):
                raise ValueError("A reparação foi alterada. Volte a abrir a ficha.")
            stock = self._checked_stock(row["used_parts"], row["pricing"])
            if stock:
                last = conn.execute("SELECT coalesce(max(id), 0) FROM movements").fetchone()[0]
                conn.executemany("UPDATE components SET qty=qty+? WHERE id=?", [(n, cid) for cid, n in stock])
                conn.execute("UPDATE movements SET reason=? WHERE id>?", (f"Reposição da reparação #{repair_id}", last))
            conn.execute("DELETE FROM repairs WHERE id=?", (repair_id,))
            return True

    def get_repair_by_id(self, repair_id: int) -> Optional[Dict]:
        """Obtém uma reparação por ID."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM repairs WHERE id = ?", (repair_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_all_repairs(
        self,
        payment_filter: Optional[str] = None,
        date_start: Optional[str] = None,
        date_end: Optional[str] = None,
        limit: int = 50, offset: int = 0
    ) -> List[Dict]:
        """
        Retorna todas as reparações ordenadas por data (mais recente primeiro)
        
        Args:
            payment_filter: Filtro opcional por status de pagamento ("Pago" ou "Pendente")
            date_start: Data início (YYYY-MM-DD) para filtrar por intervalo (opcional)
            date_end: Data fim (YYYY-MM-DD) para filtrar por intervalo (opcional)
            limit: Limite máximo de linhas a devolver (padrão: 50)
        
        Returns:
            Lista de reparações
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Construir query dinâmica com AND
            query = "SELECT * FROM repairs"
            conditions = []
            params = []
            
            if payment_filter and payment_filter != "All":
                conditions.append("payment_status = ?")
                params.append(payment_filter)
            
            # Filtro por datas (comparar apenas YYYY-MM-DD; a coluna date pode ter hora)
            if date_start:
                conditions.append("substr(date, 1, 10) >= ?")
                params.append(date_start)
            if date_end:
                conditions.append("substr(date, 1, 10) <= ?")
                params.append(date_end)
            
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            
            query += " ORDER BY date DESC, id DESC LIMIT ? OFFSET ?"
            params.extend((limit, offset))
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    
    def search_repairs(
        self,
        search_term: str,
        payment_filter: Optional[str] = None,
        date_start: Optional[str] = None,
        date_end: Optional[str] = None,
        limit: int = 50, offset: int = 0
    ) -> List[Dict]:
        """
        Pesquisa reparações (super search) por:
        - Nome do cliente (repairs.client / clients.name)
        - NIF (clients.nif) via JOIN
        - Dispositivo (IMEI/Serial) (repairs.device_imei)
        - Tipo de equipamento (repairs.problem_summary)
        - Descrição (repairs.description)
        
        Args:
            search_term: Termo de pesquisa
            payment_filter: Filtro opcional por status de pagamento ("Pago" ou "Pendente")
            date_start: Data início (YYYY-MM-DD) para filtrar por intervalo (opcional)
            date_end: Data fim (YYYY-MM-DD) para filtrar por intervalo (opcional)
            limit: Limite máximo de linhas a devolver (padrão: 50)
        
        Returns:
            Lista de reparações encontradas
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            search_pattern = f"%{search_term}%"
            
            # Construir query dinâmica com AND
            query = """
                SELECT r.* FROM repairs r
                LEFT JOIN clients c ON r.client_id = c.id
                WHERE (
                    r.client LIKE ?
                    OR r.description LIKE ?
                    OR r.device_imei LIKE ?
                    OR r.problem_summary LIKE ?
                    OR c.nif LIKE ?
                    OR c.name LIKE ?
                    OR c.phone LIKE ?
                )
            """
            params = [
                search_pattern,
                search_pattern,
                search_pattern,
                search_pattern,
                search_pattern,
                search_pattern,
                search_pattern,
            ]
            
            if payment_filter and payment_filter != "All":
                query += " AND r.payment_status = ?"
                params.append(payment_filter)
            
            if date_start:
                query += " AND substr(r.date, 1, 10) >= ?"
                params.append(date_start)
            if date_end:
                query += " AND substr(r.date, 1, 10) <= ?"
                params.append(date_end)
            
            query += " ORDER BY r.date DESC, r.id DESC LIMIT ? OFFSET ?"
            params.extend((limit, offset))
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    
    # ========== OPERAÇÕES COM CONFIGURAÇÕES ==========
    
    def get_setting(self, key: str, default_value: str = "") -> str:
        """
        Obtém o valor de uma configuração
        
        Args:
            key: Chave da configuração
            default_value: Valor padrão se não existir
        
        Returns:
            Valor da configuração ou default_value
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            return row["value"] if row else default_value
    
    def set_setting(self, key: str, value: str) -> bool:
        """
        Define o valor de uma configuração
        
        Args:
            key: Chave da configuração
            value: Valor a definir
        
        Returns:
            True se sucesso
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (key, value)
                )
                conn.commit()
                return True
        except Exception:
            return False
    
    def get_transport_rules(self) -> List[Dict]:
        """
        Retorna as regras de transporte como lista de dicionários
        
        Returns:
            Lista de regras: [{"max_weight": float, "price": float}, ...]
        """
        import json
        rules_json = self.get_setting("transport_rules", "[]")
        try:
            rules = json.loads(rules_json)
            if isinstance(rules, list):
                return rules
            return []
        except (json.JSONDecodeError, TypeError):
            return []
    
    def set_transport_rules(self, rules_list: List[Dict]) -> bool:
        """
        Guarda as regras de transporte como JSON string
        
        Args:
            rules_list: Lista de dicionários [{"max_weight": float, "price": float}, ...]
        
        Returns:
            True se sucesso
        """
        import json
        try:
            rules_json = json.dumps(rules_list)
            return self.set_setting("transport_rules", rules_json)
        except Exception:
            return False
    
    # ========== EXPORTAÇÃO / IMPORTAÇÃO MASTER (EXCEL) ==========
    def _map_row_to_db(self, row, mapping_dict: Dict[str, str]) -> Dict[str, Any]:
        """
        Mapeia uma linha do Excel (com cabeçalhos em português) de volta para colunas da base de dados.
        
        Args:
            row: Pandas Series representando uma linha do DataFrame
            mapping_dict: Dicionário de mapeamento DB -> Excel (ex: CLIENTS_MAP, STOCK_MAP)
        
        Returns:
            Dicionário com chaves de colunas da base de dados e valores da linha
        """
        # Inverter o mapeamento: {'ID': 'id', 'Nome': 'name', ...}
        inv_map = {v: k for k, v in mapping_dict.items()}
        if mapping_dict is REPAIRS_MAP:
            inv_map["Tipo de trabalho"] = "labor_type"
            inv_map.update({"Peças Utilizadas": "used_parts", "Pecas Utilizadas": "used_parts"})
        db_data = {}
        
        for excel_header, value in row.items():
            # Tentar mapeamento direto (português -> DB)
            if excel_header in inv_map:
                db_key = inv_map[excel_header]
                db_data[db_key] = value
            # Fallback: se o cabeçalho já está em inglês (compatibilidade retroativa)
            elif excel_header.lower() in mapping_dict:
                db_key = excel_header.lower()
                db_data[db_key] = value
        
        return db_data

    def export_master_database(self, filename: str) -> bool:
        from database.excel_export import export
        return export(self, filename)

    def preview_excel(self, filename, table):
        from database.excel_import import preview
        return preview(self, filename, table)

    def apply_excel(self, plan):
        from database.excel_import import apply
        return apply(self, plan)

    def import_clients_from_excel(self, filename: str) -> Dict:
        return self.apply_excel(self.preview_excel(filename, "clients"))

    def import_stock_from_excel(self, filename: str) -> Dict:
        return self.apply_excel(self.preview_excel(filename, "components"))

    def import_repairs_from_excel(self, filename: str) -> Dict:
        return self.apply_excel(self.preview_excel(filename, "repairs"))

    def create_backup(self, full=False):
        try:
            recovery.backup(self, full)
            return True
        except Exception as exc:
            self.backup_error = str(exc)
            return False

    def restore_backup(self, backup_file_path, expected=None):
        try:
            recovery.restore(self, backup_file_path, expected)
            return True
        except Exception as exc:
            self.backup_error = str(exc)
            return False

    # ========== ESTATÍSTICAS DO DASHBOARD ==========
    
    def get_dashboard_stats(self) -> Dict:
        """
        Obtém estatísticas para o dashboard
        
        Returns:
            Dicionário com:
            - total_sales: Soma de total de reparações pagas (apenas 'Pago')
            - pending_repairs: Número de reparações com status 'Pendente'
            - low_stock_count: Número de componentes com qty < 5
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Total de vendas (APENAS reparações pagas)
                cursor.execute(
                    "SELECT SUM(total) FROM repairs WHERE payment_status = 'Pago'"
                )
                result = cursor.fetchone()
                total_sales = float(result[0]) if result and result[0] is not None else 0.0
                
                # Contar reparações pendentes
                cursor.execute("SELECT COUNT(*) FROM repairs WHERE payment_status = 'Pendente'")
                result = cursor.fetchone()
                pending_repairs = result[0] if result else 0
                
                # Contar componentes com stock baixo (qty < 5)
                cursor.execute("SELECT COUNT(*) FROM components WHERE qty < 5")
                result = cursor.fetchone()
                low_stock_count = result[0] if result else 0
                
                return {
                    "total_sales": total_sales,
                    "pending_repairs": pending_repairs,
                    "low_stock_count": low_stock_count
                }
        except Exception as e:
            print(f"Erro ao obter estatísticas: {str(e)}")
            return {
                "total_sales": 0.0,
                "pending_repairs": 0,
                "low_stock_count": 0
            }
    
    def get_unpaid_repairs(self) -> List[Dict]:
        """
        Obtém lista de reparações não pagas (pendentes)
        
        Returns:
            Lista de dicionários com dados das reparações pendentes
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM repairs WHERE payment_status = 'Pendente' ORDER BY date DESC"
                )
                rows = cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            print(f"Erro ao obter reparações não pagas: {str(e)}")
            return []
    
    def get_paid_sales_total(self) -> float:
        """
        Obtém o total de vendas pagas
        
        Returns:
            Soma de total de reparações com payment_status = 'Pago'
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT SUM(total) FROM repairs WHERE payment_status = 'Pago'"
                )
                result = cursor.fetchone()
                return float(result[0]) if result and result[0] is not None else 0.0
        except Exception as e:
            print(f"Erro ao obter total de vendas pagas: {str(e)}")
            return 0.0
