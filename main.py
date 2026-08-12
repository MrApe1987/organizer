import fnmatch
import json
import os
import shutil
import time
import threading
from datetime import datetime
from tkinter import *
from tkinter import filedialog, messagebox, ttk

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler


CONFIG_FILE = "config_monitor.json"
HISTORICO_FILE = "historico_movimentacoes.json"

# Categorias Padrão para Organização Automática
CATEGORIAS_PADRAO = {
    "Imagens": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp"],
    "Documentos": [".pdf", ".docx", ".doc", ".txt", ".xlsx", ".pptx", ".csv"],
    "Compactados": [".zip", ".rar", ".7z", ".tar", ".gz"],
    "Instaladores": [".exe", ".msi", ".deb", ".dmg"],
    "Vídeos": [".mp4", ".mkv", ".avi", ".mov"],
    "Áudios": [".mp3", ".wav", ".flac", ".aac"]
}


def carregar_json(caminho, padrao):
    if os.path.exists(caminho):
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return padrao
    return padrao


def salvar_json(caminho, dados):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=4)


# --- Handler do Watchdog ---
class MonitorHandler(FileSystemEventHandler):
    def __init__(self, regras, log_callback, registrar_historico_callback):
        super().__init__()
        self.regras = regras
        self.log_callback = log_callback
        self.registrar_historico_callback = registrar_historico_callback

    def on_created(self, event):
        if event.is_directory:
            return

        caminho_origem = event.src_path
        nome_arquivo = os.path.basename(caminho_origem)

        if nome_arquivo.endswith(('.tmp', '.crdownload', '.part', '.download')):
            return

        threading.Thread(
            target=self.processar_arquivo,
            args=(nome_arquivo, caminho_origem),
            daemon=True
        ).start()

    def processar_arquivo(self, nome_arquivo, caminho_origem):
        self.aguardar_escrita(caminho_origem)
        mover_arquivo_com_regras(caminho_origem, self.regras, self.log_callback, self.registrar_historico_callback)

    def aguardar_escrita(self, caminho):
        tamanho_anterior = -1
        while os.path.exists(caminho):
            try:
                tamanho_atual = os.path.getsize(caminho)
                if tamanho_atual == tamanho_anterior and tamanho_atual > 0:
                    break
                tamanho_anterior = tamanho_atual
                time.sleep(1)
            except (FileNotFoundError, PermissionError):
                time.sleep(1)


# --- Função Auxiliar de Movimentação ---
def mover_arquivo_com_regras(caminho_origem, regras, log_callback, registrar_historico_callback):
    if not os.path.exists(caminho_origem):
        return

    nome_arquivo = os.path.basename(caminho_origem)

    for regra in regras:
        termo = regra["termo"].lower()
        pasta_destino = regra["destino"]

        # Suporta busca por palavra ou por wildcard (ex: *.pdf)
        corresponde = fnmatch.fnmatch(nome_arquivo.lower(), termo) or (termo in nome_arquivo.lower())

        if corresponde:
            pasta_atual = os.path.dirname(caminho_origem)
            if os.path.abspath(pasta_atual).lower() == os.path.abspath(pasta_destino).lower():
                continue

            if not os.path.exists(pasta_destino):
                try:
                    os.makedirs(pasta_destino)
                except Exception as e:
                    log_callback(f"[ERRO] Falha ao criar destino: {e}")
                    return

            destino_final = os.path.join(pasta_destino, nome_arquivo)

            if os.path.exists(destino_final):
                base, ext = os.path.splitext(nome_arquivo)
                contador = 1
                while os.path.exists(destino_final):
                    destino_final = os.path.join(pasta_destino, f"{base} ({contador}){ext}")
                    contador += 1

            try:
                shutil.move(caminho_origem, destino_final)
                log_callback(f"Movido: {nome_arquivo} ──> {pasta_destino}")
                registrar_historico_callback(caminho_origem, destino_final)
            except Exception as e:
                log_callback(f"[ERRO] Falha ao mover {nome_arquivo}: {e}")
            break


