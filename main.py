import csv, hashlib, os, secrets, shutil, sqlite3, sys, tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog, filedialog

APP_NAME = '仓库管理系统'
DEFAULT_ITEMS = [('帆布','卷'),('手提','米'),('覆膜','米'),('磁扣','个'),('按扣','个'),('拉链','米'),('拉头','个'),('小口袋','个'),('线','卷'),('包装袋','个'),('纸箱','个'),('胶布','卷')]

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
    with connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE NOT NULL,salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,unit TEXT NOT NULL,stock REAL NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,material_id INTEGER,material_name TEXT NOT NULL,operation TEXT NOT NULL,quantity REAL NOT NULL,before_stock REAL NOT NULL,after_stock REAL NOT NULL,operator TEXT NOT NULL,note TEXT NOT NULL DEFAULT '',FOREIGN KEY(material_id) REFERENCES materials(id));
        CREATE INDEX IF NOT EXISTS idx_logs_date ON logs(created_at);
        ''')
        if c.execute('SELECT COUNT(*) FROM materials').fetchone()[0] == 0:
            now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            c.executemany('INSERT INTO materials(name,unit,stock,created_at) VALUES(?,?,0,?)',[(n,u,now) for n,u in DEFAULT_ITEMS])
        # 兼容旧版本：把原管理员账号的密码凭据迁移为单一系统密码，不再要求账号。
        if not c.execute("SELECT 1 FROM settings WHERE key='admin_salt'").fetchone():
            old=c.execute('SELECT salt,password_hash FROM users ORDER BY id LIMIT 1').fetchone()
            if old:
                c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_salt',?)",(old['salt'],))
                c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_password_hash',?)",(old['password_hash'],))

def hash_password(password,salt):
    # salt 以十六进制字符串保存到 SQLite，计算时必须还原为 bytes。
    salt_bytes=bytes.fromhex(salt) if isinstance(salt,str) else salt
    return hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),salt_bytes,240000).hex()

def verify_password(password,row):
    return secrets.compare_digest(hash_password(password,row['salt']),row['password_hash'])

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title(APP_NAME+' V1.0'); self.geometry('1120x720'); self.minsize(900,600)
        self.operator=''; self.style=ttk.Style(self); self.style.configure('Treeview',rowheight=30,font=('Microsoft YaHei UI',10)); self.style.configure('Treeview.Heading',font=('Microsoft YaHei UI',10,'bold'))
        init_db(); self.login()
    def login(self):
        for w in self.winfo_children(): w.destroy()
        frame=ttk.Frame(self,padding=35); frame.place(relx=.5,rely=.45,anchor='center')
        ttk.Label(frame,text=APP_NAME,font=('Microsoft YaHei UI',22,'bold')).pack(pady=(0,18))
        with connect() as c:
            salt=c.execute("SELECT value FROM settings WHERE key='admin_salt'").fetchone()
            password_hash=c.execute("SELECT value FROM settings WHERE key='admin_password_hash'").fetchone()
        if not salt or not password_hash:
            ttk.Label(frame,text='首次使用，请设置系统密码').pack(pady=5)
            ttk.Label(frame,text='设置密码（至少 8 位）').pack(anchor='w')
            pwd=ttk.Entry(frame,width=32,show='*'); pwd.pack(pady=6); pwd.focus_set()
            ttk.Label(frame,text='再次确认密码').pack(anchor='w')
            confirm=ttk.Entry(frame,width=32,show='*'); confirm.pack(pady=6)
            def save_password():
                try:
                    value=pwd.get(); repeated=confirm.get()
                    if len(value)<8:
                        messagebox.showwarning('提示','密码至少需要 8 位',parent=self); return
                    if value!=repeated:
                        messagebox.showwarning('提示','两次输入的密码不一致',parent=self); return
                    new_salt=secrets.token_hex(16)
                    new_hash=hash_password(value,new_salt)
                    with connect() as c:
                        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_salt',?)",(new_salt,))
                        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('admin_password_hash',?)",(new_hash,))
                    self.operator='管理员'
                    messagebox.showinfo('设置成功','系统密码已设置。',parent=self)
                    self.show_main()
                except Exception as exc:
                    messagebox.showerror('设置失败',f'无法保存密码：{exc}',parent=self)
            ttk.Button(frame,text='设置密码并进入系统',command=save_password).pack(fill='x',pady=12)
            confirm.bind('<Return>',lambda e:save_password())
        else:
            ttk.Label(frame,text='请输入系统密码').pack(anchor='w')
            pwd=ttk.Entry(frame,width=32,show='*'); pwd.pack(pady=8); pwd.focus_set()
            def go():
                try:
                    value=pwd.get()
                    if not value:
                        messagebox.showwarning('提示','请输入密码',parent=self); return
                    if secrets.compare_digest(hash_password(value,salt['value']),password_hash['value']):
                        self.operator='管理员'; self.show_main()
                    else:
                        messagebox.showerror('登录失败','密码错误，请重新输入。',parent=self)
                        pwd.delete(0,'end'); pwd.focus_set()
                except Exception as exc:
                    messagebox.showerror('登录失败',f'登录时发生错误：{exc}',parent=self)
            ttk.Button(frame,text='登录',command=go).pack(fill='x',pady=12)
            pwd.bind('<Return>',lambda e:go())
    def show_main(self):
        self.auto_backup()
        for w in self.winfo_children(): w.destroy()
        top=ttk.Frame(self,padding=12); top.pack(fill='x')
        ttk.Label(top,text='仓库管理系统',font=('Microsoft YaHei UI',19,'bold')).pack(side='left')
        ttk.Label(top,text='当前用户：管理员').pack(side='right')
        tabs=ttk.Notebook(self); tabs.pack(fill='both',expand=True,padx=12,pady=8)
        self.stock_tab=ttk.Frame(tabs,padding=10); self.log_tab=ttk.Frame(tabs,padding=10); self.settings_tab=ttk.Frame(tabs,padding=10)
        tabs.add(self.stock_tab,text='库存管理'); tabs.add(self.log_tab,text='操作记录'); tabs.add(self.settings_tab,text='设置 / 备份')
        self.build_stock(); self.build_logs(); self.build_settings(); self.refresh_all()
    def build_stock(self):
        bar=ttk.Frame(self.stock_tab); bar.pack(fill='x',pady=(0,8))
        ttk.Button(bar,text='入库',command=lambda:self.stock_action('入库')).pack(side='left',padx=3)
        ttk.Button(bar,text='出库',command=lambda:self.stock_action('出库')).pack(side='left',padx=3)
        ttk.Button(bar,text='库存调整',command=lambda:self.stock_action('库存调整')).pack(side='left',padx=3)
        ttk.Button(bar,text='刷新',command=self.refresh_stock).pack(side='right',padx=3)
        cols=('id','name','unit','stock'); self.stock_tree=ttk.Treeview(self.stock_tab,columns=cols,show='headings')
        for col,title,width in [('id','编号',70),('name','物料名称',300),('unit','单位',150),('stock','当前库存',180)]: self.stock_tree.heading(col,text=title); self.stock_tree.column(col,width=width,anchor='center')
        self.stock_tree.pack(fill='both',expand=True)
        ttk.Label(self.stock_tab,text='提示：库存数量支持小数；所有确认的库存变动都会自动写入操作记录。',foreground='#555').pack(anchor='w',pady=8)
    def selected_material(self):
        s=self.stock_tree.selection()
        if not s: messagebox.showinfo('提示','请先选择一项物料'); return None
        return self.stock_tree.item(s[0])['values']
    def stock_action(self,op):
        row=self.selected_material()
        if not row:return
        mid,name,unit,stock=row
        win=tk.Toplevel(self); win.title(op); win.resizable(False,False); win.transient(self); win.grab_set()
        f=ttk.Frame(win,padding=18); f.pack()
        ttk.Label(f,text=f'{name}（单位：{unit}）').grid(row=0,column=0,columnspan=2,pady=6)
        ttk.Label(f,text='数量').grid(row=1,column=0,sticky='e',padx=6,pady=6); qty=ttk.Entry(f,width=22); qty.grid(row=1,column=1,pady=6)
        ttk.Label(f,text='备注').grid(row=2,column=0,sticky='e',padx=6,pady=6); note=ttk.Entry(f,width=22); note.grid(row=2,column=1,pady=6)
        def save():
            try: amount=float(qty.get())
            except ValueError: messagebox.showwarning('提示','请输入有效数字'); return
            if (amount<0 if op=='库存调整' else amount<=0): messagebox.showwarning('提示','库存调整不能小于 0；入库和出库数量必须大于 0'); return
            with connect() as c:
                m=c.execute('SELECT * FROM materials WHERE id=? AND active=1',(mid,)).fetchone()
                before=float(m['stock']); after=before+amount if op=='入库' else before-amount if op=='出库' else amount
                if op=='库存调整':
                    if amount<0: messagebox.showwarning('提示','库存不能为负数'); return
                    delta=after-before
                else: delta=amount if op=='入库' else -amount
                if after<0: messagebox.showwarning('库存不足',f'当前库存：{before:g} {unit}'); return
                c.execute('UPDATE materials SET stock=? WHERE id=?',(after,mid))
                c.execute('INSERT INTO logs(created_at,material_id,material_name,operation,quantity,before_stock,after_stock,operator,note) VALUES(?,?,?,?,?,?,?,?,?)',(datetime.now().strftime('%Y-%m-%d %H:%M:%S'),mid,name,op,abs(delta),before,after,self.operator,note.get().strip()))
            win.destroy(); self.refresh_all()
        ttk.Button(f,text='确认',command=save).grid(row=3,column=0,columnspan=2,pady=12)
    def build_logs(self):
        bar=ttk.Frame(self.log_tab); bar.pack(fill='x',pady=(0,8))
        ttk.Label(bar,text='物料筛选').pack(side='left'); self.log_filter=ttk.Entry(bar,width=18); self.log_filter.pack(side='left',padx=5)
        ttk.Button(bar,text='查询',command=self.refresh_logs).pack(side='left'); ttk.Button(bar,text='导出 CSV',command=self.export_logs).pack(side='right')
        cols=('time','material','op','qty','before','after','operator','note'); self.log_tree=ttk.Treeview(self.log_tab,columns=cols,show='headings')
        headers=[('time','时间',155),('material','物料',140),('op','操作',100),('qty','变动数量',100),('before','修改前',100),('after','修改后',100),('operator','操作人',110),('note','备注',220)]
        for c,t,w in headers:self.log_tree.heading(c,text=t);self.log_tree.column(c,width=w,anchor='center')
        self.log_tree.pack(fill='both',expand=True)
    def build_settings(self):
        f=ttk.Frame(self.settings_tab); f.pack(anchor='nw',fill='x')
        ttk.Button(f,text='新增物料',command=self.add_material).pack(side='left',padx=4,pady=4)
        ttk.Button(f,text='修改选中物料名称/单位',command=self.edit_material).pack(side='left',padx=4,pady=4)
        ttk.Button(f,text='删除选中物料',command=self.delete_material).pack(side='left',padx=4,pady=4)
        ttk.Button(f,text='立即备份数据库',command=self.backup).pack(side='left',padx=4,pady=4)
        ttk.Button(f,text='恢复数据库备份',command=self.restore).pack(side='left',padx=4,pady=4)
        ttk.Label(self.settings_tab,text=f'数据库位置：{DB_PATH}',wraplength=900).pack(anchor='w',pady=18)
        ttk.Label(self.settings_tab,text='建议定期将备份复制到 U 盘或其他磁盘。卸载程序不会自动删除本地数据库。',foreground='#555').pack(anchor='w')
    def add_material(self):
        n=simpledialog.askstring('新增物料','物料名称：',parent=self); u=simpledialog.askstring('新增物料','库存单位：',parent=self)
        if not n or not u:return
        try:
            with connect() as c:c.execute('INSERT INTO materials(name,unit,stock,created_at) VALUES(?,?,0,?)',(n.strip(),u.strip(),datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
        except sqlite3.IntegrityError:messagebox.showerror('错误','物料名称已存在');return
        self.refresh_all()
    def edit_material(self):
        r=self.selected_material()
        if not r:return
        n=simpledialog.askstring('修改物料','物料名称：',initialvalue=r[1],parent=self); u=simpledialog.askstring('修改物料','单位：',initialvalue=r[2],parent=self)
        if not n or not u:return
        try:
            with connect() as c:c.execute('UPDATE materials SET name=?,unit=? WHERE id=?',(n.strip(),u.strip(),r[0]))
        except sqlite3.IntegrityError:messagebox.showerror('错误','物料名称已存在');return
        self.refresh_all()
    def delete_material(self):
        r=self.selected_material()
        if not r:return
        if float(r[3])!=0:messagebox.showwarning('不能删除','该物料库存不为 0，请先处理库存');return
        if messagebox.askyesno('确认删除',f'确定删除物料“{r[1]}”吗？历史操作记录仍会保留。'):
            with connect() as c:c.execute('UPDATE materials SET active=0 WHERE id=?',(r[0],))
            self.refresh_all()
    def auto_backup(self):
        folder=data_dir()/'backups'
        dest=folder/f'warehouse_auto_{datetime.now():%Y%m%d}.db'
        if dest.exists(): return
        try:
            with connect() as c: c.execute('PRAGMA wal_checkpoint(FULL)')
            shutil.copy2(DB_PATH,dest)
        except Exception as exc:
            messagebox.showwarning('自动备份失败',f'自动备份未完成：{exc}')
    def backup(self):
        dest=data_dir()/'backups'/f'warehouse_{datetime.now():%Y%m%d_%H%M%S}.db'
        with connect() as c: c.execute('PRAGMA wal_checkpoint(FULL)')
        shutil.copy2(DB_PATH,dest); messagebox.showinfo('备份完成',f'备份已保存：\n{dest}')
    def restore(self):
        src=filedialog.askopenfilename(title='选择数据库备份',filetypes=[('SQLite 数据库','*.db')])
        if not src:return
        if not messagebox.askyesno('确认恢复','恢复会覆盖当前库存和记录，建议先备份。继续吗？'):return
        try:
            test=sqlite3.connect(src); test.execute('PRAGMA integrity_check'); test.close()
            with connect() as c:c.execute('PRAGMA wal_checkpoint(FULL)')
            shutil.copy2(src,DB_PATH); messagebox.showinfo('恢复完成','数据库已恢复，请重新登录。'); self.login()
        except Exception as e:messagebox.showerror('恢复失败',str(e))
    def export_logs(self):
        p=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV 文件','*.csv')],initialfile='仓库操作记录.csv')
        if not p:return
        with connect() as c: rows=c.execute('SELECT created_at,material_name,operation,quantity,before_stock,after_stock,operator,note FROM logs ORDER BY id DESC').fetchall()
        with open(p,'w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f);w.writerow(['时间','物料','操作类型','变动数量','修改前库存','修改后库存','操作人','备注']);w.writerows([tuple(x) for x in rows])
        messagebox.showinfo('导出完成',f'已导出 {len(rows)} 条记录')
    def refresh_stock(self):
        for x in self.stock_tree.get_children():self.stock_tree.delete(x)
        with connect() as c: rows=c.execute('SELECT id,name,unit,stock FROM materials WHERE active=1 ORDER BY id').fetchall()
        for r in rows:self.stock_tree.insert('','end',values=(r['id'],r['name'],r['unit'],f"{r['stock']:g}"))
    def refresh_logs(self):
        for x in self.log_tree.get_children():self.log_tree.delete(x)
        key=self.log_filter.get().strip()
        with connect() as c: rows=c.execute('SELECT * FROM logs WHERE material_name LIKE ? ORDER BY id DESC LIMIT 2000',(f'%{key}%',)).fetchall()
        for r in rows:self.log_tree.insert('','end',values=(r['created_at'],r['material_name'],r['operation'],f"{r['quantity']:g}",f"{r['before_stock']:g}",f"{r['after_stock']:g}",r['operator'],r['note']))
    def refresh_all(self):self.refresh_stock();self.refresh_logs()

if __name__=='__main__':
    App().mainloop()
