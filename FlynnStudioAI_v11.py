"""Flynn Studio AI 1.1. Local four-part arranger for Windows."""
import json
import os
from pathlib import Path
import queue
import random
import re
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import wave
from array import array

import flynn_core as core
import flynn_variations as variations
import flynn_samples as samples
from flynn_browser import open_browser
from flynn_ref_ui import open_reference
from flynn_ui import (BG,PANEL,INSET,TXT,MUTED,MINT,LIGHT,LINE,COLORS,FACE,
                      label,button,combo,init_theme,card)

MAJOR=(0,2,4,5,7,9,11)
PARTS=core.PARTS
NAMES=('Melody','Chords','Drums','808 bass')
HITS={36:'Kick',38:'Snare',42:'Closed hat',46:'Open hat',49:'Crash'}
HERE=Path(__file__).resolve().parent
PACK=HERE.parent/'FlynnStudioAI_v10_Release'/'FlynnStudioAI_v10_SoundLibrary'
TEMPLATE=Path.home()/'FlynnStudioAI'/'Clean template v0.6'/'Flynn_Clean_Trap_16bars.flp'
if core.TEMPLATE.is_file(): TEMPLATE=core.TEMPLATE
def read_audio(path):
    match=re.search(r'(?:^|[^A-Za-z0-9])([A-Ga-g])([#b]?)([0-8])(?=$|[^0-9A-Za-z])',Path(path).stem)
    root=60
    if match:
        root=(int(match[3])+1)*12+core.KEYS.index(match[1].upper())+{'':0,'b':-1,'#':1}[match[2]]
    return core.PREVIEW_RATE,samples.read_sample(path,core.PREVIEW_RATE,8),root

def validate_num(text,low,high,field):
    if not text.isdecimal() or len(text)>7 or not low<=int(text)<=high:
        raise ValueError(f'{field} must be a whole number from {low} to {high}.')
    return int(text)

def row(parent):
    f=tk.Frame(parent,bg=parent['bg'])
    f.pack(fill='x')
    return f

def left(widget,gap=7):
    widget.pack(side='left',padx=(0,gap))
    return widget

def right(widget,gap=7):
    widget.pack(side='right',padx=(gap,0))
    return widget

