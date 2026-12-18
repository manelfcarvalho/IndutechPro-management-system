"""
Página de Gestão de Clientes (CRM)
Permite visualizar, adicionar, editar e remover clientes
"""

from tkinter import messagebox
from typing import Optional

import customtkinter as ctk

from ui.listing import Listing
from ui.theme import (
    apply_modern_style,
    create_action_button,
    create_action_footer,
)
from ui.panel import Dialog
from ui.utils import run_db_operation


class ClientListPage(Listing):
    section="client_list"

    def open_client_dialog(self, client: Optional[dict] = None):
        """Abre diálogo para adicionar/editar cliente"""
        is_edit = client is not None
        client_id = client.get("id") if client else None

        # Criar janela de diálogo
        dialog = Dialog(self.app.root)
        dialog.title("Editar Cliente" if is_edit else "Novo Cliente")
        dialog.geometry("500x500")
        dialog.minsize(400, 450)
        dialog.configure(fg_color="#151617")
        dialog.transient(self.app.root)
        dialog.grab_set()

        # Frame principal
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
            text="Editar Cliente" if is_edit else "Novo Cliente",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#f5f5f5",
        )
        title_label.pack(anchor="w", padx=18, pady=(18, 18))

        # Campos
        name_label = ctk.CTkLabel(main_frame, text="Nome *", font=ctk.CTkFont(size=12, weight="bold"), text_color="#b8b8b8")
        name_label.pack(anchor="w", padx=18, pady=(0, 5))
        name_entry = ctk.CTkEntry(main_frame, font=ctk.CTkFont(size=14), height=34)
        name_entry.pack(fill="x", padx=18, pady=(0, 12))
        if client:
            name_entry.insert(0, client.get("name", ""))

        phone_label = ctk.CTkLabel(main_frame, text="Telemóvel *", font=ctk.CTkFont(size=14))
        phone_label.configure(text="Telemovel *", font=ctk.CTkFont(size=12, weight="bold"), text_color="#b8b8b8")
        phone_label.pack(anchor="w", padx=18, pady=(0, 5))
        phone_entry = ctk.CTkEntry(main_frame, font=ctk.CTkFont(size=14), height=34)
        phone_entry.pack(fill="x", padx=18, pady=(0, 12))
        if client:
            phone_entry.insert(0, client.get("phone", ""))

        nif_label = ctk.CTkLabel(main_frame, text="NIF", font=ctk.CTkFont(size=12, weight="bold"), text_color="#b8b8b8")
        nif_label.pack(anchor="w", padx=18, pady=(0, 5))
        nif_entry = ctk.CTkEntry(main_frame, font=ctk.CTkFont(size=14), height=34)
        nif_entry.pack(fill="x", padx=18, pady=(0, 12))
        if client:
            nif_entry.insert(0, client.get("nif", "") or "")

        address_label = ctk.CTkLabel(main_frame, text="Morada", font=ctk.CTkFont(size=12, weight="bold"), text_color="#b8b8b8")
        address_label.pack(anchor="w", padx=18, pady=(0, 5))
        address_entry = ctk.CTkEntry(main_frame, font=ctk.CTkFont(size=14), height=34)
        address_entry.pack(fill="x", padx=18, pady=(0, 18))
        if client:
            address_entry.insert(0, client.get("address", "") or "")

        # Botões
        buttons_frame = create_action_footer(main_frame)

        def on_save():
            if dialog.saving_record:
                return
            name = name_entry.get().strip()
            phone = phone_entry.get().strip()
            nif = nif_entry.get().strip()
            address = address_entry.get().strip()

            if not name:
                messagebox.showerror("Erro", "Por favor, insira o nome do cliente!")
                return

            if not phone:
                messagebox.showerror("Erro", "Por favor, insira o telemóvel do cliente!")
                return

            def db_operation():
                return self._save_client_record(client_id, name, phone, nif, address)

            def callback(client_id, error):
                if error:
                    dialog.set_saving(False)
                    messagebox.showerror("Erro", f"Erro ao guardar cliente: {str(error)}")
                    return

                messagebox.showinfo("Operação Concluída", "Cliente guardado com sucesso.")
                dialog.destroy()
                self.refresh_data()

            dialog.set_saving(True)
            run_db_operation(self.app.root, db_operation, callback)

        save_button = create_action_button(
            buttons_frame,
            text="Guardar",
            command=on_save,
            role="success",
            width=130,
        )

        cancel_button = create_action_button(
            buttons_frame,
            text="Cancelar",
            command=dialog.cancel_record,
            role="secondary",
            width=120,
        )
        dialog.guard_save(save_button, cancel_button, name_entry, phone_entry, nif_entry, address_entry)
        apply_modern_style(dialog)

        # Centralizar diálogo
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")

    def _save_client_record(self, client_id: Optional[int], name: str, phone: str, nif: str, address: str) -> int:
        """Cria ou atualiza cliente mantendo a edicao presa ao ID original."""
        if client_id:
            return self.app.db_manager.update_client(client_id, name, phone, nif, address)
        return self.app.db_manager.add_client(name, phone, nif, address)

    def delete_client(self, client: dict):
        """Remove um cliente após confirmação"""
        client_name = client.get("name", "desconhecido")
        confirm_message = (
            f"Tem a certeza que deseja apagar o cliente '{client_name}'?\n\n"
            f"Esta ação é irreversível."
        )

        if not messagebox.askyesno("Confirmar Eliminação", confirm_message):
            return

        def db_operation():
            return self.app.db_manager.delete_client(client.get("id"))

        def callback(success, error):
            if error:
                if isinstance(error, ValueError):
                    messagebox.showwarning("Cliente com historico", str(error))
                else:
                    messagebox.showerror("Erro", f"Erro ao apagar cliente: {str(error)}")
                return

            if success:
                messagebox.showinfo("Operação Concluída", "Cliente eliminado com sucesso.")
                self.refresh_data()
            else:
                messagebox.showerror("Erro", "Erro ao apagar cliente!")

        run_db_operation(self.app.root, db_operation, callback)

    def import_from_excel(self):
        """Importa clientes de um ficheiro Excel (folha 'Clientes' do Master Excel, se existir)"""
        try:
            import os
            from tkinter import filedialog

            # Solicitar ficheiro para importar
            filename = filedialog.askopenfilename(
                filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
                title="Importar Clientes do Excel"
            )

            if not filename:
                return  # Utilizador cancelou

            if not os.path.exists(filename):
                messagebox.showerror("Erro", "Ficheiro não encontrado!")
                return

            # Executar importação usando método do DB (smart sheet detection)
            def db_operation():
                return self.app.db_manager.import_clients_from_excel(filename)

            def callback(result, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao importar clientes:\n\n{str(error)}")
                    return

                imported = result.get("imported", 0)
                updated = result.get("updated", 0)
                message = "Importação concluída.\n\n"
                message += f"{imported} novos clientes.\n{updated} clientes atualizados."
                messagebox.showinfo("Operação Concluída", message)
                self.refresh_data()

            run_db_operation(self.app.root, db_operation, callback)

        except Exception as e:
            messagebox.showerror("Erro", f"Erro inesperado: {str(e)}")
