# Radar GTA Cloud

Base inicial del sistema de producción para **Radar GTA**.

## Estado de esta versión

Esta versión prepara el proyecto y valida su configuración. Todavía **no genera ni publica videos** y no necesita claves API.

- Canal: Radar GTA
- Idioma: español de Argentina
- Formato previsto: 1080 × 1920, 30 FPS
- Objetivo editorial: hasta 4 borradores diarios
- Publicación automática: desactivada
- Revisión humana antes de publicar: obligatoria

## Ejecutar la validación

Requiere Python 3.11 o superior.

```bash
python -m radar_gta validate
```

## GitHub Actions

El workflow `.github/workflows/validate.yml` valida la configuración cuando hay cambios relevantes y también puede ejecutarse manualmente desde la pestaña **Actions**. No publica contenido y no utiliza secretos.

## Reglas editoriales

Cada contenido debe:
- Citar y conservar las fuentes y su fecha de consulta.
- Separar hechos confirmados, rumores y teorías.
- Atribuir los rumores y marcarlos claramente como no confirmados.
- No presentar filtraciones, especulaciones ni teorías como hechos.
- Pasar una revisión humana antes de publicarse.

## Etapas previstas

1. Validación de configuración.
2. Recolección de noticias y fuentes.
3. Preparación de guiones y metadatos.
4. Narración sintética y edición/renderizado vertical.
5. Control de calidad y guardado de borradores.
6. Integración de publicación de YouTube, solo después de configurar OAuth y habilitarla expresamente.

## Seguridad

Nunca subir al repositorio tokens, contraseñas, claves API, credenciales OAuth ni archivos privados. Cuando sean necesarios, se almacenarán como **GitHub Actions Secrets**. No pegues esos valores en el chat.

## Costos y límites

La infraestructura gratuita tiene límites de ejecución, almacenamiento, cuotas y disponibilidad. Antes de prometer una producción continua de 120 Shorts al mes se medirá el tiempo real de cada ejecución y se comprobará que el flujo completo cabe en los límites gratuitos vigentes.
