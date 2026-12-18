import csv, hashlib, os, secrets, shutil, sqlite3, tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog, filedialog

APP_NAME = '仓库管理系统'
APP_VERSION = '2.7'
DEFAULT_ITEMS = [('帆布','卷'),('手提','米'),('覆膜','米'),('磁扣','个'),('按扣','个'),('拉链','米'),('拉头','个'),('小口袋','个'),('线','卷'),('包装袋','个'),('纸箱','个'),('胶布','卷')]
FONT = ('Microsoft YaHei UI', 12, 'bold')

def data_dir():
    root = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'CKWarehouse'
    root.mkdir(parents=True, exist_ok=True)
    (root/'backups').mkdir(exist_ok=True)
    return root

DB_PATH = data_dir() / 'warehouse.db'

def connect():
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA journal_mode=WAL')
    return con

def init_db():
    # 首次升级旧数据库前先做一份独立快照，避免迁移过程影响原始数据。
    if DB_PATH.exists():
        raw = sqlite3.connect(DB_PATH)
        try:
            has_categories = raw.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='categories'").fetchone()
            if not has_categories:
                snapshot = data_dir()/'backups'/f'warehouse_pre_v11_{datetime.now():%Y%m%d_%H%M%S}.db'
                target = sqlite3.connect(snapshot)
                raw.backup(target)
                target.close()
        finally:
            raw.close()
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE NOT NULL,salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,unit TEXT NOT NULL,stock REAL NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY,material_id INTEGER NOT NULL,name TEXT NOT NULL,stock REAL NOT NULL DEFAULT 0,created_at TEXT NOT NULL,UNIQUE(material_id,name),FOREIGN KEY(material_id) REFERENCES materials(id));
        CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,material_id INTEGER,material_name TEXT NOT NULL,category_name TEXT NOT NULL DEFAULT '',operation TEXT NOT NULL,quantity REAL NOT NULL,before_stock REAL NOT NULL,after_stock REAL NOT NULL,operator TEXT NOT NULL,note TEXT NOT NULL DEFAULT '',FOREIGN KEY(material_id) REFERENCES materials(id));
        CREATE INDEX IF NOT EXISTS idx_logs_date ON logs(created_at);
        """)
        cols = [r['name'] for r in c.execute('PRAGMA table_info(logs)')]
        if 'category_name' not in cols:
            c.execute("ALTER TABLE logs ADD COLUMN category_name TEXT NOT NULL DEFAULT ''")
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        if c.execute('SELECT COUNT(*) FROM materials').fetchone()[0] == 0:
            c.executemany('INSERT INTO materials(name,unit,stock,created_at) VALUES(?,?,0,?)', [(n,u,now) for n,u in DEFAULT_ITEMS])
        # 将旧版每种物料的库存迁移到“未分类”，后续可在设置中新增/重命名类目。
        for m in c.execute('SELECT id,stock FROM materials WHERE active=1').fetchall():
            if not c.execute('SELECT 1 FROM categories WHERE material_id=? LIMIT 1',(m['id'],)).fetchone():
                c.execute('INSERT INTO categories(material_id,name,stock,created_at) VALUES(?,?,?,?)',(m['id'],'未分类',m['stock'],now))
        c.execute("UPDATE logs SET category_name='未分类' WHERE category_name='' AND material_id IS NOT NULL")
        # 兼容旧版本管理员密码。
        if not c.execute("SELECT 1 FROM settings WHERE key='admin_salt'").fetchone():
            old=c.execute('SELECT salt,password_hash FROM users ORDER BY id LIMIT 1').fetchone()
            if old:
                c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_salt',?)",(old['salt'],))
                c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_password_hash',?)",(old['password_hash'],))

def hash_password(password,salt):
    salt_bytes=bytes.fromhex(salt) if isinstance(salt,str) else salt
    return hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),salt_bytes,240000).hex()

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME+' V'+APP_VERSION)
        self.window_height = max(600, min(800, self.winfo_screenheight() - 100))
        self.minsize(600,560)
        self.update_idletasks()
        window_width = 900
        x=max(0,(self.winfo_screenwidth()-window_width)//2)
        y=max(0,(self.winfo_screenheight()-self.window_height)//2)
        self.geometry(f'{window_width}x{self.window_height}+{x}+{y}')
        self.operator=''
        self.rows=[]
        self.checked=False
        self.configure(background='#F3F6FA')
        self.style=ttk.Style(self)
        try:
            self.style.theme_use('clam')
        except tk.TclError:
            pass
        # 统一视觉风格：浅灰蓝背景、白色内容区、蓝色交互强调。
        self.style.configure('.',font=FONT)
        self.style.configure('TFrame',background='#F3F6FA')
        self.style.configure('Header.TFrame',background='#173B63')
        self.style.configure('Card.TFrame',background='#FFFFFF')
        self.style.configure('TLabel',background='#F3F6FA',foreground='#263445',font=FONT)
        self.style.configure('HeaderTitle.TLabel',background='#173B63',foreground='#FFFFFF',font=('Microsoft YaHei UI',19,'bold'))
        self.style.configure('Version.TLabel',background='#173B63',foreground='#C5D6E8',font=('Microsoft YaHei UI',9,'bold'))
        self.style.configure('TLabelframe',background='#FFFFFF',bordercolor='#DCE4EE',relief='solid')
        self.style.configure('TLabelframe.Label',background='#FFFFFF',foreground='#315B91',font=('Microsoft YaHei UI',10,'bold'))
        self.style.configure('TButton',background='#E8EFF8',foreground='#24466F',bordercolor='#D5E0EE',padding=(10,7),relief='flat')
        self.style.configure('Small.TButton',background='#EAF1F8',foreground='#24466F',bordercolor='#D5E0EE',padding=(6,4),font=('Microsoft YaHei UI',9,'bold'),relief='flat')
        self.style.map('Small.TButton',background=[('pressed','#D4E2F3'),('active','#DCE8F6')],foreground=[('disabled','#9AA7B5'),('!disabled','#24466F')])
        self.style.map('TButton',background=[('pressed','#D4E2F3'),('active','#DCE8F6')],foreground=[('disabled','#9AA7B5'),('!disabled','#24466F')])
        self.style.configure('TEntry',fieldbackground='#FFFFFF',foreground='#263445',bordercolor='#CBD5E1',padding=6)
        self.style.configure('TCombobox',fieldbackground='#FFFFFF',background='#FFFFFF',foreground='#263445',arrowcolor='#426B9B',padding=5,font=('Microsoft YaHei UI',12,'bold'))
        self.option_add('*TCombobox*Listbox.font',('Microsoft YaHei UI',12,'bold'))
        self.style.map('TCombobox',fieldbackground=[('readonly','#FFFFFF')],selectbackground=[('readonly','#DCE8F6')],selectforeground=[('readonly','#263445')])
        self.style.configure('Treeview',rowheight=42,font=FONT,background='#FFFFFF',fieldbackground='#FFFFFF',foreground='#263445',bordercolor='#E1E8F0',relief='flat')
        self.style.configure('Treeview.Heading',font=('Microsoft YaHei UI',12,'bold'),background='#EAF0F7',foreground='#29496F',padding=(8,8),relief='flat')
        self.style.map('Treeview',background=[('selected','#D9E8FA')],foreground=[('selected','#183B63')])
        # 物料表格隔行底色：白色与淡蓝色交替。
        self.style.configure('StockWhite.TLabel',background='#FFFFFF',foreground='#263445')
        self.style.configure('StockBlue.TLabel',background='#EAF4FC',foreground='#263445')
        self.style.configure('StockWhite.TEntry',fieldbackground='#FFFFFF',foreground='#263445')
        self.style.configure('StockBlue.TEntry',fieldbackground='#EAF4FC',foreground='#263445')
        self.style.configure('StockWhite.TCombobox',fieldbackground='#FFFFFF',background='#FFFFFF',foreground='#263445',arrowcolor='#426B9B')
        self.style.configure('StockBlue.TCombobox',fieldbackground='#EAF4FC',background='#EAF4FC',foreground='#263445',arrowcolor='#426B9B')
        # Windows 只读下拉框需要单独映射状态颜色，否则会被通用 TCombobox 的白色背景覆盖。
        self.style.map('StockWhite.TCombobox',fieldbackground=[('readonly','#FFFFFF'),('!disabled','#FFFFFF')],background=[('readonly','#FFFFFF'),('!disabled','#FFFFFF')],foreground=[('readonly','#263445')])
        self.style.map('StockBlue.TCombobox',fieldbackground=[('readonly','#EAF4FC'),('!disabled','#EAF4FC')],background=[('readonly','#EAF4FC'),('!disabled','#EAF4FC')],foreground=[('readonly','#263445')])

        init_db()
        self.login()

    def login(self):
        for w in self.winfo_children():
            w.destroy()

        # 独立登录欢迎页：只调整外观，不改变密码校验和数据库逻辑。
        self.configure(background='#EEF3F9')
        shell = tk.Frame(self, bg='#EEF3F9')
        shell.place(relx=0.5, rely=0.48, anchor='center', width=470, height=510)

        banner = tk.Frame(shell, bg='#173B63', height=190)
        banner.pack(fill='x')
        banner.pack_propagate(False)
        tk.Label(
            banner, text='CK  WAREHOUSE', bg='#173B63', fg='#AFC8E5',
            font=('Arial', 9, 'bold')
        ).pack(anchor='w', padx=34, pady=(25, 8))
        tk.Label(
            banner, text=APP_NAME, bg='#173B63', fg='#FFFFFF',
            font=('Microsoft YaHei UI', 23, 'bold')
        ).pack(anchor='w', padx=32, pady=(0, 10))
        tk.Label(
            banner, text='一针一线织品质，一包一袋创未来！',
            bg='#173B63', fg='#F5D99A',
            font=('Microsoft YaHei UI', 13, 'bold')
        ).pack(anchor='w', padx=34, pady=(2, 0))

        panel = tk.Frame(shell, bg='#FFFFFF', highlightthickness=1, highlightbackground='#DCE5EF')
        panel.pack(fill='both', expand=True)
        content = tk.Frame(panel, bg='#FFFFFF')
        content.pack(fill='both', expand=True, padx=38, pady=(27, 22))

        with connect() as c:
            salt=c.execute("SELECT value FROM settings WHERE key='admin_salt'").fetchone()
            ph=c.execute("SELECT value FROM settings WHERE key='admin_password_hash'").fetchone()

        first_setup = not salt or not ph
        heading = '欢迎使用' if first_setup else '欢迎回来'
        tk.Label(
            content, text=heading, bg='#FFFFFF', fg='#20354D',
            font=('Microsoft YaHei UI', 18, 'bold')
        ).pack(anchor='w')
        tk.Label(
            content,
            text='首次使用请设置管理员密码' if first_setup else '请输入管理员密码，进入仓库管理系统',
            bg='#FFFFFF', fg='#8291A3', font=('Microsoft YaHei UI', 9)
        ).pack(anchor='w', pady=(5, 19))

        def make_entry():
            wrap = tk.Frame(content, bg='#F5F8FC', highlightthickness=1, highlightbackground='#D7E1EC')
            entry = tk.Entry(
                wrap, relief='flat', bd=0, bg='#F5F8FC', fg='#26384D',
                insertbackground='#26384D', font=('Microsoft YaHei UI', 11), show='*'
            )
            entry.pack(fill='x', padx=12, ipady=10)
            wrap.pack(fill='x', pady=(5, 13))
            return entry

        if first_setup:
            tk.Label(content, text='设置密码（至少 8 位）', bg='#FFFFFF', fg='#536579',
                     font=('Microsoft YaHei UI', 9, 'bold')).pack(anchor='w')
            pwd = make_entry()
            tk.Label(content, text='再次确认密码', bg='#FFFFFF', fg='#536579',
                     font=('Microsoft YaHei UI', 9, 'bold')).pack(anchor='w')
            confirm = make_entry()

            def save():
                value=pwd.get()
                if len(value)<8:
                    messagebox.showwarning('提示','密码至少需要 8 位',parent=self)
                    return
                if value!=confirm.get():
                    messagebox.showwarning('提示','两次输入的密码不一致',parent=self)
                    return
                salt_value=secrets.token_hex(16)
                password_hash=hash_password(value,salt_value)
                with connect() as c:
                    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_salt',?)",(salt_value,))
                    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_password_hash',?)",(password_hash,))
                self.operator='管理员'
                self.show_main()

            action_text = '设置密码并进入系统'
            confirm.bind('<Return>', lambda e: save())
        else:
            tk.Label(content, text='管理员密码', bg='#FFFFFF', fg='#536579',
                     font=('Microsoft YaHei UI', 9, 'bold')).pack(anchor='w')
            pwd = make_entry()
            pwd.focus_set()

            def go():
                if secrets.compare_digest(hash_password(pwd.get(),salt['value']),ph['value']):
                    self.operator='管理员'
                    self.show_main()
                else:
                    messagebox.showerror('登录失败','密码错误，请重新输入。',parent=self)
                    pwd.delete(0,'end')
                    pwd.focus_set()

            action_text = '登  录'
            pwd.bind('<Return>', lambda e: go())

        action = save if first_setup else go
        tk.Button(
            content, text=action_text, command=action, relief='flat',
            bg='#2867A6', fg='#FFFFFF', activebackground='#1F568F',
            activeforeground='#FFFFFF', cursor='hand2',
            font=('Microsoft YaHei UI', 11, 'bold'), bd=0
        ).pack(fill='x', ipady=15 if first_setup else 11, pady=(5, 0))

        if not first_setup:
            def force_reset_password():
                answer = simpledialog.askstring(
                    '管理员强制重置密码',
                    '请输入管理员验证答案：',
                    show='*', parent=self
                )
                if answer is None:
                    return
                if not secrets.compare_digest(answer, 'huyabo'):
                    messagebox.showerror('验证失败', '答案错误，无法重置密码。', parent=self)
                    return
                new_password = simpledialog.askstring(
                    '管理员强制重置密码',
                    '验证通过。请输入新的管理员密码（至少 8 位）：',
                    show='*', parent=self
                )
                if new_password is None:
                    return
                if len(new_password) < 8:
                    messagebox.showwarning('提示', '密码至少需要 8 位。', parent=self)
                    return
                confirm_password = simpledialog.askstring(
                    '确认新密码',
                    '请再次输入新的管理员密码：',
                    show='*', parent=self
                )
                if confirm_password is None:
                    return
                if new_password != confirm_password:
                    messagebox.showerror('提示', '两次输入的密码不一致，密码未修改。', parent=self)
                    return
                new_salt = secrets.token_hex(16)
                new_hash = hash_password(new_password, new_salt)
                with connect() as c:
                    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_salt',?)", (new_salt,))
                    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_password_hash',?)", (new_hash,))
                messagebox.showinfo('重置成功', '管理员密码已重置，请使用新密码登录。', parent=self)
                self.login()

            tk.Button(
                content, text='忘记密码？管理员强制重置密码',
                command=force_reset_password, relief='flat',
                bg='#EEF3F9', fg='#315B91', activebackground='#DCE8F6',
                activeforeground='#24466F', cursor='hand2',
                font=('Microsoft YaHei UI', 9), bd=0
            ).pack(fill='x', ipady=8, pady=(8, 0))

        tk.Label(
            content, text='内部使用 · 请妥善保管管理员密码',
            bg='#FFFFFF', fg='#A0ACB9', font=('Microsoft YaHei UI', 8)
        ).pack(side='bottom', pady=(16, 0))

    def show_main(self):
        self.auto_backup()
        for w in self.winfo_children(): w.destroy()
        # 主界面直接铺满窗口，不添加右侧整体滚动条。
        content=ttk.Frame(self)
        content.pack(fill='both',expand=True)
        title=ttk.Frame(content,style='Header.TFrame',padding=(18,9)); title.pack(fill='x')
        title_inner=ttk.Frame(title,style='Header.TFrame'); title_inner.pack(fill='x')
        ttk.Label(title_inner,text=APP_NAME,style='HeaderTitle.TLabel').pack(side='left')
        ttk.Label(title_inner,text='V'+APP_VERSION,style='Version.TLabel').pack(side='right',pady=(7,0))
        tk.Label(title,text='让每一份用心，都成为好品质的底气。',bg='#173B63',fg='#C5D6E8',
                 font=('Microsoft YaHei UI',9)).pack(anchor='w',pady=(5,0))
        main=ttk.Frame(content,padding=(12,8)); main.pack(fill='both',expand=True)
        # 上方区域横向自适应：左侧库存区随窗口扩展，设置栏始终贴近窗口右侧。
        top=ttk.Frame(main)
        top.pack(side='top',fill='both',expand=True)
        left=ttk.Frame(top)
        left.pack(side='left',fill='both',expand=True)
        self.stock_area=ttk.Frame(left)
        self.stock_area.pack(fill='both',expand=True)
        self.build_stock()
        right=ttk.LabelFrame(top,text='设置',padding=8,width=190)
        right.pack(side='right',anchor='ne',fill='y',padx=(10,0))
        right.pack_propagate(False)
        self.build_settings(right)
        # 主界面底部保留操作记录，方便直接查看最近的库存变动。
        self.main_log_area=ttk.LabelFrame(main,text='操作记录',padding=8)
        self.main_log_area.pack(side='bottom',fill='both',expand=False,pady=(8,0))
        self.log_area=self.main_log_area
        self.build_logs(show_filters=False)
        self.refresh_logs()
        self.refresh_all()
        # 根据上方库存表格和设置栏的实际总宽度收缩窗口，避免设置栏右侧留下大片空白。
        self.update_idletasks()
        # 窗口宽度按库存表格与设置栏的实际需求计算，不再保留 760/900 像素的固定宽度。
        window_width = min(top.winfo_reqwidth() + 28, self.winfo_screenwidth() - 40)
        window_width = max(620, window_width)
        self.minsize(window_width, 560)
        x = max(0, (self.winfo_screenwidth() - window_width) // 2)
        y = max(0, (self.winfo_screenheight() - self.window_height) // 2)
        self.geometry(f'{window_width}x{self.window_height}+{x}+{y}')
        # 窗口尺寸变化时，动态调整库存表格可视高度；操作记录自动占用剩余空间。
        self.bind('<Configure>', self.resize_layout)

    def resize_layout(self, event=None):
        if event is not None and event.widget is not self:
            return
        canvas = getattr(self, 'stock_canvas', None)
        if canvas is None:
            return
        target_height = max(220, min(520, int(self.winfo_height() * 0.58)))
        try:
            if abs(int(canvas.cget('height')) - target_height) >= 8:
                canvas.configure(height=target_height)
        except (tk.TclError, ValueError):
            pass

    def invalidate_check(self,*_):
        self.checked=False
        if hasattr(self,'confirm_btn'): self.confirm_btn.state(['disabled'])

    def build_stock(self):
        self.rows=[]
        # 操作备注显示提示文字，未输入时实际保存内容为空。
        note_frame=ttk.Frame(self.stock_area)
        note_frame.pack(side='bottom',fill='x',pady=(2,4))
        ttk.Label(note_frame,text='操作备注').pack(side='left',padx=(2,6))
        self.note_placeholder='默认为空如有需要可保存在操作记录内'
        self.note_entry=ttk.Entry(note_frame,width=48)
        self.note_entry.pack(side='left',fill='x',expand=True)
        self.note_entry.insert(0,self.note_placeholder)
        self.note_entry.configure(foreground='#888888')
        def note_focus_in(event):
            if self.note_entry.get()==self.note_placeholder:
                self.note_entry.delete(0,'end')
                self.note_entry.configure(foreground='#222222')
        def note_focus_out(event):
            if not self.note_entry.get().strip():
                self.note_entry.delete(0,'end')
                self.note_entry.insert(0,self.note_placeholder)
                self.note_entry.configure(foreground='#888888')
        self.note_entry.bind('<FocusIn>',note_focus_in)
        self.note_entry.bind('<FocusOut>',note_focus_out)
        # 提示语放在前面，操作按钮紧随其后，均固定在滚动区域下方。
        actions=ttk.Frame(self.stock_area)
        actions.pack(side='bottom',fill='x',pady=(6,2))
        ttk.Label(actions,text='先检查；库存不足会提醒，但仍可确认（允许负库存）',foreground='#666').pack(side='left',padx=(2,10))
        ttk.Button(actions,text='检查',command=self.check_changes).pack(side='left',padx=5)
        self.confirm_btn=ttk.Button(actions,text='确认修改',command=self.confirm_changes)
        self.confirm_btn.pack(side='left',padx=5)
        self.confirm_btn.state(['disabled'])
        # 仅固定表头；全部物料行（包括第一行）都在下方滚动区域内。
        headers=['物料','类目','库存','入库','出库','改后库存']
        widths=[12,16,7,7,7,8]
        column_weights=[12,16,7,7,7,8]
        frozen=ttk.Frame(self.stock_area)
        frozen.pack(side='top',fill='x')
        fixed_grid=ttk.Frame(frozen)
        fixed_grid.pack(fill='x')
        for j,h in enumerate(headers):
            ttk.Label(fixed_grid,text=h,width=1,anchor='center',font=('Microsoft YaHei UI',12,'bold'),relief='groove',padding=5).grid(row=0,column=j,sticky='nsew')
        canvas=tk.Canvas(self.stock_area,highlightthickness=0,width=570,height=300)
        scrollbar=ttk.Scrollbar(self.stock_area,orient='vertical',command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y')
        canvas.pack(side='left',fill='both',expand=True)
        grid=ttk.Frame(canvas)
        canvas_window=canvas.create_window((0,0),window=grid,anchor='nw')
        self.stock_canvas_window=canvas_window
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(self.stock_canvas_window,width=e.width))
        grid.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<MouseWheel>',lambda e:canvas.yview_scroll(int(-e.delta/120),'units'))
        grid.bind('<MouseWheel>',lambda e:canvas.yview_scroll(int(-e.delta/120),'units'))
        self.stock_canvas=canvas
        self.stock_grid=grid
        with connect() as c: materials=c.execute('SELECT * FROM materials WHERE active=1 ORDER BY id').fetchall()
        def create_stock_row(parent,m,row_index):
            row={'material_id':m['id'],'name':m['name'],'unit':m['unit']}
            row_style='StockWhite' if row_index % 2 == 0 else 'StockBlue'
            ttk.Label(parent,text=f"{m['name']}（{m['unit']}）",width=1,anchor='w',relief='groove',padding=5,style=f'{row_style}.TLabel').grid(row=row_index,column=0,sticky='nsew')
            cats=self.get_categories(m['id'])
            values=[x['name'] for x in cats] or ['暂无类目']
            cb=ttk.Combobox(parent,state='readonly',values=values,width=1,font=('Microsoft YaHei UI',12,'bold'),style=f'{row_style}.TCombobox')
            # 弹出类目列表也跟随当前物料行的白色/淡蓝色背景。
            def sync_category_popup(event=None, combo=cb, bg=('#FFFFFF' if row_index % 2 == 0 else '#EAF4FC')):
                def apply_popup_style():
                    try:
                        popup=self.tk.call('ttk::combobox::PopdownWindow',combo)
                        listbox=f'{popup}.f.l'
                        self.tk.call(listbox,'configure','-background',bg,'-foreground','#263445',
                                     '-selectbackground','#D9E8FA','-selectforeground','#183B63',
                                     '-font',('Microsoft YaHei UI',12,'bold'))
                    except tk.TclError:
                        pass
                self.after_idle(apply_popup_style)
            cb.bind('<Button-1>',sync_category_popup,add='+')
            cb.bind('<Alt-Down>',sync_category_popup,add='+')
            cb.grid(row=row_index,column=1,sticky='ew',ipady=4,padx=1,pady=1)
            if values: cb.current(0)
            stock=ttk.Label(parent,text='0',width=1,anchor='center',relief='groove',padding=5,style=f'{row_style}.TLabel')
            stock.grid(row=row_index,column=2,sticky='nsew')
            inbound=ttk.Entry(parent,width=1,justify='center',font=('Microsoft YaHei UI',12,'bold'),style=f'{row_style}.TEntry')
            inbound.grid(row=row_index,column=3,sticky='ew',ipady=4,padx=1,pady=1)
            outbound=ttk.Entry(parent,width=1,justify='center',font=('Microsoft YaHei UI',12,'bold'),style=f'{row_style}.TEntry')
            outbound.grid(row=row_index,column=4,sticky='ew',ipady=4,padx=1,pady=1)
            after=ttk.Label(parent,text='—',width=1,anchor='center',relief='groove',padding=5,style=f'{row_style}.TLabel')
            after.grid(row=row_index,column=5,sticky='nsew')
            row.update({'combo':cb,'stock_label':stock,'in_entry':inbound,'out_entry':outbound,'after_label':after})
            cb.bind('<<ComboboxSelected>>',lambda e,r=row:self.category_changed(r))
            inbound.bind('<KeyRelease>',lambda e,r=row:self.entry_changed(r))
            outbound.bind('<KeyRelease>',lambda e,r=row:self.entry_changed(r))
            self.rows.append(row)
        for i,m in enumerate(materials):
            create_stock_row(grid,m,i)
        def sync_columns(event=None):
            total=max(600,canvas.winfo_width()-4)
            weight_sum=sum(column_weights)
            for j,weight in enumerate(column_weights):
                pixel_width=int(total*weight/weight_sum)
                for target in (fixed_grid,grid):
                    target.grid_columnconfigure(j,minsize=pixel_width,weight=0,uniform='')
        self.stock_sync_columns=sync_columns
        canvas.bind('<Configure>',lambda e:(canvas.itemconfigure(self.stock_canvas_window,width=e.width),sync_columns(e)))
        self.update_idletasks()
        sync_columns()
        canvas.configure(width=max(fixed_grid.winfo_reqwidth()+4,grid.winfo_reqwidth()+4))
        self.stock_area.bind('<Configure>',self.adjust_stock_width)
        def wheel(event):
            x=self.stock_canvas.winfo_pointerx()-self.stock_canvas.winfo_rootx()
            y=self.stock_canvas.winfo_pointery()-self.stock_canvas.winfo_rooty()
            if 0<=x<=self.stock_canvas.winfo_width() and 0<=y<=self.stock_canvas.winfo_height():
                self.stock_canvas.yview_scroll(int(-event.delta/120),'units')
                return 'break'
        self.stock_canvas.bind_all('<MouseWheel>',wheel)

    def adjust_stock_width(self, event=None):
        canvas = getattr(self, 'stock_canvas', None)
        grid = getattr(self, 'stock_grid', None)
        if canvas is None or grid is None:
            return
        try:
            self.update_idletasks()
            scrollbar_width = 18
            available = max(grid.winfo_reqwidth()+4, self.stock_area.winfo_width()-scrollbar_width)
            if abs(int(canvas.cget('width'))-available) >= 4:
                canvas.configure(width=available)
        except (tk.TclError, ValueError):
            pass

    def get_categories(self,mid):
        with connect() as c: return c.execute('SELECT * FROM categories WHERE material_id=? ORDER BY id',(mid,)).fetchall()

    def category_changed(self,row):
        self.invalidate_check()
        self.update_row_stock(row)

    def update_row_stock(self,row):
        name=row['combo'].get()
        with connect() as c:
            cat=c.execute('SELECT stock FROM categories WHERE material_id=? AND name=?',(row['material_id'],name)).fetchone()
        stock=float(cat['stock']) if cat else 0
        row['category_name']=name if cat else ''
        row['category_stock']=stock
        row['stock_label'].config(text=f'{stock:g}')
        self.calculate_row(row)

    def entry_changed(self,row):
        self.invalidate_check()
        self.calculate_row(row)

    def calculate_row(self,row):
        try:
            a=float(row['in_entry'].get() or 0); b=float(row['out_entry'].get() or 0)
            value=row.get('category_stock',0)+a-b
            row['after_label'].config(text=f'{value:g} {row["unit"]}')
        except ValueError: row['after_label'].config(text='输入有误')

    def check_changes(self):
        shortages=[]; invalid=[]; any_change=False
        for row in self.rows:
            row['after_label'].config(text='—')
            cat=row['category_name'] if 'category_name' in row else row['combo'].get()
            if not cat or cat=='暂无类目': continue
            try:
                incoming=float(row['in_entry'].get() or 0); outgoing=float(row['out_entry'].get() or 0)
                if incoming<0 or outgoing<0: raise ValueError()
            except ValueError:
                invalid.append(row['name']); continue
            if incoming or outgoing: any_change=True
            before=row.get('category_stock',0); after=before+incoming-outgoing
            row['after_label'].config(text=f'{after:g} {row["unit"]}')
            # 检查的是本次入库、出库计算后的最终库存，而不是单独比较出库量和原库存。
            if after<0:
                shortages.append((row['name'],cat,before,incoming,outgoing,after,-after,row['unit']))
        if invalid:
            messagebox.showwarning('输入错误','以下物料的入库/出库数量不是有效的非负数字：\n'+'、'.join(invalid),parent=self)
            self.invalidate_check(); return
        if not any_change:
            messagebox.showinfo('检查结果','没有填写任何入库或出库数量。',parent=self)
            self.invalidate_check(); return
        if shortages:
            lines=['检查发现以下物料改后库存小于 0：','']
            for n,cat,b,i,o,after,miss,u in shortages:
                lines.append(f'{n} / {cat}：当前 {b:g}{u}，入库 {i:g}{u}，出库 {o:g}{u}，改后库存 {after:g}{u}，缺少 {miss:g}{u}')
            lines.append('库存允许出现负数，仍可点击“确认修改”提交。')
            self.checked=True
            self.confirm_btn.state(['!disabled'])
            messagebox.showwarning('检查结果：库存不足','\n'.join(lines),parent=self)
            return
        self.checked=True
        self.confirm_btn.state(['!disabled'])
        messagebox.showinfo('检查结果：正常','所有物料的改后库存均大于或等于 0，可以点击“确认修改”提交。',parent=self)

    def confirm_changes(self):
        if not self.checked:
            messagebox.showwarning('提示','请先点击“检查”并通过检查。',parent=self); return
        changes=[]
        for row in self.rows:
            try: incoming=float(row['in_entry'].get() or 0); outgoing=float(row['out_entry'].get() or 0)
            except ValueError: self.invalidate_check(); messagebox.showwarning('提示','数量已变化，请重新检查。'); return
            if incoming or outgoing:
                changes.append((row,incoming,outgoing))
        if not changes: self.invalidate_check(); return
        try:
            with connect() as c:
                # 写入前再次核对所选类目仍存在；允许库存变为负数。
                shortage=[]
                for row,inc,out in changes:
                    cat=c.execute('SELECT id,stock FROM categories WHERE material_id=? AND name=?',(row['material_id'],row['combo'].get())).fetchone()
                    if not cat:
                        shortage.append((row,cat,inc,out))
                if shortage:
                    self.invalidate_check()
                    messagebox.showerror('库存已变化','所选类目已不存在，请刷新后重新检查。',parent=self)
                    self.refresh_all(); return
                now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                note_text=self.note_entry.get().strip()
                if note_text==self.note_placeholder:
                    note_text=''
                for row,inc,out in changes:
                    cat=c.execute('SELECT id,stock FROM categories WHERE material_id=? AND name=?',(row['material_id'],row['combo'].get())).fetchone()
                    before=float(cat['stock']); after=before+inc-out
                    c.execute('UPDATE categories SET stock=? WHERE id=?',(after,cat['id']))
                    if inc:
                        c.execute('INSERT INTO logs(created_at,material_id,material_name,category_name,operation,quantity,before_stock,after_stock,operator,note) VALUES(?,?,?,?,?,?,?,?,?,?)',(now,row['material_id'],row['name'],row['combo'].get(),'入库',inc,before,before+inc,self.operator,note_text))
                        before=before+inc
                    if out:
                        c.execute('INSERT INTO logs(created_at,material_id,material_name,category_name,operation,quantity,before_stock,after_stock,operator,note) VALUES(?,?,?,?,?,?,?,?,?,?)',(now,row['material_id'],row['name'],row['combo'].get(),'出库',out,before,after,self.operator,note_text))
        except Exception as exc:
            messagebox.showerror('修改失败',f'本次库存修改未完成：{exc}',parent=self); return
        for row,_,_ in changes:
            row['in_entry'].delete(0,'end'); row['out_entry'].delete(0,'end')
        self.note_entry.delete(0,'end')
        self.note_entry.insert(0,self.note_placeholder)
        self.note_entry.configure(foreground='#888888')
        self.checked=False; self.confirm_btn.state(['disabled'])
        self.refresh_all()
        messagebox.showinfo('完成','库存修改成功，操作记录已保存。',parent=self)

    def build_settings(self,parent):
        # 设置区按钮采用更紧凑的尺寸，避免视觉上过于拥挤。
        ttk.Button(parent,text='增加物料',command=self.add_material,width=17,style='Small.TButton').pack(fill='x',pady=3)
        ttk.Button(parent,text='增加类目',command=self.toggle_add_category,width=17,style='Small.TButton').pack(fill='x',pady=3)

        self.category_add_panel=ttk.LabelFrame(parent,text='增加类目',padding=5)
        ttk.Label(self.category_add_panel,text='选择物料').pack(anchor='w')
        with connect() as c:
            materials=c.execute('SELECT id,name FROM materials WHERE active=1 ORDER BY id').fetchall()
        self.category_add_materials={m['name']:m['id'] for m in materials}
        self.category_add_combo=ttk.Combobox(self.category_add_panel,state='readonly',values=list(self.category_add_materials),width=18)
        self.category_add_combo.pack(fill='x',pady=(2,4))
        self.category_add_combo.bind('<<ComboboxSelected>>',self.category_add_material_changed)
        self.category_add_entry=ttk.Entry(self.category_add_panel)
        self.category_add_save=ttk.Button(self.category_add_panel,text='添加类目',command=self.save_category_from_panel,style='Small.TButton')
        self.category_add_panel.pack_forget()

        ttk.Button(parent,text='删除物料',command=self.delete_material,width=17,style='Small.TButton').pack(fill='x',pady=3)
        ttk.Button(parent,text='删除类目',command=self.toggle_delete_category,width=17,style='Small.TButton').pack(fill='x',pady=3)
        self.category_delete_panel=ttk.LabelFrame(parent,text='删除类目',padding=5)
        ttk.Label(self.category_delete_panel,text='选择物料').pack(anchor='w')
        self.delete_material_combo=ttk.Combobox(self.category_delete_panel,state='readonly',width=18)
        self.delete_material_combo.pack(fill='x',pady=(2,4))
        self.delete_material_combo.bind('<<ComboboxSelected>>',self.delete_material_selected)
        ttk.Label(self.category_delete_panel,text='选择类目').pack(anchor='w')
        self.delete_category_combo=ttk.Combobox(self.category_delete_panel,state='readonly',width=18)
        self.delete_category_combo.pack(fill='x',pady=(2,4))
        ttk.Button(self.category_delete_panel,text='确认删除类目',command=self.confirm_delete_category,style='Small.TButton').pack(fill='x',pady=(2,0))
        self.category_delete_panel.pack_forget()

        for text,cmd in [('显示所有库存',self.show_all_stock),('立即备份数据库',self.backup),('恢复数据库备份',self.restore)]:
            ttk.Button(parent,text=text,command=cmd,width=17,style='Small.TButton').pack(fill='x',pady=3)

        ttk.Separator(parent).pack(fill='x',pady=8)
        db_card=tk.Frame(parent,bg='#F2F6FB',highlightthickness=1,highlightbackground='#E0E8F1')
        db_card.pack(fill='x',pady=(2,0))
        tk.Label(db_card,text='数据库存储位置',bg='#F2F6FB',fg='#315B91',
                 font=('Microsoft YaHei UI',9,'bold')).pack(anchor='w',padx=8,pady=(7,3))
        display_path = str(DB_PATH).replace(chr(92), chr(92) + chr(10))
        tk.Label(db_card,text=display_path,bg='#F2F6FB',fg='#5E6E80',
                 font=('Microsoft YaHei UI',8,'bold'),justify='left',anchor='w',
                 wraplength=160).pack(fill='x',padx=8,pady=(0,8))
        ttk.Button(parent,text='查询操作记录',command=self.open_logs_window,width=17,style='Small.TButton').pack(fill='x',pady=(8,3))

    def toggle_add_category(self):
        if self.category_add_panel.winfo_manager():
            self.category_add_panel.pack_forget()
            return
        self.category_delete_panel.pack_forget()
        with connect() as c:
            materials=c.execute('SELECT id,name FROM materials WHERE active=1 ORDER BY id').fetchall()
        self.category_add_materials={m['name']:m['id'] for m in materials}
        self.category_add_combo['values']=list(self.category_add_materials)
        self.category_add_combo.set('')
        self.category_add_entry.delete(0,'end')
        self.category_add_entry.pack_forget()
        self.category_add_save.pack_forget()
        self.category_add_panel.pack(fill='x',pady=(0,5),after=self.category_add_panel.master.winfo_children()[1])

    def category_add_material_changed(self,event=None):
        self.category_add_entry.pack(fill='x',pady=(0,4))
        self.category_add_save.pack(fill='x')
        self.category_add_entry.delete(0,'end')
        self.category_add_entry.focus_set()

    def save_category_from_panel(self):
        material_name=self.category_add_combo.get()
        mid=self.category_add_materials.get(material_name)
        name=self.category_add_entry.get().strip()
        if not mid:
            messagebox.showwarning('提示','请先选择物料',parent=self); return
        if not name:
            messagebox.showwarning('提示','请输入类目名称',parent=self); return
        try:
            with connect() as c:
                now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                c.execute('INSERT INTO categories(material_id,name,stock,created_at) VALUES(?,?,0,?)',(mid,name,now))
                old=c.execute("SELECT id,stock FROM categories WHERE material_id=? AND name='未分类'",(mid,)).fetchone()
                if old:
                    old_stock=float(old['stock'])
                    if old_stock:
                        c.execute('UPDATE categories SET stock=stock+? WHERE material_id=? AND name=?',(old_stock,mid,name))
                        c.execute('INSERT INTO logs(created_at,material_id,material_name,category_name,operation,quantity,before_stock,after_stock,operator,note) VALUES(?,?,?,?,?,?,?,?,?,?)',
                                  (now,mid,material_name,name,'类目库存转移',abs(old_stock),0,old_stock,self.operator,'从“未分类”自动转入新类目'))
                    c.execute('DELETE FROM categories WHERE id=?',(old['id'],))
        except sqlite3.IntegrityError:
            messagebox.showerror('错误','该物料下已存在此类目',parent=self); return
        self.category_add_panel.pack_forget()
        self.rebuild_stock()
        self.refresh_logs()
        messagebox.showinfo('完成',f'已为“{material_name}”增加类目“{name}”。',parent=self)

    def toggle_delete_category(self):
        # 使用独立弹窗承载两个联动下拉框，避免设置栏空间不足导致面板被挤出可视区域。
        if getattr(self, 'category_delete_window', None) is not None:
            try:
                if self.category_delete_window.winfo_exists():
                    self.category_delete_window.lift()
                    return
            except tk.TclError:
                pass

        with connect() as c:
            materials=c.execute('SELECT id,name FROM materials WHERE active=1 ORDER BY id').fetchall()
        if not materials:
            messagebox.showinfo('提示','暂无可选择的物料。',parent=self)
            return

        self.delete_material_ids={m['name']:m['id'] for m in materials}
        self.delete_category_ids={}
        win=tk.Toplevel(self)
        self.category_delete_window=win
        win.title('删除类目')
        win.transient(self)
        win.resizable(False,False)
        win.grab_set()

        body=ttk.Frame(win,padding=16)
        body.pack(fill='both',expand=True)
        ttk.Label(body,text='选择物料').pack(anchor='w')
        self.delete_material_combo=ttk.Combobox(
            body,state='readonly',width=28,values=list(self.delete_material_ids)
        )
        self.delete_material_combo.pack(fill='x',pady=(4,12))
        self.delete_material_combo.bind('<<ComboboxSelected>>',self.delete_material_selected)

        ttk.Label(body,text='选择类目').pack(anchor='w')
        self.delete_category_combo=ttk.Combobox(body,state='readonly',width=28,values=[])
        self.delete_category_combo.pack(fill='x',pady=(4,14))
        ttk.Button(body,text='确认删除类目',command=self.confirm_delete_category).pack(fill='x')

        win.update_idletasks()
        x=self.winfo_rootx()+(self.winfo_width()-win.winfo_reqwidth())//2
        y=self.winfo_rooty()+(self.winfo_height()-win.winfo_reqheight())//2
        win.geometry(f'+{max(0,x)}+{max(0,y)}')

    def delete_material_selected(self,event=None):
        mid=self.delete_material_ids.get(self.delete_material_combo.get())
        cats=self.get_categories(mid) if mid else []
        self.delete_category_ids={c['name']:c['id'] for c in cats}
        self.delete_category_combo['values']=list(self.delete_category_ids)
        self.delete_category_combo.set('')

    def confirm_delete_category(self):
        material_name=self.delete_material_combo.get()
        name=self.delete_category_combo.get()
        cat_id=getattr(self,'delete_category_ids',{}).get(name)
        if not material_name or not cat_id:
            messagebox.showwarning('提示','请先选择物料和类目',parent=self.category_delete_window)
            return
        with connect() as c:
            cat=c.execute('SELECT stock FROM categories WHERE id=?',(cat_id,)).fetchone()
        if not cat:
            messagebox.showwarning('提示','该类目已不存在，请重新选择',parent=self.category_delete_window)
            return
        if float(cat['stock'])!=0:
            messagebox.showwarning('不能删除','该类目库存不为 0，请先处理库存。',parent=self.category_delete_window)
            return
        if not messagebox.askyesno('确认删除',f'确定删除物料“{material_name}”下的类目“{name}”吗？',parent=self.category_delete_window):
            return
        with connect() as c:
            c.execute('DELETE FROM categories WHERE id=?',(cat_id,))
        win=self.category_delete_window
        self.category_delete_window=None
        win.grab_release()
        win.destroy()
        self.rebuild_stock()
        self.refresh_logs()
        messagebox.showinfo('完成',f'类目“{name}”已删除。',parent=self)
        
    def choose_material(self,title='选择物料'):
        with connect() as c: rows=c.execute('SELECT id,name FROM materials WHERE active=1 ORDER BY id').fetchall()
        if not rows: messagebox.showinfo('提示','暂无物料'); return None
        win=tk.Toplevel(self); win.title(title); win.transient(self); win.grab_set()
        v=tk.StringVar(value=rows[0]['name'])
        ttk.Label(win,text='物料').pack(padx=15,pady=(15,4))
        cb=ttk.Combobox(win,state='readonly',textvariable=v,values=[r['name'] for r in rows],width=25); cb.pack(padx=15)
        result={}
        def ok(): result['id']=next(r['id'] for r in rows if r['name']==v.get()); win.destroy()
        ttk.Button(win,text='确定',command=ok).pack(pady=12)
        self.wait_window(win)
        return result.get('id')

    def add_material(self):
        n=simpledialog.askstring('增加物料','请输入物料名称：',parent=self)
        if not n:return
        u=simpledialog.askstring('增加物料','请输入库存单位（如卷、米、个）：',parent=self)
        if not u:return
        try:
            with connect() as c:c.execute('INSERT INTO materials(name,unit,stock,created_at) VALUES(?,?,0,?)',(n.strip(),u.strip(),datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
        except sqlite3.IntegrityError: messagebox.showerror('错误','物料名称已存在'); return
        self.rebuild_stock()

    def add_category(self):
        if not hasattr(self,'category_add_panel'):
            return
        if self.category_add_panel.winfo_manager():
            self.category_add_panel.pack_forget()
            return
        with connect() as c:
            materials=c.execute('SELECT id,name FROM materials WHERE active=1 ORDER BY id').fetchall()
        self.category_add_materials={m['name']:m['id'] for m in materials}
        self.category_add_combo['values']=list(self.category_add_materials)
        self.category_add_combo.set('')
        self.category_add_entry.delete(0,'end')
        self.category_add_entry.pack_forget()
        self.category_add_save.pack_forget()
        self.category_add_panel.pack(fill='x',pady=(0,5))

    def delete_material(self):
        mid=self.choose_material('选择要删除的物料')
        if not mid:return
        with connect() as c:
            m=c.execute('SELECT name FROM materials WHERE id=?',(mid,)).fetchone()
            total=c.execute('SELECT COALESCE(SUM(stock),0) FROM categories WHERE material_id=?',(mid,)).fetchone()[0]
        if total!=0: messagebox.showwarning('不能删除','该物料仍有库存，请先处理库存。'); return
        if messagebox.askyesno('确认删除',f'确定删除“{m["name"]}”及其类目吗？历史操作记录会保留。'):
            with connect() as c:
                c.execute('DELETE FROM categories WHERE material_id=?',(mid,))
                c.execute('UPDATE materials SET active=0 WHERE id=?',(mid,))
            self.rebuild_stock(); self.refresh_logs()

    def delete_category(self):
        self.toggle_delete_category()

    def adjust_stock(self):
        mid=self.choose_material('选择要调整库存的物料')
        if not mid:return
        cats=self.get_categories(mid)
        if not cats: messagebox.showinfo('提示','请先增加类目'); return
        names=[x['name'] for x in cats]
        catname=simpledialog.askstring('选择类目','请输入类目名称：\n'+'、'.join(names),parent=self)
        cat=next((x for x in cats if x['name']==catname),None)
        if not cat:return
        value=simpledialog.askfloat('修改库存',f'请输入 {catname} 的实际库存（{cat["stock"]:g}）：',minvalue=0,parent=self)
        if value is None:return
        before=float(cat['stock'])
        with connect() as c:
            c.execute('UPDATE categories SET stock=? WHERE id=?',(value,cat['id']))
            c.execute('INSERT INTO logs(created_at,material_id,material_name,category_name,operation,quantity,before_stock,after_stock,operator,note) VALUES(?,?,?,?,?,?,?,?,?,?)',(datetime.now().strftime('%Y-%m-%d %H:%M:%S'),mid,self.material_name(mid),catname,'库存调整',abs(value-before),before,value,self.operator,'手动修改库存'))
        self.refresh_all()

    def material_name(self,mid):
        with connect() as c:
            r=c.execute('SELECT name FROM materials WHERE id=?',(mid,)).fetchone()
        return r['name'] if r else ''

    def open_logs_window(self):
        existing=getattr(self,'logs_window',None)
        if existing is not None and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            self.refresh_logs()
            return
        win=tk.Toplevel(self)
        win.title('查询操作记录')
        win.geometry('1050x520')
        win.minsize(760,360)
        win.transient(self)
        self.logs_window=win
        self.log_area=ttk.LabelFrame(win,text='操作记录',padding=8)
        self.log_area.pack(fill='both',expand=True,padx=10,pady=10)
        self.build_logs()
        self.refresh_logs()
        def close_logs():
            self.logs_window=None
            win.destroy()
            # 关闭独立查询窗口后，恢复主界面底部的操作记录控件。
            if hasattr(self,'main_log_area') and self.main_log_area.winfo_exists():
                self.log_area=self.main_log_area
                for child in self.log_area.winfo_children():
                    child.destroy()
                self.build_logs()
                self.refresh_logs()
        win.protocol('WM_DELETE_WINDOW',close_logs)

    def build_logs(self,show_filters=True):
        if show_filters:
            bar=ttk.Frame(self.log_area); bar.pack(fill='x',pady=(0,6))
            ttk.Label(bar,text='物料').pack(side='left')
            with connect() as c: names=['全部物料']+[r['name'] for r in c.execute('SELECT name FROM materials WHERE active=1 ORDER BY id')]
            self.log_material=ttk.Combobox(bar,state='readonly',values=names,width=16); self.log_material.current(0); self.log_material.pack(side='left',padx=5)
            ttk.Label(bar,text='类目').pack(side='left')
            self.log_category=ttk.Combobox(bar,state='readonly',values=['全部类目'],width=16); self.log_category.current(0); self.log_category.pack(side='left',padx=5)
            self.log_material.bind('<<ComboboxSelected>>',self.log_material_changed)
            self.log_category.bind('<<ComboboxSelected>>',lambda e:self.refresh_logs())
            ttk.Button(bar,text='导出 CSV',command=self.export_logs).pack(side='right')
        cols=('time','material','category','op','qty','before','after','operator','note')
        # 操作记录表格同时提供横向、纵向滚动条；列宽固定，内容较宽时可横向拖动查看。
        table=ttk.Frame(self.log_area)
        table.pack(fill='both',expand=True)
        self.log_tree=ttk.Treeview(table,columns=cols,show='headings',height=5)
        for col,title,width in [('time','时间',218),('material','物料',100),('category','类目',90),('op','操作',85),('qty','数量',85),('before','操作前库存',143),('after','操作后库存',143),('operator','操作人',85),('note','备注',540)]:
            self.log_tree.heading(col,text=title)
            self.log_tree.column(col,width=width,minwidth=width,anchor='center',stretch=False)
        log_y=ttk.Scrollbar(table,orient='vertical',command=self.log_tree.yview)
        log_x=ttk.Scrollbar(table,orient='horizontal',command=self.log_tree.xview)
        self.log_tree.configure(yscrollcommand=log_y.set,xscrollcommand=log_x.set)
        self.log_tree.grid(row=0,column=0,sticky='nsew')
        log_y.grid(row=0,column=1,sticky='ns')
        log_x.grid(row=1,column=0,sticky='ew')
        table.grid_rowconfigure(0,weight=1)
        table.grid_columnconfigure(0,weight=1)
        self.log_tree.bind('<MouseWheel>',lambda e:self.log_tree.yview_scroll(int(-e.delta/120),'units'))

    def log_material_changed(self,event=None):
        name=self.log_material.get()
        with connect() as c:
            if name=='全部物料': cats=[r['category_name'] for r in c.execute("SELECT DISTINCT category_name FROM logs WHERE category_name<>'' ORDER BY category_name")]
            else: cats=[r['name'] for r in c.execute('SELECT c.name FROM categories c JOIN materials m ON m.id=c.material_id WHERE m.name=? ORDER BY c.id',(name,))]
        self.log_category['values']=['全部类目']+cats
        self.log_category.current(0)
        self.refresh_logs()

    def refresh_logs(self):
        if not hasattr(self,'log_tree'): return
        for x in self.log_tree.get_children(): self.log_tree.delete(x)
        material=self.log_material.get() if hasattr(self,'log_material') else '全部物料'
        category=self.log_category.get() if hasattr(self,'log_category') else '全部类目'
        sql='SELECT * FROM logs WHERE 1=1'; args=[]
        if material and material!='全部物料': sql+=' AND material_name=?'; args.append(material)
        if category and category!='全部类目': sql+=' AND category_name=?'; args.append(category)
        sql+=' ORDER BY id DESC LIMIT 3000'
        with connect() as c: rows=c.execute(sql,args).fetchall()
        for index,r in enumerate(rows):
            row_tag='evenrow' if index % 2 == 0 else 'oddrow'
            self.log_tree.insert('','end',values=(r['created_at'],r['material_name'],r['category_name'],r['operation'],f"{r['quantity']:g}",f"{r['before_stock']:g}",f"{r['after_stock']:g}",r['operator'],r['note']),tags=(row_tag,))
        self.log_tree.tag_configure('evenrow',background='#FFFFFF')
        self.log_tree.tag_configure('oddrow',background='#EAF4FC')

    def show_all_stock(self):
        win=tk.Toplevel(self); win.title('所有库存'); win.geometry('760x520'); win.transient(self)
        frame=ttk.Frame(win,padding=10); frame.pack(fill='both',expand=True)
        cols=('material','category','stock','unit')
        tree=ttk.Treeview(frame,columns=cols,show='headings')
        for col,label,width in [('material','物料',190),('category','类目',190),('stock','库存数量',150),('unit','单位',100)]:
            tree.heading(col,text=label); tree.column(col,width=width,anchor='center')
        sy=ttk.Scrollbar(frame,orient='vertical',command=tree.yview); tree.configure(yscrollcommand=sy.set)
        tree.pack(side='left',fill='both',expand=True); sy.pack(side='right',fill='y')
        with connect() as c:
            rows=c.execute('SELECT m.name,c.name AS category,c.stock,m.unit FROM materials m JOIN categories c ON c.material_id=m.id WHERE m.active=1 ORDER BY m.id,c.id').fetchall()
        for r in rows: tree.insert('','end',values=(r['name'],r['category'],f"{r['stock']:g}",r['unit']))
        ttk.Label(win,text=f'共 {len(rows)} 个物料类目',padding=6).pack(anchor='e')

    def refresh_stock(self):
        for row in self.rows: self.update_row_stock(row)

    def rebuild_stock(self):
        for w in self.stock_area.winfo_children(): w.destroy()
        self.build_stock(); self.refresh_stock(); self.invalidate_check()
        if hasattr(self,'log_material'):
            current=self.log_material.get()
            with connect() as c: names=['全部物料']+[r['name'] for r in c.execute('SELECT name FROM materials WHERE active=1 ORDER BY id')]
            self.log_material['values']=names
            self.log_material.current(names.index(current) if current in names else 0)
            self.log_material_changed()

    def refresh_all(self):
        self.refresh_stock(); self.refresh_logs()

    def auto_backup(self):
        dest=data_dir()/'backups'/f'warehouse_auto_{datetime.now():%Y%m%d}.db'
        if dest.exists(): return
        try:
            with connect() as c: c.execute('PRAGMA wal_checkpoint(FULL)')
            shutil.copy2(DB_PATH,dest)
        except Exception as exc: messagebox.showwarning('自动备份失败',f'自动备份未完成：{exc}')

    def backup(self):
        dest=data_dir()/'backups'/f'warehouse_{datetime.now():%Y%m%d_%H%M%S}.db'
        with connect() as c: c.execute('PRAGMA wal_checkpoint(FULL)')
        shutil.copy2(DB_PATH,dest); messagebox.showinfo('备份完成',f'备份已保存：\n{dest}')

    def restore(self):
        src=filedialog.askopenfilename(title='选择数据库备份',filetypes=[('SQLite 数据库','*.db')])
        if not src:return
        if not messagebox.askyesno('确认恢复','恢复会覆盖当前库存和记录，建议先备份。继续吗？'):return
        try:
            test=sqlite3.connect(src); result=test.execute('PRAGMA integrity_check').fetchone()[0]; test.close()
            if result!='ok': raise ValueError('备份数据库完整性检查未通过')
            with connect() as c:c.execute('PRAGMA wal_checkpoint(FULL)')
            shutil.copy2(src,DB_PATH); messagebox.showinfo('恢复完成','数据库已恢复，请重新登录。'); self.login()
        except Exception as exc: messagebox.showerror('恢复失败',str(exc))

    def export_logs(self):
        path=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV 文件','*.csv')],initialfile='仓库操作记录.csv')
        if not path:return
        with connect() as c: rows=c.execute('SELECT created_at,material_name,category_name,operation,quantity,before_stock,after_stock,operator,note FROM logs ORDER BY id DESC').fetchall()
        with open(path,'w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f); w.writerow(['时间','物料','类目','操作类型','数量','操作前库存','操作后库存','操作人','备注']); w.writerows([tuple(x) for x in rows])
        messagebox.showinfo('导出完成',f'已导出 {len(rows)} 条记录')

if __name__=='__main__':
    App().mainloop()
