# Radar GTA Cloud

Sistema cloud-first para preparar y programar Shorts del canal Radar GTA.

## Qué hace

El flujo diario está diseñado para:
1. Leer noticias recientes sobre GTA VI desde fuentes RSS.
2. Generar cuatro guiones diferentes en español argentino con Gemini.
3. Crear narración con Piper TTS usando una voz argentina.
4. Crear portadas originales, subtítulos y MP4 verticales.
5. Guardar videos, guiones y metadatos como artefactos de GitHub Actions.
6. Si AUTO_PUBLISH está activado y los secretos de YouTube existen, subir los videos y programar su publicación.

## Configuración actual

- Formato: 1080 × 1920, 30 FPS.
- Objetivo: cuatro Shorts por día.
- Horarios: 12:00, 15:00, 18:00 y 21:00 (Buenos Aires).
- Ejecución diaria: 07:13 (Buenos Aires).
- Publicación: desactivada hasta configurar secretos y la variable AUTO_PUBLISH.
- Los videos usan gráficos creados por el proyecto, sin descargar gameplay, tráileres, capturas ni música de terceros.

## Activación

Seguí la guía docs/SETUP.md. No pegues claves, tokens ni credenciales en el chat ni en el código.

## Límites conocidos

Si no encuentra cuatro noticias recientes, distintas y con fecha válida, la ejecución falla sin inventar contenido. Los límites gratuitos de Gemini pueden cambiar. GitHub puede demorar los workflows programados. Una subida o programación puede ser rechazada por YouTube. No hay garantía de cuatro publicaciones exitosas todos los días.

La primera ejecución debe hacerse con auto_publish desactivado. Revisá los cuatro MP4 antes de activar la publicación programada.

## Política editorial y monetización

Cada Short debe aportar información o análisis diferente, conservar su fuente y distinguir claramente hechos confirmados, rumores y teorías. Evitá producir videos intercambiables o repetitivos: el contenido masivo o repetitivo sin valor original puede no ser monetizable según las políticas de YouTube.
