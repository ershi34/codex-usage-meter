"""Codex 用量助手 — desktop viewer for local Codex usage counters."""
import math
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import date, timedelta
from collections import defaultdict
from usage_engine import Index, PRICE_FILE, cost, rate, json, datetime

BG='#eef2f5'
INK='#132638'
MUTED='#526878'
TEAL='#00745e'
NAVY='#132c3d'
WHITE='#ffffff'
FONT='Microsoft YaHei UI'
def money(value):
    return f'${value:,.4f}' if value>=.0001 or not value else '<$0.0001'

def stats(records,prices):
    totals=[sum(getattr(r,k) for r in records) for k in ('total','inp','cached','output','reason')]
    amounts=[cost(r,prices) for r in records]
    known=[n for n in amounts if n is not None]
    amount=money(sum(known)) if known or not amounts else '未计价'
    if known and len(known)<len(amounts):
        amount+=' *'
    return [f'{n:,}' for n in totals]+[amount]

def label(parent,text='',size=13,color=INK,bold=False,**kw):
    return tk.Label(parent,text=text,bg=parent['bg'],fg=color,bd=0,padx=0,pady=0,
                    font=(FONT,-size,'bold' if bold else 'normal'),**kw)

def button(parent,text,command):
    return tk.Button(parent,text=text,command=command,bg=WHITE,fg=TEAL,bd=0,relief='flat',
                     activebackground='#d6e9e3',cursor='hand2',padx=12,pady=5,font=(FONT,-13,'bold'))

