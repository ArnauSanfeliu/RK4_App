# RK4_App: builds per Windows, Ubuntu/Linux and macOS

Aquest paquet conté fitxers preparats a partir de l'estructura pública actual de
`ArnauSanfeliu/RK4_App`. No modifica el repositori automàticament: cal copiar
els fitxers a la teva còpia local i fer `git push`.

## Fitxers inclosos

- `.github/workflows/build.yml`: workflow de GitHub Actions amb tres runners.
- `main_crossplatform.py`: versió de `main.py` amb l'ús de la icona `.ico`
  limitat a Windows. Cal substituir el `main.py` del repositori per aquest
  contingut (o aplicar-hi el mateix canvi).
- Aquest README amb els passos.

El workflow conserva `requirements.txt` i empra `RK4.spec`? No: construeix amb
la CLI de PyInstaller perquè el separador de `--add-data` és diferent a
Windows (`;`) i Unix (`:`). També empaqueta explícitament els recursos
`assets/`, `fonts/` i `docs/`, i recopila els fitxers de `dearpygui`.

## Passos des de Windows

1. Descarrega i descomprimeix aquest ZIP.
2. Obre la carpeta local del repositori `RK4_App`.
3. Copia la carpeta `.github` d'aquest paquet a l'arrel del repositori.
   Si ja tens `.github`, combina les carpetes sense esborrar altres fitxers.
4. Obre `main_crossplatform.py`, copia'n tot el contingut i substitueix
   el contingut de `main.py` del repositori. Desa'l com `main.py`.
5. Comprova que existeixen `assets/`, `fonts/`, `docs/`, `requirements.txt`
   i `main.py` a l'arrel del repositori.
6. Fes commit i push:

   ```powershell
   git add .github/workflows/build.yml main.py
   git commit -m "Add cross-platform GitHub Actions builds"
   git push origin main
   ```

7. A GitHub, obre el repositori i ves a **Actions**. Selecciona
   **Build RK4 for Windows, Linux and macOS** i espera que acabin els tres jobs.
8. Obre l'execució completada. A **Artifacts** trobaràs:
   - `RK4-Windows`: `RK4.exe`
   - `RK4-Linux`: carpeta amb el binari `RK4` i `_internal/`
   - `RK4-macOS`: contingut del paquet `RK4.app`

## Com executar les versions

- Windows: extreu l'artifact i obre `RK4.exe`.
- Linux: conserva tota la carpeta `RK4`, obre un terminal dins la carpeta
  i executa `./RK4`. Si cal: `chmod +x RK4`.
- macOS: descarrega i extreu l'artifact; conserva el paquet `RK4.app` complet
  i obre'l des del Finder.

No copiïs només el binari Linux: la carpeta `_internal` forma part del build.

## Notes importants

- El workflow utilitza Python 3.12 i instal·la les dependències de
  `requirements.txt` (actualment Dear PyGui 2.3.1) i PyInstaller 6.x.
- GitHub Actions compila cada versió al seu sistema operatiu; no intenta
  convertir un `.exe` de Windows en una app de Mac/Linux.
- El primer build és una prova de compilació, no una garantia que la GUI
  s'executi a qualsevol ordinador. Cal provar cada artifact en un ordinador
  Windows, Ubuntu i Mac real.
- A Ubuntu, les biblioteques gràfiques del sistema (OpenGL/X11/Wayland)
  poden ser necessàries. El runner de GitHub no pot garantir que tots els
  ordinadors Linux tinguin aquestes biblioteques.
- A macOS, aquest build no està signat ni notaritzat. Gatekeeper pot mostrar
  un avís en descarregar-lo. Per a distribució pública cal valorar Developer
  ID signing i notarització d'Apple.
- El runner `macos-latest` genera l'aplicació per a l'arquitectura que ofereix
  aquell runner. Si necessites compatibilitat tant amb Apple Silicon com amb
  Macs Intel, caldrà afegir builds separats i provar-los.
- `RK4.spec` i `build.bat` originals es poden conservar per al procediment
  local de Windows. Aquest workflow no els necessita.

## Si un job falla

Obre el job fallit a **Actions**, copia el missatge d'error complet (sobretot
les últimes 30-50 línies) i revisa'l abans de tornar a executar. Els errors de
paquets natius, llibreries gràfiques o hooks de PyInstaller poden requerir
ajustos específics.
