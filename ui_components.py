"""Shared themed widgets for RX100 Studio."""
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

import design_tokens as tokens
from studio_style import configure_elements, symbol


def themed(widget, **roles):
    widget.theme_roles = roles
    return widget


def apply_colors(widget, palette):
    if roles := getattr(widget, "theme_roles", None):
        widget.configure(**{option: palette[role] for option, role in roles.items()})
    if icon := getattr(widget, "studio_icon", None):
        name, role = icon
        widget.icon_photo = ImageTk.PhotoImage(symbol(name, palette[role]), master=widget)
        widget.configure(image=widget.icon_photo)
    for child in widget.winfo_children():
        apply_colors(child, palette)


def frame(parent, *, surface="panel", **kwargs):
    return themed(tk.Frame(parent, **kwargs), bg=surface)


def label(parent, text="", *, kind="body", color="text", surface="panel", **kwargs):
    typography = tokens.TYPE[kind]
    widget = tk.Label(parent, text=text, font=typography.tk, **kwargs)
    return themed(widget, bg=surface, fg=color)


def heading(parent, title):
    label(parent, title.upper(), kind="eyebrow", color="muted", anchor="w").pack(
        fill="x", padx=tokens.SECTION_PADDING[0], pady=tokens.SECTION_PADDING[1])


def divider(parent):
    return frame(parent, surface="divider", height=tokens.BORDER)


def button(parent, text, action, *, primary=False, compact=False, icon=None, **kwargs):
    style = "Primary.TButton" if primary else "Tool.TButton" if compact else "Studio.TButton"
    if compact:
        kwargs.setdefault("width", 0)
    widget = ttk.Button(parent, text=text, command=action, style=style, **kwargs)
    if icon:
        widget.studio_icon = (icon, "accent_text" if primary else "secondary")
        widget.configure(compound="left", text="  " + text)
    widget.bind("<Return>", lambda _: widget.invoke())
    return widget


def slider(parent, variable, low, high, step, changed):
    """Use a native scale with discrete steps for both dragging and keys."""
    def move(value):
        value = min(high, max(low, round(float(value) / step) * step))
        variable.set(round(value, 6))
        changed()
        return "break"

    control = ttk.Scale(parent, variable=variable, from_=low, to=high, orient="horizontal",
                        takefocus=True, command=move, style="Studio.Horizontal.TScale")
    for key, delta in (("Left", -step), ("Right", step), ("Down", -step), ("Up", step)):
        control.bind(f"<{key}>", lambda _, d=delta: move(variable.get() + d))
    control.bind("<Home>", lambda _: move(low))
    control.bind("<End>", lambda _: move(high))
    return control


def select(parent, variable, values, width=None):
    options = {} if width is None else {"width": width}
    return ttk.Combobox(parent, textvariable=variable, values=values, state="readonly",
                        style="Studio.TCombobox", font=tokens.TYPE["body"].tk, **options)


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
    configure_elements(style, colors)
    style.configure("Project.Treeview", background=colors["panel"], fieldbackground=colors["panel"],
                    foreground=colors["text"], borderwidth=0, rowheight=tokens.PROJECT_ROW,
                    font=tokens.TYPE["body"].tk)
    style.layout("Project.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.configure("Project.Treeview.Item", padding=(tokens.SPACE[2], 0))
    style.layout("Project.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}),
        ("Treeitem.text", {"side": "left", "sticky": "nswe"})]})])
    style.map("Project.Treeview", background=[("selected", colors["selection"])],
              foreground=[("selected", colors["text"])])
    style.configure("Studio.TCheckbutton", font=tokens.TYPE["body"].tk, background=colors["panel"],
                    foreground=colors["text"], indicatorbackground=colors["control"],
                    indicatorforeground=colors["accent"], focuscolor=colors["focus"],
                    focusthickness=tokens.FOCUS_BORDER, padding=tokens.ROW_PADDING)
    style.map("Studio.TCheckbutton", background=[("active", colors["control"])],
              foreground=[("disabled", colors["disabled"])])
