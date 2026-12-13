"""
Página de Nova Reparação
Permite registar reparações e utilizar componentes do stock
"""

from tkinter import messagebox

import customtkinter as ctk

from ui.theme import (
    apply_modern_style,
    create_action_button,
    create_action_footer,
    create_popup_card,
)
from ui.utils import run_db_operation


class ServiceDialogs:
    def open_quick_stock_entry(self, component: dict):
        """Permite adicionar stock a um componente sem sair da folha de obra."""
        if component.get("id") is None:
            messagebox.showerror("Erro", "Componente invalido. Verifique os dados do stock.")
            return

        dialog = ctk.CTkToplevel(self.app.root)
        dialog.title("Adicionar Stock")
        dialog.geometry("500x360")
        dialog.minsize(460, 340)
        dialog.configure(fg_color="#151617")
        dialog.transient(self.app.root)
        dialog.grab_set()

        main_frame = create_popup_card(dialog)

        title_label = ctk.CTkLabel(
            main_frame,
            text="Adicionar stock",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#f5f5f5",
            anchor="w",
        )
        title_label.pack(fill="x", padx=18, pady=(16, 4))

        subtitle_label = ctk.CTkLabel(
            main_frame,
            text="Atualizar quantidade antes de usar na folha de obra.",
            font=ctk.CTkFont(size=12),
            text_color="#b8b8b8",
            anchor="w",
        )
        subtitle_label.pack(fill="x", padx=18, pady=(0, 10))

        component_frame = ctk.CTkFrame(
            main_frame,
            fg_color="#151617",
            corner_radius=8,
            border_width=1,
            border_color="#35363a",
        )
        component_frame.pack(fill="x", padx=18, pady=(0, 10))
        component_frame.grid_columnconfigure(0, weight=1)

        component_name = ctk.CTkLabel(
            component_frame,
            text=f"{component['code']} - {component['name']}",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#f5f5f5",
            anchor="w",
        )
        component_name.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))

        current_stock_label = ctk.CTkLabel(
            component_frame,
            text=f"Stock atual: {component['qty']}",
            font=ctk.CTkFont(size=12),
            text_color="#b8b8b8",
            anchor="w",
        )
        current_stock_label.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 10))

        quantity_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        quantity_frame.pack(fill="x", padx=18, pady=(0, 8))
        quantity_frame.grid_columnconfigure(1, weight=1)

        qty_label = ctk.CTkLabel(
            quantity_frame,
            text="Adicionar",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#b8b8b8",
            anchor="w",
        )
        qty_label.grid(row=0, column=0, sticky="w", padx=(0, 10), pady=0)

        qty_entry = ctk.CTkEntry(quantity_frame, font=ctk.CTkFont(size=14), height=34, width=120)
        qty_entry.grid(row=0, column=1, sticky="w", pady=0)
        qty_entry.insert(0, "1")

        units_label = ctk.CTkLabel(
            quantity_frame,
            text="unidades",
            font=ctk.CTkFont(size=12),
            text_color="#b8b8b8",
            anchor="w",
        )
        units_label.grid(row=0, column=2, sticky="w", padx=(10, 0), pady=0)

        preview_label = ctk.CTkLabel(
            main_frame,
            text="Novo stock: -",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#16A34A",
            anchor="w",
        )
        preview_label.pack(fill="x", padx=18, pady=(0, 0))

        def update_preview(_event=None):
            try:
                qty_to_add = int(qty_entry.get().strip())
                if qty_to_add <= 0:
                    raise ValueError
                preview_label.configure(text=f"Novo stock: {component['qty'] + qty_to_add}")
            except ValueError:
                preview_label.configure(text="Novo stock: -")

        qty_entry.bind("<KeyRelease>", update_preview)
        update_preview()

        buttons_frame = create_action_footer(main_frame)

        def save_stock():
            try:
                qty_to_add = int(qty_entry.get().strip())
                if qty_to_add <= 0:
                    messagebox.showwarning("Atenção", "A quantidade deve ser maior que zero.")
                    return
            except ValueError:
                messagebox.showerror("Erro", "Por favor, insira uma quantidade valida.")
                return

            def db_operation():
                return self.app.db_manager.add_stock_quantity(component["id"], qty_to_add)

            def callback(new_qty, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao adicionar stock: {str(error)}")
                    return

                if new_qty is None:
                    messagebox.showerror("Erro", "Nao foi possivel adicionar stock ao componente.")
                    return

                updated_component = dict(component)
                updated_component["qty"] = int(new_qty)
                self.components_cache[updated_component["id"]] = updated_component

                dialog.destroy()
                self.refresh_data()

            run_db_operation(self.app.root, db_operation, callback)

        create_action_button(buttons_frame, "Guardar", save_stock, role="success", width=120)
        create_action_button(buttons_frame, "Cancelar", dialog.destroy, role="secondary", width=110)
        apply_modern_style(dialog)
        dialog.bind("<Return>", lambda _event: save_stock())

        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
        qty_entry.focus_set()

    def open_cost_settings(self):
        """Abre diálogo completo para configurar preços (taxas horárias e regras de transporte)"""
        try:
            # Obter valores atuais
            current_labor_rate_1 = float(self.app.db_manager.get_setting("labor_rate_1", "30.0"))
            current_labor_rate_2 = float(self.app.db_manager.get_setting("labor_rate_2", "45.0"))
            current_placas_price = float(self.app.db_manager.get_setting("placas_price", "50.0"))
            current_elec_rate = float(self.app.db_manager.get_setting("electricity_rate", "0.50"))
            current_test_rate = float(self.app.db_manager.get_setting("test_hourly_rate", "20.00"))
            current_rules = self.app.db_manager.get_transport_rules()

            # Criar janela de diálogo
            dialog = ctk.CTkToplevel(self.app.root)
            dialog.title("Configurar Preços")
            dialog.geometry("760x680")
            dialog.minsize(720, 620)
            dialog.configure(fg_color="#151617")
            dialog.transient(self.app.root)
            dialog.resizable(True, True)

            header = ctk.CTkFrame(
                dialog,
                fg_color="#202124",
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            header.pack(fill="x", padx=20, pady=(20, 12))

            ctk.CTkLabel(
                header,
                text="Configurar preços",
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color="#f5f5f5",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(12, 2))

            ctk.CTkLabel(
                header,
                text="Taxas de mao de obra, eletricidade, testes e transporte.",
                font=ctk.CTkFont(size=12),
                text_color="#b8b8b8",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(0, 12))

            # Container principal com scroll
            main_scroll = ctk.CTkScrollableFrame(
                dialog,
                fg_color="#202124",
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            main_scroll.pack(fill="both", expand=True, padx=20, pady=(0, 12))

            # === SEÇÃO A: Taxas Horárias ===
            section_a_label = ctk.CTkLabel(main_scroll, text="Taxas Horárias", font=ctk.CTkFont(size=18, weight="bold"))
            section_a_label.pack(pady=(0, 10), anchor="w")

            def align_rate_row(row_frame):
                children = row_frame.winfo_children()
                if not children:
                    return
                children[0].configure(width=190, anchor="w", text_color="#dbe4ee")
                if len(children) > 1:
                    children[1].configure(width=150, height=32)

            # Mão de Obra 1
            labor1_frame = ctk.CTkFrame(main_scroll, fg_color="transparent")
            labor1_frame.pack(fill="x", pady=5)

            ctk.CTkLabel(labor1_frame, text="Mão de Obra 1 (€/h):", font=ctk.CTkFont(size=14)).pack(
                side="left", padx=(0, 10)
            )
            labor1_entry = ctk.CTkEntry(labor1_frame, width=150, height=30)
            labor1_entry.pack(side="left")
            labor1_entry.insert(0, str(current_labor_rate_1))
            align_rate_row(labor1_frame)

            # Mão de Obra 2
            labor2_frame = ctk.CTkFrame(main_scroll, fg_color="transparent")
            labor2_frame.pack(fill="x", pady=5)

            ctk.CTkLabel(labor2_frame, text="Mão de Obra 2 (€/h):", font=ctk.CTkFont(size=14)).pack(
                side="left", padx=(0, 10)
            )
            labor2_entry = ctk.CTkEntry(labor2_frame, width=150, height=30)
            labor2_entry.pack(side="left")
            labor2_entry.insert(0, str(current_labor_rate_2))
            align_rate_row(labor2_frame)

            # Placas
            placas_frame = ctk.CTkFrame(main_scroll, fg_color="transparent")
            placas_frame.pack(fill="x", pady=5)

            ctk.CTkLabel(placas_frame, text="Placas (Preço/Un):", font=ctk.CTkFont(size=14)).pack(
                side="left", padx=(0, 10)
            )
            placas_entry = ctk.CTkEntry(placas_frame, width=150, height=30)
            placas_entry.pack(side="left")
            placas_entry.insert(0, str(current_placas_price))
            align_rate_row(placas_frame)

            # Eletricidade
            elec_frame = ctk.CTkFrame(main_scroll, fg_color="transparent")
            elec_frame.pack(fill="x", pady=5)

            ctk.CTkLabel(elec_frame, text="Eletricidade (€/h):", font=ctk.CTkFont(size=14)).pack(
                side="left", padx=(0, 10)
            )
            elec_entry = ctk.CTkEntry(elec_frame, width=150, height=30)
            elec_entry.pack(side="left")
            elec_entry.insert(0, str(current_elec_rate))
            align_rate_row(elec_frame)

            # Taxa Teste/Diagnóstico
            test_frame = ctk.CTkFrame(main_scroll, fg_color="transparent")
            test_frame.pack(fill="x", pady=5)

            ctk.CTkLabel(test_frame, text="Taxa Teste/Diagnóstico (€/h):", font=ctk.CTkFont(size=14)).pack(
                side="left", padx=(0, 10)
            )
            test_entry = ctk.CTkEntry(test_frame, width=150, height=30)
            test_entry.pack(side="left")
            test_entry.insert(0, str(current_test_rate))
            align_rate_row(test_frame)

            # Separador
            separator = ctk.CTkFrame(main_scroll, height=1, fg_color="#35363a")
            separator.pack(fill="x", pady=20)

            # === SEÇÃO B: Regras de Transporte ===
            section_b_label = ctk.CTkLabel(
                main_scroll, text="Regras de Transporte (Intervalos de Peso)", font=ctk.CTkFont(size=18, weight="bold")
            )
            section_b_label.pack(pady=(0, 10), anchor="w")

            # Container para regras (scrollável)
            rules_container = ctk.CTkScrollableFrame(
                main_scroll,
                height=250,
                fg_color="#151617",
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            rules_container.pack(fill="both", expand=True, pady=10)

            # Converter regras antigas para novo formato (compatibilidade)
            # Formato antigo: [{"max_weight": 2, "price": 5}] ou [{"min": 0, "max": 2, "price": 5}]
            # Formato novo (simples): [{"max": 2, "price": 5}]
            def normalize_rules(rules):
                """Normaliza regras para formato simples: [{"max": X, "price": Y}]"""
                if not rules:
                    return []

                normalized = []

                # Se já está no formato simples, retornar como está
                if rules and "max" in rules[0] and "min" not in rules[0]:
                    # Ordenar por max
                    return sorted(rules, key=lambda x: x.get("max", 0))

                # Converter formato antigo para novo
                # Pode ser {"max_weight": X} ou {"min": A, "max": B}
                sorted_rules = sorted(rules, key=lambda x: x.get("max_weight", x.get("max", 0)))

                for rule in sorted_rules:
                    if "max_weight" in rule:
                        # Formato antigo: {"max_weight": X, "price": Y}
                        normalized.append({"max": rule.get("max_weight", 0), "price": rule.get("price", 0)})
                    elif "max" in rule:
                        # Formato com min: {"min": A, "max": B, "price": Y} -> {"max": B, "price": Y}
                        normalized.append({"max": rule.get("max", 0), "price": rule.get("price", 0)})

                return normalized

            # Normalizar regras para formato simples
            current_rules = normalize_rules(current_rules)

            # Lista de linhas de transporte (com StringVars para reatividade)
            transport_rows = []

            def recalculate_chain(*args):
                """Recalcula a cadeia em tempo real quando max_var muda"""
                current_floor = 0.0

                for row in transport_rows:
                    # 1. Atualizar label "De" da linha atual
                    row["min_label"].configure(text=f"{current_floor:.2f} kg")

                    # 2. Ler valor do max_var
                    max_str = row["max_var"].get().strip().replace(",", ".")

                    # 3. Se válido, atualizar current_floor
                    if max_str:
                        try:
                            max_value = float(max_str)
                            if max_value > current_floor:
                                current_floor = max_value
                        except ValueError:
                            # Valor inválido, manter current_floor como está
                            pass

            def refresh_rules_display():
                """Atualiza a exibição das regras usando StringVars com trace"""
                # Limpar widgets existentes e traces
                for widget in rules_container.winfo_children():
                    widget.destroy()

                # Limpar traces antigos
                for row in transport_rows:
                    if "max_var" in row and hasattr(row["max_var"], "trace_remove"):
                        try:
                            # Remover trace se existir
                            if "trace_id" in row:
                                row["max_var"].trace_remove("write", row["trace_id"])
                        except:
                            pass

                transport_rows.clear()

                # Ordenar regras por max (crescente)
                current_rules.sort(key=lambda x: x.get("max", 0))

                # Criar cabeçalhos
                header_frame = ctk.CTkFrame(rules_container, fg_color=["#e0e0e0", "#3a3a3a"])
                header_frame.pack(fill="x", pady=(0, 5))

                ctk.CTkLabel(header_frame, text="De (> kg)", font=ctk.CTkFont(size=12, weight="bold"), width=120).pack(
                    side="left", padx=5
                )
                ctk.CTkLabel(
                    header_frame, text="Até (<= kg)", font=ctk.CTkFont(size=12, weight="bold"), width=120
                ).pack(side="left", padx=5)
                ctk.CTkLabel(header_frame, text="Preço (€)", font=ctk.CTkFont(size=12, weight="bold"), width=120).pack(
                    side="left", padx=5
                )
                ctk.CTkLabel(header_frame, text="Ações", font=ctk.CTkFont(size=12, weight="bold"), width=100).pack(
                    side="left", padx=5
                )

                # Criar linhas com StringVars
                for index, rule in enumerate(current_rules):
                    # Criar linha
                    row_frame = ctk.CTkFrame(rules_container, fg_color="transparent")
                    row_frame.pack(fill="x", pady=2)

                    # Col 1: Label "De" (read-only, será atualizado por recalculate_chain)
                    min_label = ctk.CTkLabel(
                        row_frame,
                        text="0.00 kg",  # Será atualizado por recalculate_chain
                        font=ctk.CTkFont(size=12),
                        width=120,
                        anchor="center",
                    )
                    min_label.pack(side="left", padx=5)

                    # Col 2: Entry "Até" (max) com StringVar
                    max_var = ctk.StringVar(value=str(rule.get("max", "")))
                    max_entry = ctk.CTkEntry(row_frame, width=120, height=30, justify="center", textvariable=max_var)
                    max_entry.pack(side="left", padx=5)

                    # Adicionar trace listener para reatividade
                    trace_id = max_var.trace_add("write", recalculate_chain)

                    # Col 3: Entry "Preço" com StringVar
                    price_var = ctk.StringVar(value=str(rule.get("price", "")))
                    price_entry = ctk.CTkEntry(
                        row_frame, width=120, height=30, justify="center", textvariable=price_var
                    )
                    price_entry.pack(side="left", padx=5)

                    # Col 4: Botão Remover
                    remove_btn = ctk.CTkButton(
                        row_frame,
                        text="Remover",
                        command=lambda idx=index: remove_rule(idx),
                        width=100,
                        height=30,
                        fg_color=["#F44336", "#F44336"],
                        hover_color=["#d32f2f", "#d32f2f"],
                    )
                    remove_btn.pack(side="left", padx=5)

                    # Guardar referências na lista
                    transport_rows.append(
                        {
                            "frame": row_frame,
                            "min_label": min_label,
                            "max_var": max_var,
                            "price_var": price_var,
                            "trace_id": trace_id,
                            "rule_index": index,
                        }
                    )

                # Trigger inicial para calcular labels "De"
                recalculate_chain()

            def remove_rule(index):
                """Remove uma regra e refresca a tabela"""
                if 0 <= index < len(current_rules):
                    current_rules.pop(index)
                    refresh_rules_display()

            def add_rule():
                """Adiciona uma nova regra no final da cadeia"""
                # Encontrar o último max weight das regras existentes
                last_max = 0.0
                if current_rules:
                    last_max = max(rule.get("max", 0.0) for rule in current_rules)
                elif transport_rows:
                    # Se não há regras mas há widgets, calcular do último max_var
                    try:
                        last_max_str = transport_rows[-1]["max_var"].get().strip().replace(",", ".")
                        if last_max_str:
                            last_max = float(last_max_str)
                    except:
                        pass

                # Adicionar nova regra (formato simples: apenas max e price)
                new_rule = {"max": last_max + 5.0, "price": 0.0}
                current_rules.append(new_rule)

                # Refresh toda a tabela (cria novos widgets e recalcula cadeia)
                refresh_rules_display()

            # Botão adicionar regra
            add_btn = ctk.CTkButton(
                main_scroll,
                text="Adicionar Intervalo",
                command=add_rule,
                width=200,
                height=35,
                fg_color=["#2196F3", "#2196F3"],
                hover_color=["#1976D2", "#1976D2"],
            )
            add_btn.pack(pady=10)

            # Carregar regras existentes
            refresh_rules_display()

            # Botões de ação
            buttons_frame = create_action_footer(dialog, padx=20, pady=(0, 18))

            def on_save():
                """Salva todas as configurações"""
                try:
                    # Validar taxas horárias
                    try:
                        new_labor_rate_1 = float(labor1_entry.get().strip().replace(",", "."))
                        if new_labor_rate_1 < 0:
                            raise ValueError("Taxa de mão de obra 1 deve ser positiva")
                    except ValueError:
                        messagebox.showerror("Erro", "Taxa de mão de obra 1 inválida!")
                        return

                    try:
                        new_labor_rate_2 = float(labor2_entry.get().strip().replace(",", "."))
                        if new_labor_rate_2 < 0:
                            raise ValueError("Taxa de mão de obra 2 deve ser positiva")
                    except ValueError:
                        messagebox.showerror("Erro", "Taxa de mão de obra 2 inválida!")
                        return

                    try:
                        new_placas_price = float(placas_entry.get().strip().replace(",", "."))
                        if new_placas_price < 0:
                            raise ValueError("Preço de placas deve ser positivo")
                    except ValueError:
                        messagebox.showerror("Erro", "Preço de placas inválido!")
                        return

                    try:
                        new_elec_rate = float(elec_entry.get().strip().replace(",", "."))
                        if new_elec_rate < 0:
                            raise ValueError("Taxa de eletricidade deve ser positiva")
                    except ValueError:
                        messagebox.showerror("Erro", "Taxa de eletricidade inválida!")
                        return

                    try:
                        new_test_rate = float(test_entry.get().strip().replace(",", "."))
                        if new_test_rate < 0:
                            raise ValueError("Taxa de teste/diagnóstico deve ser positiva")
                    except ValueError:
                        messagebox.showerror("Erro", "Taxa de teste/diagnóstico inválida!")
                        return

                    # Validar e coletar regras (formato simples: apenas max e price)
                    validated_rules = []
                    previous_max = 0.0

                    for row in transport_rows:
                        try:
                            max_weight = float(row["max_var"].get().strip().replace(",", "."))
                            price = float(row["price_var"].get().strip().replace(",", "."))

                            # Validações
                            if max_weight <= previous_max:
                                messagebox.showerror(
                                    "Erro",
                                    f"O peso máximo ({max_weight:.2f} kg) deve ser maior que o peso máximo anterior ({previous_max:.2f} kg)!\n\n"
                                    "Os intervalos devem estar em ordem crescente.",
                                )
                                return

                            if price < 0:
                                messagebox.showerror("Erro", "O preço não pode ser negativo!")
                                return

                            validated_rules.append({"max": max_weight, "price": price})
                            previous_max = max_weight

                        except ValueError:
                            messagebox.showerror(
                                "Erro", "Por favor, insira valores numéricos válidos em todos os campos!"
                            )
                            return

                    # Ordenar por max (garantir ordem)
                    validated_rules.sort(key=lambda x: x["max"])

                    # Salvar tudo
                    success1 = self.app.db_manager.set_setting("labor_rate_1", str(new_labor_rate_1))
                    success2 = self.app.db_manager.set_setting("labor_rate_2", str(new_labor_rate_2))
                    success3 = self.app.db_manager.set_setting("placas_price", str(new_placas_price))
                    success4 = self.app.db_manager.set_setting("electricity_rate", str(new_elec_rate))
                    success5 = self.app.db_manager.set_setting("test_hourly_rate", str(new_test_rate))
                    success6 = self.app.db_manager.set_transport_rules(validated_rules)

                    if success1 and success2 and success3 and success4 and success5 and success6:
                        messagebox.showinfo("Operação Concluída", "Preços configurados com sucesso.")
                        self.load_rates()
                        # Atualizar label de taxa de teste se estiver visível
                        if hasattr(self, "test_rate_info_label"):
                            self.update_test_rate_label()
                        self.update_total()
                        dialog.destroy()
                    else:
                        messagebox.showerror("Erro", "Erro ao guardar configurações!")
                except Exception as e:
                    messagebox.showerror("Erro", f"Erro ao guardar:\n\n{str(e)}")

            def on_cancel():
                dialog.destroy()

            save_btn = create_action_button(
                buttons_frame,
                text="Guardar",
                command=on_save,
                role="success",
                width=150,
            )

            cancel_btn = create_action_button(
                buttons_frame,
                text="Cancelar",
                command=on_cancel,
                role="secondary",
                width=150,
            )
            apply_modern_style(dialog)

            # Centralizar diálogo
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao abrir configurações:\n\n{str(e)}")
