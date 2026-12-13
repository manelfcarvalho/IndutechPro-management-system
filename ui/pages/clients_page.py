"""
Página de Histórico de Clientes
Lista todas as reparações e permite exportar para Excel
"""

import os
import re
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from database.pricing import estimate, quantity
from ui.listing import Listing
from ui.pages.service_page import LaborTypeSelector
from ui.pdf_exporter import generate_repair_pdf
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

            # Parse components usando o método do db_manager (suporta ID:QTY e Code (Qty))
            # Carregar códigos válidos para greedy matching (formato antigo)
            all_components_for_parse = self.app.db_manager.get_all_components()
            valid_codes = [c["code"] for c in all_components_for_parse] if all_components_for_parse else None
            parsed_components = self.app.db_manager._parse_used_parts(used_parts, valid_codes=valid_codes)

            for id_or_code, qty in parsed_components:
                # Determinar se é ID ou código e buscar componente
                if isinstance(id_or_code, int):
                    # É um ID (formato novo)
                    component = self.app.db_manager.get_component_by_id(id_or_code)
                    if component:
                        code = component.get("code", f"ID {id_or_code}")
                        name = component.get("name", code)
                    else:
                        code = f"ID {id_or_code}"
                        name = code
                else:
                    # É um código (formato antigo)
                    code = id_or_code
                    name = self.app.db_manager.get_component_name_by_code(code)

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

        # Carregar dados da reparação
        def load_repair_data():
            def db_operation():
                # Não usar get_all_repairs() (agora é limitado); buscar diretamente por ID
                return self.app.db_manager.get_repair_by_id(repair_id)

            def callback(repair, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao carregar reparação: {str(error)}")
                    return

                if not repair:
                    messagebox.showerror("Erro", "Reparação não encontrada!")
                    return

                # Criar janela de edição
                edit_dialog = ctk.CTkToplevel(self.app.root)
                edit_dialog.title(f"Editar Reparação #{repair_id}")
                edit_dialog.geometry("800x800")
                edit_dialog.minsize(700, 700)
                edit_dialog.configure(fg_color="#151617")
                edit_dialog.resizable(True, True)
                edit_dialog.transient(self.app.root)

                # Centralizar
                edit_dialog.update_idletasks()
                x = (edit_dialog.winfo_screenwidth() // 2) - (800 // 2)
                y = (edit_dialog.winfo_screenheight() // 2) - (800 // 2)
                edit_dialog.geometry(f"800x800+{x}+{y}")

                # Container principal
                main_frame = ctk.CTkFrame(
                    edit_dialog,
                    fg_color=PANEL_BG,
                    corner_radius=8,
                    border_width=1,
                    border_color=BORDER,
                )
                main_frame.pack(fill="both", expand=True, padx=20, pady=20)

                # Título
                title_label = ctk.CTkLabel(
                    main_frame,
                    text=f"Editar Reparação #{repair_id}",
                    font=ctk.CTkFont(size=21, weight="bold"),
                    text_color=TEXT
                )
                title_label.pack(anchor="w", padx=16, pady=(16, 14))

                # Frame scrollável para campos
                scrollable = ctk.CTkScrollableFrame(
                    main_frame,
                    fg_color="#151617",
                    corner_radius=8,
                    border_width=1,
                    border_color=BORDER,
                )
                scrollable.pack(fill="both", expand=True, padx=16, pady=(0, 16))

                # Helper function para criar campos
                def create_field(parent, label_text, default_value="", is_textbox=False):
                    frame = ctk.CTkFrame(parent, fg_color="transparent")
                    frame.pack(fill="x", padx=10, pady=8)

                    label = ctk.CTkLabel(
                        frame,
                        text=label_text,
                        font=ctk.CTkFont(size=12, weight="bold"),
                        text_color=TEXT_MUTED,
                        anchor="w"
                    )
                    label.pack(fill="x", pady=(0, 5))

                    if is_textbox:
                        entry = ctk.CTkTextbox(
                            frame,
                            height=100,
                            font=ctk.CTkFont(size=13),
                            fg_color=PANEL_BG,
                            text_color=TEXT,
                            border_width=1,
                            border_color=BORDER,
                            wrap="word"
                        )
                        entry.pack(fill="x")
                        if default_value:
                            entry.insert("1.0", str(default_value))
                    else:
                        entry = ctk.CTkEntry(
                            frame,
                            font=ctk.CTkFont(size=13),
                            height=35,
                            fg_color=PANEL_BG,
                            text_color=TEXT,
                            border_color=BORDER,
                        )
                        entry.pack(fill="x")
                        if default_value:
                            entry.insert(0, str(default_value))

                    return entry

                # Campos editáveis - Informações Básicas
                device_entry = create_field(
                    scrollable,
                    "Dispositivo (IMEI / Nº Série):",
                    repair.get("device_imei", "")
                )

                problem_entry = create_field(
                    scrollable,
                    "Tipo de Equipamento:",
                    repair.get("problem_summary", "")
                )

                warranty_entry = create_field(
                    scrollable,
                    "Número de Garantia:",
                    repair.get("warranty_number", "")
                )

                description_entry = create_field(
                    scrollable,
                    "Descrição Completa:",
                    repair.get("description", ""),
                    is_textbox=True
                )

                # ========== SEÇÃO: COMPONENTES USADOS ==========
                components_section = ctk.CTkFrame(
                    scrollable,
                    fg_color=PANEL_BG,
                    corner_radius=8,
                    border_width=1,
                    border_color=BORDER,
                )
                components_section.pack(fill="x", padx=10, pady=15)

                # Título da seção
                components_title = ctk.CTkLabel(
                    components_section,
                    text="Componentes Usados",
                    font=ctk.CTkFont(size=16, weight="bold"),
                    text_color=TEXT,
                    anchor="w"
                )
                components_title.pack(fill="x", padx=15, pady=(15, 10))

                # Estrutura de dados para componentes selecionados
                # Lista de dicts: [{"id": int, "code": str, "name": str, "price": float, "qty": int}, ...]
                selected_components_list = []

                # Container para a lista de componentes (scrollable)
                components_list_container = ctk.CTkScrollableFrame(
                    components_section,
                    height=200,
                    fg_color="#151617",
                    corner_radius=8,
                    border_width=1,
                    border_color=BORDER,
                )
                components_list_container.pack(fill="both", expand=True, padx=15, pady=(0, 10))

                # Label para total de peças (será atualizado dinamicamente)
                total_parts_label = ctk.CTkLabel(
                    components_section,
                    text="Total Peças: 0.00 €",
                    font=ctk.CTkFont(size=14, weight="bold"),
                    text_color=BRAND,
                    anchor="w"
                )
                total_parts_label.pack(fill="x", padx=15, pady=(0, 10))

                # Função para atualizar o total de peças
                def update_parts_total():
                    total = sum(comp["price"] * comp["qty"] for comp in selected_components_list)
                    total_parts_label.configure(text=f"Total Peças: {total:.2f} €")

                # Função para criar uma linha de componente na lista
                def create_component_row(component_data):
                    """Cria uma linha visual para um componente na lista"""
                    item_frame = ctk.CTkFrame(
                        components_list_container,
                        fg_color=PANEL_BG,
                        corner_radius=6,
                        border_width=1,
                        border_color="#303236",
                    )
                    item_frame.pack(fill="x", pady=3)

                    # Informações do componente
                    info_frame = ctk.CTkFrame(item_frame, fg_color="transparent")
                    info_frame.pack(side="left", fill="x", expand=True, padx=10, pady=8)

                    # Nome e código
                    name_label = ctk.CTkLabel(
                        info_frame,
                        text=f"{component_data['code']} - {component_data['name']}",
                        font=ctk.CTkFont(size=12, weight="bold"),
                        anchor="w"
                    )
                    name_label.pack(fill="x")

                    # Preço unitário e subtotal
                    subtotal = component_data["price"] * component_data["qty"]
                    details_label = ctk.CTkLabel(
                        info_frame,
                        text=f"Preço Unit.: {component_data['price']:.2f} € | Qtd: {component_data['qty']} | Total: {subtotal:.2f} €",
                        font=ctk.CTkFont(size=11),
                        text_color=["#666666", "#999999"],
                        anchor="w"
                    )
                    details_label.pack(fill="x")

                    # Frame para botões
                    buttons_frame = ctk.CTkFrame(item_frame, fg_color="transparent")
                    buttons_frame.pack(side="right", padx=10, pady=8)

                    # Botão remover (X) - Pack primeiro para ficar à direita
                    def safe_remove_command(comp_id):
                        try:
                            # Remover da lista
                            selected_components_list[:] = [c for c in selected_components_list if c["id"] != comp_id]
                            # Atualizar UI
                            refresh_components_list()
                            update_parts_total()
                        except Exception:
                            pass

                    remove_button = ctk.CTkButton(
                        buttons_frame,
                        text="X",
                        command=lambda: safe_remove_command(component_data["id"]),
                        font=ctk.CTkFont(size=14, weight="bold"),
                        fg_color=["#f44336", "#f44336"],
                        hover_color=["#d32f2f", "#d32f2f"],
                        width=35,
                        height=30
                    )
                    remove_button.pack(side="right")

                    # Botão aumentar quantidade (+)
                    def safe_increase_command(comp_id):
                        try:
                            for comp in selected_components_list:
                                if comp["id"] == comp_id:
                                    comp["qty"] += 1
                                    break
                            refresh_components_list()
                            update_parts_total()
                        except Exception:
                            pass

                    increase_button = ctk.CTkButton(
                        buttons_frame,
                        text="+",
                        command=lambda: safe_increase_command(component_data["id"]),
                        font=ctk.CTkFont(size=16, weight="bold"),
                        fg_color=["#4CAF50", "#4CAF50"],
                        hover_color=["#45a049", "#45a049"],
                        width=35,
                        height=30
                    )
                    increase_button.pack(side="right", padx=(0, 5))

                    # Label de quantidade
                    qty_label = ctk.CTkLabel(
                        buttons_frame,
                        text=str(component_data["qty"]),
                        font=ctk.CTkFont(size=14, weight="bold"),
                        width=40
                    )
                    qty_label.pack(side="right", padx=5)

                    # Botão diminuir quantidade (-) - apenas se qty > 1
                    if component_data["qty"] > 1:
                        def safe_decrease_command(comp_id):
                            try:
                                for comp in selected_components_list:
                                    if comp["id"] == comp_id and comp["qty"] > 1:
                                        comp["qty"] -= 1
                                        break
                                refresh_components_list()
                                update_parts_total()
                            except Exception:
                                pass

                        decrease_button = ctk.CTkButton(
                            buttons_frame,
                            text="-",
                            command=lambda: safe_decrease_command(component_data["id"]),
                            font=ctk.CTkFont(size=16, weight="bold"),
                            fg_color=["#F39C12", "#F39C12"],
                            hover_color=["#D35400", "#D35400"],
                            width=35,
                            height=30
                        )
                        decrease_button.pack(side="right", padx=(0, 5))

                # Função para atualizar a lista visual de componentes
                def refresh_components_list():
                    # Limpar container
                    for widget in components_list_container.winfo_children():
                        widget.destroy()

                    # Recriar linhas
                    for comp in selected_components_list:
                        create_component_row(comp)

                    # Se lista vazia, mostrar mensagem
                    if not selected_components_list:
                        empty_label = ctk.CTkLabel(
                            components_list_container,
                            text="Nenhum componente adicionado",
                            font=ctk.CTkFont(size=12),
                            text_color=["#666666", "#999999"]
                        )
                        empty_label.pack(pady=20)

                # Barra de pesquisa e adicionar
                # Frame para pesquisa de componentes
                search_frame = ctk.CTkFrame(components_section, fg_color="transparent")
                search_frame.pack(fill="x", padx=15, pady=(0, 15))

                # Label
                search_label = ctk.CTkLabel(
                    search_frame,
                    text="Pesquisar Componente (Nome ou Código):",
                    font=ctk.CTkFont(size=12, weight="bold"),
                    anchor="w"
                )
                search_label.pack(fill="x", pady=(0, 5))

                # Entry para pesquisa
                component_search_entry = ctk.CTkEntry(
                    search_frame,
                    font=ctk.CTkFont(size=12),
                    placeholder_text="Digite nome ou código..."
                )
                component_search_entry.pack(fill="x", pady=(0, 5))

                # Frame para resultados da pesquisa (suggestions list)
                component_results_frame = ctk.CTkScrollableFrame(
                    search_frame,
                    fg_color=["#ffffff", "#2b2b2b"],
                    height=150  # Altura máxima limitada
                )
                component_results_frame.pack(fill="x", padx=0, pady=(0, 0))
                component_results_frame.pack_forget()  # Ocultar inicialmente

                # Variáveis para armazenar dados de componentes
                all_components = []  # Lista completa de componentes (dicts)
                search_timer = None  # Timer para debouncing

                # Função para pesquisar componentes (executada após delay)
                def perform_component_search():
                    """Executa a pesquisa real de componentes"""
                    query = component_search_entry.get().strip().lower()

                    # Limpar resultados anteriores
                    for widget in component_results_frame.winfo_children():
                        widget.destroy()

                    if not query or len(query) < 1:
                        # Se vazio, ocultar resultados
                        component_results_frame.pack_forget()
                        return

                    # Filtrar componentes que contêm o texto (case-insensitive)
                    # Buscar em código ou nome
                    filtered = [
                        comp for comp in all_components
                        if query in comp.get('code', '').lower() or query in comp.get('name', '').lower()
                    ]

                    if not filtered:
                        # Nenhum resultado
                        no_results = ctk.CTkLabel(
                            component_results_frame,
                            text="Nenhum componente encontrado",
                            font=ctk.CTkFont(size=12),
                            text_color=["#999999", "#666666"]
                        )
                        no_results.pack(pady=10)
                        component_results_frame.pack(fill="x", padx=0, pady=(5, 0))
                        return

                    # Mostrar resultados (máximo 10 para não sobrecarregar)
                    max_results = min(10, len(filtered))
                    for comp in filtered[:max_results]:
                        comp_frame = ctk.CTkFrame(component_results_frame, fg_color="transparent")
                        comp_frame.pack(fill="x", padx=5, pady=2)

                        # Formato: [ID] Name | Stock: X
                        stock_qty = comp.get('qty', 0)
                        comp_info = f"[{comp.get('code', 'N/A')}] {comp.get('name', 'N/A')} | Stock: {stock_qty}"

                        comp_button = ctk.CTkButton(
                            comp_frame,
                            text=comp_info,
                            command=lambda c=comp: select_component(c),
                            font=ctk.CTkFont(size=11),
                            fg_color=["#e0e0e0", "#3a3a3a"],
                            hover_color=["#d0d0d0", "#4a4a4a"],
                            anchor="w",
                            height=30
                        )
                        comp_button.pack(fill="x")

                    # Mostrar frame de resultados
                    component_results_frame.pack(fill="x", padx=0, pady=(5, 0))

                # Função para pesquisar componentes (com debouncing)
                def on_component_search(event=None):
                    """Handler para pesquisa de componentes (com debounce)"""
                    nonlocal search_timer

                    # Cancelar timer anterior se existir
                    if search_timer:
                        edit_dialog.after_cancel(search_timer)

                    # Agendar pesquisa após 300ms
                    search_timer = edit_dialog.after(300, perform_component_search)

                # Bind KeyRelease no entry
                component_search_entry.bind("<KeyRelease>", on_component_search)

                # Função para selecionar um componente
                def select_component(comp):
                    """Adiciona um componente à lista de componentes usados"""
                    # Verificar se já existe na lista
                    existing_idx = None
                    for i, selected_comp in enumerate(selected_components_list):
                        if selected_comp["id"] == comp["id"]:
                            existing_idx = i
                            break

                    if existing_idx is not None:
                        # Incrementar quantidade
                        selected_components_list[existing_idx]["qty"] += 1
                    else:
                        # Adicionar novo componente
                        selected_components_list.append({
                            "id": comp["id"],
                            "code": comp["code"],
                            "name": comp["name"],
                            "price": comp.get("price", 0.0),
                            "qty": 1
                        })

                    # Limpar pesquisa e ocultar resultados
                    component_search_entry.delete(0, "end")
                    component_results_frame.pack_forget()

                    # Atualizar UI
                    refresh_components_list()
                    update_parts_total()

                # Carregar todos os componentes
                def load_components_for_search():
                    def db_operation():
                        return self.app.db_manager.get_all_components()

                    def callback(components, error):
                        nonlocal all_components

                        if error:
                            messagebox.showerror("Erro", f"Erro ao carregar componentes: {str(error)}")
                            return

                        # Armazenar lista completa de componentes
                        all_components = components

                    run_db_operation(self.app.root, db_operation, callback)

                # Carregar componentes
                load_components_for_search()

                # Parse componentes existentes da reparação
                used_parts_str = repair.get("used_parts", "")
                if used_parts_str and used_parts_str.strip() and used_parts_str.strip() != "Nenhum":
                    # Carregar dados completos dos componentes
                    def load_existing_components():
                        def db_operation():
                            # Buscar todos os componentes para lookup (por ID e por código)
                            all_components_db = self.app.db_manager.get_all_components()
                            component_lookup_by_code = {c["code"]: c for c in all_components_db}
                            component_lookup_by_id = {c["id"]: c for c in all_components_db}

                            # Obter lista de códigos válidos para greedy matching (formato antigo)
                            valid_codes = [c["code"] for c in all_components_db] if all_components_db else None

                            # Usar o método do db_manager para parse com greedy matching
                            parsed_components = self.app.db_manager._parse_used_parts(used_parts_str, valid_codes=valid_codes)

                            # Construir lista de componentes selecionados
                            result = []
                            for id_or_code, qty in parsed_components:
                                comp = None

                                # Determinar se é ID ou código
                                if isinstance(id_or_code, int):
                                    # É um ID (formato novo: ID:QTY)
                                    comp = component_lookup_by_id.get(id_or_code)
                                else:
                                    # É um código (formato antigo: Code (Qty))
                                    comp = component_lookup_by_code.get(id_or_code)

                                if comp:
                                    result.append({
                                        "id": comp["id"],
                                        "code": comp["code"],
                                        "name": comp["name"],
                                        "price": comp.get("price", 0.0),
                                        "qty": qty
                                    })
                            return result

                        def callback(components, error):
                            if error:
                                messagebox.showerror("Erro", f"Erro ao carregar componentes: {str(error)}")
                            else:
                                selected_components_list.extend(components)
                                refresh_components_list()
                                update_parts_total()

                        run_db_operation(self.app.root, db_operation, callback)

                    load_existing_components()
                else:
                    # Lista vazia, mostrar mensagem
                    refresh_components_list()

                # Separador visual
                separator = ctk.CTkFrame(scrollable, fg_color=BORDER, height=1)
                separator.pack(fill="x", padx=10, pady=15)

                # Campos de Custos - Mão de Obra
                hours_label = ctk.CTkLabel(
                    scrollable,
                    text="Horas de Mão de Obra:",
                    font=ctk.CTkFont(size=12, weight="bold"),
                    anchor="w"
                )
                hours_label.pack(fill="x", padx=10, pady=(5, 5))

                hours_entry = ctk.CTkEntry(
                    scrollable,
                    font=ctk.CTkFont(size=13),
                    height=35
                )
                hours_entry.pack(fill="x", padx=10, pady=(0, 10))
                hours_entry.insert(0, str(repair.get("hours_worked", 1.0)))

                # Tipo de Mão de Obra
                labor_type_label = ctk.CTkLabel(
                    scrollable,
                    text="Tipo de Mão de Obra:",
                    font=ctk.CTkFont(size=12, weight="bold"),
                    anchor="w"
                )
                labor_type_label.pack(fill="x", padx=10, pady=(5, 5))

                # Determinar tipo de mão de obra atual
                current_labor_type = repair.get("labor_type", "labor1")
                labor_type_map = {
                    "labor1": "Mão de Obra 1",
                    "labor2": "Mão de Obra 2",
                    "placas": "Placas"
                }
                # Mapear de volta para valores do DB
                reverse_map = {v: k for k, v in labor_type_map.items()}
                current_display = labor_type_map.get(current_labor_type, "Mão de Obra 1")

                labor_type_segmented = LaborTypeSelector(
                    scrollable,
                    values=["Mão de Obra 1", "Mão de Obra 2", "Placas"],
                    command=None,
                )
                labor_type_segmented.pack(fill="x", padx=10, pady=(0, 10))
                labor_type_segmented.set(current_display)

                # Eletricidade
                electricity_entry = create_field(
                    scrollable,
                    "Horas de Eletricidade:",
                    str(repair.get("electricity_hours", 0.0))
                )

                # Transporte
                weight_entry = create_field(
                    scrollable,
                    "Peso da Encomenda (Kg):",
                    str(repair.get("package_weight", 0.0))
                )

                # Testes/Diagnóstico
                test_frame = ctk.CTkFrame(scrollable, fg_color="transparent")
                test_frame.pack(fill="x", padx=10, pady=8)

                test_label = ctk.CTkLabel(
                    test_frame,
                    text="Realizou Testes/Diagnóstico?",
                    font=ctk.CTkFont(size=12, weight="bold"),
                    anchor="w"
                )
                test_label.pack(fill="x", pady=(0, 5))

                # Switch para testes
                test_switch = ctk.CTkSwitch(
                    test_frame,
                    text="Sim",
                    font=ctk.CTkFont(size=12)
                )
                test_switch.pack(side="left", pady=(0, 10))

                # Verificar se há horas de teste para ativar switch
                horas_teste = repair.get("horas_teste", 0.0)
                if horas_teste and horas_teste > 0:
                    test_switch.select()

                # Campo de horas de teste
                test_hours_frame = ctk.CTkFrame(test_frame, fg_color="transparent")
                test_hours_frame.pack(fill="x", pady=(5, 0))

                test_hours_label = ctk.CTkLabel(
                    test_hours_frame,
                    text="Horas de Teste:",
                    font=ctk.CTkFont(size=11),
                    anchor="w"
                )
                test_hours_label.pack(side="left", padx=(20, 10))

                test_hours_entry = ctk.CTkEntry(
                    test_hours_frame,
                    font=ctk.CTkFont(size=13),
                    height=30,
                    width=150
                )
                test_hours_entry.pack(side="left")
                if horas_teste and horas_teste > 0:
                    test_hours_entry.insert(0, str(horas_teste))
                else:
                    test_hours_entry.insert(0, "1.0")
                    test_hours_entry.configure(state="disabled")

                # Função para habilitar/desabilitar campo de horas de teste
                def on_test_switch_change():
                    if test_switch.get():
                        test_hours_entry.configure(state="normal")
                    else:
                        test_hours_entry.configure(state="disabled")
                        test_hours_entry.delete(0, "end")
                        test_hours_entry.insert(0, "0.0")

                test_switch.configure(command=on_test_switch_change)

                # Botões de ação
                buttons_frame = create_action_footer(main_frame, padx=16, pady=(10, 16))

                def save_changes():
                    try:
                        # Validar campos obrigatórios
                        description = description_entry.get("1.0", "end-1c").strip()
                        if not description:
                            messagebox.showwarning("Atenção", "A descrição é obrigatória!")
                            return

                        hours_worked = quantity(hours_entry.get(), "Mão de obra")
                        electricity_hours = quantity(electricity_entry.get(), "Eletricidade")
                        package_weight = quantity(weight_entry.get(), "Peso")
                        horas_teste = quantity(test_hours_entry.get(),"Testes") if test_switch.get() else 0
                        labor_type = {"Mão de Obra 1":"labor1", "Mão de Obra 2":"labor2", "Placas":"placas"}[labor_type_segmented.get()]
                        from database.pricing import rates_for
                        rates = rates_for(self.app.db_manager)
                        quote = estimate([(p["qty"],p["price"]) for p in selected_components_list],
                            labor_type, hours_worked, electricity_hours, package_weight, horas_teste, rates,
                            self.app.db_manager.get_transport_rules())
                        transport_cost, total = quote[3], quote[5]
                        preco_hora_teste = rates["test"] if horas_teste else 0
                        used_parts_str = ",".join(f"{p['id']}:{p['qty']}" for p in selected_components_list) or "Nenhum"

                        # Coletar todos os dados
                        new_data = {
                            'device_imei': device_entry.get().strip(),
                            'problem_summary': problem_entry.get().strip(),
                            'warranty_number': warranty_entry.get().strip(),
                            'description': description,
                            'hours_worked': hours_worked,
                            'used_parts': used_parts_str,
                            'labor_type': labor_type,
                            'electricity_hours': electricity_hours,
                            'package_weight': package_weight,
                            'transport_cost': transport_cost,
                            'horas_teste': horas_teste,
                            'preco_hora_teste': preco_hora_teste,
                            'total': total  # Será recalculado no backend com custo de peças
                        }

                        if not messagebox.askyesno("Confirmar orçamento",
                                f"Guardar a obra com os preços atuais?\nLíquido anterior: {repair['total']:.2f} €"
                                f"\nNovo líquido estimado: {total:.2f} €", parent=hours_entry.winfo_toplevel()):
                            return
                        # Atualizar base de dados com validação de stock
                        def db_operation():
                            try:
                                return self.app.db_manager.update_repair_with_stock_validation(repair_id, new_data)
                            except ValueError as ve:
                                # Re-raise ValueError para ser tratado no callback
                                raise ve
                            except Exception as e:
                                # Outros erros também são re-levantados
                                raise ValueError(f"Erro ao atualizar reparação: {str(e)}")

                        def callback(result, error):
                            if error:
                                # Verificar se é erro de stock insuficiente
                                error_msg = str(error)
                                if "Stock insuficiente" in error_msg or "insuficiente" in error_msg.lower():
                                    messagebox.showerror(
                                        "Stock Insuficiente",
                                        f"{error_msg}\n\n"
                                        "Por favor, ajuste as quantidades ou verifique o stock disponível."
                                    )
                                else:
                                    messagebox.showerror("Erro", f"Erro ao guardar alterações: {error_msg}")
                            elif result:
                                messagebox.showinfo(
                                    "Operação Concluída",
                                    f"Dados da reparação atualizados com sucesso!\n\n"
                                    f"Total recalculado: {total:.2f} €"
                                )
                                edit_dialog.destroy()
                                # Atualizar tabela principal
                                self.refresh_data(force=True)
                            else:
                                messagebox.showerror("Erro", "Erro ao guardar alterações!")

                        run_db_operation(self.app.root, db_operation, callback)

                    except ValueError as e:
                        # Erro de validação (stock ou valores numéricos)
                        error_msg = str(e)
                        if "Stock insuficiente" in error_msg or "insuficiente" in error_msg.lower():
                            messagebox.showerror(
                                "Stock Insuficiente",
                                f"{error_msg}\n\n"
                                "Por favor, ajuste as quantidades ou verifique o stock disponível."
                            )
                        else:
                            messagebox.showerror("Erro", f"Por favor, insira valores numéricos válidos!\n\n{error_msg}")
                    except Exception as e:
                        messagebox.showerror("Erro", f"Erro inesperado: {str(e)}")

                save_button = create_action_button(
                    buttons_frame,
                    text="Guardar Alterações",
                    command=save_changes,
                    role="success",
                    width=170,
                )

                cancel_button = create_action_button(
                    buttons_frame,
                    text="Cancelar",
                    command=edit_dialog.destroy,
                    role="secondary",
                    width=120,
                )
                apply_modern_style(edit_dialog)

            run_db_operation(self.app.root, db_operation, callback)

        # Carregar dados após um pequeno delay
        self.after(100, load_repair_data)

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
            min_delay=0.6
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

