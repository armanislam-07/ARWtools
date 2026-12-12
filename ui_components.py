"""Shared themed widgets for RX100 Studio."""
import tkinter as tk
from tkinter import ttk

import design_tokens as tokens


def themed(widget, **roles):
    widget.theme_roles = roles
    return widget


def apply_colors(widget, palette):
    if roles := getattr(widget, "theme_roles", None):
        widget.configure(**{option: palette[role] for option, role in roles.items()})
    for child in widget.winfo_children():
        apply_colors(child, palette)


def frame(parent, *, surface="panel", **kwargs):
    return themed(tk.Frame(parent, **kwargs), bg=surface)


def label(parent, text="", *, kind="body", color="text", surface="panel", **kwargs):
    typography = tokens.TYPE[kind]
    widget = tk.Label(parent, text=text, font=typography.tk, **kwargs)
    return themed(widget, bg=surface, fg=color)


def heading(parent, title):
    label(parent, title, kind="section", anchor="w").pack(
        fill="x", padx=tokens.SECTION_PADDING[0], pady=tokens.SECTION_PADDING[1])


def divider(parent):
    return frame(parent, surface="divider", height=tokens.BORDER)


def button(parent, text, action, *, primary=False, **kwargs):
    style = "Primary.TButton" if primary else "Studio.TButton"
    widget = ttk.Button(parent, text=text, command=action, style=style, **kwargs)
    widget.bind("<Return>", lambda _: widget.invoke())
    return widget


def select(parent, variable, values, width=None):
    options = {} if width is None else {"width": width}
    return ttk.Combobox(parent, textvariable=variable, values=values, state="readonly",
                        style="Studio.TCombobox", **options)


def scrollbar(parent, view, orientation="vertical"):
    return ttk.Scrollbar(parent, command=view, orient=orientation, takefocus=False,
                         style=f"Studio.{orientation.capitalize()}.TScrollbar")


def checkbutton(parent, text, variable):
    return ttk.Checkbutton(parent, text=text, variable=variable, style="Studio.TCheckbutton")


def modal(parent, title, return_focus):
    dialog = themed(tk.Toplevel(parent), bg="panel")
    dialog.title(title)
    dialog.transient(parent)
    dialog.configure(padx=tokens.DIALOG_PADDING, pady=tokens.DIALOG_PADDING)
    dialog.resizable(False, False)

    def dismiss(_event=None):
        dialog.destroy()
        parent.after_idle(return_focus.focus_set)
        return "break"

    dialog.protocol("WM_DELETE_WINDOW", dismiss)
    dialog.bind("<Escape>", dismiss)
    dialog.grab_set()
    return dialog, dismiss


def configure_styles(style, colors):
    for name, surface, foreground, border, padding in (
        ("Studio.TButton", "control", "text", "border", tokens.CONTROL_PADDING),
        ("Primary.TButton", "accent", "accent_text", "accent", tokens.CONTROL_PADDING),
        ("Look.TButton", "panel", "secondary", "divider", tokens.CARD_PADDING),
        ("Selected.Look.TButton", "selection", "text", "accent", tokens.CARD_PADDING),
    ):
        style.configure(name, font=tokens.TYPE["label" if name == "Primary.TButton" else "body"].tk,
                        background=colors[surface], foreground=colors[foreground],
                        bordercolor=colors[border], lightcolor=colors[surface],
                        darkcolor=colors[surface], focuscolor=colors["focus"],
                        focusthickness=tokens.FOCUS_BORDER, padding=padding)
        style.map(name, background=[("disabled", colors["panel"]), ("pressed", colors["pressed"]),
                                    ("active", colors["hover" if surface == "accent" else "control"])],
                  foreground=[("disabled", colors["disabled"]), ("pressed", colors["text"]),
                              ("active", colors[foreground])],
                  bordercolor=[("focus", colors["focus"]), ("active", colors["accent"])])
    style.configure("Studio.TCombobox", font=tokens.TYPE["body"].tk,
                    fieldbackground=colors["control"], background=colors["control"],
                    foreground=colors["text"], arrowcolor=colors["secondary"],
                    bordercolor=colors["border"], lightcolor=colors["control"],
                    darkcolor=colors["control"], padding=tokens.SELECT_PADDING)
    style.map("Studio.TCombobox", fieldbackground=[("readonly", colors["control"])],
              foreground=[("readonly", colors["text"])],
              selectbackground=[("readonly", colors["selection"])],
              selectforeground=[("readonly", colors["text"])],
              bordercolor=[("focus", colors["focus"]), ("active", colors["accent"])])
    style.configure("Studio.TCheckbutton", font=tokens.TYPE["body"].tk, background=colors["panel"],
                    foreground=colors["text"], indicatorbackground=colors["control"],
                    indicatorforeground=colors["accent"], focuscolor=colors["focus"],
                    focusthickness=tokens.FOCUS_BORDER, padding=tokens.ROW_PADDING)
    style.map("Studio.TCheckbutton", background=[("active", colors["control"])],
              foreground=[("disabled", colors["disabled"])])
    for orientation in ("Vertical", "Horizontal"):
        name = f"Studio.{orientation}.TScrollbar"
        style.configure(name, background=colors["control"], troughcolor=colors["base"],
                        arrowcolor=colors["secondary"], bordercolor=colors["divider"],
                        lightcolor=colors["control"], darkcolor=colors["control"])
        style.map(name, background=[("active", colors["selection"])],
                  lightcolor=[("active", colors["selection"])],
                  darkcolor=[("active", colors["selection"])])
