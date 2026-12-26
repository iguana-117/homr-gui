import ctypes
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from homr_gui import Cancelled, UserError, __version__, engine
from homr_gui.pages import parse_pages
from homr_gui.render import page_count

TITLE = "homr GUI"
DOWNLOAD_SIZE = {engine.CUDA: "circa 2,5 GB", engine.CPU: "circa 500 MB"}
ABOUT = f"""homr GUI {__version__}
Trasforma spartiti PDF in MusicXML.
https://github.com/iguana-117/homr-gui

Copyright © 2026 iguana-117
Software libero con licenza GPL-3.0 o successiva, SENZA ALCUNA GARANZIA.
Testo della licenza: https://www.gnu.org/licenses/gpl-3.0.html

Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0
Modelli di homr: CC BY-SA 4.0

Include uv (MIT / Apache-2.0), pypdfium2 e PDFium (BSD-3-Clause / Apache-2.0)."""


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.messages: queue.Queue[tuple] = queue.Queue()
        self.job: engine.Job | None = None
        self.closing = False
        self.suggested_output = ""
        self.last_output: Path | None = None

        self.pdf = tk.StringVar()
        self.pages = tk.StringVar()
        self.pages_hint = tk.StringVar(value="vuoto = tutte")
        self.output = tk.StringVar()
        self.engine = tk.StringVar(value=engine.CUDA if engine.has_nvidia_gpu() else engine.CPU)
        self.status = tk.StringVar(value="Scegli un PDF.")

        self._build()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self._poll)

    # --- finestra ---

    def _build(self) -> None:
        self.root.title(TITLE)
        frame = ttk.Frame(self.root, padding=14)
        frame.grid(sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        def label(row: int, text: str) -> None:
            ttk.Label(frame, text=text).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=4)

        label(0, "PDF")
        pdf_entry = ttk.Entry(frame, textvariable=self.pdf, width=62)
        pdf_entry.grid(row=0, column=1, sticky="ew")
        pdf_entry.bind("<FocusOut>", lambda _: self._pdf_changed())
        pdf_button = ttk.Button(frame, text="Sfoglia…", command=self.choose_pdf)
        pdf_button.grid(row=0, column=2, padx=(8, 0))

        label(1, "Pagine")
        pages_row = ttk.Frame(frame)
        pages_row.grid(row=1, column=1, sticky="w")
        pages_entry = ttk.Entry(pages_row, textvariable=self.pages, width=16)
        pages_entry.pack(side="left")
        ttk.Label(pages_row, textvariable=self.pages_hint).pack(side="left", padx=8)

        label(2, "Salva in")
        output_entry = ttk.Entry(frame, textvariable=self.output)
        output_entry.grid(row=2, column=1, sticky="ew")
        output_button = ttk.Button(frame, text="Sfoglia…", command=self.choose_output)
        output_button.grid(row=2, column=2, padx=(8, 0))

        label(3, "Motore")
        engines = ttk.Frame(frame)
        engines.grid(row=3, column=1, sticky="w")
        cuda = ttk.Radiobutton(
            engines, text="GPU NVIDIA (CUDA)", variable=self.engine, value=engine.CUDA
        )
        cuda.pack(side="left")
        cpu = ttk.Radiobutton(engines, text="CPU", variable=self.engine, value=engine.CPU)
        cpu.pack(side="left", padx=14)

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(12, 8))
        self.convert_button = ttk.Button(buttons, text="Converti", command=self.convert)
        self.convert_button.pack(side="left")
        self.cancel_button = ttk.Button(
            buttons, text="Annulla", command=self.cancel, state="disabled"
        )
        self.cancel_button.pack(side="left", padx=8)
        self.open_button = ttk.Button(
            buttons, text="Apri cartella", command=self.open_folder, state="disabled"
        )
        self.open_button.pack(side="right")

        ttk.Label(frame, textvariable=self.status).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(0, 4)
        )
        self.bar = ttk.Progressbar(frame, maximum=1)
        self.bar.grid(row=6, column=0, columnspan=3, sticky="ew")

        footer = ttk.Frame(frame)
        footer.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.details_button = ttk.Button(footer, text="Mostra dettagli", command=self.toggle_details)
        self.details_button.pack(side="left")
        ttk.Button(footer, text="Informazioni", command=self.about).pack(side="right")
        remove_button = ttk.Button(footer, text="Rimuovi componenti…", command=self.remove)
        remove_button.pack(side="right", padx=8)

        self.details = ttk.Frame(frame)
        self.details.columnconfigure(0, weight=1)
        self.details.rowconfigure(0, weight=1)
        self.log = tk.Text(self.details, height=14, width=80, wrap="word", state="disabled")
        self.log.grid(sticky="nsew")
        scroll = ttk.Scrollbar(self.details, command=self.log.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=scroll.set)
        frame.rowconfigure(8, weight=1)

        self.inputs = [
            pdf_entry, pdf_button, pages_entry, output_entry, output_button,
            cuda, cpu, self.convert_button, remove_button,
        ]  # fmt: skip

    def toggle_details(self, show: bool | None = None) -> None:
        if show is None:
            show = not self.details.winfo_ismapped()
        if show:
            self.details.grid(row=8, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        else:
            self.details.grid_remove()
        self.details_button.configure(text="Nascondi dettagli" if show else "Mostra dettagli")

    def about(self) -> None:
        messagebox.showinfo("Informazioni", ABOUT, parent=self.root)

    # --- scelta dei file ---

    def choose_pdf(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Scegli lo spartito", filetypes=[("PDF", "*.pdf")]
        )
        if path:
            self.pdf.set(str(Path(path)))
            self._pdf_changed()

    def _pdf_changed(self) -> None:
        text = self.pdf.get().strip().strip('"')
        self.pdf.set(text)
        if not text or self.job:
            return
        pdf = Path(text)
        try:
            count = page_count(pdf)
        except UserError as error:
            self.pages_hint.set("vuoto = tutte")
            self.status.set(str(error).replace("\n", " "))
            return
        self.pages_hint.set(f"vuoto = tutte, {count} nel PDF")
        self.status.set("Pronto.")
        # Non tocca un nome scritto a mano.
        if self.output.get() in ("", self.suggested_output):
            self.suggested_output = str(pdf.with_suffix(".musicxml"))
            self.output.set(self.suggested_output)

    def choose_output(self) -> None:
        current = Path(self.output.get() or "spartito.musicxml")
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Salva il MusicXML",
            defaultextension=".musicxml",
            filetypes=[("MusicXML", "*.musicxml")],
            initialfile=current.name,
            initialdir=str(current.parent),
            confirmoverwrite=False,  # la conferma arriva una volta sola, in convert()
        )
        if path:
            self.output.set(str(Path(path)))

    def _output_path(self) -> Path:
        text = self.output.get().strip().strip('"')
        if not text:
            raise UserError("Scegli il file di uscita.")
        output = Path(text)
        if output.suffix.lower() not in {".musicxml", ".xml"}:
            output = output.with_name(output.name + ".musicxml")
        if not output.is_absolute():
            # Un nome semplice finisce accanto al PDF.
            output = Path(self.pdf.get()).parent / output
        if not output.parent.is_dir():
            raise UserError(f"La cartella di uscita non esiste:\n{output.parent}")
        return output

    # --- conversione ---

    def convert(self) -> None:
        if self.job:
            return
        try:
            text = self.pdf.get().strip().strip('"')
            if not text:
                raise UserError("Scegli un PDF.")
            pdf = Path(text)
            pages = parse_pages(self.pages.get(), page_count(pdf))
            output = self._output_path()
        except UserError as error:
            messagebox.showerror(TITLE, str(error), parent=self.root)
            return
        if output.exists() and not messagebox.askyesno(
            TITLE, f"{output.name} esiste già. Sostituirlo?", parent=self.root
        ):
            return
        chosen = self.engine.get()
        install = not engine.is_installed(chosen)
        if install and not messagebox.askyesno(
            TITLE,
            f"Al primo uso con {'CUDA' if chosen == engine.CUDA else 'la CPU'} vanno scaricati homr, "
            f"le librerie e i modelli: {DOWNLOAD_SIZE[chosen]}, in\n{engine.home()}\n\nContinuare?",
            parent=self.root,
        ):
            return

        self.output.set(str(output))
        self._clear_log()
        put = self.messages.put
        job = engine.Job(
            lambda line: put(("log", line)),
            lambda text, fraction: put(("progress", text, fraction)),
        )

        def work() -> None:
            try:
                if install:
                    job.install(chosen)
                put(("done", job.convert(pdf, pages, output, chosen)))
            except Cancelled:
                put(("cancelled",))
            except UserError as error:
                put(("error", str(error)))
            except Exception as error:  # il thread non deve morire in silenzio
                put(("error", f"Errore imprevisto: {error}"))

        self._set_busy(job)
        threading.Thread(target=work, daemon=True).start()

    def cancel(self) -> None:
        if self.job:
            self.cancel_button.configure(state="disabled")
            self.status.set("Annullo…")
            # taskkill può richiedere un attimo: non blocca la finestra.
            threading.Thread(target=self.job.cancel, daemon=True).start()

    def _set_busy(self, job: engine.Job | None) -> None:
        self.job = job
        for widget in self.inputs:
            widget.configure(state="disabled" if job else "normal")
        self.cancel_button.configure(state="normal" if job else "disabled")
        if job:
            self.open_button.configure(state="disabled")
        else:
            self._show_progress(0)

    def _show_progress(self, fraction: float | None) -> None:
        if fraction is None:
            if str(self.bar["mode"]) != "indeterminate":
                self.bar.configure(mode="indeterminate")
                self.bar.start(15)
        else:
            self.bar.stop()
            self.bar.configure(mode="determinate", value=fraction)

    def _poll(self) -> None:
        try:
            while True:
                self._handle(*self.messages.get_nowait())
        except queue.Empty:
            pass
        if self.closing and not self.job:
            self.root.destroy()
            return
        self.root.after(100, self._poll)

    def _handle(self, kind: str, *data) -> None:
        if kind == "log":
            self._append_log(data[0])
        elif kind == "progress":
            self.status.set(data[0])
            self._show_progress(data[1])
        elif kind == "cancelled":
            self._set_busy(None)
            self.status.set("Annullato.")
        elif kind == "error":
            self._set_busy(None)
            self.status.set("Non riuscito.")
            self.toggle_details(True)
            if not self.closing:
                messagebox.showerror(TITLE, data[0], parent=self.root)
        elif kind == "done":
            self._done(data[0])

    def _done(self, result: engine.Result) -> None:
        self._set_busy(None)
        self.bar.configure(value=1)
        self.last_output = result.output
        self.open_button.configure(state="normal")
        self.status.set(f"Fatto: {result.output.name}")
        warnings = []
        if result.empty_pages:
            pages = ", ".join(map(str, result.empty_pages))
            warnings.append(f"Pagine saltate perché senza pentagrammi: {pages}.")
        if result.used_cpu_fallback:
            warnings.append("La GPU non è partita: homr ha usato la CPU. Il motivo è nei dettagli.")
        if warnings and not self.closing:
            messagebox.showwarning(TITLE, "\n\n".join(warnings), parent=self.root)

    # --- log e altro ---

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _append_log(self, line: str) -> None:
        # homr stampa anche l'intero spartito su una riga.
        if len(line) > 1000:
            line = line[:1000] + " […]"
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.configure(state="disabled")
        self.log.see("end")

    def open_folder(self) -> None:
        if self.last_output and self.last_output.parent.is_dir():
            os.startfile(self.last_output.parent)

    def remove(self) -> None:
        if not messagebox.askyesno(
            TITLE,
            f"Eliminare homr, le librerie e i modelli scaricati in\n{engine.home()}?\n\n"
            "Alla prossima conversione andranno scaricati di nuovo.",
            icon="warning",
            default="no",
            parent=self.root,
        ):
            return
        self.status.set("Rimuovo i componenti…")
        self.root.update_idletasks()
        try:
            engine.remove_all()
        except OSError as error:
            messagebox.showerror(TITLE, f"Rimozione incompleta: {error}", parent=self.root)
            self.status.set("Rimozione incompleta.")
            return
        self.status.set("Componenti rimossi.")

    def close(self) -> None:
        if not self.job:
            self.root.destroy()
            return
        if messagebox.askyesno(TITLE, "Interrompere il lavoro e chiudere?", parent=self.root):
            self.closing = True  # _poll chiude quando il lavoro si è fermato
            self.cancel()


def main() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    App(root)
    root.update_idletasks()
    root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.mainloop()
