"""Reusable Tk widgets for Flynn Studio AI."""
import tkinter as tk
from tkinter import ttk, font

BG, PANEL, INSET = '#10141D', '#1A2130', '#111926'
TXT, MUTED, MINT = '#F0F3FC', '#A6B2C9', '#73E0C1'
LIGHT, LINE = '#283347', '#334156'
COLORS = ('#92BAFF','#C8AEFF','#F7BC87',MINT)
FACE = 'Segoe UI'

def rounded(c, w, h, r, color, border=None):
    r = min(r, w/2, h/2)
    return c.create_polygon(1,r,1,1,r,1,w-r,1,w-1,1,w-1,r,w-1,h-r,
                            w-1,h-1,w-r,h-1,r,h-1,1,h-1,1,h-r,
                            smooth=True, splinesteps=20, fill=color,
                            outline=border or color, width=1)

class Action(tk.Canvas):
    def __init__(self,parent,text,command,accent=False,**kw):
        self.f = font.Font(family=FACE,size=kw.pop('size',10),weight='bold')
        self.caption, self.action, self.primary = text,command,accent
        self.hot = self.focused = False
        self.on = kw.pop("state","normal") != "disabled"
        self.color = kw.pop("color",None)
        super().__init__(parent,bg=parent.cget("bg"),highlightthickness=0,
                         bd=0,takefocus=1,cursor='hand2',
                         width=kw.pop('width',self.f.measure(text)+26),
                         height=kw.pop('height',self.f.metrics('linespace')+16),**kw)
        self.bind('<Configure>',self.draw)
        for event,attr,val in [('<Enter>','hot',True),('<Leave>','hot',False),
                               ('<FocusIn>','focused',True),('<FocusOut>','focused',False)]:
            self.bind(event,lambda e,a=attr,v=val:self.flag(a,v))
        for event in ('<ButtonRelease-1>','<Return>','<space>'):
            self.bind(event,self.invoke)
    def flag(self,attr,val):
        setattr(self,attr,val)
        self.draw()
    def enable(self,on):
        self.on=on
        self.configure(cursor='hand2' if on else 'arrow',takefocus=on)
        self.draw()
    def draw(self,e=None):
        self.delete('all')
        w,h=self.winfo_width(),self.winfo_height()
        if w<5: return
        fill=('#9BEEDA' if self.hot else MINT) if self.primary else ('#3A4861' if self.hot else LIGHT)
        rounded(self,w,h,12,fill if self.on else INSET,MINT if self.focused else None)
        ink=('#09261F' if self.primary else (self.color or TXT)) if self.on else '#75849B'
        self.create_text(w/2,h/2,text=self.caption,fill=ink,font=self.f)
    def invoke(self,event=None):
        if self.on:
            self.action()
        return 'break'

def button(parent,text,command,accent=False,**kw):
    return Action(parent,text,command,accent,**kw)

def card(parent):
    outer=tk.Canvas(parent,bd=0,highlightthickness=0,bg=parent['bg'],width=10,height=10)
    outer.pack(fill='x',pady=(0,9))
    inner=tk.Frame(outer,bg=PANEL)
    wid=outer.create_window(15,12,anchor='nw',window=inner)
    def size(e=None):
        w=outer.winfo_width()
        h=inner.winfo_reqheight()+24
        if w<10:return
        outer.itemconfigure(wid,width=max(1,w-30))
        if int(outer['height'])!=h:outer.configure(height=h)
        outer.delete('plate')
        item=rounded(outer,w,h,20,PANEL)
        outer.addtag_withtag('plate',item)
        outer.tag_lower(item)
    outer.bind('<Configure>',size)
    inner.bind('<Configure>',size)
    return inner

def label(parent,text='',size=10,color=TXT,bold=False,**kwargs):
    return tk.Label(parent,text=text,font=(FACE,size,'bold' if bold else 'normal'),
                    fg=color,bg=parent['bg'],bd=0,**kwargs)

def combo(parent,var,values,width,fn=None):
    box=ttk.Combobox(parent,textvariable=var,values=values,state='readonly',width=width,font=(FACE,10))
    if fn: box.bind('<<ComboboxSelected>>',lambda e:fn())
    box.bind('<MouseWheel>',lambda e:'break')
    return box

def init_theme(root):
    root.configure(bg=BG)
    root.option_add('*Font','{Segoe UI} 10')
    root.option_add('*TCombobox*Listbox.background',INSET)
    root.option_add('*TCombobox*Listbox.foreground',TXT)
    root.option_add('*TCombobox*Listbox.selectBackground',LINE)
    style=ttk.Style(root)
    style.theme_use('clam')
    style.configure('.',background=PANEL,foreground=TXT,fieldbackground=INSET,
                    bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,focuscolor=MINT,
                    insertcolor=TXT,arrowcolor=MUTED,font=(FACE,10))
    for name in ['TEntry','TCombobox','TSpinbox']:
        style.configure(name,padding=(7,6),foreground=TXT,selectforeground=TXT,selectbackground=LINE)
        style.map(name,fieldbackground=[('readonly',INSET),('disabled',PANEL)],
                  foreground=[('disabled','#8290A4'),('readonly',TXT)],
                  bordercolor=[('focus',MINT)],background=[('active',LINE)])
    style.configure('TScrollbar',troughcolor=BG,background=LINE,arrowsize=12)
    style.configure('Treeview',background=INSET,fieldbackground=INSET,
                    rowheight=max(28,font.Font(family=FACE,size=10).metrics('linespace')+9))
    style.configure('Treeview.Heading',background=LIGHT,font=(FACE,10,'bold'))
    style.map('Treeview',background=[('selected','#264C4B')],foreground=[('selected',MINT)])
    style.map('Treeview.Heading',background=[('active',LINE)])
    style.map('TCheckbutton',background=[('active',LIGHT)])
