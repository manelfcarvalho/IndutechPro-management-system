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
from ui.panel import Dialog
from ui.utils import run_db_operation


class ServiceDialogs:
    def open_quick_stock_entry(self, component: dict):
        """Permite adicionar stock a um componente sem sair da folha de obra."""
        if component.get("id") is None:
            messagebox.showerror("Erro", "Componente invalido. Verifique os dados do stock.")
            return

        dialog = Dialog(self.app.root)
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

        saving = False

        def cancel():
            if not saving:
                dialog.destroy()

        dialog.protocol("WM_DELETE_WINDOW", cancel)

        def save_stock():
            nonlocal saving
            if saving:
                return
            try:
                qty_to_add = int(qty_entry.get().strip())
                if qty_to_add <= 0:
                    messagebox.showwarning("Atenção", "A quantidade deve ser maior que zero.")
                    return
            except ValueError:
                messagebox.showerror("Erro", "Por favor, insira uma quantidade valida.")
                return

            saving = True
            for widget in (save_button, cancel_button, qty_entry):
                widget.configure(state="disabled")

            def db_operation():
                return self.app.db_manager.add_stock_quantity(component["id"], qty_to_add)

            def callback(new_qty, error):
                nonlocal saving
                if not dialog.winfo_exists():
                    return
                if error or new_qty is None:
                    saving = False
                    for widget in (save_button, cancel_button, qty_entry):
                        widget.configure(state="normal")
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

        save_button = create_action_button(buttons_frame, "Guardar", save_stock, role="success", width=120)
        cancel_button = create_action_button(buttons_frame, "Cancelar", cancel, role="secondary", width=110)
        apply_modern_style(dialog)
        dialog.bind("<Return>", lambda _event: save_stock())

        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
        qty_entry.focus_set()

    def open_cost_settings(self):
        from ui.settings import show_settings
        show_settings(self.app,"Tarifas",self)
