"""
ui/dnd_ctk.py — customtkinter root con supporto drag-and-drop nativo via tkinterdnd2.

Il problema: customtkinter.CTk() non eredita da TkinterDnD.Tk, quindi i metodi
drop_target_register() e dnd_bind() non esistono sulla finestra root.
La soluzione è iniettare il supporto TkinterDnD nel root CTk dopo l'inizializzazione.
"""

import customtkinter
from tkinterdnd2 import TkinterDnD


class DnDAwareCTk(customtkinter.CTk):
    """
    Root window che combina customtkinter CTk con il supporto drag-and-drop
    di tkinterdnd2. Usare questa classe al posto di customtkinter.CTk()
    come finestra principale dell'applicazione.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Inietta l'estensione Tcl/Tk di tkinterdnd2 nel root window
        self.TkdndVersion = TkinterDnD._require(self)
