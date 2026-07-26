# Selection Translator — DeepL

Aplicación de escritorio para Windows 10/11 x64 que traduce selecciones del
español al inglés mediante la API oficial de DeepL. Conserva F8 para
seleccionar/copiar/traducir/reemplazar y F7 para recuperar el último original.

La aplicación registra únicamente hotkeys explícitos con `RegisterHotKey`; no
instala hooks globales ni captura teclas normales.

## Requisitos

- Windows 10 u 11 x64.
- Python 3.12 x64.
- Una cuenta de **DeepL API** Free o Pro y conexión a Internet.

Una cuenta normal de DeepL Translator no siempre incluye acceso API. Crea o
administra la cuenta desde la [guía oficial de DeepL
API](https://developers.deepl.com/docs/getting-started/quickstart) y copia la
clave desde la sección API Keys. No compartas esa clave ni la guardes en
archivos del proyecto.

## Instalación

Abre PowerShell en la carpeta del proyecto:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

Ya no se necesitan PyTorch, Transformers, CUDA, SentencePiece, Sacremoses ni
modelos de Hugging Face.

## Guardar la API key

En la aplicación:

1. Abre la página **DeepL**.
2. Pega la clave en el campo enmascarado.
3. Pulsa **Guardar**.
4. Pulsa **Probar conexión**.

La clave se guarda mediante `keyring` en Windows Credential Manager. La
interfaz muestra sólo sus últimos cuatro caracteres. Para reemplazarla, pega
una nueva y pulsa **Reemplazar**; para borrarla, pulsa **Eliminar**.

También puedes definir una variable de entorno:

```powershell
$env:DEEPL_API_KEY = Read-Host "API key de DeepL"
python app.py
```

El orden de prioridad es:

1. `DEEPL_API_KEY`.
2. Windows Credential Manager.
3. Solicitud desde la página DeepL.

Si existe `DEEPL_API_KEY`, eliminar la credencial guardada no desactiva esa
variable. Ni `config.json`, ni los logs, ni la caché contienen la API key.

## Uso

### F8

1. Enfoca un editor compatible.
2. Pulsa F8.
3. La aplicación envía Ctrl+A si está configurado, copia el texto y consulta la
   caché.
4. Si no hay coincidencia, envía el texto a DeepL sin bloquear la interfaz.
5. Pega la traducción en la misma aplicación.

Mientras una traducción está activa, nuevas pulsaciones F8 se rechazan. Si la
aplicación se cierra durante la solicitud, la respuesta no se pega.

### F7

F7 restaura el último texto original sin llamar a DeepL y sin consumir
caracteres. Se niega a restaurar si:

- cambió la ventana activa;
- el contenido actual ya no coincide con la última traducción;
- no existe un reemplazo anterior;
- Ctrl+A automático estaba desactivado.

### Traductor manual y calidad

La página Traductor permite introducir una frase y muestra resultado, latencia,
caracteres enviados, caché y destino. **Cargar frase de comparación** usa:

```text
El jugador remueve dos bloques de la parte frontal del auto.
```

También puede ejecutarse:

```powershell
python scripts\quality_check.py
python scripts\quality_check.py --target EN-GB
```

El script hace una solicitud real si no hay caché y, por tanto, consume cuota.

## Configuración

`config.json` se crea automáticamente. Sus opciones DeepL principales son:

- destino `EN-US` o `EN-GB`;
- formalidad admitida por el SDK;
- preservar formato;
- caché;
- timeout;
- reintentos automáticos del SDK;
- intervalo de actualización de cuota;
- umbrales de advertencia y crítico;
- ID opcional de un glosario alojado en DeepL.

Una configuración antigua de Marian se migra automáticamente. Antes de
modificarla se guarda una copia:

```text
config.marian-backup-AAAAMMDD-HHMMSS.json
```

La migración conserva hotkeys y preferencias, elimina campos de modelo/CUDA y
nunca incorpora credenciales.

## Caché

La caché LRU incluye en su clave:

- esquema de caché;
- proveedor `deepl`;
- texto normalizado;
- origen y destino;
- formalidad;
- preservación de formato;
- ID del glosario.

Por ello nunca se devuelve un resultado Marian como si fuera DeepL. Una
coincidencia exacta funciona incluso sin conexión y no realiza una nueva
solicitud. La persistencia en disco sigue desactivada por defecto.

## Uso mensual

La página DeepL muestra:

- caracteres usados y límite;
- caracteres restantes;
- porcentaje;
- estado normal, advertencia o crítico;
- hora de la consulta;
- si el dato está confirmado por DeepL o estimado localmente.

El uso se consulta al iniciar, manualmente o como máximo según el intervalo
configurado (15 minutos por defecto). Tras una traducción se suma una
estimación local; la siguiente consulta oficial la reconcilia. F7, probar la
conexión y consultar uso no traducen texto.

DeepL API Free tiene una cuota mensual definida por DeepL; revisa la
[documentación oficial de uso y límites](https://developers.deepl.com/docs/resources/usage-limits)
para el valor vigente.

## Errores comunes

- **Sin API key:** abre DeepL y guarda una clave.
- **API key inválida:** reemplázala; la aplicación no vuelve a intentar errores
  permanentes.
- **Cuota agotada:** F8 queda bloqueado para nuevas solicitudes, pero F7 y las
  coincidencias de caché siguen disponibles. Pulsa Actualizar uso.
- **Rate limit o error temporal:** el SDK aplica backoff y como máximo los
  reintentos configurados.
- **Timeout, DNS o sin Internet:** no se modifica el campo activo y se restaura
  el portapapeles anterior cuando está configurado.
- **Aplicación elevada:** Windows puede bloquear `SendInput` desde un proceso
  con menor nivel de integridad.
- **Hotkey ocupado:** elige otro en Configuración.

Los errores mostrados están saneados. Los logs técnicos no incluyen la clave,
el header de autorización ni los textos completos.

## Tests

La suite normal usa clientes falsos y no contacta a DeepL:

```powershell
python -m pytest -q
```

La prueba de integración es opt-in, consume una traducción corta y requiere la
variable de entorno:

```powershell
$env:DEEPL_API_KEY = Read-Host "API key de DeepL"
python -m pytest -m integration --run-integration -q
```

La clave nunca se imprime.

## Empaquetado

La configuración [selection-translator-deepl.spec](selection-translator-deepl.spec)
incluye PySide6, DeepL, keyring y sus backends, y excluye explícitamente
PyTorch/Transformers/CUDA.

```powershell
python -m pip install -r requirements-build.txt
pyinstaller --clean selection-translator-deepl.spec
```

El ejecutable queda en `dist\SelectionTranslatorDeepL.exe`. Todavía debe
validarse en una instalación limpia de Windows antes de considerarlo
distribuible.

## Logs y privacidad

- Logs: `logs\selection-translator-deepl.log`
- Configuración: `config.json`
- Caché opcional: `cache\translations.json`

Los logs registran inicialización, conexión, latencia, número de caracteres,
caché, uso, reintentos y categorías de error. No registran textos ni secretos.
