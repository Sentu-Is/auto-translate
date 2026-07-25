# Pruebas manuales pendientes

Estas pruebas dependen del escritorio Windows real y no se sustituyen de forma
fiable con widgets offscreen o mocks.

- [ ] Ejecutar `python app.py` y confirmar que la ventana permanece interactiva
      durante la primera descarga/carga de MarianMT.
- [ ] Traducir manualmente `Hola, ¿cómo estás?` y revisar texto y tiempo.
- [ ] Abrir Bloc de notas, escribir texto, pulsar F8 y confirmar
      Ctrl+A → Ctrl+C → traducción → Ctrl+V.
- [ ] Mantener F8 presionado y confirmar que sólo ocurre una traducción.
- [ ] Pulsar F7 sin cambiar de ventana y confirmar la restauración.
- [ ] Cambiar a otra ventana antes de F7 y confirmar que la restauración se
      cancela con una advertencia.
- [ ] Intentar registrar un hotkey ya ocupado y confirmar el error y la
      recuperación de los hotkeys anteriores.
- [ ] Cerrar con “Minimizar a la bandeja” activo y confirmar que F8 sigue
      disponible.
- [ ] Desactivar “Minimizar a la bandeja”, cerrar y confirmar el cierre total.
- [ ] Verificar el menú completo de bandeja.
- [ ] Activar “Iniciar con Windows”, cerrar sesión y comprobar el inicio
      minimizado; después desactivarlo.
- [ ] Revisar `logs\marian-selection-translator.log` y confirmar que no contiene
      textos completos.
- [ ] Probar una aplicación elevada y documentar si Windows bloquea `SendInput`.
- [ ] Probar un control de contraseña Win32 y confirmar que se rechaza F8.
- [ ] Ejecutar el benchmark CPU.
- [ ] Instalar PyTorch con el comando CUDA del selector oficial, confirmar
      `torch.cuda.is_available()` y ejecutar el benchmark CUDA.
- [ ] Probar restauración del portapapeles de texto con
      `restore_clipboard_after_paste=true`.
- [ ] Confirmar la limitación documentada con portapapeles que contenga imagen,
      HTML u objetos OLE.
