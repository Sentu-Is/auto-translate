# Pruebas manuales pendientes

- [ ] Iniciar sin `DEEPL_API_KEY` ni credencial y confirmar que abre DeepL.
- [ ] Guardar una clave en Credential Manager y comprobar que sólo se muestran
      sus últimos cuatro caracteres.
- [ ] Cerrar y abrir la aplicación y confirmar que la credencial se recupera.
- [ ] Probar conexión y actualizar cuota sin realizar una traducción.
- [ ] Traducir manualmente la frase de comparación y revisar naturalidad.
- [ ] Traducir la misma frase otra vez y confirmar “Caché DeepL” y cero
      caracteres enviados.
- [ ] Probar EN-US y EN-GB.
- [ ] Probar las opciones de formalidad.
- [ ] Abrir Bloc de notas, pulsar F8 y confirmar reemplazo.
- [ ] Mantener F8 presionado y confirmar una sola traducción.
- [ ] Pulsar F7 y confirmar restauración sin cambio en uso estimado.
- [ ] Editar la traducción antes de F7 y confirmar que la restauración se niega.
- [ ] Cambiar de ventana antes de F7 y confirmar la advertencia.
- [ ] Desconectar Internet y confirmar que una coincidencia de caché funciona.
- [ ] Desconectar Internet sin caché y confirmar que no pega ni pierde el
      portapapeles anterior.
- [ ] Simular o alcanzar cuota agotada y comprobar que F8 se bloquea, F7 sigue
      disponible y Actualizar uso permanece activo.
- [ ] Reemplazar y eliminar la clave desde la interfaz.
- [ ] Definir `DEEPL_API_KEY` y comprobar su prioridad sobre keyring.
- [ ] Revisar `logs\selection-translator-deepl.log` y confirmar que no contiene
      API key, textos completos ni Authorization.
- [ ] Activar/desactivar inicio con Windows.
- [ ] Verificar bandeja, minimizar y cierre completo.
- [ ] Construir el ejecutable con PyInstaller.
- [ ] Probar el ejecutable en una instalación limpia de Windows 10 x64.
- [ ] Probar el ejecutable en una instalación limpia de Windows 11 x64.
