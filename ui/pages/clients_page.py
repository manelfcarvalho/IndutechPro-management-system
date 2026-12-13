"""
Página de Histórico de Clientes
Lista todas as reparações e permite exportar para Excel
"""

import os
import re
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ui.listing import Listing
from ui.theme import (
    BORDER,
    BRAND,
    PANEL_BG,
    TEXT,
    TEXT_MUTED,
    apply_modern_style,
    create_action_button,
    create_action_footer,
)
from ui.utils import run_db_operation, run_db_operation_with_loading


class ClientsPage(Listing):
    section="clients"

    def _show_repair_details_impl(self, repair: dict):
        """Implementação real do popup de detalhes (chamado após delay) - Padrão Withdraw-Update-Show para macOS"""
        # STEP 1: Criar janela e IMEDIATAMENTE esconder (withdraw)
        popup = ctk.CTkToplevel(self.app.root)
        popup.title(f"Detalhes da Reparação - {repair.get('client', 'Cliente')}")
        popup.configure(fg_color="#151617")
        popup.withdraw()  # Esconder instantaneamente para evitar crash no macOS

        # STEP 2: Construir toda a UI enquanto a janela está escondida
        # Frame principal
        main_frame = ctk.CTkFrame(
            popup,
            fg_color=PANEL_BG,
            corner_radius=8,
            border_width=1,
            border_color=BORDER,
        )
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)

        # Título
        title_label = ctk.CTkLabel(
            main_frame,
            text=f"Reparação #{repair.get('id', 'N/A')} - {repair.get('client', 'Cliente')}",
            font=ctk.CTkFont(size=21, weight="bold"),
            text_color=TEXT
        )
        title_label.pack(anchor="w", padx=16, pady=(16, 14))

        # Frame scrollável para conteúdo
        scrollable = ctk.CTkScrollableFrame(
            main_frame,
            fg_color="#151617",
            corner_radius=8,
            border_width=1,
            border_color=BORDER,
        )
        scrollable.pack(fill="both", expand=True, padx=16)

        # Seção 1: Descrição Completa
        desc_frame = ctk.CTkFrame(
            scrollable,
            fg_color=PANEL_BG,
            corner_radius=8,
            border_width=1,
            border_color=BORDER,
        )
        desc_frame.pack(fill="x", padx=10, pady=10)

        desc_title = ctk.CTkLabel(
            desc_frame,
            text="Descrição Completa:",
            font=ctk.CTkFont(size=16, weight="bold"),
            anchor="w"
        )
        desc_title.pack(fill="x", padx=15, pady=(15, 10))

        description = repair.get("description", "Nenhuma descrição disponível")
        desc_text = ctk.CTkTextbox(
            desc_frame,
            height=150,
            font=ctk.CTkFont(size=13),
            fg_color="#151617",
            text_color=TEXT_MUTED,
            border_width=1,
            border_color=BORDER,
            wrap="word"
        )
        desc_text.pack(fill="x", padx=15, pady=(0, 15))
        desc_text.insert("1.0", description)
        desc_text.configure(state="disabled")  # Read-only

        # Seção 2: Componentes Utilizados (Tabela com 3 colunas)
        parts_frame = ctk.CTkFrame(
            scrollable,
            fg_color=PANEL_BG,
            corner_radius=8,
            border_width=1,
            border_color=BORDER,
        )
        parts_frame.pack(fill="x", padx=10, pady=10)

        parts_title = ctk.CTkLabel(
            parts_frame,
            text="Componentes Utilizados:",
            font=ctk.CTkFont(size=16, weight="bold"),
            anchor="w"
        )
        parts_title.pack(fill="x", padx=15, pady=(15, 10))

        used_parts = repair.get("used_parts", "Nenhum")
        if used_parts and used_parts != "Nenhum":
            # Criar tabela com cabeçalho
            table_container = ctk.CTkFrame(parts_frame, fg_color="transparent")
            table_container.pack(fill="x", padx=15, pady=(0, 15))

            # Configurar grid para 3 colunas
            table_container.grid_columnconfigure(0, weight=1, uniform="parts_cols")
            table_container.grid_columnconfigure(1, weight=3, uniform="parts_cols")
            table_container.grid_columnconfigure(2, weight=1, uniform="parts_cols")

            # Cabeçalho da tabela
            header_frame = ctk.CTkFrame(
                table_container,
                fg_color="#151b21",
                corner_radius=6,
                border_width=1,
                border_color="#2c333b",
            )
            header_frame.pack(fill="x", pady=(0, 5))
            header_frame.grid_columnconfigure(0, weight=1, uniform="parts_cols")
            header_frame.grid_columnconfigure(1, weight=3, uniform="parts_cols")
            header_frame.grid_columnconfigure(2, weight=1, uniform="parts_cols")

            headers = ["Código", "Nome", "Quantidade"]
            labels = []
            for i, header in enumerate(headers):
                header_label = ctk.CTkLabel(
                    header_frame,
                    text=header,
                    font=ctk.CTkFont(size=13, weight="bold"),
                    anchor="w"
                )
                header_label.grid(row=0, column=i, padx=5, pady=8, sticky="ew")

            for ref, qty, component in self.app.db_manager.repair_parts(used_parts):
                code = component["code"] if component else (f"ID {ref}" if isinstance(ref, int) else ref)
                name = component["name"] if component else code

                # Converter qty para string se necessário
                qty_display = str(qty) if isinstance(qty, int) else str(qty)

                # Criar linha da tabela
                row_frame = ctk.CTkFrame(table_container, fg_color="transparent")
                row_frame.pack(fill="x", pady=2)
                row_frame.grid_columnconfigure(0, weight=1, uniform="parts_cols")
                row_frame.grid_columnconfigure(1, weight=3, uniform="parts_cols")
                row_frame.grid_columnconfigure(2, weight=1, uniform="parts_cols")

                # Código (Coluna 1)
                code_label = ctk.CTkLabel(
                    row_frame,
                    text=code,
                    font=ctk.CTkFont(size=12),
                    anchor="w"
                )
                code_label.grid(row=0, column=0, padx=5, pady=5, sticky="ew")

                # Nome (Coluna 2) - obtido da base de dados
                name_label = ctk.CTkLabel(
                    row_frame,
                    text=name,
                    font=ctk.CTkFont(size=12),
                    anchor="w"
                )
                name_label.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

                # Quantidade (Coluna 3)
                qty_label = ctk.CTkLabel(
                    row_frame,
                    text=qty_display,
                    font=ctk.CTkFont(size=12),
                    anchor="w"
                )
                qty_label.grid(row=0, column=2, padx=5, pady=5, sticky="ew")
        else:
            no_parts = ctk.CTkLabel(
                parts_frame,
                text="Nenhum componente utilizado",
                font=ctk.CTkFont(size=13),
                text_color=["#666666", "#999999"],
                anchor="w"
            )
            no_parts.pack(fill="x", padx=15, pady=(0, 15))

        # Seção 3: Informações Adicionais
        info_frame = ctk.CTkFrame(
            scrollable,
            fg_color=PANEL_BG,
            corner_radius=8,
            border_width=1,
            border_color=BORDER,
        )
        info_frame.pack(fill="x", padx=10, pady=10)

        info_title = ctk.CTkLabel(
            info_frame,
            text="Informações Adicionais:",
            font=ctk.CTkFont(size=16, weight="bold"),
            anchor="w"
        )
        info_title.pack(fill="x", padx=15, pady=(15, 10))

        # Data
        date_str = repair.get("date", "")
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S")
            formatted_date = dt.strftime("%d/%m/%Y %H:%M")
        except:
            formatted_date = date_str

        date_info = ctk.CTkLabel(
            info_frame,
            text=f"Data: {formatted_date}",
            font=ctk.CTkFont(size=13),
            anchor="w"
        )
        date_info.pack(fill="x", padx=15, pady=2)

        # IMEI / Nº Série
        device_imei = repair.get("device_imei", "") or ""
        if device_imei:
            imei_info = ctk.CTkLabel(
                info_frame,
                text=f"IMEI / Nº Série: {device_imei}",
                font=ctk.CTkFont(size=13),
                anchor="w"
            )
            imei_info.pack(fill="x", padx=15, pady=2)

        # Nº Garantia
        warranty_number = repair.get("warranty_number", "") or ""
        if warranty_number:
            warranty_info = ctk.CTkLabel(
                info_frame,
                text=f"Nº Garantia: {warranty_number}",
                font=ctk.CTkFont(size=13),
                anchor="w"
            )
            warranty_info.pack(fill="x", padx=15, pady=2)

        # Total
        total_info = ctk.CTkLabel(
            info_frame,
            text=f"Total: {repair.get('total', 0.0):.2f} €",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=BRAND,
            anchor="w"
        )
        total_info.pack(fill="x", padx=15, pady=2)

        # Estado
        payment_status = repair.get("payment_status", "Pendente")
        status_info = ctk.CTkLabel(
            info_frame,
            text=f"Estado: {payment_status}",
            font=ctk.CTkFont(size=13),
            text_color=["#4CAF50", "#4CAF50"] if payment_status == "Pago" else ["#F44336", "#F44336"],
            anchor="w"
        )
        status_info.pack(fill="x", padx=15, pady=(0, 15))

        # Botões (Editar e Fechar)
        buttons_frame = create_action_footer(main_frame, pady=(12, 0))

        # Botão Editar Dados
        edit_button = create_action_button(
            buttons_frame,
            text="Editar Dados",
            command=lambda: self.open_edit_repair_window(repair.get('id'), popup),
            role="brand",
            width=140,
        )

        # Botão Fechar
        close_button = create_action_button(
            buttons_frame,
            text="Fechar",
            command=popup.destroy,
            role="secondary",
            width=120,
        )

        # STEP 3: Configurar geometria e forçar cálculo de layout
        popup.geometry("720x560")
        popup.minsize(620, 480)
        popup.resizable(True, True)
        popup.transient(self.app.root)
        apply_modern_style(popup)
        popup.update_idletasks()  # Forçar Tkinter a calcular layout

        # STEP 4: Centralizar antes de mostrar
        x = (popup.winfo_screenwidth() // 2) - (popup.winfo_width() // 2)
        y = (popup.winfo_screenheight() // 2) - (popup.winfo_height() // 2)
        popup.geometry(f"+{x}+{y}")

        # STEP 5: Mostrar a janela (deiconify) e usar topmost (mais seguro que grab no macOS)
        popup.deiconify()  # Mostrar a janela
        popup.attributes("-topmost", True)  # Manter no topo (mais seguro que grab_set no macOS)

    def show_repair_details(self, repair: dict):
        """Abre popup com detalhes completos da reparação (com delay para evitar crash no macOS)"""
        # Usar after() com delay maior (100ms) para evitar segmentation fault no macOS
        # Isso dá tempo para a animação do botão terminar completamente
        self.after(100, lambda: self._show_repair_details_impl(repair))

    def open_edit_repair_window(self, repair_id: int, details_popup=None):
        """
        Abre janela de edição de dados da reparação

        Args:
            repair_id: ID da reparação a editar
            details_popup: Janela de detalhes (opcional, para fechar após abrir edição)
        """
        # Fechar janela de detalhes se estiver aberta
        if details_popup:
            details_popup.destroy()

        from ui.repair_editor import open_editor

        open_editor(self, repair_id)

    @staticmethod
    def _safe_invoice_filename_part(value, fallback: str) -> str:
        text = str(value or "").strip() or fallback
        text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", text)
        text = re.sub(r"\s+", "_", text)
        text = re.sub(r"_+", "_", text).strip("._ ")
        return text or fallback

    @classmethod
    def _build_default_invoice_filename(cls, repair: dict) -> str:
        client_name = cls._safe_invoice_filename_part(repair.get("client"), "Cliente")
        invoice_id = cls._safe_invoice_filename_part(repair.get("id"), "sem_id")
        date_str = str(repair.get("date", "") or "")

        parsed_date = None
        for date_format in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed_date = datetime.strptime(date_str, date_format)
                break
            except ValueError:
                continue

        if parsed_date is None:
            parsed_date = datetime.now()

        date_formatted = parsed_date.strftime("%d-%m-%Y")
        return f"Fatura_{client_name}_{invoice_id}_{date_formatted}.pdf"

    def generate_pdf(self,repair):
        # Formatar nome do ficheiro
        default_filename = self._build_default_invoice_filename(repair)

        # Solicitar localização para salvar
        filename = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
            initialfile=default_filename,
            title="Guardar Fatura como PDF"
        )

        if not filename:
            return  # Utilizador cancelou

        # Verificar se ficheiro está bloqueado
        if os.path.exists(filename):
            try:
                test_file = open(filename, 'a')
                test_file.close()
            except (IOError, PermissionError, OSError):
                messagebox.showerror(
                    "Erro",
                    "O ficheiro está aberto ou não tem permissões de escrita.\n\n"
                    "Por favor, feche o ficheiro PDF se estiver aberto e tente novamente."
                )
                return

        # Gerar PDF em background (incluir taxas no repair dict)
        def db_operation():
            """
            Função pesada executada em background:
            - Lê taxas/config da BD
            - Enriquece o dict da reparação
            - Gera o PDF com reportlab
            """
            try:
                # Obter taxas da base de dados
                electricity_rate = float(self.app.db_manager.get_setting("electricity_rate", "0.50"))
                repair_with_rate = repair.copy()
                repair_with_rate["electricity_rate"] = electricity_rate
                # labor_type, hours_worked (qty), electricity_hours, package_weight, transport_cost já vêm do repair dict

                # Buscar dados completos do cliente se client_id estiver disponível
                client_id = repair.get("client_id")
                if client_id:
                    client_data = self.app.db_manager.get_client_by_id(client_id)
                    if client_data:
                        repair_with_rate["client_nif"] = client_data.get("nif", "")
                        repair_with_rate["client_address"] = client_data.get("address", "")
                        repair_with_rate["client_phone"] = client_data.get("phone", "")

                # Passar db_manager para buscar preços de componentes
                from ui.pdf_exporter import generate_repair_pdf

                success = generate_repair_pdf(repair_with_rate, filename, db_manager=self.app.db_manager)
                return {"success": success, "error": None}
            except ImportError as e:
                return {"success": False, "error": ("import_error", str(e))}
            except Exception as e:
                return {"success": False, "error": ("general", str(e))}

        def callback(result, error):
            """Callback no main thread após geração do PDF."""
            if error:
                messagebox.showerror("Erro", f"Erro ao gerar PDF:\n\n{str(error)}")
                return

            if not isinstance(result, dict):
                messagebox.showerror("Erro", "Erro inesperado ao gerar PDF.")
                return

            success = result.get("success", False)
            err_info = result.get("error")

            if not success:
                if err_info:
                    kind, msg = err_info
                    if kind == "import_error":
                        messagebox.showerror(
                            "Erro",
                            "Biblioteca 'reportlab' não encontrada!\n\n"
                            "Por favor, instale usando:\npip install reportlab\n\n"
                            f"Detalhes: {msg}"
                        )
                    else:
                        messagebox.showerror("Erro", f"Erro ao gerar PDF:\n\n{msg}")
                else:
                    messagebox.showerror("Erro", "Erro ao gerar PDF. Verifique os dados da reparação.")
                return

            # Sucesso
            messagebox.showinfo(
                "Operação Concluída",
                f"Fatura gerada com sucesso.\n\n"
                f"Ficheiro: {os.path.basename(filename)}"
            )

            # Tentar abrir automaticamente
            try:
                if os.name == 'nt':  # Windows
                    os.startfile(filename)
                elif os.name == 'posix':  # macOS e Linux
                    import subprocess
                    import sys
                    subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",filename])
            except Exception:
                # Ignorar se não conseguir abrir
                pass

        # Executar geração com overlay/progress em background
        run_db_operation_with_loading(
            self.app.root,
            self,           # parent widget para overlay
            db_operation,
            callback,
            loading_message="A gerar PDF...",
        )

    # Botão Remover (com confirmação segura)
    def safe_delete(self,repair):
        confirm_message = (
            f"Tem a certeza que pretende eliminar este registo?\n\n"
            f"Cliente: {repair['client']}\n"
            f"Total: {repair['total']:.2f} €\n\n"
            f"Os componentes utilizados serão restaurados ao stock.\n"
            f"Esta ação é irreversível."
        )

        if messagebox.askyesno("Confirmar Eliminação", confirm_message):
            def db_operation():
                return self.app.db_manager.delete_repair(repair["id"])

            def callback(result, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao remover registo: {str(error)}")
                elif result:
                    messagebox.showinfo("Operação Concluída", "Registo removido com sucesso.")
                    self.refresh_data(force=True)
                else:
                    messagebox.showerror("Erro", "Erro ao remover registo!")

            run_db_operation(self.app.root, db_operation, callback)

