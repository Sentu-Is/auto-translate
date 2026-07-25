# Marian Selection Translator

Aplicación de escritorio para Windows 10/11 x64 que traduce texto del español
al inglés localmente con MarianMT. Registra hotkeys concretos mediante
`RegisterHotKey`; no instala hooks de teclado ni captura pulsaciones normales.

## Estado de esta entrega

La primera versión se ejecuta desde Python y ofrece:

- traducción manual sin bloquear la interfaz;
- carga única de `Helsinki-NLP/opus-mt-es-en` en CPU o CUDA;
- F8 para seleccionar, copiar, traducir y reemplazar;
- F7 para restaurar el último original en la misma ventana;
- `Ctrl+Shift+F8` para traducir sólo el portapapeles;
- configuración JSON, caché LRU, glosario, bandeja y logs rotativos.

## Requisitos

- Windows 10 u 11 x64.
- Python 3.12 x64.
- Conexión a Internet sólo para instalar dependencias y descargar el modelo por
  primera vez. Después, la inferencia no usa APIs externas.

## Instalación exacta en Windows

Abre PowerShell en la carpeta del proyecto.

1. Crea el entorno virtual:

   ```powershell
   py -3.12 -m venv .venv
   ```

2. Actívalo:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

3. Actualiza pip:

   ```powershell
   python -m pip install --upgrade pip
   ```

4. Instala PyTorch. No hay un comando CUDA universal: abre el
   [selector oficial de PyTorch](https://pytorch.org/get-started/locally/),
   selecciona Windows, Pip, Python y la plataforma de cómputo compatible con tu
   sistema; copia y ejecuta exactamente el comando que indique. Para CPU,
   selecciona CPU en ese mismo selector.

5. Instala las demás dependencias. `pip` conservará la instalación de PyTorch
   ya compatible:

   ```powershell
   python -m pip install -r requirements.txt
   ```

6. Descarga el modelo:

   ```powershell
   python scripts\download_model.py
   ```

7. Ejecuta la aplicación:

   ```powershell
   python app.py
   ```

8. Ejecuta los tests (no descargan el modelo):

   ```powershell
   python -m pytest -q
   ```

9. Ejecuta el benchmark. Elige explícitamente CPU o CUDA:

   ```powershell
   python scripts\benchmark_translation.py --device cpu
   python scripts\benchmark_translation.py --device cuda
   ```

10. Diagnostica CUDA:

    ```powershell
    python -c "import torch; print('torch:', torch.__version__); print('CUDA compilada:', torch.version.cuda); print('disponible:', torch.cuda.is_available()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'ninguna')"
    ```

## Uso

Espera a que la página Estado muestre `Listo`. En un editor como Bloc de notas,
enfoca el campo con texto y pulsa F8. Por defecto se envía Ctrl+A, luego Ctrl+C,
se espera un cambio real en el número de secuencia del portapapeles, se traduce
y se envía Ctrl+V. Pulsa F7 sin cambiar de ventana para recuperar el original.

Para controles externos lentos, `behavior.selection_settle_ms` espera tras
Ctrl+A antes de copiar y `behavior.copy_timeout_ms` controla el tiempo total de
espera; la aplicación reintenta Ctrl+C una vez antes de cancelar.

Si desactivas Ctrl+A, selecciona tú el texto antes de F8. La restauración
automática mediante F7 se rechaza en ese modo porque no existe una forma
universal y segura de reconstruir una selección arbitraria en aplicaciones
ajenas.

Cerrar la ventana la oculta en la bandeja si la opción está activa. Usa
`Salir completamente` en el menú de bandeja para liberar hotkeys y recursos.

## Configuración

`config.json` se crea automáticamente a partir de los valores internos si no
existe. `config.example.json` documenta todas las opciones. Si el JSON es
inválido, la aplicación conserva el archivo y ofrece restaurar los valores
predeterminados de forma explícita.

Los hotkeys admiten Ctrl, Alt, Shift o Win junto con F1–F24, letras, números y
algunas teclas de navegación. Se usa `MOD_NOREPEAT` para evitar repeticiones al
mantener una tecla presionada. Si Windows u otra aplicación ya ocupa una
combinación, se muestra el error y no queda un registro parcial.

La caché en memoria usa una clave que incluye texto normalizado, modelo,
idiomas, `num_beams` y la huella del glosario. La persistencia en
`cache\translations.json` es opcional y está desactivada por defecto.

## Glosario

`glossary.json` contiene pares español→inglés. Se aplica **antes de la
tokenización y traducción**, por palabras o expresiones completas con límites
Unicode. Esto evita que `jugador` modifique `jugadores`. Los términos más largos
tienen prioridad. Cambiar el glosario cambia la huella usada por la caché, por
lo que no reutiliza traducciones antiguas.

## Privacidad, seguridad y limitaciones

- La traducción es local una vez descargado el modelo.
- No se escribe el texto completo en los logs. La caché persistente sí contiene
  textos y por eso está desactivada inicialmente.
- La preservación del portapapeles de esta versión cubre texto Unicode; formatos
  complejos como imágenes, HTML u objetos OLE no se serializan.
- La detección de contraseñas es conservadora y actualmente reconoce controles
  Win32 `Edit` con `ES_PASSWORD`. Navegadores y aplicaciones con controles
  personalizados pueden ocultar esa información; no uses F8 en contraseñas.
- La restauración exige que el identificador de ventana activa coincida con el
  registrado al traducir. Esta defensa no puede distinguir dos campos dentro
  de la misma ventana.
- Algunas aplicaciones elevadas rechazan `SendInput` desde un proceso no
  elevado por las reglas de integridad de Windows.
- CPU/CUDA, hotkeys y bandeja requieren validación manual en la máquina final.

## Logs y rutas

- Logs rotativos: `logs\marian-selection-translator.log`
- Caché opcional: `cache\translations.json`
- Configuración: `config.json`
- Caché del modelo: la ubicación normal administrada por Hugging Face, salvo que
  uses `download_model.py --output RUTA` y cambies `translation.model` a RUTA.

Los logs incluyen inicio/cierre, carga y dispositivo del modelo, registro de
hotkeys, errores, uso de caché y tiempos; no incluyen el texto completo.

## Arquitectura

`TranslationService` posee tokenizer y modelo durante toda la sesión.
`SelectionWorkflow` coordina entrada/portapapeles sin conocer la UI.
`HotkeyManager` integra `WM_HOTKEY` con el filtro de eventos nativo de Qt.
Los trabajos de carga, inferencia y reemplazo se ejecutan mediante
`QThreadPool`; las páginas sólo intercambian señales.
