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
from ui.panel import Dialog, Scroll
from ui.utils import run_db_operation


class StockPage(Listing):
    section="stock"

    def open_component_dialog(self, component_id=None):
        from ui.stock_editor import open_editor

        open_editor(self, component_id)

    def open_margin_settings(self):
        from ui.stock_editor import margin_settings

        margin_settings(self)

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
            dialog = Dialog(self)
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
            
            results_scrollable = Scroll(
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

            selected = None
            selected_term = None
            generation = 0
            timer = None

            def save_quantity():
                if dialog.saving_record:
                    return
                if selected is None or selected_term != search_entry.get().strip():
                    messagebox.showwarning("Stock", "Selecione o componente antes de guardar.", parent=dialog)
                    return
                try:
                    amount = int(qty_entry.get().strip())
                except ValueError:
                    amount = 0
                if not amount:
                    messagebox.showwarning("Stock", "Indique uma quantidade inteira diferente de zero.", parent=dialog)
                    return
                if selected["qty"] + amount < 0:
                    messagebox.showwarning("Stock", f"Stock insuficiente. Stock atual: {selected['qty']}", parent=dialog)
                    return
                component_id = selected["id"]

                def callback(new_qty, error):
                    if error or new_qty is None:
                        dialog.set_saving(False)
                        messagebox.showerror("Stock", str(error or "Não foi possível atualizar o stock."), parent=dialog)
                        return
                    messagebox.showinfo("Stock atualizado", f"Novo total: {new_qty}", parent=dialog)
                    dialog.destroy()
                    self.refresh_data(force=True)

                dialog.set_saving(True)
                run_db_operation(
                    self.app.root, lambda: self.app.db_manager.add_stock_quantity(component_id, amount), callback
                )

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
                command=dialog.cancel_record,
                role="secondary",
                width=120,
            )

            dialog.guard_save(save_button, cancel_button, search_entry, qty_entry)
            qty_entry.bind("<Return>", lambda event: save_quantity())

            def clear_results():
                for widget in results_scrollable.winfo_children():
                    widget.destroy()

            def select(comp, term):
                nonlocal selected, selected_term
                if dialog.saving_record or term != search_entry.get().strip():
                    return
                selected, selected_term = comp, term
                clear_results()
                selected_info_label.configure(text=f"[{comp['code']}] {comp['name']} (Stock atual: {comp['qty']})")
                quantity_frame.pack(fill="x", padx=16, pady=(5, 0))
                qty_entry.delete(0, "end")
                qty_entry.focus_set()

            def search(event=None, exact=False):
                nonlocal generation, timer, selected
                if dialog.saving_record or (event and event.keysym == "Return" and not exact):
                    return
                if timer is not None:
                    dialog.after_cancel(timer)
                    timer = None
                generation += 1
                request = generation
                term = search_entry.get().strip()
                selected = None
                quantity_frame.pack_forget()
                clear_results()
                if not term:
                    return

                def display(components, error):
                    if not dialog.winfo_exists() or request != generation or term != search_entry.get().strip():
                        return
                    if error:
                        messagebox.showerror("Stock", str(error), parent=dialog)
                        return
                    if exact:
                        matches = [c for c in components if c["code"].strip().casefold() == term.casefold()]
                        if len(matches) == 1:
                            select(matches[0], term)
                            return
                    if not components:
                        ctk.CTkLabel(results_scrollable, text="Nenhum componente encontrado").pack(pady=20)
                    for comp in components:
                        def choose(item=comp):
                            select(item, term)

                        create_list_item(
                            results_scrollable,
                            title=f"[{comp['code']}] {comp['name']}",
                            subtitle=f"Stock atual: {comp['qty']}",
                            command=choose,
                            action_text="Selecionar",
                            action_command=choose,
                            action_role="success",
                            action_width=100,
                        )

                def run():
                    nonlocal timer
                    timer = None
                    run_db_operation(
                        self.app.root,
                        lambda: self.app.db_manager.search_stock_smart(term, limit=10 if exact else 5),
                        display,
                    )

                if exact:
                    run()
                else:
                    timer = dialog.after(300, run)

            def stop_search(event):
                if event.widget is dialog and timer is not None:
                    dialog.after_cancel(timer)

            dialog.bind("<Destroy>", stop_search, add="+")
            search_entry.bind("<KeyRelease>", search)
            search_entry.bind("<Return>", lambda event: search(event, exact=True))
            if initial:
                search_entry.insert(0, initial["code"])
                search(exact=True)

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