# --- Interface Gráfica ---
class MonitorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Monitor Avançado de Pastas")
        self.root.geometry("760x730")
        self.root.configure(bg="#F5F5F7")

        config = carregar_json(CONFIG_FILE, {"pastas": [os.path.expanduser("~/Downloads")], "regras": []})
        self.pastas_monitorar = config.get("pastas", [])
        self.regras = config.get("regras", [])
        self.historico = carregar_json(HISTORICO_FILE, [])

        self.observer = None
        self.monitorando = False

        self.criar_interface()
        self.atualizar_listas_interface()

    def criar_interface(self):
        # Header
        header = Frame(self.root, bg="#2C3E50", height=60)
        header.pack(fill="x")
        header.pack_propagate(0)

        Label(header, text="Monitor de Arquivos Inteligente", bg="#2C3E50",
              fg="white", font=("Segoe UI", 13, "bold")).pack(side="left", padx=20, pady=15)

        self.lbl_status = Label(header, text="STATUS: DESLIGADO", bg="#E74C3C",
                                fg="white", font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.lbl_status.pack(side="right", padx=20)

        corpo = Frame(self.root, bg="#F5F5F7")
        corpo.pack(fill="both", expand=True, padx=20, pady=10)

        # 1. Pastas a Monitorar
        Label(corpo, text="1. Pastas Monitoradas (Salvas via JSON):", bg="#F5F5F7",
              font=("Segoe UI", 10, "bold")).pack(anchor="w")

        f_pastas = Frame(corpo, bg="#F5F5F7")
        f_pastas.pack(fill="x", pady=(2, 8))

        self.listbox_pastas = Listbox(f_pastas, height=3, bg="white", borderwidth=1)
        self.listbox_pastas.pack(side="left", fill="x", expand=True, padx=(0, 5))

        f_btn_pastas = Frame(f_pastas, bg="#F5F5F7")
        f_btn_pastas.pack(side="right")
        ttk.Button(f_btn_pastas, text="Adicionar", command=self.adicionar_pasta_monitorar).pack(fill="x", pady=1)
        ttk.Button(f_btn_pastas, text="Remover", command=self.remover_pasta_monitorar).pack(fill="x", pady=1)

        # 2. Regras
        Label(corpo, text="2. Regras de Movimentação (Termo ou *.extensao):", bg="#F5F5F7",
              font=("Segoe UI", 10, "bold")).pack(anchor="w")

        f_inputs = Frame(corpo, bg="#F5F5F7")
        f_inputs.pack(fill="x", pady=(2, 5))

        Label(f_inputs, text="Termo:", bg="#F5F5F7").pack(side="left")
        self.txt_termo = Entry(f_inputs, width=12)
        self.txt_termo.pack(side="left", padx=(5, 8))

        self.txt_destino = Entry(f_inputs)
        self.txt_destino.pack(side="left", fill="x", expand=True, padx=(0, 5))

        ttk.Button(f_inputs, text="Destino", command=self.selecionar_destino).pack(side="left", padx=(0, 5))
        ttk.Button(f_inputs, text="Adicionar Regra", command=self.adicionar_regra).pack(side="left")

        f_regras = Frame(corpo, bg="#F5F5F7")
        f_regras.pack(fill="x", pady=(2, 8))

        self.listbox_regras = Listbox(f_regras, height=3, bg="white", borderwidth=1)
        self.listbox_regras.pack(side="left", fill="x", expand=True, padx=(0, 5))
        ttk.Button(f_regras, text="Remover", command=self.remover_regra).pack(side="right", anchor="n")

        # 3. Ferramentas de Organização Manual (Existentes)
        f_varrer = Frame(corpo, bg="#F5F5F7")
        f_varrer.pack(fill="x", pady=4)

        ttk.Button(f_varrer, text="🧹 Organizar Arquivos Antigos (Aplicar Regras)",
                   command=self.varrer_e_organizar_existentes).pack(side="left", fill="x", expand=True, padx=(0, 5))

        ttk.Button(f_varrer, text="📂 Auto-Organizar por Extensão (.pdf, .jpg...)",
                   command=self.auto_organizar_por_categoria).pack(side="right", fill="x", expand=True)

        # 4. Controles Principais e Undo
        f_acoes = Frame(corpo, bg="#F5F5F7")
        f_acoes.pack(fill="x", pady=6)

        self.btn_toggle = Button(f_acoes, text="LIGAR MONITORAMENTO EM TEMPO REAL", bg="#27AE60", fg="white",
                                 font=("Segoe UI", 10, "bold"), relief="flat",
                                 command=self.toggle_monitoramento, pady=6)
        self.btn_toggle.pack(side="left", fill="x", expand=True, padx=(0, 5))

        self.btn_undo = Button(f_acoes, text="↩ Desfazer Última Ação", bg="#E67E22", fg="white",
                               font=("Segoe UI", 10, "bold"), relief="flat",
                               command=self.desfazer_ultima_acao, pady=6)
        self.btn_undo.pack(side="right")

        # 5. Log
        Label(corpo, text="Log de Atividades:", bg="#F5F5F7", font=("Segoe UI", 9, "bold")).pack(anchor="w")

        f_log = Frame(corpo, bg="#F5F5F7")
        f_log.pack(fill="both", expand=True, pady=(2, 0))

        scrollbar = Scrollbar(f_log)
        scrollbar.pack(side="right", fill="y")

        self.txt_log = Text(f_log, bg="#1E1E1E", fg="#D4D4D4", wrap="word",
                            yscrollcommand=scrollbar.set, state="disabled", height=6)
        self.txt_log.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.txt_log.yview)

    # --- Persistência em JSON ---
    def salvar_configuracoes(self):
        salvar_json(CONFIG_FILE, {"pastas": self.pastas_monitorar, "regras": self.regras})

    def atualizar_listas_interface(self):
        self.listbox_pastas.delete(0, END)
        for p in self.pastas_monitorar:
            self.listbox_pastas.insert(END, p)

        self.listbox_regras.delete(0, END)
        for r in self.regras:
            self.listbox_regras.insert(END, f"'{r['termo']}'  ──>  {r['destino']}")

    # --- Ações de Tela ---
    def adicionar_pasta_monitorar(self):
        pasta = filedialog.askdirectory(title="Selecione pasta para monitorar")
        if pasta and pasta not in self.pastas_monitorar:
            self.pastas_monitorar.append(pasta)
            self.salvar_configuracoes()
            self.atualizar_listas_interface()

    def remover_pasta_monitorar(self):
        sel = self.listbox_pastas.curselection()
        if sel:
            idx = sel[0]
            del self.pastas_monitorar[idx]
            self.salvar_configuracoes()
            self.atualizar_listas_interface()

    def selecionar_destino(self):
        pasta = filedialog.askdirectory(title="Selecione a pasta de destino")
        if pasta:
            self.txt_destino.delete(0, END)
            self.txt_destino.insert(0, pasta)

    def adicionar_regra(self):
        termo = self.txt_termo.get().strip()
        destino = self.txt_destino.get().strip()
        if not termo or not destino:
            messagebox.showwarning("Aviso", "Preencha o termo e o destino.")
            return

        self.regras.append({"termo": termo, "destino": destino})
        self.salvar_configuracoes()
        self.atualizar_listas_interface()
        self.txt_termo.delete(0, END)
        self.txt_destino.delete(0, END)

    def remover_regra(self):
        sel = self.listbox_regras.curselection()
        if sel:
            idx = sel[0]
            del self.regras[idx]
            self.salvar_configuracoes()
            self.atualizar_listas_interface()

    # --- Varredura Manual / Organização de Antigos ---
    def varrer_e_organizar_existentes(self):
        """Aplica as regras cadastradas em todos os arquivos já existentes."""
        if not self.regras:
            messagebox.showwarning("Aviso", "Cadastre regras antes de executar a varredura.")
            return

        def rodar():
            self.log("[INÍCIO] Varrendo arquivos existentes...")
            total_movidos = 0
            for pasta in self.pastas_monitorar:
                if not os.path.exists(pasta):
                    continue
                for item in os.listdir(pasta):
                    caminho_item = os.path.join(pasta, item)
                    if os.path.isfile(caminho_item):
                        if not item.endswith(('.tmp', '.crdownload', '.part', '.download')):
                            mover_arquivo_com_regras(caminho_item, self.regras, self.log, self.registrar_historico)
                            total_movidos += 1
            self.log(f"[FIM] Varredura concluída.")

        threading.Thread(target=rodar, daemon=True).start()

    def auto_organizar_por_categoria(self):
        """Organiza automaticamente por tipo de extensão dentro da própria pasta."""
        def rodar():
            self.log("[AUTO-ORGANIZAR] Separando arquivos por tipo...")
            for pasta in self.pastas_monitorar:
                if not os.path.exists(pasta):
                    continue
                for item in os.listdir(pasta):
                    caminho_item = os.path.join(pasta, item)
                    if os.path.isfile(caminho_item):
                        ext = os.path.splitext(item)[1].lower()
                        for cat, extensoes in CATEGORIAS_PADRAO.items():
                            if ext in extensoes:
                                pasta_cat = os.path.join(pasta, cat)
                                regra_temp = [{"termo": f"*{ext}", "destino": pasta_cat}]
                                mover_arquivo_com_regras(caminho_item, regra_temp, self.log, self.registrar_historico)
                                break
            self.log("[AUTO-ORGANIZAR] Concluído com sucesso!")

        threading.Thread(target=rodar, daemon=True).start()

    def log(self, mensagem):
        def escrever():
            try:
                if self.root.winfo_exists():
                    self.txt_log.configure(state="normal")
                    hora = datetime.now().strftime("%H:%M:%S")
                    self.txt_log.insert(END, f"[{hora}] {mensagem}\n")
                    self.txt_log.see(END)
                    self.txt_log.configure(state="disabled")
            except Exception:
                pass

        try:
            if self.root.winfo_exists():
                self.root.after(0, escrever)
        except Exception:
            pass

    # --- Desfazer Movimentação ---
    def registrar_historico(self, origem, destino):
        item = {
            "origem": origem,
            "destino": destino,
            "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        self.historico.append(item)
        salvar_json(HISTORICO_FILE, self.historico)

    def desfazer_ultima_acao(self):
        if not self.historico:
            messagebox.showinfo("Informação", "Não há nenhuma movimentação para desfazer.")
            return

        ultima = self.historico.pop()
        origem_original = ultima["origem"]
        destino_atual = ultima["destino"]

        if os.path.exists(destino_atual):
            try:
                pasta_origem = os.path.dirname(origem_original)
                if not os.path.exists(pasta_origem):
                    os.makedirs(pasta_origem)

                shutil.move(destino_atual, origem_original)
                salvar_json(HISTORICO_FILE, self.historico)
                nome_arq = os.path.basename(origem_original)
                self.log(f"[DESFEITO] {nome_arq} devolvido para -> {pasta_origem}")
                messagebox.showinfo("Sucesso", f"O arquivo '{nome_arq}' foi retornado à origem!")
            except Exception as e:
                self.log(f"[ERRO DESFAZER] {e}")
                self.historico.append(ultima)
        else:
            messagebox.showerror("Erro", f"O arquivo não foi encontrado em: {destino_atual}")

    # --- Watchdog e Encerramento ---
    def toggle_monitoramento(self):
        if not self.monitorando:
            self.iniciar_monitoramento()
        else:
            self.parar_monitoramento()

    def iniciar_monitoramento(self):
        if not self.pastas_monitorar or not self.regras:
            messagebox.showwarning("Aviso", "Cadastre ao menos uma pasta e uma regra.")
            return

        handler = MonitorHandler(self.regras, self.log, self.registrar_historico)
        self.observer = Observer()

        pastas_ok = 0
        for p in self.pastas_monitorar:
            if os.path.exists(p):
                self.observer.schedule(handler, path=p, recursive=False)
                pastas_ok += 1

        if pastas_ok == 0:
            messagebox.showerror("Erro", "Nenhuma pasta configurada existe no disco.")
            return

        self.observer.start()
        self.monitorando = True
        self.lbl_status.config(text="STATUS: LIGADO", bg="#27AE60")
        self.btn_toggle.config(text="DESLIGAR MONITORAMENTO", bg="#C0392B")
        self.log(f"Monitoramento ativo em {pastas_ok} pasta(s).")

    def parar_monitoramento(self):
        if self.observer and self.monitorando:
            self.observer.stop()
            self.observer.join()

        self.monitorando = False
        self.lbl_status.config(text="STATUS: DESLIGADO", bg="#E74C3C")
        self.btn_toggle.config(text="LIGAR MONITORAMENTO EM TEMPO REAL", bg="#27AE60")
        self.log("Monitoramento desligado.")

    def encerrar(self):
        if self.monitorando:
            self.parar_monitoramento()
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    root = Tk()
    app = MonitorApp(root)
    root.protocol("WM_DELETE_WINDOW", app.encerrar)
    root.mainloop()