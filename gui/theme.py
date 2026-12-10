"""Shared desktop colors and ttk styles for Nandi."""

from __future__ import annotations

from tkinter import ttk


CANVAS = "#f3f6f5"
SURFACE = "#ffffff"
INK = "#20302e"
MUTED = "#65736f"
BORDER = "#dce5e1"
ACCENT = "#087e71"


def apply_theme(style: ttk.Style) -> None:
    style.configure("TFrame", background=CANVAS)
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure("Toolbar.TFrame", background=SURFACE)
    style.configure("TLabel", background=CANVAS, foreground=INK, font=("Segoe UI", 10))
    style.configure("Surface.TLabel", background=SURFACE, foreground=INK, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", background=SURFACE, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Brand.TLabel", background=SURFACE, foreground=INK, font=("Segoe UI Semibold", 18))
    style.configure("Section.TLabel", background=SURFACE, foreground=INK, font=("Segoe UI Semibold", 12))
    style.configure("TButton", font=("Segoe UI", 10), padding=(12, 7))
    style.configure("Primary.TButton", background=ACCENT, foreground=SURFACE)
    style.map("Primary.TButton", background=[("active", "#096d63"), ("disabled", BORDER)])
    style.configure("TEntry", padding=6, fieldbackground=SURFACE)
    style.configure("TCombobox", padding=5, fieldbackground=SURFACE)
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=INK,
                    rowheight=30, borderwidth=0, font=("Segoe UI", 10))
    style.configure("Treeview.Heading", background=CANVAS, foreground=MUTED,
                    relief="flat", font=("Segoe UI Semibold", 9))
    style.map("Treeview", background=[("selected", "#dcefe9")], foreground=[("selected", INK)])
    style.configure("TNotebook", background=CANVAS, borderwidth=0)
    style.configure("TNotebook.Tab", font=("Segoe UI", 10), padding=(12, 9))
    style.map("TNotebook.Tab", background=[("selected", SURFACE)], foreground=[("selected", ACCENT)])
