"""
Controlador Principal da Aplicação Indutechpro
Gerencia a janela principal e navegação entre páginas
"""

import customtkinter as ctk
from tkinter import messagebox
import sys
from PIL import Image
import os
from database.db_manager import DatabaseManager
from ui.utils import resource_path
from ui.pages.home_page import HomePage
from ui.pages.stock_page import StockPage
from ui.pages.service_page import ServicePage
from ui.pages.clients_page import ClientsPage
from ui.pages.client_list_page import ClientListPage
from ui.theme import apply_modern_style


class IndutechproApp:
    """Classe principal da aplicação"""
    
    def __init__(self):
        """Inicializa a aplicação"""
        # Configurar tema CustomTkinter
        ctk.set_appearance_mode("dark")  # Modo escuro
        ctk.set_default_color_theme("blue")  # Tema base azul
        
        # Cores personalizadas para Indutechpro (Laranja e Azul Escuro)
        # Sobrescrever cores padrão
        ctk.set_widget_scaling(1.0)
        
        # Criar janela principal
        self.root = ctk.CTk()
        self.root.title("Indutechpro - Sistema de Gestão")
        self.root.geometry("1150x760")
        self.root.minsize(860, 560)
        
        # Mac-specific optimizations: Prevent aggressive redraws on focus
        try:
            # Disable automatic updates on focus events
            self.root.update_idletasks()
            # Prevent window from redrawing aggressively on focus gain (Mac)
            # This reduces lag when Alt+Tab'ing back into the app
            self.root.configure(highlightthickness=0)
        except:
            pass
        
        # Fechar conexão ao sair
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # Track current page to prevent unnecessary refreshes
        self.current_page_name = None
        self._prevent_focus_refresh = True  # Prevent refresh on focus events
        self.nav_buttons = {}
        
        # Bind focus events but prevent automatic refresh
        self.root.bind("<FocusIn>", self._on_focus_in)
        self.root.bind("<Map>", self._on_map)
        
        # Container para páginas (criar primeiro para splash overlay)
        self.root.configure(fg_color="#151617")
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, weight=0)
        self.root.grid_columnconfigure(1, weight=1)

        self.sidebar = self._create_sidebar()
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        self.container = ctk.CTkFrame(self.root, fg_color="#151617", corner_radius=0)
        self.container.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
        
        # Criar splash screen como Frame overlay
        self.splash_frame = self._create_splash_overlay()
        
        # Dicionário para armazenar páginas
        self.pages = {}
        
        # Inicializar em background thread
        self.root.after(30, self._finish_init)

    def _create_sidebar(self):
        """Cria a navegacao lateral persistente."""
        sidebar = ctk.CTkFrame(
            self.root,
            width=236,
            fg_color="#0b0e11",
            corner_radius=0,
        )
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(8, weight=1)

        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.grid(row=0, column=0, sticky="ew", padx=18, pady=(26, 24))
        brand_frame.grid_columnconfigure(0, weight=1)

        logo_path = resource_path("assets/logo.png")
        logo_label = None
        try:
            if os.path.exists(logo_path):
                pil_image = Image.open(logo_path)
                original_w, original_h = pil_image.size
                ratio = min(176 / original_w, 44 / original_h)
                logo_image = ctk.CTkImage(
                    light_image=pil_image,
                    dark_image=pil_image,
                    size=(int(original_w * ratio), int(original_h * ratio)),
                )
                logo_label = ctk.CTkLabel(brand_frame, image=logo_image, text="")
        except Exception:
            logo_label = None

        if logo_label is None:
            logo_label = ctk.CTkLabel(
                brand_frame,
                text="INDUTECHPRO",
                font=ctk.CTkFont(size=17, weight="bold"),
                text_color="#FF5722",
                anchor="w",
            )
        logo_label.grid(row=0, column=0, sticky="w")

        nav_items = [
            ("home", "Dashboard"),
            ("service", "Nova reparação"),
            ("stock", "Stock"),
            ("client_list", "Clientes"),
            ("clients", "Histórico"),
        ]
        for index, (page_name, label) in enumerate(nav_items, start=1):
            self._add_nav_button(sidebar, page_name, label, row=index)

        from updater import VERSION, check
        ctk.CTkButton(sidebar, text="Procurar atualizações", command=lambda: check(self) if not getattr(self, "testing", False) else messagebox.showinfo("Demonstração", "Atualizações desativadas")).grid(
            row=9, column=0, padx=16, sticky="ew")
        footer = ctk.CTkLabel(
            sidebar,
            text=f"Indutechpro  ·  {VERSION}",
            font=ctk.CTkFont(size=11),
            text_color="#5f646c",
            anchor="w",
        )
        footer.grid(row=10, column=0, sticky="ew", padx=20, pady=(8, 18))

        return sidebar

    def _add_nav_button(self, sidebar, page_name, label, row):
        button = ctk.CTkButton(
            sidebar,
            text=f"  {label}",
            command=lambda name=page_name: self.show_page(name),
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
            height=40,
            corner_radius=9,
            fg_color="transparent",
            hover_color="#171c22",
            text_color="#c9ced6",
            border_width=0,
            border_color="#FF5722",
        )
        button.grid(row=row, column=0, sticky="ew", padx=14, pady=4)
        self.nav_buttons[page_name] = button

    def _update_nav_state(self, active_page):
        for page_name, button in self.nav_buttons.items():
            is_active = page_name == active_page
            button.configure(
                fg_color="#151b21" if is_active else "transparent",
                hover_color="#202832" if is_active else "#171c22",
                text_color="#ffffff" if is_active else "#c9ced6",
                border_width=1 if is_active else 0,
            )
    
    def _create_splash_overlay(self):
        """Cria o splash screen como Frame overlay"""
        splash_frame = ctk.CTkFrame(
            self.root,
            fg_color=["#1a1a1a", "#1a1a1a"],
            corner_radius=0
        )
        splash_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        splash_frame.lift()
        
        # Container centralizado
        center_frame = ctk.CTkFrame(splash_frame, fg_color="transparent")
        center_frame.place(relx=0.5, rely=0.5, anchor="center")
        
        # Logo
        logo_path = resource_path("assets/logo.png")
        
        try:
            if os.path.exists(logo_path):
                pil_image = Image.open(logo_path)
                original_w, original_h = pil_image.size
                max_width, max_height = 300, 200
                ratio = min(max_width / original_w, max_height / original_h)
                new_width = int(original_w * ratio)
                new_height = int(original_h * ratio)
                
                logo_image = ctk.CTkImage(
                    light_image=pil_image,
                    dark_image=pil_image,
                    size=(new_width, new_height)
                )
                
                logo_label = ctk.CTkLabel(
                    center_frame,
                    image=logo_image,
                    text=""
                )
                logo_label.pack(pady=(20, 30))
            else:
                logo_label = ctk.CTkLabel(
                    center_frame,
                    text="INDUTECHPRO",
                    font=ctk.CTkFont(size=48, weight="bold"),
                    text_color=["#FF5722", "#FF5722"]
                )
                logo_label.pack(pady=(20, 30))
        except Exception:
            logo_label = ctk.CTkLabel(
                center_frame,
                text="INDUTECHPRO",
                font=ctk.CTkFont(size=48, weight="bold"),
                text_color=["#FF5722", "#FF5722"]
            )
            logo_label.pack(pady=(20, 30))
        
        # Texto de carregamento
        self.splash_label = ctk.CTkLabel(
            center_frame,
            text="A inicializar sistema...",
            font=ctk.CTkFont(size=16),
            text_color=["#cccccc", "#cccccc"]
        )
        self.splash_label.pack(pady=(0, 20))
        
        # Barra de progresso
        self.splash_progress = ctk.CTkProgressBar(
            center_frame,
            width=400,
            height=20,
            progress_color=["#FF5722", "#FF5722"],
            fg_color=["#2b2b2b", "#2b2b2b"]
        )
        self.splash_progress.pack(pady=(0, 20))
        self.splash_progress.set(0)
        
        # Versão/Info
        version_label = ctk.CTkLabel(
            center_frame,
            text="Sistema de Gestão de Reparações",
            font=ctk.CTkFont(size=12),
            text_color=["#999999", "#999999"]
        )
        version_label.pack(pady=(10, 0))
        
        return splash_frame
    
    def _finish_init(self):
        """Finaliza inicialização e remove splash"""
        try:
            # Inicializar base de dados
            self.db_manager = DatabaseManager()
            
            # Registar páginas e carregar apenas a inicial
            self.create_pages()
            
            # Remover splash overlay
            if hasattr(self, 'splash_frame'):
                self.splash_frame.destroy()
            
            # Mostrar página inicial (Home)
            self.show_page("home", force_refresh=True)
            if getattr(sys, "frozen", False) and not getattr(self, "testing", False):
                from updater import check, ready
                ready()
                self.root.after(3000, lambda: check(self, quiet=True))
        except Exception as e:
            self.root.destroy()
            if getattr(self, "testing", False):
                raise
            messagebox.showerror("Não foi possível abrir a oficina", str(e))
            raise SystemExit(1)
    
    def create_pages(self):
        """Regista as páginas disponíveis."""
        self.factories = {"home": HomePage, "stock": StockPage, "clients": ClientsPage,
                          "service": ServicePage, "client_list": ClientListPage}

    def show_page(self, page_name: str, force_refresh: bool = False):
        """
        Mostra uma página específica
        
        Args:
            page_name: Nome da página ("home", "stock", "service", "clients")
            force_refresh: Se True, força refresh mesmo se página já está visível
        """
        if not hasattr(self, "factories") or page_name not in self.factories:
            return
        created = page_name not in self.pages
        if created:
            self.pages[page_name] = self.factories[page_name](self.container, self)
        
        target_page = self.pages[page_name]
        
        # Se já é a página atual e não é refresh forçado, não fazer nada
        if page_name == self.current_page_name and not force_refresh:
            return
        
        # Se a página já está visível mas é uma mudança de página, apenas esconder outras
        is_already_visible = False
        try:
            if target_page.winfo_viewable():
                is_already_visible = True
        except:
            pass
        
        # Esconder todas as páginas
        for page in self.pages.values():
            page.pack_forget()
        
        # Mostrar página solicitada
        target_page.pack(fill="both", expand=True)
        self.current_page_name = page_name
        self._update_nav_state(page_name)
        self._schedule_style_refresh(target_page)
        
        if not created and hasattr(target_page, "refresh_data"):
            if page_name == "service":
                target_page.refresh_data(force=True)
            else:
                target_page.refresh_data()

    def _schedule_style_refresh(self, page):
        """Apply shared styling now and after async page refresh callbacks."""
        for delay in (120,):
            try:
                self.root.after(delay, lambda target=page: apply_modern_style(target))
            except Exception:
                pass
    
    def _on_focus_in(self, _):
        """
        Handler para quando a janela ganha foco
        NÃO atualiza dados automaticamente para evitar lag
        """
        try:
            # Apenas atualizar o display, não recarregar dados
            if self._prevent_focus_refresh:
                return
            # Se precisar de atualizar no futuro, fazer aqui de forma otimizada
        except Exception:
            pass  # Ignorar erros para não quebrar o event loop
    
    def _on_map(self, _):
        """
        Handler para quando a janela é mapeada (mostrada)
        NÃO atualiza dados automaticamente
        """
        try:
            # Não fazer nada - evita refresh desnecessário
            pass
        except Exception:
            pass  # Ignorar erros para não quebrar o event loop
    
    def on_closing(self):
        """Limpa recursos ao fechar a aplicação"""
        if getattr(self, "restoring", False):
            return
        if hasattr(self, 'db_manager'):
            if "service" in self.pages:
                if not self.pages["service"].save_draft():
                    if not messagebox.askyesno("Rascunho", "Não foi possível guardar o rascunho. Fechar?"):
                        return
            if not self.db_manager.create_backup():
                if not messagebox.askyesno("Falha na cópia", self.db_manager.backup_error + "\nFechar sem cópia?"):
                    return

            # Fechar conexão
            self.db_manager.close_connection()
        self.root.destroy()
    
    def run(self):
        """Inicia o loop principal da aplicação"""
        # Mac optimization: Reduce update frequency
        try:
            # Set update interval to be less aggressive
            self.root.after(100, lambda: None)  # Initial delay
        except:
            pass
        self.root.mainloop()
