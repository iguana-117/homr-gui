# homr GUI

Una finestra per trasformare spartiti PDF in MusicXML con [homr](https://github.com/liebharc/homr), con GPU NVIDIA (CUDA) o solo CPU. Windows a 64 bit.

Scarica `homr-gui.exe` dalle [Release](https://github.com/iguana-117/homr-gui/releases/latest).

## Uso

1. Apri `homr-gui.exe`. Non servono Python, uv o mutool.
2. Scegli il PDF, le pagine (`2-7`, `1,3-5`, vuoto = tutte) e il file di uscita.
3. Scegli il motore e premi **Converti**.

Al primo uso di ciascun motore vengono scaricati homr, le librerie e i modelli: circa 2,5 GB per CUDA e 500 MB per la CPU. Finiscono in `%LOCALAPPDATA%\homr-gui`; **Rimuovi componenti** li elimina.

Se la memoria della GPU non basta, usa il motore CPU: è più lento.

L'exe non è firmato, quindi Windows SmartScreen può mostrare un avviso al primo avvio.

## Sviluppo

Serve [uv](https://docs.astral.sh/uv/).

```powershell
uv run homr-gui   # avvia dai sorgenti
uv run pytest     # test
.\build.ps1       # crea dist\homr-gui.exe
```

La versione di homr è `HOMR_VERSION` in `src/homr_gui/engine.py`. Cambiandola, l'app reinstalla homr alla conversione successiva. I messaggi del log riconosciuti da `parse_line` vanno ricontrollati a ogni aggiornamento.

`HOMR_GUI_HOME` cambia la cartella dei componenti, utile per le prove.

## Licenze

homr GUI è software libero con licenza [GPL-3.0 o successiva](LICENSE).

Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0. Vedi [licenses/NOTICE.txt](licenses/NOTICE.txt).
