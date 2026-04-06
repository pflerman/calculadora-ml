#!/usr/bin/env python3
"""Calculadora de precio de venta para MercadoLibre Argentina."""

import json
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.error import URLError
import math
import threading

CONFIG_PATH = Path.home() / ".calculadora_ml_config.json"
HISTORIAL_PATH = Path.home() / ".calculadora_ml_historial.json"

YELLOW = "#FFE600"
BLUE = "#2D3277"
WHITE = "#FFFFFF"
LIGHT_BG = "#F5F5F5"
DARK_TEXT = "#333333"
GREEN = "#00A650"
RED = "#CC0000"



def load_config():
    defaults = {
        "tipo_cambio": 1350.0,
        "multiplicador": 1.9,
        "costo_flex": 6500.0,
        "margen": 30.0,
        "iibb": 3.0,
        "proveedor": "andres",
        "ultimo_precio_andres": "",
        "ultimo_precio_saobernardo": "",
        "cantidad": 1,
        "cuotas": "2800",
        "categoria": "Zapateros",
        "comision": 14.0,
        "ventas_mes": 10,
    }
    try:
        with open(CONFIG_PATH) as f:
            saved = json.load(f)
        defaults.update(saved)
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return defaults


def save_config(data):
    with open(CONFIG_PATH, "w") as f:
        json.dump(data, f, indent=2)


def load_historial():
    try:
        with open(HISTORIAL_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_historial(entries):
    with open(HISTORIAL_PATH, "w") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)