class App:
    def __init__(self,root):
        self.root=root
        root.title('Codex 用量助手')
        root.configure(bg=BG)
        root.geometry('1050x720')
        root.minsize(960,620)
        root.option_add('*TCombobox*Listbox.font',(FONT,-13))
        self.index=Index()
        self.prices=json.loads(PRICE_FILE.read_text('utf8')) if PRICE_FILE.exists() else {}
        self.day=None
        self.pin=None
        self.page='每轮对话'
        self.last_session=''
        style=ttk.Style()
        style.theme_use('clam')
        style.configure('TCombobox',padding=5,arrowsize=13)
        style.map('TCombobox',fieldbackground=[('readonly',WHITE)],foreground=[('readonly',INK)])
        style.configure('Treeview',font=('Segoe UI',-14),rowheight=31,background=WHITE,
                        foreground=INK,fieldbackground=WHITE,borderwidth=0)
        style.configure('Treeview.Heading',background='#e2e9ee',foreground=MUTED,
                        font=(FONT,-12,'bold'),relief='flat',padding=6)
        style.map('Treeview',background=[('selected','#c3e7dc')],foreground=[('selected',INK)])
        top=tk.Frame(root,bg=NAVY,padx=22,pady=13)
        top.pack(fill='x')
        label(top,'Codex  用量助手',20,WHITE,True).pack(side='left')
        self.status=label(top,'首次读取本机记录…',12,'#83edcd')
        self.status.pack(side='right')
        body=tk.Frame(root,bg=BG,padx=22,pady=14)
        body.pack(expand=True,fill='both')
        row=tk.Frame(body,bg=BG)
        row.pack(fill='x')
        label(row,'查看会话',13,MUTED,True).pack(side='left',padx=(0,10))
        self.combo=ttk.Combobox(row,state='readonly',width=48,font=(FONT,-13))
        self.combo.pack(side='left')
        self.combo.bind('<<ComboboxSelected>>',self.pick)
        button(row,'模型单价',self.price_editor).pack(side='right')
        self.model=label(row,'',13,TEAL,True)
        self.model.pack(side='right',padx=17)
        cards=tk.Frame(body,bg=BG)
        cards.pack(fill='x',pady=(12,10))
        self.numbers=[]
        for i,title in enumerate(['最近一次请求','当前轮对话','会话累计','上下文占用估算']):
            cards.columnconfigure(i,weight=1,uniform='card')
            card=tk.Frame(cards,bg=WHITE,padx=15,pady=10)
            card.grid(row=0,column=i,padx=(0,9 if i<3 else 0),sticky='nsew')
            label(card,title,13,MUTED,True).pack(anchor='w')
            value=label(card,'—',23,INK if i!=3 else TEAL,True)
            value.pack(anchor='w',pady=3)
            sub=label(card,'',12,MUTED)
            sub.pack(anchor='w')
            self.numbers.append((value,sub))
            if i==3:
                self.gauge=tk.Canvas(card,bg='#e4ebec',height=5,width=190,highlightthickness=0)
                self.gauge.pack(fill='x',pady=(6,0))
                self.bar=self.gauge.create_rectangle(0,0,0,5,fill=TEAL,outline='')
                self.gauge.bind('<Configure>',lambda e:self.progress())
                self.percent=0
        self.overview=tk.Frame(body,bg=WHITE,padx=12,pady=6)
        self.overview.pack(fill='x')
        self.period=[]
        for i,title in enumerate(['今日','本周','本月','全部记录']):
            self.overview.columnconfigure(i,weight=1,uniform='sum')
            item=tk.Frame(self.overview,bg=WHITE,padx=4,pady=4)
            item.grid(row=0,column=i,sticky='ew')
            label(item,title+'  ·  全部会话',12,MUTED).pack(anchor='w')
            qty=label(item,'—',18,INK,True)
            qty.pack(anchor='w')
            usd=label(item,'',12,TEAL)
            usd.pack(anchor='w')
            self.period.append((qty,usd))
        tabs=tk.Frame(body,bg=BG)
        tabs.pack(fill='x',pady=(14,6))
        self.tabs={}
        for name in ['每轮对话','逐次请求','会话列表','按天','按周','按月','按模型']:
            b=button(tabs,name,lambda n=name:self.switch(n))
            b.pack(side='left',padx=(0,4))
            self.tabs[name]=b
        self.scope=label(tabs,'',12,MUTED)
        self.scope.pack(side='right')
        table=tk.Frame(body,bg=WHITE)
        table.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(table,columns=list('abcdefgh'),show='headings',height=7,selectmode='browse')
        for k,title,width in zip('abcdefgh',['时间','请求数','总 Token','输入','其中缓存','输出','其中推理','估算 USD'],[184,65,132,128,122,104,88,108]):
            self.tree.column(k,width=width,minwidth=58,anchor='w' if k=='a' else 'e')
            self.tree.heading(k,text=title,anchor='w' if k=='a' else 'e')
        self.tree.tag_configure('odd',background='#f5f8f9')
        self.tree.bind('<Double-1>',self.drill)
        bar=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side='right',fill='y')
        self.tree.pack(side='left',fill='both',expand=True)
        self.footer=label(body,'',12,MUTED,anchor='w')
        self.footer.pack(fill='x',pady=(8,2))
        label(body,'按本机时间统计，周一开始。缓存已包含在输入中，推理已包含在输出中。上下文按最近一次请求总量与日志窗口估算。',12,MUTED).pack(anchor='w')
        self.root.after(50,self.poll)

    def progress(self):
        self.gauge.coords(self.bar,0,0,self.gauge.winfo_width()*min(self.percent,1),5)
        self.gauge.itemconfigure(self.bar,fill=TEAL if self.percent<.8 else '#bd631e')

    def poll(self):
        try:
            if self.index.scan() or date.today()!=self.day:
                self.day=date.today()
                self.refresh()
            note=f'  ·  {self.index.issues} 条异常' if self.index.issues else ''
            self.status.config(text='●  本地监控   '+datetime.now().strftime('%H:%M:%S')+'    每 2 秒更新'+note)
        except Exception as err:
            self.status.config(text='更新失败  '+type(err).__name__)
        self.root.after(2000,self.poll)

    def pick(self,event):
        self.pin=self.ids[self.combo.current()]
        self.switch('每轮对话')

    def switch(self,name):
        self.page=name
        self.tree.yview_moveto(0)
        self.refresh()

    def drill(self,event):
        if self.page=='会话列表' and self.tree.focus():
            self.pin=self.tree.focus()
            self.switch('每轮对话')

    def refresh(self):
        data=self.index.records
        last={}
        for r in reversed(data):
            last.setdefault(r.session,r)
        self.ids=[None]+list(last)
        if self.pin not in self.ids:
            self.pin=None
        sid=self.pin or next(iter(last),None)
        choices=['自动跟随最近活跃会话']+[f'{r.time:%m-%d %H:%M}  ·  {k[-8:]}  ·  {r.model}' for k,r in last.items()]
        if not self.combo.instate(['pressed']):
            self.combo['values']=choices
            self.combo.current(self.ids.index(self.pin))
        session=[r for r in data if r.session==sid]
        if session:
            recent=session[-1]
            turn=[r for r in session if r.turn==recent.turn]
            self.model.config(text=recent.model+'   /   '+sid[-8:])
            for i,items in enumerate(([recent],turn,session)):
                values=stats(items,self.prices)
                self.numbers[i][0].config(text=values[0])
                self.numbers[i][1].config(text=f'{len(items):,} 次请求   ·   '+values[-1]+(' USD' if '$' in values[-1] else ''))
            used,cap=recent.used,recent.window
            self.percent=used/cap if cap else 0
            self.numbers[3][0].config(text=f'{self.percent:.1%}' if cap and used else '暂无记录')
            self.numbers[3][1].config(text=f'{used:,} / {cap:,}' if cap and used else '未上报窗口或最近用量')
            self.progress()
        day=date.today()
        for (value,sub),begin in zip(self.period,[day,day-timedelta(days=day.weekday()),day.replace(day=1),date.min]):
            subset=[r for r in data if begin<=r.time.date()<=day]
            values=stats(subset,self.prices)
            value.config(text=values[0])
            sub.config(text=f'{len(subset):,} 次请求   ·   '+values[-1])
        priced=sum(r.total for r in data if cost(r,self.prices) is not None)
        total=sum(r.total for r in data)
        self.footer.config(text=f'累计 {len(last)} 个会话（含归档）   ·   费用按 API 公开价或自定义价估算，非实际账单。* 表示部分计价，覆盖全部 Token 的 {priced/max(1,total):.2%}。')
        for name,b in self.tabs.items():
            b.config(bg=TEAL if name==self.page else WHITE,fg=WHITE if name==self.page else MUTED)
        self.render_rows(session,data)

    def render_rows(self,session,data):
        page=self.page
        local=page in ('每轮对话','逐次请求')
        self.scope.config(text='当前会话' if local else '全部会话  ·  双击查看' if page=='会话列表' else '全部会话')
        groups=defaultdict(list)
        for i,r in enumerate(reversed(session if local else data)):
            d=r.time.date()
            key={'每轮对话':r.turn,'逐次请求':i,'会话列表':r.session,'按天':str(d),
                 '按周':str(d-timedelta(days=d.weekday())),'按月':str(d)[:7],'按模型':r.model}[page]
            groups[key].append(r)
        self.tree.heading('a',text={'每轮对话':'开始时间 · 轮次','逐次请求':'时间 · 序号','会话列表':'最近活动 · 会话','按周':'周一日期'}.get(page,page))
        y=self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        for j,(key,items) in enumerate(groups.items()):
            name=key
            if local:name=items[-1].time.strftime('%m-%d %H:%M:%S')+f'   #{len(groups)-j}'
            if page=='会话列表':name=items[0].time.strftime('%m-%d %H:%M')+'   '+key[-8:]
            self.tree.insert('','end',iid=str(key),values=[name,len(items),*stats(items,self.prices)],tags=('odd' if j%2 else 'even',))
        if y:self.tree.yview_moveto(y)

    def price_editor(self):
        win=tk.Toplevel(self.root)
        win.title('模型单价')
        win.config(bg=WHITE,padx=22,pady=18)
        win.transient(self.root)
        win.grab_set()
        label(win,'模型单价  /  USD 每百万 Token',17,INK,True).pack(anchor='w')
        models=sorted(set(r.model.lower() for r in self.index.records)|set(self.prices)|{'gpt-6.3-astra'})
        select=ttk.Combobox(win,values=models,width=37,font=(FONT,-14),state='readonly')
        select.pack(anchor='w',pady=10)
        select.set(self.model.cget('text').split('   /')[0].lower() or models[0])
        note=label(win,'',12,TEAL)
        note.pack(anchor='w')
        entries=[]
        for name in ('普通输入','缓存命中','输出','缓存写入'):
            row=tk.Frame(win,bg=WHITE)
            row.pack(fill='x',pady=4)
            label(row,name).pack(side='left')
            entry=ttk.Entry(row,width=19,font=('Segoe UI',-14))
            entry.pack(side='right')
            entries.append(entry)
        def fill(event=None):
            m=select.get()
            vals=rate(m,datetime.now().astimezone(),self.prices)
            note.config(text='使用自定义固定价' if m in self.prices else '未计价，输入单价后可补算' if not vals else '内置参考价 · 2026-12-14')
            for i,e in enumerate(entries):
                e.delete(0,'end')
                if vals:e.insert(0,str(vals[i]))
        def commit(reset=False):
            key=select.get()
            if reset:self.prices.pop(key,None)
            else:
                try:
                    vals=[float(e.get()) for e in entries]
                    if not all(math.isfinite(v) and v>=0 for v in vals):raise ValueError()
                except ValueError:
                    messagebox.showerror('单价无效','请填入四个不小于 0 的数字。',parent=win)
                    return
                self.prices[key]=vals
            PRICE_FILE.write_text(json.dumps(self.prices,ensure_ascii=False,indent=2),'utf8')
            self.refresh()
            win.destroy()
        select.bind('<<ComboboxSelected>>',fill)
        fill()
        text=('内置单价采用标准文本价格，按当前价回算历史用量。\n'
              'OpenAI 超过 272k 输入按长上下文计，缓存写入按 30 分钟。\n'
              'DeepSeek Flash 按工作日峰谷区分，未另扣法定节假日。\n'
              '自定义固定价将覆盖该模型所有时段和档位。\n'
              '估算不含工具、生成图片等附加费用。')
        label(win,text,12,MUTED,justify='left').pack(anchor='w',pady=12)
        button(win,'恢复默认',lambda:commit(True)).pack(side='left')
        button(win,'保存固定价',commit).pack(side='right')

if __name__=='__main__':
    root=tk.Tk()
    app=App(root)
    root.mainloop()