class Studio:
    def __init__(self,root):
        self.root=root
        self.home=HERE
        init_theme(root)
        root.title("Flynn Studio AI 1.1")
        self.u=max(1,root.winfo_fpixels('1i')/96)
        sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
        w,h=min(sw-30,int(1160*self.u)),min(sh-95,int(850*self.u))
        root.geometry(f'{w}x{h}')
        root.minsize(min(w,790),min(h,530))
        self.status=tk.StringVar(value='Ready')
        self.key=tk.StringVar(value='A')
        self.mode=tk.StringVar(value='Minor')
        self.genre=tk.StringVar(value='Trap')
        self.bpm=tk.StringVar(value='140')
        self.idea=tk.StringVar(value='808')
        self.source=None
        self.history=[[] for _ in PARTS]
        self.seeds=[[] for _ in PARTS]
        self.signature=None
        self.sounds=[tk.StringVar(value=n) for n in core.SOUND_BANK]
        self.custom=[{} for _ in PARTS]
        self.kit={}
        self.plan=core.parse_plan(core.PRESETS['Street session'])
        self.request=core.PRESETS['Street session']
        self.library=samples.Library([])
        self.settings=HERE/'library-folders.json'
        self.roots=[str(PACK)] if PACK.is_dir() else []
        try:
            saved=json.loads(self.settings.read_text(encoding='utf-8'))
            if isinstance(saved,list):
                self.roots=list(dict.fromkeys(self.roots+[p for p in saved if isinstance(p,str)]))
        except (OSError,ValueError): pass
        self.events=queue.Queue()
        self.audio=None
        self.cancel=threading.Event()
        self.scan_id=0
        self.dest=Path.home()/'FlynnStudioAI'/'Beats v1.1'
        self.last=None
        self.drum_title=tk.StringVar(value='Kit details')
        self.scan_title=tk.StringVar(value='Indexing WAVs…')
        self.root.report_callback_exception=lambda t,e,tb:self.info(str(e),True)
        self.layout()
        self.refresh()
        self.rescan()
        self.pump()
        root.bind('<Control-s>',lambda e:self.export())
        root.bind('<Escape>',lambda e:self.stop())
        root.protocol('WM_DELETE_WINDOW',self.close)

    def info(self,s,err=False):
        self.notice.config(fg='#FFAC96' if err else MINT)
        self.status.set(s)

    def async_job(self,fn,done,onerr=None):
        def worker():
            try:
                val=fn()
                self.events.put(lambda:done(val))
            except Exception as e:
                self.events.put(lambda msg=str(e):onerr(msg) if onerr else self.info(msg,True))
        threading.Thread(target=worker,daemon=True).start()

    def pump(self):
        self.root.after(60,self.pump)
        while not self.events.empty():
            self.events.get_nowait()()

    def rescan(self,callback=None):
        self.scan_id+=1
        ident=self.scan_id
        roots=self.roots.copy()
        self.scan_title.set('Indexing WAVs…')
        def finish(lib):
            if ident==self.scan_id:
                self.library=lib
                self.scan_title.set(f'{len(lib.paths):,} WAVs'+(f'   ·   {len(lib.errors)} skipped' if lib.errors else ''))
            if callback:callback()
        if callback:core.write_json(self.settings,roots)
        self.async_job(lambda:samples.scan_library(roots),finish)

    def layout(self):
        r=self.root
        top=row(r)
        top.configure(padx=18,pady=12)
        mark=left(tk.Canvas(top,width=39,height=37,bg=BG,highlightthickness=0),10)
        for i,a in enumerate((4,9,15,7,11,4)):
            mark.create_line(4+i*6,18-a,4+i*6,18+a,width=4,fill=MINT,capstyle='round')
        left(label(top,'Flynn Studio AI',17,TXT,True))
        left(label(top,'1.1',10,MINT,True))
        right(button(top,'Reference',lambda:open_reference(self)))
        right(button(top,'Sound library',lambda:open_browser(self)))
        right(label(top,textvariable=self.scan_title,color=MUTED),12)
        foot=tk.Frame(r,bg=INSET,padx=18,pady=10)
        foot.pack(fill='x',side='bottom')
        transport=row(foot)
        left(button(transport,'Play loop',lambda:self.play(loop=True),True))
        left(button(transport,'Play song',self.play))
        left(button(transport,'Stop',self.stop))
        right(button(transport,'Export MIDI',self.export,True),0)
        right(button(transport,'More exports',self.exports))
        right(button(transport,'Arrange',self.arrange))
        self.notice=label(foot,textvariable=self.status,color=MINT,anchor='w',justify='left')
        self.notice.pack(fill='x',pady=(6,0))
        foot.bind('<Configure>',lambda e:self.notice.config(wraplength=max(360,e.width-42)))
        area=row(r)
        area.pack_configure(expand=True,fill='both')
        sc=tk.Canvas(area,bg=BG,bd=0,highlightthickness=0)
        vs=ttk.Scrollbar(area,command=sc.yview)
        hs=ttk.Scrollbar(area,orient='horizontal',command=sc.xview)
        vs.pack(side='right',fill='y')
        sc.pack(fill='both',expand=True)
        sc.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        content=tk.Frame(sc,bg=BG,padx=16,pady=3)
        pane=sc.create_window(0,0,anchor='nw',window=content)
        def resize(e=None):
            target=max(int(920*self.u),sc.winfo_width())
            sc.itemconfigure(pane,width=target)
            sc.configure(scrollregion=sc.bbox('all'))
            if target>sc.winfo_width():
                if not hs.winfo_manager():hs.pack(side='bottom',fill='x',before=sc)
            elif hs.winfo_manager(): hs.pack_forget()
        sc.bind('<Configure>',resize)
        content.bind('<Configure>',resize)
        r.bind('<MouseWheel>',lambda e:sc.yview_scroll(-int(e.delta/120),'units') if sc.bbox('all')[3]>sc.winfo_height() else None)
        base=card(content)
        setup=row(base)
        self.inputs=[]
        for name,var,values,width in [('Style',self.genre,core.STYLES,13),('Key',self.key,core.KEYS,4),
                                      ('Scale',self.mode,('Minor','Major'),7),('BPM',self.bpm,None,5),
                                      ('Idea',self.idea,None,7)]:
            left(label(setup,name,10,MUTED),5)
            box=combo(setup,var,values,width,self.refresh) if values else ttk.Entry(setup,textvariable=var,width=width)
            if not values:
                box.bind('<Return>',lambda e:self.refresh())
                box.bind('<FocusOut>',lambda e:self.refresh())
            self.inputs.append(left(box,13))
        right(button(setup,'New beat',self.new,True),0)
        harmony=row(base)
        harmony.pack_configure(pady=(10,0))
        self.chords=left(label(harmony,'',12,MINT,True))
        self.summary=right(label(harmony,'',10,MUTED),0)
        self.grids=[];self.counts=[];self.boxes=[];self.undos=[]
        for i,name in enumerate(NAMES):
            frame=card(content)
            a=row(frame)
            left(label(a,f'0{i+1}',10,COLORS[i],True),9)
            left(label(a,name,13,TXT,True,width=9,anchor='w'),6)
            self.boxes.append(left(combo(a,self.sounds[i],core.SOUND_CHOICES[i],21,lambda i=i:self.change_sound(i))))
            left(button(a,'WAV',lambda i=i:open_browser(self,i)))
            right(button(a,'Randomize',lambda i=i:self.roll(i),color=COLORS[i]),0)
            self.undos.append(right(button(a,'Undo',lambda i=i:self.undo(i))))
            right(button(a,'Solo',lambda i=i:self.play(i,loop=True)))
            if i==2: right(button(a,'Edit kit',self.edit_kit))
            else:self.counts.append(right(label(a,'',9,MUTED),9))
            if i==2:self.counts.append(None)
            grid=tk.Canvas(frame,height=int(48*self.u),bg=INSET,bd=0,highlightthickness=0)
            grid.pack(fill='x',pady=(9,0))
            grid.bind('<Configure>',lambda e,i=i:self.draw(i))
            self.grids.append(grid)
        more=row(content)
        left(button(more,'Load four MIDI parts',self.load))
        left(button(more,'Return to generated',self.reset))
        self.kit_info=right(label(more,textvariable=self.drum_title,color=MUTED),0)
        more.pack_configure(pady=(2,12))


    def tempo(self):
        return validate_num(self.bpm.get().strip(),40,240,'Tempo')

    def refresh(self):
        bpm=self.tempo()
        key=self.key.get()
        self.scale=MAJOR if self.mode.get()=='Major' else core.SCALE
        style=None if self.source else self.genre.get()
        idea=None if self.source else validate_num(self.idea.get().strip(),1,999999,'Idea')
        sig=(key,self.scale,style,idea)
        if sig!=self.signature:
            self.stop()
            self.base=self.source or core.generate_idea(key,idea,style,self.scale)
            self.loops={p:list(notes) for p,notes in self.base.items()}
            self.history=[[] for _ in PARTS]
            self.seeds=[[] for _ in PARTS]
            self.signature=sig
            self.info('Loaded four parts. Harmony is estimated.' if self.source else
                      'Randomize one part at a time. Undo restores its previous pattern.')
        self.style,self.seed=style,idea
        pcs=[(core.KEYS.index(key)+i)%12 for i in self.scale]
        prog=variations.progression(self.base,key,style,idea,self.scale)
        names=[]
        for d in prog:
            pcs3=((pcs[(d+2)%7]-pcs[d])%12,(pcs[(d+4)%7]-pcs[d])%12)
            names.append(core.KEYS[pcs[d]]+{(3,7):'m',(4,7):'',(3,6):'dim'}.get(pcs3,''))
        self.chords.configure(text='     /     '.join(names))
        secs=round(sum(s.bars for s in self.plan)*240/bpm)
        meter=f'{sum(s.bars for s in self.plan)} bars   ·   {secs//60}:{secs%60:02d}'
        self.summary.configure(text=('Imported' if self.source else core.resolved_style(style,idea))+'   ·   '+meter)
        for i in range(4): self.draw(i)

    def draw(self,i):
        if not hasattr(self,'loops'): return
        notes=self.loops[PARTS[i]]
        c=self.grids[i]
        w,h=c.winfo_width(),c.winfo_height()
        c.delete('all')
        self.undos[i].enable(bool(self.history[i]))
        if self.counts[i]:self.counts[i].configure(text=f'{len(notes)} notes')
        if w<4:return
        for j in range(1,16):
            x=round(w*j/16)
            c.create_line(x,0,x,h,fill=LINE if j%4==0 else '#20293B')
        if not notes: return
        pitches=sorted({n.pitch for n in notes})
        for n in notes:
            frac=pitches.index(n.pitch)/(len(pitches)-1) if len(pitches)>1 else .5
            x=round(w*n.start/(core.BAR*4))
            y=round(h-7-frac*(h-14))
            length=max(3,round(w*n.duration/(core.BAR*4))-2)
            c.create_rectangle(x+1,y-2,min(w,x+length),y+2,fill=COLORS[i],outline='')

    def new(self):
        self.idea.set(str(random.SystemRandom().randint(1,999999)))
        self.reset()

    def reset(self):
        self.source=None
        for j in (0,1,2,4): self.inputs[j].configure(state='normal' if j==4 else 'readonly')
        self.signature=None
        self.refresh()

    def load(self,paths=None):
        paths=paths or filedialog.askopenfilenames(title='Select the four original Flynn v0.2 MIDI parts',filetypes=[('MIDI','*.mid')])
        if not paths:return
        key,bpm,loops=core.load_v02(paths)
        self.source=loops
        self.signature=None
        self.key.set(key); self.mode.set('Minor'); self.bpm.set(str(bpm))
        for j in (0,1,2,4): self.inputs[j].configure(state='disabled')
        self.refresh()

    def roll(self,i,pitch=None):
        self.refresh()
        self.stop()
        lane=PARTS[i]
        previous=self.loops[lane]
        # Infer from the original four parts, even after other lanes are changed.
        source=dict(self.base)
        source[lane]=previous if i==2 else self.base[lane]
        for attempt in range(10):
            seed=random.SystemRandom().randrange(1,2**31)
            notes=variations.vary(source,i,self.key.get(),seed,self.style,self.seed,self.scale,pitch)[lane]
            if notes!=previous:break
        if notes==previous:raise ValueError('Could not find a different pattern. Try another style.')
        self.history[i].append(previous)
        if len(self.history[i])>32:self.history[i].pop(0)
        self.seeds[i].append([seed,pitch])
        self.loops[lane]=notes
        self.draw(i)
        self.info(f'{HITS.get(pitch,NAMES[i])} changed. The progression and other parts are unchanged.')

    def undo(self,i):
        if not self.history[i]:return
        self.stop()
        self.loops[PARTS[i]]=self.history[i].pop()
        self.seeds[i].pop()
        self.draw(i)
        self.info(NAMES[i]+' restored.')

    def change_sound(self,i):
        self.stop()
        if i==2:
            self.kit.clear()
            self.drum_title.set('Using built-in drum kit')
        self.info(NAMES[i]+' sound changed. Notes are unchanged.')

    def set_sample(self,lane,pitch,path):
        path=Path(path).resolve()
        samples.sample_info(path)
        self.stop()
        if lane==2:
            pitch=pitch or 36
            self.kit[pitch]=path
            self.drum_title.set('Custom kit   ·   '+', '.join(HITS[n] for n in sorted(self.kit)))
        else:
            name='Custom WAV: '+path.name
            j=1
            while name in self.custom[lane] and self.custom[lane][name]!=path:
                j+=1
                name=f'Custom WAV: {path.stem} ({j}){path.suffix}'
            self.custom[lane][name]=path
            self.boxes[lane]['values']=(*core.SOUND_CHOICES[lane],*self.custom[lane])
            self.sounds[lane].set(name)
        self.info(HITS.get(pitch,NAMES[lane])+'   /   '+path.name)

    def sound_data(self):
        sounds=tuple(v.get() for v in self.sounds)
        paths=tuple(self.custom[i].get(s) for i,s in enumerate(sounds))
        return sounds,paths

    def apply_reference(self,key,mode,bpm,instruments):
        if self.source and key: raise ValueError('Return to generated parts before changing the key of imported MIDI.')
        if key and key not in core.KEYS:raise ValueError('Choose a supported key.')
        if bpm is not None:validate_num(str(bpm),40,240,'Tempo')
        self.stop()
        if key:self.key.set(key)
        if mode:self.mode.set(mode.title())
        if bpm:self.bpm.set(str(bpm))
        assignments={'Piano':(1,'Electric Piano'),'Keys':(1,'Electric Piano'),
            'Guitar':(0,'Clean Guitar'),'Strings':(1,'Wide Pad'),'Pad':(1,'Warm Pad'),
            'Pluck':(0,'Synpluck Musicbox'),'Bell':(0,'Glass Bell'),'Lead':(0,'Soft Lead'),
            'Drums':(2,'Dry Trap Kit'),'808':(3,'808 Beneath'),'Bass':(3,'Short Sub')}
        used=set()
        for name in instruments or []:
            if name in assignments:
                i,sound=assignments[name]
                if i not in used:
                    self.sounds[i].set(sound)
                    self.change_sound(i)
                    used.add(i)
        self.refresh()
        self.info('Reference applied. First matching sound per part wins. New beat creates another idea with these settings.')

    def window(self,name):
        w=tk.Toplevel(self.root,bg=BG,padx=16,pady=16)
        w.title(name); w.transient(self.root)
        label(w,name,15,TXT,True).pack(anchor='w',pady=(0,10))
        return w

    def edit_kit(self):
        w=self.window('Drum kit')
        label(w,'Assign a WAV or randomize a single hit. Undo on the Drums row reverses the last pattern edit.',color=MUTED).pack()
        def update():
            for p,txt in cells.items():
                txt.config(text=self.kit[p].name[:27] if p in self.kit else 'Built-in')
        cells={}
        for p,hit in HITS.items():
            r=row(w);r.pack_configure(pady=5)
            left(label(r,hit,11,TXT,True,width=11,anchor='w'))
            cells[p]=left(label(r,width=27,anchor='w',color=MUTED))
            right(button(r,'Randomize',lambda p=p:self.roll(2,p)))
            right(button(r,'Choose WAV',lambda p=p:open_browser(self,2,p)))
            def clear(p=p):
                self.stop();self.kit.pop(p,None);update()
                self.drum_title.set(f'{len(self.kit)} custom drum hits')
            right(button(r,'Reset',clear))
        update()
        w.bind('<FocusIn>',lambda e:update())
        return w


    def stop(self):
        self.cancel.set()
        if self.audio:
            import winsound
            winsound.PlaySound(None,0)
            self.audio.unlink(missing_ok=True)
            self.audio=None
            self.info('Playback stopped.')

    def close(self):
        self.stop()
        self.root.destroy()

    def listen(self,render):
        self.stop()
        self.cancel=flag=threading.Event()
        self.info('Preparing preview…')
        def worker():
            with tempfile.NamedTemporaryFile(prefix='Flynn_v11_',suffix='.wav',delete=False) as f:
                path=Path(f.name)
            try:
                render(path,flag)
                if flag.is_set():path.unlink(missing_ok=True)
                return path
            except Exception:
                path.unlink(missing_ok=True)
                raise
        def play(path):
            if flag.is_set():
                path.unlink(missing_ok=True)
                return
            import winsound
            with wave.open(str(path),'rb') as wav:ms=int(1000*wav.getnframes()/wav.getframerate())
            try:winsound.PlaySound(str(path),winsound.SND_ASYNC|winsound.SND_FILENAME|winsound.SND_NODEFAULT)
            except Exception:
                path.unlink(missing_ok=True)
                raise
            self.audio=path
            self.info('Playing preview. Press Esc or Stop to end playback.')
            def finish():
                if self.audio==path:
                    self.stop()
                    self.info('Preview complete.')
            self.root.after(ms+300,finish)
        self.async_job(worker,play,lambda msg:None if flag.is_set() else self.info(msg,True))

    def audition(self,path):
        def render(dest,flag):
            data=samples.read_sample(path,24000,5)
            with wave.open(str(dest),'wb') as f:
                f.setparams((1,2,24000,0,'NONE',''))
                f.writeframes(array('h',(int(max(-1,min(1,x))*22000) for x in data)).tobytes())
        self.listen(render)

    def renderer(self,solo=None,loop=False):
        self.refresh()
        plan=list(self.plan)
        if loop:
            plan=[core.Section('Loop',4,tuple(solo in (None,i) for i in range(4)))]
        sounds,paths=self.sound_data()
        if solo is not None:paths=tuple(p if i==solo else None for i,p in enumerate(paths))
        args=(self.key.get(),self.tempo(),dict(self.loops),plan,sounds,paths)
        kit=self.kit.copy() if solo in (None,2) else {}
        return lambda path,flag:core.render_preview_wav(path,*args,loader=read_audio,drum_paths=kit,cancel=flag)

    def play(self,solo=None,loop=False):
        self.listen(self.renderer(solo,loop))

    def arrange(self):
        w=self.window('Arrange song')
        r=row(w)
        left(label(r,'Describe the sections and their lengths.',color=MUTED))
        preset=tk.StringVar(value='Choose preset')
        edit=tk.Text(w,bg=INSET,fg=TXT,insertbackground=TXT,wrap='word',width=66,height=3,
                     padx=10,pady=8,bd=0,undo=True)
        edit.pack(fill='x',pady=9)
        edit.insert('1.0',self.request)
        note=label(w,color=MINT,wraplength=660,justify='left')
        note.pack(anchor='w')
        grid=tk.Frame(w,bg=PANEL,padx=8,pady=8)
        grid.pack(fill='both',expand=True,pady=(8,4))
        vs=ttk.Scrollbar(grid)
        vs.pack(side='right',fill='y')
        keys=('Section','Bars',*NAMES)
        tree=ttk.Treeview(grid,columns=keys,show='headings',height=7,yscrollcommand=vs.set)
        vs.configure(command=tree.yview)
        tree.pack(fill='both',expand=True)
        for i,k in enumerate(keys):
            tree.column(k,width=int((120 if i==0 else 78)*self.u),anchor='center')
            tree.heading(k,text=k)
        tmp=list(self.plan)
        review=self.request
        def display():
            tree.delete(*tree.get_children())
            for j,s in enumerate(tmp):
                tree.insert('',tk.END,iid=str(j),values=(s.name,s.bars,*['On' if b else '–' for b in s.parts]))
            note.configure(text=f'{sum(s.bars for s in tmp)} bars. Click any instrument cell to toggle it.',fg=MINT)
        def build():
            nonlocal review
            text=edit.get('1.0','end-1c').strip()
            try:
                tmp[:]=core.parse_plan(text)
                review=text
                display()
            except ValueError as e:note.configure(text=str(e),fg='#FFAC96')
        def select():
            edit.delete('1.0','end');edit.insert('1.0',core.PRESETS[preset.get()])
            build()
        right(combo(r,preset,tuple(core.PRESETS),19,select))
        def toggle(e):
            j=tree.identify_row(e.y)
            col=tree.identify_column(e.x)
            if not j or not col:return
            i=int(col[1:])-3
            if 0<=i<4:
                sec=tmp[int(j)]
                parts=list(sec.parts);parts[i]=not parts[i]
                tmp[int(j)]=sec._replace(parts=tuple(parts))
                display()
        def apply():
            if edit.get('1.0','end-1c').strip()!=review:
                build()
                if edit.get('1.0','end-1c').strip()!=review:return
            try:core.validate_plan(tmp)
            except ValueError as e:
                note.configure(text=str(e),fg='#FFAC96');return
            self.stop();self.plan=list(tmp);self.request=review
            self.refresh();w.destroy();self.info('Song arrangement updated.')
        tree.bind('<ButtonRelease-1>',toggle)
        controls=row(w)
        left(button(controls,'Build arrangement',build))
        right(button(controls,'Use arrangement',apply,True))
        display()
        return w

    def metadata(self):
        sounds,paths=self.sound_data()
        data=core.export_metadata(self.key.get(),self.tempo(),self.plan,sounds,paths,
            'Originals' if self.source else 'Generated',self.style,self.seed,self.request,
            'Imported MIDI' if self.source else 'Generated')
        data.update(version='1.1',mode=self.mode.get(),ppq=core.PPQ,
            drum_samples={str(k):str(p) for k,p in self.kit.items()},
            variation_history=dict(zip(PARTS,self.seeds)),
            loop_notes={p:[list(n) for n in notes] for p,notes in self.loops.items()})
        return data

    def export(self,part=None,kind='MIDI',dest=None):
        self.refresh()
        key=self.key.get();bpm=self.tempo();major=self.mode.get()=='Major'
        meta=self.metadata()
        name=f"Flynn_{self.seed or 'Import'}_{key}{'maj' if major else 'm'}_{bpm}"
        self.dest.mkdir(parents=True,exist_ok=True)
        if kind=='FLP':
            sounds,paths=self.sound_data()
            out=core.clean_export(key,bpm,self.loops,self.plan,'Take_'+str(self.seed or 'Imported'),
                library=Path(dest) if dest else self.dest,source=TEMPLATE,
                sound_names=sounds,sample_paths=paths,metadata=meta,major=major)
            self.last=out
            self.info('Created '+out.name+'. Assign custom WAVs in FL Studio using the JSON sound list.')
            return out
        ext='.wav' if kind=='WAV' else '.mid'
        if part:name+='_'+part.replace(' ','_')
        if kind=='Sampler':
            if self.source:raise ValueError('Return to generated parts to compare genres.')
            name+='_Genres'
            meta={'version':'1.1','key':key,'bpm':bpm,'mode':self.mode.get(),'idea':self.seed,
                  'sections':['Trap','Pop','EDM','Cinematic'],'bars_per_section':8}
        if dest is None:
            dest=filedialog.asksaveasfilename(parent=self.root,initialdir=self.dest,
                    initialfile=name+ext,defaultextension=ext,filetypes=[(kind,'*'+ext)])
        if not dest:return
        out=Path(dest)
        side=out.with_suffix('.json')
        if out.exists() or side.exists():
            raise ValueError('Choose a new filename to preserve the existing export and notes.')
        if kind=='WAV':
            render=self.renderer()
            def write():
                with tempfile.NamedTemporaryFile(dir=out.parent,suffix='.wav',delete=False) as f:
                    tmp=Path(f.name)
                try:
                    render(tmp,threading.Event())
                    tmp.rename(out)
                    core.write_json(side,meta)
                    return out
                finally:tmp.unlink(missing_ok=True)
            self.info('Rendering song audio…')
            self.async_job(write,self.exported)
            return
        raw=core.compare_midi(key,bpm,self.seed,major) if kind=='Sampler' else core.build_midi(
             key,bpm,part=part,loops=self.loops,plan=self.plan,major=major)
        with out.open('xb') as f:f.write(raw)
        core.write_json(side,meta)
        self.exported(out)
        return out

    def exported(self,path):
        self.last=path
        self.info('Saved '+path.name+' with matching JSON notes.')

    def exports(self):
        w=self.window('Export options')
        r=row(w);part=tk.StringVar(value='All four parts')
        left(combo(r,part,('All four parts',*PARTS),20))
        right(button(r,'Export MIDI',lambda:self.export(None if part.get()=='All four parts' else part.get()),True))
        for name,fn in [('Export song WAV',lambda:self.export(kind='WAV')),
                        ('Create FL Studio project',lambda:self.export(kind='FLP')),
                        ('Export genre sampler',lambda:self.export(kind='Sampler')),
                        ('Show export folder',self.reveal)]:
            button(w,name,fn).pack(fill='x',pady=(8,0))
        label(w,'MIDI stores notes. The FL project uses the original template. Custom WAV paths are listed in JSON. Export song WAV to hear your selected sounds.',color=MUTED,wraplength=440,justify='left').pack(fill='x',pady=(10,0))
        return w

    def reveal(self):
        self.dest.mkdir(parents=True,exist_ok=True)
        os.startfile(str(self.last.parent if self.last else self.dest))

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser(description='Flynn Studio AI 1.1')
    cli.add_argument('--source-dir',type=Path)
    args=cli.parse_args()
    root=tk.Tk()
    app=Studio(root)
    if args.source_dir:app.load(core.original_paths(args.source_dir))
    root.mainloop()
