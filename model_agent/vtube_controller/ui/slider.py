from __future__ import annotations

import tkinter as tk


class Slider(tk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        *,
        name: str,
        initial: float = 0.0,
        min_val: float = -1.0,
        max_val: float = 1.0,
        resolution: float = 0.01,
        on_change=None,
    ) -> None:
        super().__init__(master)
        self.name = name
        self._on_change_cb = on_change

        self.var = tk.DoubleVar(value=float(initial))

        self.label = tk.Label(self, text=name)
        self.label.pack(side=tk.LEFT, padx=6)

        self.scale = tk.Scale(
            self,
            from_=float(min_val),
            to=float(max_val),
            orient=tk.HORIZONTAL,
            resolution=float(resolution),
            variable=self.var,
            command=self._on_scale_changed,
            length=240,
        )
        self.scale.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.value_label = tk.Label(self, text=f"{self.var.get():.2f}")
        self.value_label.pack(side=tk.LEFT, padx=6)

    def _on_scale_changed(self, value_str: str) -> None:
        try:
            val = float(value_str)
        except Exception:
            return
        self.value_label.config(text=f"{val:.2f}")
        if callable(self._on_change_cb):
            self._on_change_cb(self.name, val)
