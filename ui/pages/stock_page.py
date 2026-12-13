"""
Página de Gestão de Stock
Permite adicionar, visualizar, pesquisar e editar componentes
"""

import os
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ui.listing import Listing
from ui.theme import (
    apply_modern_style,
    create_action_button,
    create_action_footer,
    create_list_item,
)
from ui.utils import run_db_operation


class StockPage(Listing):
    section="stock"

    def open_component_dialog(self, component_id=None):
        from ui.stock_editor import open_editor

        open_editor(self, component_id)

    def open_margin_settings(self):
        """Abre diálogo para configurar margem padrão"""
        # Criar janela de diálogo
        dialog = ctk.CTkToplevel(self)
        dialog.title("Configurar Margem Padrão")
        dialog.geometry("460x260")
        dialog.configure(fg_color="#151617")
        dialog.transient(self)  # Tornar modal
        dialog.grab_set()  # Capturar eventos
        
        # Centralizar
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (460 // 2)
        y = (dialog.winfo_screenheight() // 2) - (260 // 2)
        dialog.geometry(f"460x260+{x}+{y}")
        
        # Container principal
        main_frame = ctk.CTkFrame(
            dialog,
            fg_color="#202124",
            corner_radius=8,
            border_width=1,
            border_color="#35363a",
        )
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Título
        title_label = ctk.CTkLabel(
            main_frame,
            text="Margem de Lucro Padrão",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#f5f5f5",
        )
        title_label.pack(anchor="w", padx=18, pady=(18, 6))
        
        # Descrição
        desc_label = ctk.CTkLabel(
            main_frame,
            text="Qual a margem de lucro padrão (%)?",
            font=ctk.CTkFont(size=13),
            text_color="#b8b8b8",
        )
        desc_label.pack(anchor="w", padx=18, pady=(0, 14))
        
        # Campo de entrada
        entry_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        entry_frame.pack(fill="x", padx=18, pady=(0, 18))
        
        margin_entry = ctk.CTkEntry(
            entry_frame,
            font=ctk.CTkFont(size=16),
            height=36,
            width=180
        )
        margin_entry.pack(anchor="w")
        
        # Carregar valor atual
        try:
            current_margin = self.app.db_manager.get_setting("default_margin", "30")
            margin_entry.insert(0, current_margin)
        except:
            margin_entry.insert(0, "30")
        
        # Botões
        buttons_frame = create_action_footer(main_frame)
        
        def save_margin():
            try:
                margin_value = margin_entry.get().strip().replace(",", ".")
                margin_float = float(margin_value)
                
                if margin_float < 0:
                    messagebox.showwarning("Atenção", "A margem deve ser positiva.")
                    return
                
                # Guardar na base de dados
                success = self.app.db_manager.set_setting("default_margin", margin_value)
                
                if success:
                    # Atualizar todos os preços de venda em massa com a nova margem
                    def db_operation():
                        return self.app.db_manager.update_all_sale_prices(margin_float)
                    
                    def callback(result, error):
                        if error:
                            messagebox.showerror("Erro", f"Erro ao atualizar preços: {str(error)}")
                        elif result:
                            # Atualizar a tabela na UI para mostrar os novos preços
                            self.refresh_data(force=True)
                            messagebox.showinfo(
                                "Operação Concluída",
                                f"Margem padrão definida para {margin_value}%.\n\nPreços de todo o stock atualizados com a nova margem!"
                            )
                            dialog.destroy()
                        else:
                            messagebox.showerror("Erro", "Erro ao atualizar preços de venda!")
                    
                    run_db_operation(self.app.root, db_operation, callback)
                else:
                    messagebox.showerror("Erro", "Erro ao guardar configuração!")
            except ValueError:
                messagebox.showerror("Erro", "Por favor, insira um valor numérico válido!")
            except Exception as e:
                messagebox.showerror("Erro", f"Erro: {str(e)}")
        
        save_button = create_action_button(
            buttons_frame,
            text="Guardar",
            command=save_margin,
            role="success",
            width=120,
        )
        
        cancel_button = create_action_button(
            buttons_frame,
            text="Cancelar",
            command=dialog.destroy,
            role="secondary",
            width=120,
        )
        apply_modern_style(dialog)
        
        # Focar no campo de entrada
        margin_entry.focus_set()
        
        # Permitir Enter para guardar
        margin_entry.bind("<Return>", lambda e: save_margin())
    
    def edit_component(self, component_id):
        self.open_component_dialog(component_id)

    open_component_details = edit_component

    def delete_component(self, component_id: int):
        """Remove um componente com confirmação segura"""
        # Primeiro obter informações do componente para mostrar no diálogo
        def get_component():
            return self.app.db_manager.get_component_by_id(component_id)
        
        def confirm_and_delete(component, error):
            if error:
                messagebox.showerror("Erro", f"Erro ao carregar componente: {str(error)}")
                return
            
            if not component:
                messagebox.showerror("Erro", "Componente não encontrado!")
                return
            
            # Mostrar diálogo de confirmação com nome do componente
            component_name = component.get("name", "desconhecido")
            confirm_message = (
                f"Tem a certeza que pretende eliminar o componente '{component_name}'?\n\n"
                f"Esta ação é irreversível."
            )
            
            if messagebox.askyesno("Confirmar Eliminação", confirm_message):
                # Proceder com eliminação
                def db_operation():
                    return self.app.db_manager.delete_component(component_id)
                
                def callback(result, error):
                    if error:
                        messagebox.showerror("Erro", f"Erro ao remover componente: {str(error)}")
                    elif result:
                        messagebox.showinfo("Operação Concluída", "Componente removido com sucesso.")
                        self.refresh_data()
                    else:
                        messagebox.showerror("Erro", "Erro ao remover componente!")
                
                run_db_operation(self.app.root, db_operation, callback)
        
        run_db_operation(self.app.root, get_component, confirm_and_delete)
    
    def open_fast_restock_dialog(self, initial=None):
        """
        Abre diálogo para entrada rápida de stock.
        Fluxo: Pesquisar/Scan -> Selecionar -> Inserir quantidade -> Guardar.
        """
        try:
            # Criar janela de diálogo
            dialog = ctk.CTkToplevel(self)
            dialog.title("Entrada de Stock")
            dialog.geometry("640x660")
            dialog.minsize(560, 560)
            dialog.configure(fg_color="#151617")
            dialog.resizable(True, True)
            dialog.transient(self)
            
            # Centralizar
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (640 // 2)
            y = (dialog.winfo_screenheight() // 2) - (660 // 2)
            dialog.geometry(f"640x660+{x}+{y}")
            
            # Container principal
            main_frame = ctk.CTkFrame(
                dialog,
                fg_color="#202124",
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            main_frame.pack(fill="both", expand=True, padx=20, pady=20)
            
            # Título
            title_label = ctk.CTkLabel(
                main_frame,
                text="Entrada de Stock",
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color="#f5f5f5",
                anchor="w",
            )
            title_label.pack(fill="x", padx=16, pady=(16, 2))

            subtitle_label = ctk.CTkLabel(
                main_frame,
                text="Pesquisar componente, selecionar e atualizar quantidade.",
                font=ctk.CTkFont(size=12),
                text_color="#b8b8b8",
                anchor="w",
            )
            subtitle_label.pack(fill="x", padx=16, pady=(0, 12))
            
            # Barra de pesquisa (topo)
            search_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
            search_frame.pack(fill="x", padx=16, pady=(0, 10))
            
            search_label = ctk.CTkLabel(
                search_frame,
                text="Pesquisar",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#b8b8b8",
            )
            search_label.pack(side="left", padx=(0, 10))
            
            search_entry = ctk.CTkEntry(
                search_frame,
                placeholder_text="Digite o código ou nome...",
                font=ctk.CTkFont(size=14),
                height=35
            )
            search_entry.pack(side="left", fill="x", expand=True)
            search_entry.focus_set()
            
            # Área de resultados (scrollable) - começa vazia
            results_label = ctk.CTkLabel(
                main_frame,
                text="Resultados:",
                font=ctk.CTkFont(size=12),
                anchor="w"
            )
            results_label.pack(fill="x", padx=16, pady=(10, 5))
            
            results_scrollable = ctk.CTkScrollableFrame(
                main_frame,
                fg_color="#151617",
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            results_scrollable.pack(fill="both", expand=True, padx=16, pady=(0, 10))

            # Frame oculto para seleção + quantidade (mostrado após seleção)
            quantity_frame = ctk.CTkFrame(
                main_frame,
                fg_color="#151617",
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            quantity_frame.pack(fill="x", padx=16, pady=(5, 0))
            quantity_frame.pack_forget()
            
            selected_info_label = ctk.CTkLabel(
                quantity_frame,
                text="",
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color="#f5f5f5",
                anchor="w"
            )
            selected_info_label.pack(fill="x", padx=14, pady=(12, 8))

            qty_row = ctk.CTkFrame(quantity_frame, fg_color="transparent")
            qty_row.pack(fill="x", padx=14, pady=(0, 12))
            qty_row.grid_columnconfigure(1, weight=1)
            
            qty_label = ctk.CTkLabel(
                qty_row,
                text="Quantidade a Adicionar:",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#b8b8b8",
            )
            qty_label.grid(row=0, column=0, sticky="w", padx=(0, 10))
            
            qty_entry = ctk.CTkEntry(
                qty_row,
                font=ctk.CTkFont(size=14),
                height=35,
                width=120,
            )
            qty_entry.grid(row=0, column=1, sticky="w")

            units_label = ctk.CTkLabel(
                qty_row,
                text="unidades",
                font=ctk.CTkFont(size=12),
                text_color="#b8b8b8",
            )
            units_label.grid(row=0, column=2, sticky="w", padx=(10, 0))

            # Estado do componente selecionado
            selected_component = {"id": None, "code": "", "name": "", "qty": 0}

            def save_quantity():
                try:
                    qty_str = qty_entry.get().strip()
                    if not qty_str:
                        messagebox.showwarning("Atenção", "Por favor, insira uma quantidade!")
                        return
                    
                    quantity_to_add = int(qty_str)
                    if quantity_to_add == 0:
                        messagebox.showwarning("Atenção", "A quantidade deve ser diferente de zero!")
                        return
                    
                    if selected_component["id"] is None:
                        messagebox.showwarning("Atenção", "Nenhum componente selecionado!")
                        return
                    
                    if selected_component["qty"] + quantity_to_add < 0:
                        messagebox.showwarning(
                            "Atenção",
                            f"Stock insuficiente. Stock atual: {selected_component['qty']}"
                        )
                        return
                    
                    component_id = selected_component["id"]
                    
                    def db_operation():
                        return self.app.db_manager.add_stock_quantity(component_id, quantity_to_add)
                    
                    def callback(new_qty, error):
                        if error:
                            messagebox.showerror("Erro", f"Erro ao adicionar stock: {str(error)}")
                        elif new_qty is not None:
                            messagebox.showinfo(
                                "Stock Atualizado",
                                f"Stock atualizado com sucesso!\n\nNovo total: {new_qty}"
                            )
                            dialog.destroy()
                            self.refresh_data(force=True)
                        else:
                            messagebox.showerror("Erro", "Erro ao adicionar stock!")
                    
                    run_db_operation(self.app.root, db_operation, callback)
                    
                except ValueError:
                    messagebox.showerror("Erro", "Por favor, insira um número válido!")
                except Exception as e:
                    messagebox.showerror("Erro", f"Erro inesperado: {str(e)}")
            
            buttons_frame = create_action_footer(main_frame, padx=16, pady=(8, 16))

            save_button = create_action_button(
                buttons_frame,
                text="Guardar",
                command=save_quantity,
                role="success",
                width=120,
            )
            
            cancel_button = create_action_button(
                buttons_frame,
                text="Cancelar",
                command=dialog.destroy,
                role="secondary",
                width=120,
            )

            # Permitir Enter para guardar rapidamente
            dialog.bind("<Return>", lambda e: save_quantity())

            # Renderização de resultados
            def render_results(components):
                for widget in results_scrollable.winfo_children():
                    widget.destroy()

                if not components:
                    no_data_label = ctk.CTkLabel(
                        results_scrollable,
                        text="Nenhum componente encontrado",
                        font=ctk.CTkFont(size=14),
                        text_color=["#666666", "#999999"]
                    )
                    no_data_label.pack(pady=20)
                    return

                for comp in components:
                    comp_id = comp.get("id")
                    code = comp.get("code", "")
                    name = comp.get("name", "")
                    qty = comp.get("qty", 0)

                    def on_select(local_comp=comp):
                        selected_component["id"] = local_comp.get("id")
                        selected_component["code"] = local_comp.get("code", "")
                        selected_component["name"] = local_comp.get("name", "")
                        selected_component["qty"] = local_comp.get("qty", 0)

                        for widget in results_scrollable.winfo_children():
                            widget.destroy()

                        info_text = f"[{selected_component['code']}] {selected_component['name']} (Stock Atual: {selected_component['qty']})"
                        selected_info_label.configure(text=info_text)
                        quantity_frame.pack(fill="x", padx=16, pady=(5, 0))
                        qty_entry.delete(0, "end")
                        qty_entry.focus_set()

                    create_list_item(
                        results_scrollable,
                        title=f"[{code}] {name}",
                        subtitle=f"Stock atual: {qty}",
                        command=lambda lc=comp: on_select(lc),
                        action_text="Selecionar",
                        action_command=lambda lc=comp: on_select(lc),
                        action_role="success",
                        action_width=100,
                    )

            def perform_search(term: str, limit: int = 5, auto_select_on_exact_code: bool = False):
                term = term.strip()
                if not term:
                    for widget in results_scrollable.winfo_children():
                        widget.destroy()
                    quantity_frame.pack_forget()
                    selected_component["id"] = None
                    return

                def db_operation():
                    return self.app.db_manager.search_stock_smart(term, limit=limit)

                def callback(components, error):
                    if error:
                        messagebox.showerror("Erro", f"Erro ao pesquisar componentes: {str(error)}")
                        return

                    if auto_select_on_exact_code and components:
                        term_lower = term.lower().strip()
                        exact_matches = [
                            c for c in components
                            if str(c.get("code", "")).lower().strip() == term_lower
                        ]
                        if len(exact_matches) == 1:
                            comp = exact_matches[0]
                            selected_component["id"] = comp.get("id")
                            selected_component["code"] = comp.get("code", "")
                            selected_component["name"] = comp.get("name", "")
                            selected_component["qty"] = comp.get("qty", 0)

                            for widget in results_scrollable.winfo_children():
                                widget.destroy()

                            info_text = f"[{selected_component['code']}] {selected_component['name']} (Stock Atual: {selected_component['qty']})"
                            selected_info_label.configure(text=info_text)
                            quantity_frame.pack(fill="x", padx=16, pady=(5, 0))
                            qty_entry.delete(0, "end")
                            qty_entry.focus_set()
                            return

                    # Caso geral: renderizar top N resultados
                    render_results(components)

                run_db_operation(self.app.root, db_operation, callback)

            # Debounce interno para pesquisa
            SEARCH_DELAY = 300
            search_timer = {"id": None}

            def on_search_key_release(event=None):
                try:
                    if search_timer["id"] is not None:
                        dialog.after_cancel(search_timer["id"])
                    term = search_entry.get()
                    search_timer["id"] = dialog.after(
                        SEARCH_DELAY,
                        lambda: perform_search(term, limit=5, auto_select_on_exact_code=False)
                    )
                except Exception:
                    pass

            def on_search_return(event=None):
                term = search_entry.get()
                perform_search(term, limit=10, auto_select_on_exact_code=True)

            search_entry.bind("<KeyRelease>", on_search_key_release)
            search_entry.bind("<Return>", on_search_return)
            if initial:
                search_entry.insert(0,initial["code"])
                on_search_return()

            # Botão fechar
            apply_modern_style(dialog)

        except Exception as e:
            print(f"CRITICAL ERROR: Erro ao abrir Entrada de Stock: {e}")
            messagebox.showerror("Erro", f"Erro inesperado ao abrir Entrada de Stock:\n\n{e}")
    
    def import_from_excel(self):
        """Importa componentes de um ficheiro Excel (folha 'Stock' do Master Excel, se existir)"""
        try:
            # Solicitar ficheiro para importar
            filename = filedialog.askopenfilename(
                filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
                title="Importar Stock do Excel"
            )
            
            if not filename:
                return  # Utilizador cancelou
            
            if not os.path.exists(filename):
                messagebox.showerror("Erro", "Ficheiro não encontrado!")
                return
            
            # Executar importação usando método do DB (smart sheet detection)
            def db_operation():
                return self.app.db_manager.import_stock_from_excel(filename)
            
            def callback(result, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao importar stock:\n\n{str(error)}")
                    return
                
                imported = result.get("imported", 0)
                updated = result.get("updated", 0)
                message = "Importação concluída.\n\n"
                message += f"{imported} novos componentes.\n{updated} componentes atualizados."
                messagebox.showinfo("Operação Concluída", message)
                self.refresh_data(force=True)
            
            run_db_operation(self.app.root, db_operation, callback)
        
        except Exception as e:
            messagebox.showerror("Erro", f"Erro inesperado: {str(e)}")