class CalculadoraML(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Calculadora MercadoLibre — palishopping")
        self.configure(bg=WHITE)
        self.resizable(True, True)
        self.minsize(900, 650)

        # Size and center based on screen
        scr_w = self.winfo_screenwidth()
        scr_h = self.winfo_screenheight()
        if scr_w <= 1366:
            win_w = int(scr_w * 0.85)
            win_h = int(scr_h * 0.85)
        else:
            win_w, win_h = 1200, 750
        x = (scr_w - win_w) // 2
        y = (scr_h - win_h) // 2
        self.geometry(f"{win_w}x{win_h}+{x}+{y}")

        self.cfg = load_config()
        self._last_calc = None  # stores last valid calculation for historial
        self._build_ui()
        self._bind_events()
        self._calcular()
        self._fetch_tc_blue()

    # ── UI ──────────────────────────────────────────────────────

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg=YELLOW, height=60)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="Calculadora ML", font=("Helvetica", 20, "bold"),
            bg=YELLOW, fg=BLUE,
        ).pack(side="left", padx=16, pady=10)
        tk.Label(
            header, text="palishopping · Responsable Inscripto",
            font=("Helvetica", 11), bg=YELLOW, fg=BLUE,
        ).pack(side="right", padx=16)

        # Mode toggle bar
        mode_bar = tk.Frame(self, bg=LIGHT_BG, pady=4)
        mode_bar.pack(fill="x")
        self.modo_var = tk.StringVar(value="normal")
        tk.Radiobutton(
            mode_bar, text="Modo normal", variable=self.modo_var, value="normal",
            bg=LIGHT_BG, fg=BLUE, activebackground=LIGHT_BG,
            font=("Helvetica", 11, "bold"), command=self._on_modo_change,
        ).pack(side="left", padx=(16, 8))
        tk.Radiobutton(
            mode_bar, text="Modo precio objetivo", variable=self.modo_var, value="objetivo",
            bg=LIGHT_BG, fg=BLUE, activebackground=LIGHT_BG,
            font=("Helvetica", 11, "bold"), command=self._on_modo_change,
        ).pack(side="left")

        # Main content
        main = tk.Frame(self, bg=WHITE)
        main.pack(fill="both", expand=True, padx=12, pady=12)

        # Left panel — inputs (fixed width)
        left = tk.LabelFrame(
            main, text="  Datos de entrada  ", font=("Helvetica", 13, "bold"),
            bg=WHITE, fg=BLUE, padx=12, pady=8, width=420,
        )
        left.pack(side="left", fill="y", padx=(0, 8))
        left.pack_propagate(False)
        self._left = left

        # Proveedor
        tk.Label(left, text="Proveedor", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT).grid(
            row=0, column=0, sticky="w", pady=(4, 2),
        )
        self.proveedor_var = tk.StringVar(value=self.cfg["proveedor"])
        prov_frame = tk.Frame(left, bg=WHITE)
        prov_frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 6))
        tk.Radiobutton(
            prov_frame, text="Andrés (USD FOB)", variable=self.proveedor_var,
            value="andres", bg=WHITE, fg=DARK_TEXT, activebackground=WHITE,
            font=("Helvetica", 11), command=self._on_proveedor_change,
        ).pack(side="left")
        tk.Radiobutton(
            prov_frame, text="São Bernardo (ARS)", variable=self.proveedor_var,
            value="saobernardo", bg=WHITE, fg=DARK_TEXT, activebackground=WHITE,
            font=("Helvetica", 11), command=self._on_proveedor_change,
        ).pack(side="left", padx=(12, 0))

        # Precio
        self.lbl_precio = tk.Label(left, text="Precio FOB (USD)", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT)
        self.lbl_precio.grid(row=2, column=0, sticky="w", pady=(4, 2))
        initial_precio = self.cfg.get(f"ultimo_precio_{self.cfg['proveedor']}", "")
        self.precio_var = tk.StringVar(value=str(initial_precio) if initial_precio else "")
        self.entry_precio = tk.Entry(left, textvariable=self.precio_var, width=14, font=("Helvetica", 12))
        self.entry_precio.grid(row=2, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        # Cantidad / pack
        self.lbl_cantidad = tk.Label(left, text="Cantidad / pack", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT)
        self.lbl_cantidad.grid(row=3, column=0, sticky="w", pady=(4, 2))
        self.cantidad_var = tk.StringVar(value=str(self.cfg["cantidad"]))
        self.entry_cantidad = tk.Spinbox(
            left, textvariable=self.cantidad_var, from_=1, to=9999,
            increment=1, width=12, font=("Helvetica", 12),
        )
        self.entry_cantidad.grid(row=3, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        # Tipo de cambio
        self.lbl_tc = tk.Label(left, text="Tipo cambio blue", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT)
        self.lbl_tc.grid(row=4, column=0, sticky="w", pady=(4, 2))
        tc_frame = tk.Frame(left, bg=WHITE)
        tc_frame.grid(row=4, column=1, sticky="e", pady=(4, 2), padx=(8, 0))
        self.tc_var = tk.StringVar(value=str(self.cfg["tipo_cambio"]))
        self.entry_tc = tk.Entry(tc_frame, textvariable=self.tc_var, width=10, font=("Helvetica", 12))
        self.entry_tc.pack(side="left")
        self.btn_refresh_tc = tk.Button(
            tc_frame, text="\U0001f504", font=("Helvetica", 11), bg=WHITE,
            bd=0, padx=4, cursor="hand2", command=self._fetch_tc_blue,
        )
        self.btn_refresh_tc.pack(side="left", padx=(4, 0))
        self.lbl_tc_status = tk.Label(left, text="", font=("Helvetica", 10), bg=WHITE, fg="#888")
        self.lbl_tc_status.grid(row=31, column=0, columnspan=2, sticky="w")
        self._tc_frame = tc_frame

        # Multiplicador
        self.lbl_mult = tk.Label(left, text="Multiplicador nac.", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT)
        self.lbl_mult.grid(row=5, column=0, sticky="w", pady=(4, 2))
        self.mult_var = tk.StringVar(value=str(self.cfg["multiplicador"]))
        self.entry_mult = tk.Entry(left, textvariable=self.mult_var, width=14, font=("Helvetica", 12))
        self.entry_mult.grid(row=5, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        ttk.Separator(left, orient="horizontal").grid(row=6, column=0, columnspan=2, sticky="ew", pady=8)

        # Precio objetivo (solo visible en modo objetivo)
        self.lbl_precio_obj = tk.Label(left, text="Precio objetivo (ARS)", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT)
        self.lbl_precio_obj.grid(row=7, column=0, sticky="w", pady=(4, 2))
        self.precio_obj_var = tk.StringVar(value="")
        self.entry_precio_obj = tk.Entry(left, textvariable=self.precio_obj_var, width=14, font=("Helvetica", 12))
        self.entry_precio_obj.grid(row=7, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        # Categoría
        self._categorias = [
            ("Zapateros", 14.0),
            ("Organizadores / Cajas", 16.5),
            ("Percheros", 14.0),
            ("Bolsas al vacío", 16.5),
            ("Almacenaje ropa", 16.5),
            ("Artículos de limpieza", 16.5),
            ("Otra (16.5%)", 16.5),
        ]
        self._cat_map = {name: pct for name, pct in self._categorias}

        tk.Label(left, text="Categoría", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT).grid(
            row=8, column=0, sticky="w", pady=(4, 2),
        )
        cat_row = tk.Frame(left, bg=WHITE)
        cat_row.grid(row=8, column=1, sticky="e", pady=(4, 2), padx=(8, 0))
        self.categoria_var = tk.StringVar(value=self.cfg.get("categoria", "Zapateros"))
        cat_combo = ttk.Combobox(
            cat_row, textvariable=self.categoria_var, state="readonly", width=18,
            font=("Helvetica", 11),
            values=[name for name, _ in self._categorias],
        )
        cat_combo.pack(side="left")
        cat_combo.bind("<<ComboboxSelected>>", self._on_categoria_select)
        self.lbl_cat_pct = tk.Label(cat_row, text="", font=("Helvetica", 11, "bold"), bg=WHITE, fg=BLUE)
        self.lbl_cat_pct.pack(side="left", padx=(6, 0))

        # Comisión (%)
        tk.Label(left, text="Comisión (%)", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT).grid(
            row=9, column=0, sticky="w", pady=(4, 2),
        )
        self.comision_var = tk.StringVar(value=str(self.cfg.get("comision", 14.0)))
        self.entry_comision = tk.Entry(left, textvariable=self.comision_var, width=14, font=("Helvetica", 12))
        self.entry_comision.grid(row=9, column=1, sticky="e", pady=(4, 2), padx=(8, 0))
        self._update_cat_pct_label()

        # Cuotas ML
        tk.Label(left, text="Cuotas ML", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT).grid(
            row=10, column=0, sticky="w", pady=(4, 2),
        )
        self.cuotas_var = tk.StringVar(value=str(self.cfg.get("cuotas", "2800")))
        cuotas_opts = [
            ("0", "Sin cuotas"),
            ("2800", "3-12 c/interés $2.800"),
            ("5040", "3 mismo precio $5.040"),
            ("7952", "6 mismo precio $7.952"),
            ("12992", "12 mismo precio $12.992"),
        ]
        cuotas_combo = ttk.Combobox(
            left, textvariable=self.cuotas_var, state="readonly", width=22,
            font=("Helvetica", 11),
            values=[v for v, _ in cuotas_opts],
        )
        cuotas_combo.grid(row=10, column=1, sticky="e", pady=(4, 2), padx=(8, 0))
        # Display labels instead of raw values
        self._cuotas_opts = cuotas_opts
        self._cuotas_map = {v: lbl for v, lbl in cuotas_opts}
        self._cuotas_rmap = {lbl: v for v, lbl in cuotas_opts}
        cuotas_combo["values"] = [lbl for _, lbl in cuotas_opts]
        cuotas_combo.set(self._cuotas_map.get(self.cuotas_var.get(), cuotas_opts[1][1]))
        cuotas_combo.bind("<<ComboboxSelected>>", self._on_cuotas_select)
        self._cuotas_combo = cuotas_combo

        # Envío Flex
        self.flex_var = tk.BooleanVar(value=True)
        self.chk_flex = tk.Checkbutton(
            left, text="Incluir envío Flex", variable=self.flex_var,
            bg=WHITE, fg=DARK_TEXT, activebackground=WHITE, font=("Helvetica", 11),
        )
        self.chk_flex.grid(row=11, column=0, sticky="w", pady=(4, 2))
        self.costo_flex_var = tk.StringVar(value=str(self.cfg["costo_flex"]))
        self.entry_flex = tk.Entry(left, textvariable=self.costo_flex_var, width=14, font=("Helvetica", 12))
        self.entry_flex.grid(row=11, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        # Margen
        self.lbl_margen = tk.Label(left, text="Margen deseado (%)", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT)
        self.lbl_margen.grid(row=12, column=0, sticky="w", pady=(4, 2))
        self.margen_var = tk.StringVar(value=str(self.cfg["margen"]))
        self.entry_margen = tk.Entry(left, textvariable=self.margen_var, width=14, font=("Helvetica", 12))
        self.entry_margen.grid(row=12, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        # Ventas / mes
        tk.Label(left, text="Ventas / mes", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT).grid(
            row=13, column=0, sticky="w", pady=(4, 2),
        )
        self.ventas_mes_var = tk.StringVar(value=str(self.cfg.get("ventas_mes", 10)))
        tk.Spinbox(
            left, textvariable=self.ventas_mes_var, from_=1, to=99999,
            increment=1, width=12, font=("Helvetica", 12),
        ).grid(row=13, column=1, sticky="e", pady=(4, 2), padx=(8, 0))

        # IIBB
        tk.Label(left, text="IIBB (%)", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT).grid(
            row=14, column=0, sticky="w", pady=(4, 2),
        )
        self.iibb_var = tk.StringVar(value=str(self.cfg["iibb"]))
        tk.Entry(left, textvariable=self.iibb_var, width=14, font=("Helvetica", 12)).grid(
            row=14, column=1, sticky="e", pady=(4, 2), padx=(8, 0),
        )

        # ── Right panel — Notebook ─────────────────────────────
        notebook = ttk.Notebook(main)
        notebook.pack(side="right", fill="both", expand=True, padx=(8, 0))

        # ── Tab 1: Calculadora (with scroll) ──────────────────
        tab1_outer = tk.Frame(notebook, bg=WHITE)
        notebook.add(tab1_outer, text="  Calculadora  ")

        canvas = tk.Canvas(tab1_outer, bg=WHITE, highlightthickness=0)
        scrollbar = ttk.Scrollbar(tab1_outer, orient="vertical", command=canvas.yview)
        right = tk.Frame(canvas, bg=WHITE)

        right.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas_window = canvas.create_window((0, 0), window=right, anchor="nw")

        def _on_canvas_configure(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _on_canvas_configure)

        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        # Mouse wheel scroll
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        def _on_mousewheel_linux(event):
            if event.num == 4:
                canvas.yview_scroll(-3, "units")
            elif event.num == 5:
                canvas.yview_scroll(3, "units")
        canvas.bind_all("<Button-4>", _on_mousewheel_linux)
        canvas.bind_all("<Button-5>", _on_mousewheel_linux)
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        self._right = right

        # Precio sugerido box
        precio_box = tk.Frame(right, bg=BLUE, padx=16, pady=12)
        precio_box.pack(fill="x")
        self.lbl_result_title = tk.Label(
            precio_box, text="PRECIO DE VENTA SUGERIDO", font=("Helvetica", 11, "bold"),
            bg=BLUE, fg=YELLOW,
        )
        self.lbl_result_title.pack(anchor="w")
        self.lbl_precio_venta = tk.Label(
            precio_box, text="$0", font=("Helvetica", 32, "bold"), bg=BLUE, fg=WHITE,
        )
        self.lbl_precio_venta.pack(anchor="w", pady=(4, 0))

        # Precio redondeado
        self.round_frame = tk.Frame(right, bg=YELLOW, padx=16, pady=8)
        self.round_frame.pack(fill="x", pady=(2, 0))
        tk.Label(
            self.round_frame, text="Redondeado \u2192", font=("Helvetica", 11, "bold"),
            bg=YELLOW, fg=BLUE,
        ).pack(side="left")
        self.lbl_precio_round = tk.Label(
            self.round_frame, text="$0", font=("Helvetica", 20, "bold"), bg=YELLOW, fg=BLUE,
        )
        self.lbl_precio_round.pack(side="left", padx=(8, 0))
        tk.Button(
            self.round_frame, text="Copiar", font=("Helvetica", 11, "bold"),
            bg=BLUE, fg=WHITE, activebackground="#1a2060", activeforeground=WHITE,
            bd=0, padx=12, pady=2, cursor="hand2", command=self._copiar_precio,
        ).pack(side="right")

        # Warning label (for modo objetivo)
        self.lbl_warning = tk.Label(
            right, text="", font=("Helvetica", 11, "bold"), bg=WHITE, fg=RED,
        )
        self.lbl_warning.pack(fill="x", pady=(4, 0))

        # Desglose
        desglose_frame = tk.LabelFrame(
            right, text="  Desglose  ", font=("Helvetica", 13, "bold"),
            bg=WHITE, fg=BLUE, padx=12, pady=8,
        )
        desglose_frame.pack(fill="x", pady=(6, 0))

        self.desglose_labels = {}
        self.desglose_name_labels = {}
        items = [
            ("costo_unitario", "Costo unitario"),
            ("costo_total", "Costo total"),
            ("comision", "Comisión ML"),
            ("iva_comision", "IVA sobre comisión (21%)"),
            ("cuotas", "Cuotas ML"),
            ("iibb", "IIBB"),
            ("percepcion", "Percepción ML (1.5%)"),
            ("flex", "Costo Flex"),
            ("ganancia", "Ganancia neta"),
            ("margen_real", "Margen real"),
        ]
        for i, (key, label) in enumerate(items):
            name_lbl = tk.Label(
                desglose_frame, text=label, font=("Helvetica", 11), bg=WHITE, fg=DARK_TEXT,
            )
            name_lbl.grid(row=i, column=0, sticky="w", pady=2)
            lbl = tk.Label(
                desglose_frame, text="\u2014", font=("Helvetica", 11, "bold"), bg=WHITE, fg=DARK_TEXT,
            )
            lbl.grid(row=i, column=1, sticky="e", pady=2, padx=(20, 0))
            self.desglose_labels[key] = lbl
            self.desglose_name_labels[key] = name_lbl
        desglose_frame.columnconfigure(1, weight=1)

        # Proyección mensual
        proy_frame = tk.LabelFrame(
            right, text="  Proyección mensual  ", font=("Helvetica", 13, "bold"),
            bg=WHITE, fg=BLUE, padx=12, pady=8,
        )
        proy_frame.pack(fill="x", pady=(6, 0))
        self.proy_labels = {}
        for i, (key, label) in enumerate([
            ("facturacion", "Facturación bruta"),
            ("ganancia_mes", "Ganancia neta"),
            ("costo_mes", "Costo total"),
        ]):
            tk.Label(
                proy_frame, text=label, font=("Helvetica", 11), bg=WHITE, fg=DARK_TEXT,
            ).grid(row=i, column=0, sticky="w", pady=2)
            lbl = tk.Label(
                proy_frame, text="\u2014", font=("Helvetica", 11, "bold"), bg=WHITE,
                fg=BLUE if key != "ganancia_mes" else GREEN,
            )
            lbl.grid(row=i, column=1, sticky="e", pady=2, padx=(20, 0))
            self.proy_labels[key] = lbl
        proy_frame.columnconfigure(1, weight=1)

        # Buttons bar (guardar historial + ver historial)
        btn_bar = tk.Frame(right, bg=WHITE)
        btn_bar.pack(fill="x", pady=(8, 4))
        self.btn_guardar = tk.Button(
            btn_bar, text="\U0001f4be Guardar en historial", font=("Helvetica", 11, "bold"),
            bg=GREEN, fg=WHITE, activebackground="#008040", activeforeground=WHITE,
            bd=0, padx=12, pady=4, cursor="hand2", command=self._guardar_historial,
        )
        self.btn_guardar.pack(side="left")
        tk.Button(
            btn_bar, text="\U0001f4cb Historial", font=("Helvetica", 11, "bold"),
            bg=BLUE, fg=WHITE, activebackground="#1a2060", activeforeground=WHITE,
            bd=0, padx=12, pady=4, cursor="hand2", command=self._abrir_historial,
        ).pack(side="right")

        # ── Tab 2: Impuestos (IVA) ────────────────────────────
        self._build_iva_tab(notebook)

        # Status bar
        self.status_var = tk.StringVar(value="")
        tk.Label(
            self, textvariable=self.status_var, font=("Helvetica", 10),
            bg=LIGHT_BG, fg="#888", anchor="w", padx=8, pady=2,
        ).pack(fill="x", side="bottom")

        self._on_proveedor_change()
        self._on_modo_change()

    # ── IVA Tab ─────────────────────────────────────────────────

    def _build_iva_tab(self, notebook):
        tab = tk.Frame(notebook, bg=WHITE)
        notebook.add(tab, text="  Impuestos (IVA)  ")

        # Header
        hdr = tk.Frame(tab, bg=BLUE, padx=16, pady=10)
        hdr.pack(fill="x")
        tk.Label(
            hdr, text="ANÁLISIS DE IVA POR VENTA", font=("Helvetica", 13, "bold"),
            bg=BLUE, fg=YELLOW,
        ).pack(anchor="w")

        content = tk.Frame(tab, bg=WHITE, padx=16, pady=8)
        content.pack(fill="both", expand=True)

        self.iva_labels = {}

        def _section(parent, title, fg_color, row_start):
            tk.Label(
                parent, text=title, font=("Helvetica", 12, "bold"),
                bg=WHITE, fg=fg_color,
            ).grid(row=row_start, column=0, columnspan=3, sticky="w", pady=(12, 4))
            return row_start + 1

        def _header_row(parent, row):
            for col, txt, anchor in [(0, "Concepto", "w"), (1, "Neto", "e"), (2, "IVA", "e")]:
                tk.Label(
                    parent, text=txt, font=("Helvetica", 11, "bold", "underline"),
                    bg=WHITE, fg=DARK_TEXT,
                ).grid(row=row, column=col, sticky=anchor, padx=(0, 20) if col < 2 else 0, pady=2)
            return row + 1

        def _row(parent, key, label, fg, row):
            tk.Label(
                parent, text=label, font=("Helvetica", 11), bg=WHITE, fg=DARK_TEXT,
            ).grid(row=row, column=0, sticky="w", pady=2)
            neto = tk.Label(parent, text="\u2014", font=("Helvetica", 11, "bold"), bg=WHITE, fg=fg)
            neto.grid(row=row, column=1, sticky="e", pady=2, padx=(20, 20))
            iva = tk.Label(parent, text="\u2014", font=("Helvetica", 11, "bold"), bg=WHITE, fg=fg)
            iva.grid(row=row, column=2, sticky="e", pady=2)
            self.iva_labels[f"{key}_neto"] = neto
            self.iva_labels[f"{key}_iva"] = iva
            return row + 1

        def _result_row(parent, key, label, row):
            ttk.Separator(parent, orient="horizontal").grid(
                row=row, column=0, columnspan=3, sticky="ew", pady=6,
            )
            row += 1
            tk.Label(
                parent, text=label, font=("Helvetica", 12, "bold"), bg=WHITE, fg=DARK_TEXT,
            ).grid(row=row, column=0, sticky="w", pady=2)
            lbl = tk.Label(parent, text="\u2014", font=("Helvetica", 12, "bold"), bg=WHITE, fg=RED)
            lbl.grid(row=row, column=2, sticky="e", pady=2)
            self.iva_labels[key] = lbl
            return row + 1

        r = 0
        # IVA Débito
        r = _section(content, "IVA DÉBITO (lo que cobrás)", BLUE, r)
        r = _header_row(content, r)
        r = _row(content, "venta", "Precio de venta", BLUE, r)

        # IVA Crédito
        r = _section(content, "IVA CRÉDITO (lo que recuperás)", GREEN, r)
        r = _header_row(content, r)
        r = _row(content, "mercaderia", "Costo mercadería (Andrés)", GREEN, r)
        r = _row(content, "flex", "Costo Flex (Héctor)", GREEN, r)
        r = _row(content, "comision_ml", "Comisión ML", GREEN, r)

        # Neto
        r = _result_row(content, "neto_venta", "IVA neto a pagar AFIP (por venta)", r)

        # Proyección mensual
        r = _section(content, "PROYECCIÓN MENSUAL", BLUE, r)
        for key, label in [
            ("debito_mes", "IVA débito mensual"),
            ("credito_mes", "IVA crédito mensual"),
            ("neto_mes", "IVA neto mensual AFIP"),
        ]:
            tk.Label(
                content, text=label, font=("Helvetica", 11), bg=WHITE, fg=DARK_TEXT,
            ).grid(row=r, column=0, sticky="w", pady=2)
            lbl = tk.Label(content, text="\u2014", font=("Helvetica", 12, "bold"), bg=WHITE, fg=BLUE)
            lbl.grid(row=r, column=2, sticky="e", pady=2)
            self.iva_labels[key] = lbl
            r += 1

        content.columnconfigure(1, weight=1)
        content.columnconfigure(2, weight=1)

        # Disclaimer
        tk.Label(
            tab, text="Este cálculo es orientativo. Consultá con tu contadora para la liquidación mensual.",
            font=("Helvetica", 10, "italic"), bg=WHITE, fg="#888",
        ).pack(side="bottom", pady=(4, 8))

    def _update_iva(self, precio_round, costo_ars, costo_flex, monto_comision):
        fmt = lambda v: f"${v:,.0f}"
        ventas = max(1, int(self._parse(self.ventas_mes_var, 10)))

        # Débito
        venta_neto = precio_round / 1.21
        iva_debito = venta_neto * 0.21
        self.iva_labels["venta_neto"].config(text=fmt(venta_neto))
        self.iva_labels["venta_iva"].config(text=fmt(iva_debito))

        # Créditos
        # Mercadería: costo_ars ya es neto (Andrés factura sin IVA, IVA es aparte)
        iva_cred_merc = costo_ars * 0.21
        self.iva_labels["mercaderia_neto"].config(text=fmt(costo_ars))
        self.iva_labels["mercaderia_iva"].config(text=fmt(iva_cred_merc))

        # Flex: costo_flex incluye IVA (Héctor)
        flex_neto = costo_flex / 1.21
        iva_cred_flex = flex_neto * 0.21
        self.iva_labels["flex_neto"].config(text=fmt(flex_neto))
        self.iva_labels["flex_iva"].config(text=fmt(iva_cred_flex))

        # Comisión ML: monto_comision es neto según factura
        iva_cred_com = monto_comision * 0.21
        self.iva_labels["comision_ml_neto"].config(text=fmt(monto_comision))
        self.iva_labels["comision_ml_iva"].config(text=fmt(iva_cred_com))

        # Neto por venta
        total_credito = iva_cred_merc + iva_cred_flex + iva_cred_com
        neto = iva_debito - total_credito
        if neto >= 0:
            self.iva_labels["neto_venta"].config(text=fmt(neto), fg=RED)
        else:
            self.iva_labels["neto_venta"].config(text=f"${neto:,.0f} (saldo a favor)", fg=GREEN)

        # Proyección mensual
        debito_mes = iva_debito * ventas
        credito_mes = total_credito * ventas
        neto_mes = neto * ventas
        self.iva_labels["debito_mes"].config(text=fmt(debito_mes), fg=BLUE)
        self.iva_labels["credito_mes"].config(text=fmt(credito_mes), fg=GREEN)
        if neto_mes >= 0:
            self.iva_labels["neto_mes"].config(text=fmt(neto_mes), fg=RED)
        else:
            self.iva_labels["neto_mes"].config(text=f"${neto_mes:,.0f} (saldo a favor)", fg=GREEN)

    def _clear_iva(self):
        for lbl in self.iva_labels.values():
            lbl.config(text="\u2014", fg=DARK_TEXT)

    # ── Events ──────────────────────────────────────────────────

    def _bind_events(self):
        for var in (
            self.precio_var, self.cantidad_var, self.tc_var, self.mult_var,
            self.cuotas_var, self.costo_flex_var, self.margen_var, self.ventas_mes_var, self.iibb_var,
            self.comision_var, self.proveedor_var, self.precio_obj_var,
        ):
            var.trace_add("write", lambda *_: self._calcular())
        self.flex_var.trace_add("write", lambda *_: self._calcular())

    def _on_modo_change(self):
        is_objetivo = self.modo_var.get() == "objetivo"
        if is_objetivo:
            self.lbl_precio_obj.grid()
            self.entry_precio_obj.grid()
            self.lbl_result_title.config(text="ANÁLISIS DE PRECIO OBJETIVO")
            self.round_frame.pack_forget()
            self.lbl_margen.config(text="Margen mínimo (%)")
        else:
            self.lbl_precio_obj.grid_remove()
            self.entry_precio_obj.grid_remove()
            self.lbl_result_title.config(text="PRECIO DE VENTA SUGERIDO")
            # Insert round_frame right after precio_box (its parent's first child)
            self.round_frame.pack(fill="x", pady=(2, 0), after=self.round_frame.master.winfo_children()[0])
            self.lbl_margen.config(text="Margen deseado (%)")
        self.lbl_warning.config(text="")
        self._calcular()

    def _on_proveedor_change(self):
        # Save current precio to the outgoing proveedor's slot
        old_prov = self.cfg.get("proveedor", "andres")
        current_precio = self.precio_var.get()
        if current_precio:
            self.cfg[f"ultimo_precio_{old_prov}"] = current_precio

        is_andres = self.proveedor_var.get() == "andres"
        self.cfg["proveedor"] = self.proveedor_var.get()

        # Load the incoming proveedor's saved precio
        saved = self.cfg.get(f"ultimo_precio_{self.proveedor_var.get()}", "")
        self.precio_var.set(str(saved) if saved else "")

        if is_andres:
            self.lbl_precio.config(text="Precio FOB (USD)")
            self.lbl_tc.grid()
            self._tc_frame.grid()
            self.lbl_tc_status.grid()
            self.lbl_mult.grid()
            self.entry_mult.grid()
        else:
            self.lbl_precio.config(text="Precio (ARS)")
            self.lbl_tc.grid_remove()
            self._tc_frame.grid_remove()
            self.lbl_tc_status.grid_remove()
            self.lbl_mult.grid_remove()
            self.entry_mult.grid_remove()

    def _on_categoria_select(self, _event=None):
        cat = self.categoria_var.get()
        pct = self._cat_map.get(cat, 16.5)
        self.comision_var.set(str(pct))
        self._update_cat_pct_label()

    def _update_cat_pct_label(self):
        cat = self.categoria_var.get()
        pct = self._cat_map.get(cat, 16.5)
        self.lbl_cat_pct.config(text=f"{pct}%")

    def _on_cuotas_select(self, _event=None):
        label = self._cuotas_combo.get()
        val = self._cuotas_rmap.get(label, "2800")
        self.cuotas_var.set(val)

    def _parse(self, var, fallback=0.0):
        try:
            return float(var.get().replace(",", "."))
        except (ValueError, tk.TclError):
            return fallback

    # ── Cálculo ─────────────────────────────────────────────────

    def _get_common_params(self):
        """Return shared calculation parameters."""
        precio = self._parse(self.precio_var)
        tc = self._parse(self.tc_var)
        mult = self._parse(self.mult_var, 1.9)
        cantidad = max(1, int(self._parse(self.cantidad_var, 1)))
        margen = self._parse(self.margen_var, 30.0) / 100.0
        iibb = self._parse(self.iibb_var, 3.0) / 100.0
        costo_flex = self._parse(self.costo_flex_var) if self.flex_var.get() else 0.0
        comision = self._parse(self.comision_var, 16.5) / 100.0
        cuotas_costo = self._parse(self.cuotas_var, 0.0)

        if self.proveedor_var.get() == "andres":
            costo_unitario = precio * tc * mult
        else:
            costo_unitario = precio
        costo_ars = costo_unitario * cantidad

        return precio, tc, mult, cantidad, margen, iibb, costo_flex, comision, cuotas_costo, costo_unitario, costo_ars

    def _calcular(self):
        if self.modo_var.get() == "objetivo":
            self._calcular_objetivo()
        else:
            self._calcular_normal()
        self._save_config()

    def _calcular_normal(self):
        precio, tc, mult, cantidad, margen, iibb, costo_flex, comision, cuotas_costo, costo_unitario, costo_ars = self._get_common_params()

        denominador = 1 - comision * 1.21 - iibb - 0.015 - margen

        if denominador <= 0 or precio <= 0:
            self._clear_results()
            self._last_calc = None
            return

        precio_venta = (costo_ars + costo_flex + cuotas_costo) / denominador

        precio_round = math.ceil(precio_venta / 1000) * 1000 - 1
        if precio_round < precio_venta:
            precio_round += 1000

        monto_comision = precio_venta * comision
        monto_iva = monto_comision * 0.21
        monto_iibb = precio_venta * iibb
        monto_percepcion = precio_venta * 0.015
        ganancia = precio_venta - costo_ars - monto_comision - monto_iva - cuotas_costo - monto_iibb - monto_percepcion - costo_flex
        margen_real = (ganancia / precio_venta) * 100

        self.lbl_precio_venta.config(text=f"${precio_venta:,.0f}")
        self.lbl_precio_round.config(text=f"${precio_round:,.0f}")
        self.lbl_warning.config(text="")
        self._show_desglose(costo_unitario, costo_ars, cantidad, monto_comision, monto_iva, cuotas_costo, monto_iibb, monto_percepcion, costo_flex, ganancia, margen_real)

        self._last_calc = {
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "proveedor": self.proveedor_var.get(),
            "precio_input": precio,
            "cantidad": cantidad,
            "moneda_input": "USD" if self.proveedor_var.get() == "andres" else "ARS",
            "tipo_cambio": tc if self.proveedor_var.get() == "andres" else None,
            "multiplicador": mult if self.proveedor_var.get() == "andres" else None,
            "comision": f"{comision*100:.1f}%",
            "margen_config": f"{margen*100:.1f}%",
            "precio_sugerido": round(precio_venta),
            "precio_redondeado": precio_round,
            "ganancia_neta": round(ganancia),
        }
        self._update_proyeccion(precio_round, ganancia, costo_ars)
        self._update_iva(precio_round, costo_ars, costo_flex, monto_comision)

    def _calcular_objetivo(self):
        precio, tc, mult, cantidad, margen, iibb, costo_flex, comision, cuotas_costo, costo_unitario, costo_ars = self._get_common_params()
        precio_obj = self._parse(self.precio_obj_var)

        if precio <= 0 or precio_obj <= 0:
            self._clear_results()
            self._last_calc = None
            return

        precio_venta = precio_obj
        monto_comision = precio_venta * comision
        monto_iva = monto_comision * 0.21
        monto_iibb = precio_venta * iibb
        monto_percepcion = precio_venta * 0.015
        ganancia = precio_venta - costo_ars - monto_comision - monto_iva - cuotas_costo - monto_iibb - monto_percepcion - costo_flex
        margen_real = (ganancia / precio_venta) * 100

        self.lbl_precio_venta.config(text=f"${precio_venta:,.0f}")

        # Warning if below desired margin
        if margen_real < margen * 100:
            self.lbl_warning.config(
                text=f"\u26a0 Margen {margen_real:.1f}% inferior al mínimo {margen*100:.1f}%",
            )
        else:
            self.lbl_warning.config(text="")

        self._show_desglose(costo_unitario, costo_ars, cantidad, monto_comision, monto_iva, cuotas_costo, monto_iibb, monto_percepcion, costo_flex, ganancia, margen_real)

        self._last_calc = {
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "proveedor": self.proveedor_var.get(),
            "precio_input": precio,
            "cantidad": cantidad,
            "moneda_input": "USD" if self.proveedor_var.get() == "andres" else "ARS",
            "tipo_cambio": tc if self.proveedor_var.get() == "andres" else None,
            "multiplicador": mult if self.proveedor_var.get() == "andres" else None,
            "comision": f"{comision*100:.1f}%",
            "margen_config": f"{margen*100:.1f}%",
            "precio_sugerido": round(precio_venta),
            "precio_redondeado": round(precio_venta),
            "ganancia_neta": round(ganancia),
        }
        self._update_proyeccion(round(precio_venta), ganancia, costo_ars)
        self._update_iva(round(precio_venta), costo_ars, costo_flex, monto_comision)

    def _show_desglose(self, costo_unitario, costo_total, cantidad, comision, iva, cuotas, iibb, percepcion, flex, ganancia, margen_real):
        fmt = lambda v: f"${v:,.0f}"
        if cantidad > 1:
            self.desglose_labels["costo_unitario"].config(text=fmt(costo_unitario))
            self.desglose_name_labels["costo_unitario"].config(text="Costo unitario")
            self.desglose_name_labels["costo_total"].config(text=f"Costo total (\u00d7{cantidad})")
            self.desglose_labels["costo_total"].config(text=fmt(costo_total))
            self.desglose_name_labels["costo_total"].grid()
            self.desglose_labels["costo_total"].grid()
        else:
            self.desglose_name_labels["costo_unitario"].config(text="Costo del producto")
            self.desglose_labels["costo_unitario"].config(text=fmt(costo_unitario))
            self.desglose_name_labels["costo_total"].grid_remove()
            self.desglose_labels["costo_total"].grid_remove()
        self.desglose_labels["comision"].config(text=fmt(comision))
        self.desglose_labels["iva_comision"].config(text=fmt(iva))
        if cuotas > 0:
            self.desglose_labels["cuotas"].config(text=fmt(cuotas))
            self.desglose_name_labels["cuotas"].grid()
            self.desglose_labels["cuotas"].grid()
        else:
            self.desglose_name_labels["cuotas"].grid_remove()
            self.desglose_labels["cuotas"].grid_remove()
        self.desglose_labels["iibb"].config(text=fmt(iibb))
        self.desglose_labels["percepcion"].config(text=fmt(percepcion))
        self.desglose_labels["flex"].config(text=fmt(flex))
        color = GREEN if ganancia > 0 else RED
        self.desglose_labels["ganancia"].config(text=fmt(ganancia), fg=color)
        self.desglose_labels["margen_real"].config(text=f"{margen_real:.1f}%", fg=color)

    def _clear_results(self):
        self.lbl_precio_venta.config(text="\u2014")
        self.lbl_precio_round.config(text="\u2014")
        self.lbl_warning.config(text="")
        for lbl in self.desglose_labels.values():
            lbl.config(text="\u2014", fg=DARK_TEXT)
        self.desglose_name_labels["costo_unitario"].config(text="Costo del producto")
        self.desglose_name_labels["costo_total"].grid_remove()
        self.desglose_labels["costo_total"].grid_remove()
        self.desglose_name_labels["cuotas"].grid_remove()
        self.desglose_labels["cuotas"].grid_remove()
        for lbl in self.proy_labels.values():
            lbl.config(text="\u2014")
        self._clear_iva()

    def _update_proyeccion(self, precio_round, ganancia, costo_ars):
        ventas = max(1, int(self._parse(self.ventas_mes_var, 10)))
        fmt = lambda v: f"${v:,.0f}"
        self.proy_labels["facturacion"].config(text=fmt(precio_round * ventas))
        self.proy_labels["ganancia_mes"].config(text=fmt(ganancia * ventas))
        self.proy_labels["costo_mes"].config(text=fmt(costo_ars * ventas))

    # ── Config persistence ──────────────────────────────────────

    def _save_config(self):
        try:
            prov = self.proveedor_var.get()
            data = {
                "tipo_cambio": self._parse(self.tc_var),
                "multiplicador": self._parse(self.mult_var, 1.9),
                "cantidad": max(1, int(self._parse(self.cantidad_var, 1))),
                "cuotas": self.cuotas_var.get(),
                "categoria": self.categoria_var.get(),
                "comision": self._parse(self.comision_var, 16.5),
                "costo_flex": self._parse(self.costo_flex_var),
                "margen": self._parse(self.margen_var, 30.0),
                "ventas_mes": max(1, int(self._parse(self.ventas_mes_var, 10))),
                "iibb": self._parse(self.iibb_var, 3.0),
                "proveedor": prov,
                "ultimo_precio_andres": self.cfg.get("ultimo_precio_andres", ""),
                "ultimo_precio_saobernardo": self.cfg.get("ultimo_precio_saobernardo", ""),
            }
            current_precio = self.precio_var.get()
            if current_precio:
                data[f"ultimo_precio_{prov}"] = current_precio
            self.cfg.update(data)
            save_config(data)
        except OSError:
            pass

    # ── TC blue fetch ───────────────────────────────────────────

    def _fetch_tc_blue(self):
        self.lbl_tc_status.config(text="consultando...", fg="#888")
        self.btn_refresh_tc.config(state="disabled")

        def _do_fetch():
            try:
                req = Request(
                    "https://api.bluelytics.com.ar/v2/latest",
                    headers={"User-Agent": "CalculadoraML/1.0"},
                )
                with urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode())
                valor = float(data["blue"]["value_sell"])
                hora = datetime.now().strftime("%H:%M")
                self.after(0, lambda: self._apply_tc(valor, hora))
            except (URLError, KeyError, ValueError, OSError):
                self.after(0, self._tc_fetch_failed)

        threading.Thread(target=_do_fetch, daemon=True).start()

    def _apply_tc(self, valor, hora):
        self.tc_var.set(str(valor))
        self.lbl_tc_status.config(text=f"actualizado {hora}", fg=GREEN)
        self.btn_refresh_tc.config(state="normal")

    def _tc_fetch_failed(self):
        self.lbl_tc_status.config(text="sin conexión", fg=RED)
        self.btn_refresh_tc.config(state="normal")

    # ── Clipboard ───────────────────────────────────────────────

    def _copiar_precio(self):
        text = self.lbl_precio_round.cget("text")
        if text and text != "\u2014":
            self.clipboard_clear()
            self.clipboard_append(text.replace("$", "").replace(",", ""))
            self.status_var.set(f"Copiado: {text}")
            self.after(2000, lambda: self.status_var.set(""))

    # ── Historial ───────────────────────────────────────────────

    def _guardar_historial(self):
        if not self._last_calc:
            self.status_var.set("No hay cálculo válido para guardar")
            self.after(2000, lambda: self.status_var.set(""))
            return
        entries = load_historial()
        self._last_calc["fecha"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        entries.insert(0, self._last_calc)
        save_historial(entries)
        self.status_var.set("\U0001f4be Guardado en historial")
        self.after(2000, lambda: self.status_var.set(""))

    def _abrir_historial(self):
        win = tk.Toplevel(self)
        win.title("Historial de cálculos")
        win.configure(bg=WHITE)
        win.geometry("780x400")
        win.transient(self)

        cols = ("fecha", "prov", "input", "tc", "comision", "precio", "redondeado", "ganancia")
        headers = ("Fecha", "Prov.", "Precio in", "TC", "Com.", "Sugerido", "Redond.", "Ganancia")

        tree_frame = tk.Frame(win, bg=WHITE)
        tree_frame.pack(fill="both", expand=True, padx=8, pady=8)

        scroll = ttk.Scrollbar(tree_frame, orient="vertical")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", yscrollcommand=scroll.set)
        scroll.config(command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        widths = (120, 60, 90, 70, 55, 90, 90, 90)
        for col, hdr, w in zip(cols, headers, widths):
            tree.heading(col, text=hdr)
            tree.column(col, width=w, anchor="e" if col != "fecha" else "w")

        entries = load_historial()
        for e in entries:
            prov = "Andrés" if e.get("proveedor") == "andres" else "S.Bernardo"
            moneda = e.get("moneda_input", "ARS")
            precio_in = f"{moneda} {e.get('precio_input', 0):,.1f}"
            tc = f"${e['tipo_cambio']:,.0f}" if e.get("tipo_cambio") else "\u2014"
            tree.insert("", "end", values=(
                e.get("fecha", ""),
                prov,
                precio_in,
                tc,
                e.get("comision", ""),
                f"${e.get('precio_sugerido', 0):,}",
                f"${e.get('precio_redondeado', 0):,}",
                f"${e.get('ganancia_neta', 0):,}",
            ))

        btn_frame = tk.Frame(win, bg=WHITE)
        btn_frame.pack(fill="x", padx=8, pady=(0, 8))

        def limpiar():
            if messagebox.askyesno("Limpiar historial", "¿Eliminar todo el historial?", parent=win):
                save_historial([])
                for item in tree.get_children():
                    tree.delete(item)

        tk.Button(
            btn_frame, text="\U0001f5d1 Limpiar historial", font=("Helvetica", 11, "bold"),
            bg=RED, fg=WHITE, activebackground="#990000", activeforeground=WHITE,
            bd=0, padx=12, pady=4, cursor="hand2", command=limpiar,
        ).pack(side="left")

        tk.Button(
            btn_frame, text="Cerrar", font=("Helvetica", 11),
            bg=LIGHT_BG, fg=DARK_TEXT, bd=0, padx=12, pady=4,
            cursor="hand2", command=win.destroy,
        ).pack(side="right")


if __name__ == "__main__":
    app = CalculadoraML()
    app.mainloop()
