# RUNBOOK — cómo se armó esta base

Historia de la reducción, para que nadie reintroduzca por accidente algo que se sacó a propósito.
Fecha: **29 de agosto de 2026**.

---

## De dónde salió

El repo arrancó como copia de un backend Django 4.2 de agentes IA para Moodle. De ahí interesaba
exactamente una cosa: la **capa de plataforma** ya resuelta — usuario custom, perfiles, menú y
permisos por URL, parámetros del sistema, geografía y el layout Bootstrap 5.

Todo lo demás era dominio de aquel producto y se retiró.

## Qué se quitó

| Pieza | Qué era | Por qué se fue |
|---|---|---|
| `agents_ai/` | Motor de agentes IA: providers LLM, FAISS/Weaviate, LangGraph, consumo de tokens, imágenes | Dominio ajeno. El asistente del cotizador se portará desde `mgaseguros` |
| `crm/` | Planes, suscripciones, pedidos, compras, wallet de créditos, licencias por aula | Dominio ajeno |
| `monitoreo/` | Monitoreo de instancias Moodle, sitios, métricas, alertas | Dominio ajeno |
| `moodle/` | Plugins PHP | Dominio ajeno |
| `deploy/` | Unidades systemd de los workers Celery | Sin Celery no hay qué desplegar |
| `cron_jobs/`, `cronjob/` | Tareas programadas del producto anterior | Dominio ajeno |
| Celery + Redis | Broker, worker, cache compartido | El proyecto no tiene trabajo de fondo. Cache = `LocMemCache` |
| Stack de IA | `langchain*`, `faiss`, `openai`, `anthropic`, `langgraph`, `tiktoken`, `rank-bm25`, Google GenAI | Salió de `requirements.txt` con `agents_ai`. Vuelve al portar el core de IA, con versiones nuevas |
| `docs/` | 163 MB de material del producto anterior | Nada aplicable |
| `.ai/docs/` | 39 documentos del vault del producto anterior | Se conservaron solo `lenguaje` y `setup_obsidian_vault` |
| Skills `moodle-*` | `moodle-external-api-development`, `moodle5-theme` | Dominio ajeno |

Además se recortaron las pantallas que dependían de eso: paneles de consumo y licencias,
asistente de producto, descarga de plugins, conexión de aulas, y la documentación interna de
Redis/Celery/Weaviate.

## Qué quedó

```
core/  autenticacion/  seguridad/  area_geografica/  public/  pwa/
```

Con `manage.py check` limpio y el servidor levantando en el puerto 8000.

## Base de datos

Se restauró un respaldo del producto anterior sobre la base `cotizadortenant` y se limpió:

1. Se eliminaron las 66 tablas de `agents_ai`, `crm` y `monitoreo`.
2. Se quitó `seguridad_configuracion.token_ia_id` (FK al pool de API keys).
3. El historial de migraciones venía de otra línea de desarrollo — nombres distintos para el
   mismo esquema. Se regeneró un `0001_initial` por app y se marcó como aplicado
   (`migrate --fake-initial`), tras verificar **columna por columna** que los modelos y la base
   coincidían. El historial original quedó respaldado en CSV antes de tocarlo.

Quedaron 44 tablas y cero desfase entre modelos y base.

## Reglas permanentes

- No reintroducir imports a `agents_ai`, `crm`, `monitoreo` ni nada de Moodle.
- No agregar Celery ni Redis sin una necesidad concreta y declarada.
- No instalar `django-tenant-schemas`: la separación por empresa es por columna. Ver `CLAUDE.md`.
- Las dependencias de IA vuelven solo cuando se porte el core desde `mgaseguros`, y en sus
  versiones nuevas (langchain 0.3, faiss 1.11), no en las que corren allá sobre Python 3.8.
