"""
Utilitários para a interface de utilizador
Inclui threading helpers, debouncer e loading overlay
"""

import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import customtkinter as ctk
from typing import Callable, Any, Optional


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
        # Get the directory of the main.py file (project root)
        # This file is in ui/utils.py, so we go up 2 levels to get project root
        current_file = os.path.abspath(__file__)
        ui_dir = os.path.dirname(current_file)
        project_root = os.path.dirname(ui_dir)
        return project_root


def resource_path(relative_path):
    """
    Get absolute path to resource, works for dev and for PyInstaller.
    Uses get_base_path() to determine the correct base directory.
    
    Args:
        relative_path: Path relative to the base directory (e.g., "assets/logo.png")
    
    Returns:
        str: Absolute path to the resource
    """
    root = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, relative_path)


class Debouncer:
    """Classe para adiar execução de funções (debounce)"""
    def __init__(self, func: Callable, master, delay: int = 300):
        self.func = func
        self.master = master
        self.delay = delay
        self.after_id: Optional[str] = None
        self._lock = threading.Lock()  # Thread-safe debouncer
    
    def __call__(self, *args, **kwargs):
        """Chama a função após delay, cancelando chamadas anteriores"""
        try:
            with self._lock:
                if self.after_id:
                    try:
                        self.master.after_cancel(self.after_id)
                    except:
                        pass  # Ignorar se já foi cancelado
                
                # Agendar nova chamada
                self.after_id = self.master.after(
                    self.delay, 
                    lambda: self._safe_call(*args, **kwargs)
                )
        except Exception:
            # Se falhar, tentar chamar diretamente (fallback)
            try:
                self._safe_call(*args, **kwargs)
            except:
                pass
    
    def _safe_call(self, *args, **kwargs):
        """Chama a função de forma segura com try/except"""
        try:
            self.func(*args, **kwargs)
        except Exception:
            pass  # Ignorar erros para não quebrar o event loop


class BackgroundTasks:
    """Only the Tk thread schedules or delivers callbacks. Idle windows never poll."""

    def __init__(self, root):
        self.root = root
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="indutech")
        self.pending = {}
        self.timer = None
        self.closed = False
        self.delivering = False

    def submit(self, task, callback, *args, **kwargs):
        if self.closed:
            raise RuntimeError("A aplicação está a fechar.")
        future = self.pool.submit(task, *args, **kwargs)
        self.pending[future] = callback
        if self.timer is None and not self.delivering:
            self.timer = self.root.after(10, self.deliver)
        return future

    def deliver(self):
        self.timer = None
        self.delivering = True
        for future in tuple(self.pending):
            if self.closed:
                return
            if not future.done():
                continue
            callback = self.pending.pop(future)
            if future.cancelled():
                continue
            error = future.exception()
            try:
                callback(None if error else future.result(), error)
            except Exception as exc:
                self.root.report_callback_exception(type(exc), exc, exc.__traceback__)
        self.delivering = False
        if self.pending and self.timer is None:
            self.timer = self.root.after(15, self.deliver)

    def shutdown(self):
        self.closed = True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.pending.clear()
        self.pool.shutdown(wait=False)


def run_db_operation(root, db_func: Callable, ui_callback: Callable, *args, **kwargs):
    return root.tasks.submit(db_func, ui_callback, *args, **kwargs)


class LoadingOverlay:
    """
    Overlay de carregamento profissional
    Mostra um indicador visual enquanto operações pesadas executam
    """
    
    def __init__(self, parent, message: str = "A carregar..."):
        """
        Inicializa o overlay de carregamento
        
        Args:
            parent: Widget pai onde o overlay será exibido
            message: Mensagem a mostrar
        """
        self.parent = parent
        self.message = message
        self.overlay_frame = None
        self.progress_bar = None
        self.label = None
        self._is_visible = False
    
    def show(self, message: Optional[str] = None):
        """
        Mostra o overlay de carregamento
        
        Args:
            message: Mensagem opcional (usa a padrão se None)
        """
        if self._is_visible:
            return  # Já está visível
        
        if message:
            self.message = message
        
        # Criar frame overlay (semi-transparente)
        # Nota: CustomTkinter não suporta rgba diretamente, usar cor sólida escura
        self.overlay_frame = ctk.CTkFrame(
            self.parent,
            fg_color=["#000000", "#000000"],  # Preto sólido
            corner_radius=0  # Sem cantos arredondados para cobrir tudo
        )
        
        # Cobrir todo o parent
        self.overlay_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        
        # Container para conteúdo centralizado
        content_container = ctk.CTkFrame(
            self.overlay_frame,
            fg_color="transparent"
        )
        content_container.place(relx=0.5, rely=0.5, anchor="center")
        
        # Container interno (card branco/escuro)
        inner_frame = ctk.CTkFrame(
            content_container,
            fg_color=["#ffffff", "#2b2b2b"],
            corner_radius=10
        )
        inner_frame.pack(padx=40, pady=40)
        
        # Label de mensagem
        self.label = ctk.CTkLabel(
            inner_frame,
            text=self.message,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=["#333333", "#ffffff"]
        )
        self.label.pack(pady=(30, 20), padx=40)
        
        # Barra de progresso indeterminada
        self.progress_bar = ctk.CTkProgressBar(
            inner_frame,
            width=300,
            height=6,
            progress_color=["#FF5722", "#FF5722"],
            fg_color=["#e0e0e0", "#444444"],
            mode="indeterminate"
        )
        self.progress_bar.pack(pady=(0, 30), padx=40)
        self.progress_bar.start()  # Iniciar animação
        
        self.overlay_frame.lift()  # Trazer para frente
        
        self._is_visible = True
        
        # Forçar atualização visual
        self.parent.update_idletasks()
    
    def hide(self):
        """Esconde o overlay de carregamento"""
        if not self._is_visible or not self.overlay_frame:
            return
        
        try:
            if self.progress_bar:
                self.progress_bar.stop()
            
            if self.overlay_frame:
                self.overlay_frame.destroy()
                self.overlay_frame = None
                self.progress_bar = None
                self.label = None
            
            self._is_visible = False
            
            # Forçar atualização visual
            self.parent.update_idletasks()
        except Exception:
            # Ignorar erros ao esconder
            self._is_visible = False
    
    def update_message(self, message: str):
        """
        Atualiza a mensagem do overlay
        
        Args:
            message: Nova mensagem
        """
        if self.label and self._is_visible:
            self.label.configure(text=message)
            self.parent.update_idletasks()


def run_db_operation_with_loading(
    root, 
    parent_widget, 
    db_func: Callable, 
    ui_callback: Callable,
    loading_message: str = "A carregar...",
    show_after_ms: int = 160,
    *args,
    **kwargs
):
    """Show progress only for slow jobs, without delaying work or completion."""
    overlay = LoadingOverlay(parent_widget, loading_message)
    pending = root.after(show_after_ms, overlay.show)

    def finish(result, error):
        root.after_cancel(pending)
        overlay.hide()
        ui_callback(result, error)

    return run_db_operation(root, db_func, finish, *args, **kwargs), overlay
