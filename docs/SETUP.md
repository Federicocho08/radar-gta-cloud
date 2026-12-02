# Activar Radar GTA automático

El generador diario ya está preparado en el repositorio. Para publicar mientras estás de vacaciones faltan tus credenciales personales de Google y una prueba de extremo a extremo.

**No pegues claves ni tokens en este chat, en el README o en los archivos del repositorio.** Guardalos únicamente como GitHub Secrets.

## 1. Crear la clave de Gemini

1. Abrí https://aistudio.google.com/app/apikey.
2. Creá una API key en un proyecto.
3. En GitHub abrí el repositorio y entrá en Settings → Secrets and variables → Actions → New repository secret.
4. Nombre del secreto: GEMINI_API_KEY.
5. Valor: la API key.

El código utiliza gemini-3.5-flash-lite, cuyo nivel gratuito aparece en la tabla oficial de precios de Gemini API. La disponibilidad, RPM y RPD del nivel gratuito pueden cambiar y no son una garantía de producción ininterrumpida.

## 2. Crear credenciales OAuth para YouTube

1. Abrí https://console.cloud.google.com/ y creá un proyecto llamado Radar GTA Automation.
2. En APIs & Services → Library, habilitá YouTube Data API v3.
3. Abrí Google Auth Platform y completá Branding.
4. Configurá Audience como External. Para uso personal, podés comenzar en Testing y agregarte como test user.
5. En Data Access agregá el scope https://www.googleapis.com/auth/youtube.upload.
6. En Clients creá un OAuth Client ID de tipo Web application.
7. Agregá esta URI de redirección autorizada: https://developers.google.com/oauthplayground.
8. Guardá el Client ID y el Client Secret.

## 3. Obtener el refresh token

1. Abrí https://developers.google.com/oauthplayground/.
2. Entrá en el engranaje de configuración.
3. Activá Use your own OAuth credentials y colocá tu Client ID y Client Secret.
4. En Step 1 ingresá el scope https://www.googleapis.com/auth/youtube.upload y autorizá con la cuenta dueña del canal Radar GTA.
5. En Step 2 intercambiá el código por tokens.
6. Copiá el refresh_token de la respuesta. No compartas el access token ni el refresh token.

**Muy importante para las vacaciones:** si la app OAuth es External y queda en Testing, Google emite refresh tokens que caducan a los 7 días para scopes de YouTube. Para que la autorización no se corte durante un viaje de más de una semana, cambiá Publishing status a In production antes de generar el token. Puede aparecer una advertencia de app no verificada; revisá que el único permiso solicitado sea youtube.upload. Google también puede revocar tokens por otros motivos.

## 4. Guardar los tres secretos de YouTube

En el repositorio abrí Settings → Secrets and variables → Actions y creá estos secretos:

- YOUTUBE_CLIENT_ID: OAuth Client ID.
- YOUTUBE_CLIENT_SECRET: OAuth Client Secret.
- YOUTUBE_REFRESH_TOKEN: refresh token.

No subas el JSON de credenciales al repositorio.

## 5. Probar el sistema antes de activar publicaciones

1. Abrí Actions → Radar GTA — producción diaria → Run workflow.
2. Dejá auto_publish desactivado. La ejecución debe encontrar cuatro noticias, generar cuatro MP4 y adjuntar un artefacto.
3. Descargá el artefacto y revisá voz, subtítulos, portadas, títulos y fuentes.
4. Si la producción está bien, ejecutá de nuevo y activá auto_publish. Esa prueba subirá cuatro videos y los dejará programados en YouTube.
5. Confirmá en YouTube Studio que aparezcan cuatro videos programados para el canal correcto.

El workflow incluye una prueba de voz y renderizado con un video de muestra antes de buscar noticias.

## 6. Activar el modo diario

1. Abrí Settings → Secrets and variables → Actions → Variables.
2. Creá una variable de repositorio llamada AUTO_PUBLISH con valor exacto true.
3. Confirmá que existan GEMINI_API_KEY, YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET y YOUTUBE_REFRESH_TOKEN.

El workflow corre todos los días a las 07:13 de Buenos Aires. Al terminar programa cuatro Shorts para las 12:00, 15:00, 18:00 y 21:00, en hora argentina. Los videos se suben como privados con publishAt para que YouTube los haga públicos en el horario programado.

## Qué ocurre cuando algo falla

- Si no hay cuatro noticias recientes, distintas y con fecha válida, la ejecución se detiene sin inventar contenido.
- Si Gemini alcanza su cuota gratuita, la ejecución se detiene.
- Si Piper, FFmpeg o la subida falla, GitHub Actions marca la ejecución como fallida.
- Los videos y guiones generados se guardan como artefacto durante 14 días.
- GitHub puede retrasar o descartar una ejecución programada durante períodos de carga. Los workflows en repositorios públicos se desactivan automáticamente tras 60 días sin actividad en el repositorio.
- Una ejecución parcialmente subida puede dejar algunos Shorts programados y otros pendientes. Revisá YouTube Studio tras la primera prueba.

## Cuotas y costos

GitHub Actions usa runners estándar gratuitos en repositorios públicos. YouTube asigna por defecto 100 llamadas diarias al método videos.insert; cuatro subidas diarias quedan por debajo de ese límite. Las cuotas de Gemini gratuito y las condiciones de los proveedores pueden cambiar.

## Derechos y monetización

El sistema genera fondos gráficos propios y no descarga gameplay, tráileres, capturas ni música de terceros. Conserva links a las publicaciones que fundamentan cada guion. Para añadir gameplay o material visual, utilizá grabaciones propias o material autorizado.

No conviertas las cuatro publicaciones en variaciones mecánicas de una misma plantilla. YouTube puede excluir de monetización contenido repetitivo, producido en masa o sin valor original.
