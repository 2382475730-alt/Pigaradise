"""Shared Tk controls, type and surfaces for the native research workbench."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from .display import FONT, px
from .startup import _FRAME_SIZE, _FRAMES

BASE = '#f5f5f7'
SOFT = '#f5f5f7'
INK = '#1d1d1f'
MUTED = '#626267'
ACCENT = '#272729'
SELECTED = '#e9e9ed'
RULE = '#e6e6e9'



def _surface(radius, fill, outline=None, background=None, stroke=1):
    # Tiny stretchable UI primitives. Supersampling keeps corners smooth on Windows Tk.
    side = 2 * radius + 4
    image = Image.new('RGBA', (side * 4, side * 4), background or (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, side * 4 - 1, side * 4 - 1), radius=radius * 4,
                           fill=fill, outline=outline, width=stroke * 4)
    return image.resize((side, side), Image.Resampling.LANCZOS)


def card_corners(card, radius=14, surround=BASE, border=None):
    """Mask the corners of a padded white surface without changing its layout manager."""
    radius = px(radius)
    root = card.winfo_toplevel()
    if not hasattr(root, '_card_images'):
        root._card_images = {}
    key = (radius, surround, border, card['bg'])
    if key not in root._card_images:
        shape = _surface(radius, card['bg'], border, surround)
        far = shape.width - radius
        root._card_images[key] = [
            ImageTk.PhotoImage(shape.crop((x, y, x + radius, y + radius)), master=root)
            for x, y in ((0, 0), (far, 0), (0, far), (far, far))]
    if not hasattr(card, '_corners'):
        card._corners = []
        for pos in ('nw', 'ne', 'sw', 'se'):
            item = tk.Label(card, bd=0, padx=0, pady=0, highlightthickness=0, bg=surround)
            item.place(relx=int('e' in pos), rely=int('s' in pos), anchor=pos, bordermode='outside')
            card._corners.append(item)
    for item, image in zip(card._corners, root._card_images[key]):
        item.configure(image=image)
        item.lift()


def _control(root, style, name, radius, normal, hover, *, kind='Button', selected=None, pressed=None, surround=BASE):
    """Skin native ttk controls while retaining their focus, shortcuts and disabled states."""
    radius = px(radius)
    def surface(color, outline=None):
        image = ImageTk.PhotoImage(_surface(radius, color, outline, surround), master=root)
        root._control_images.append(image)
        return image

    states = [('disabled', surface('#efeff1'))]
    if selected:
        states += [('selected', 'focus', surface(selected, '#9289af')), ('selected', surface(selected))]
    states += [('pressed', surface(pressed or '#dcdcde')), ('focus', surface(normal, '#9289af')),
               ('active', surface(hover))]
    element = 'Swine.' + name
    style.element_create(element, 'image', surface(normal), *states, border=radius, padding=0, sticky='nswe')
    label = (kind + '.label', {'sticky': 'nswe'})
    padding = (kind + '.padding', {'sticky': 'nswe', 'children': [label]})
    style.layout(name, [(element, {'sticky': 'nswe', 'children': [padding]})])


def apply_theme(root):
    root.configure(bg=BASE)
    root.option_add('*TCombobox*Listbox.font', (FONT, 10))
    root.option_add('*TCombobox*Listbox.selectBackground', SELECTED)
    root.option_add('*TCombobox*Listbox.selectForeground', INK)
    root.option_add('*TCombobox.font', (FONT, 10))
    root.option_add('*TEntry.font', (FONT, 10))
    style = ttk.Style(root)
    style.theme_use('clam')
    root._control_images = []
    style.configure('.', font=(FONT, 10), background=BASE, foreground=INK, selectbackground=SELECTED,
                    selectforeground=INK, bordercolor=RULE, lightcolor=BASE, darkcolor=BASE, focuscolor=ACCENT)
    style.configure('TLabel', background=BASE, foreground=INK)
    style.configure('Title.TLabel', font=(FONT, 17, 'bold'))
    style.configure('Heading.TLabel', font=(FONT, 12, 'bold'))
    style.configure('Sub.TLabel', foreground=MUTED)
    for name, fg, bg, active in (
        ('TButton', INK, '#eaeaec', '#dedee1'),
        ('Accent.TButton', 'white', ACCENT, '#444447'),
        ('Quiet.TButton', INK, '#efeff2', '#e3e3e6'),
        ('Toolbar.TButton', '#535357', 'white', '#f2f2f4'),
    ):
        pressed = '#111113' if fg == 'white' else None
        _control(root, style, name, 10, bg, active, pressed=pressed,
                 surround='white' if name == 'Toolbar.TButton' else BASE)
        if name != 'Toolbar.TButton':
            _control(root, style, 'Card.' + name, 10, bg, active, pressed=pressed, surround='white')
        style.configure(name, padding=px((12, 6)), width=0, relief='flat', borderwidth=0,
                        foreground=fg, anchor='center')
        style.map(name, foreground=[('disabled', '#838387')])
    _control(root, style, 'Nav.TButton', 12, SOFT, '#ededf0', selected='white', surround=SOFT)
    style.configure('Nav.TButton', font=(FONT, 11), padding=px((21, 6)), foreground=MUTED, width=0)
    style.map('Nav.TButton', foreground=[('selected', INK), ('active', INK)],
              font=[('selected', (FONT, 11, 'bold'))])
    _control(root, style, 'Link.TButton', 11, 'white', SOFT, surround='white')
    style.configure('Link.TButton', foreground='#49494d', padding=px((8, 4)), width=0)
    style.map('Link.TButton', foreground=[('disabled', '#85858c'), ('active', INK)])
    for name in ('TEntry', 'TCombobox', 'TSpinbox'):
        style.configure(name, padding=px((6, 5)), foreground=INK, background='white',
                        fieldbackground='white', lightcolor='white', darkcolor='white',
                        arrowcolor=ACCENT, bordercolor='#ceced2')
        style.map(name, fieldbackground=[('readonly', 'white')],
                  bordercolor=[('focus', ACCENT)], foreground=[('readonly', INK)],
                  selectforeground=[('readonly', INK)], selectbackground=[('readonly', 'white')])
    style.configure('TNotebook', borderwidth=0, tabmargins=(0, 0, 0, 8), background=BASE)
    style.layout('TNotebook', [('Notebook.padding', {'sticky': 'nswe'})])
    _control(root, style, 'TNotebook.Tab', 10, BASE, SELECTED, kind='Notebook', selected='white')
    style.configure('TNotebook.Tab', padding=px((16, 7)), borderwidth=0, background=BASE, foreground=MUTED)
    style.map('TNotebook.Tab', foreground=[('selected', INK), ('active', INK)],
              padding=[('selected', px((16, 7)))], expand=[('selected', (0, 0, 0, 0))])
    style.layout('Main.TNotebook.Tab', [])
    style.configure('Main.TNotebook', tabmargins=0, borderwidth=0)
    style.configure('Treeview', rowheight=px(30), font=(FONT, 10), foreground=INK, background='white',
                    fieldbackground='white', borderwidth=0, relief='flat')
    style.map('Treeview', background=[('selected', SELECTED)], foreground=[('selected', '#121214')])
    style.configure('Treeview.Heading', font=(FONT, 10, 'bold'), padding=px((6, 6)), background=SOFT,
                    foreground='#525256', borderwidth=0, relief='flat', lightcolor=SOFT, darkcolor=SOFT)
    style.map('Treeview.Heading', background=[('active', '#e6e6e8')])
    style.configure('TRadiobutton', background='white', indicatorbackground='white', padding=3)
    style.map('TRadiobutton', background=[('active', SOFT)], indicatorbackground=[('selected', ACCENT)])
    _control(root, style, 'Peer.Toolbutton', 9, SELECTED, '#efeff1', kind='Radiobutton', selected='white', surround=SELECTED)
    style.configure('Peer.Toolbutton', padding=px((12, 5)), width=0, font=(FONT, 10), foreground=MUTED)
    style.map('Peer.Toolbutton', foreground=[('selected', INK), ('active', INK)],
              font=[('selected', (FONT, 10, 'bold'))])
    _control(root, style, 'Segment.TRadiobutton', 10, BASE, '#e9e9ed', kind='Radiobutton', selected='#e3e3e8')
    _control(root, style, 'Card.Segment.TRadiobutton', 10, 'white', '#e9e9ed',
             kind='Radiobutton', selected='#e3e3e8', surround='white')
    style.configure('Segment.TRadiobutton', padding=px((11, 5)), borderwidth=0, relief='flat', foreground=MUTED)
    style.map('Segment.TRadiobutton', foreground=[('selected', INK), ('disabled', '#828287')])
    for name in ('Vertical.TScrollbar', 'Horizontal.TScrollbar'):
        style.configure(name, arrowsize=px(12), background='#cbcbce', troughcolor=BASE,
                        arrowcolor=MUTED, lightcolor='#cbcbce', darkcolor='#cbcbce', borderwidth=0)


def app_bar(root, sprite=None):
    bar = tk.Frame(root, bg='white', height=px(66), padx=px(18))
    bar.pack(fill='x')
    bar.pack_propagate(False)
    if _FRAMES.is_file():
        if sprite is not None:
            mark = sprite.crop((0, 0, _FRAME_SIZE, _FRAME_SIZE))
        else:
            with Image.open(_FRAMES) as sheet:
                mark = sheet.crop((0, 0, _FRAME_SIZE, _FRAME_SIZE)).convert('RGBA')
        mark = mark.crop(mark.getbbox())
        mark.thumbnail((px(38), px(38)), Image.Resampling.LANCZOS)
        root.brand_icon = ImageTk.PhotoImage(mark, master=root)
        root.iconphoto(True, root.brand_icon)
        tk.Label(bar, image=root.brand_icon, bd=0, bg='white').pack(side='left', padx=px((5, 8)))
    tk.Label(bar, text='猪逻辑公园', font=(FONT, 14, 'bold'), bg='white', fg=INK).pack(side='left')
    band = tk.Frame(bar, bg=SOFT, padx=px(9), pady=px(4))
    band.place(relx=.5, rely=.5, anchor='center')
    nav = tk.Frame(band, bg=SOFT)
    nav.pack()
    card_corners(band, 10, 'white')
    tools = tk.Menu(bar, tearoff=False, font=(FONT, 11))
    for label, command in [('研究报告', root.open_reports), ('数据与核验', root.open_data),
                           ('导出目录', root.open_exports), ('使用说明', root.open_guide)]:
        tools.add_command(label=label, command=command)

    reduced = tk.BooleanVar(root, value=not root.motion_enabled)
    tools.add_separator()
    tools.add_checkbutton(label='减少动态效果', variable=reduced,
                          command=lambda: setattr(root, 'motion_enabled', not reduced.get()))

    def show_tools():
        tools.tk_popup(more.winfo_rootx(), more.winfo_rooty() + more.winfo_height())

    more = ttk.Button(bar, text='资料与工具  ⌄', command=show_tools, style='Toolbar.TButton', cursor='hand2')
    more.pack(side='right')
    root.live_button = ttk.Button(bar, text='数据更新', style='Toolbar.TButton', command=root.open_live, cursor='hand2')
    root.live_button.pack(side='right')
    root.bind('<F5>', lambda _: root.open_live('status').reload() if root.panel else None)
    tk.Frame(root, bg=RULE, height=1).pack(fill='x')
    return nav


def attach_tabs(nav, pages):
    items = {}
    for index, tab in enumerate(pages.tabs()):
        button = ttk.Button(nav, text=pages.tab(tab, 'text'), command=lambda t=tab: pages.select(t),
                            style='Nav.TButton', cursor='hand2')
        button.pack(side='left', padx=2)
        button.bind('<Return>', lambda _, t=tab: pages.select(t))
        pages.winfo_toplevel().bind(f'<Control-Key-{index+1}>', lambda _, t=tab: pages.select(t))
        items[tab] = button

    def select(_=None):
        root = pages.winfo_toplevel()
        if getattr(root, 'drawer', None) and root.drawer.winfo_exists():
            root.drawer.dismiss()
        for tab, button in items.items():
            button.state(['selected' if tab == pages.select() else '!selected'])
    pages.bind('<<NotebookTabChanged>>', select, add='+')
    select()
