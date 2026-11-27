# Manual de Usuario — AEGIS GRAPH AUDITOR

---

## 1. Acceso y Roles del Sistema

Accede desde tu navegador a `http://127.0.0.1:8080`:

- **Administrador (`admin`)**: gestiona usuarios, roles, espacios de trabajo, configuración de modelos IA (Ollama), métricas globales y registros de auditoría.
- **Analista (`analyst`)**: crea proyectos, carga documentos y versiones, ejecuta consultas GraphRAG, aprueba fusiones de entidades, lanza detectores de auditoría y genera informes PDF.
- **Visualizador (`viewer`)**: consulta proyectos, documentos, grafos, hallazgos e informes autorizados en modo solo lectura.

> Puedes alternar entre **Modo Oscuro** y **Modo Claro** desde el botón de sol/luna en la barra superior y cambiar de **Espacio de Trabajo** en el selector superior izquierdo.

---

## 2. Flujo de Trabajo Recomendado

### Paso 1 — Crear un Proyecto
1. En la barra lateral, abre **GENERAL → Proyectos**.
2. Haz clic en **Nuevo proyecto**, asigna un nombre (ej. *Proyecto X*) y un código único (ej. `PRJ-X2026`).

### Paso 2 — Cargar Documentos y Supervisar el Pipeline en Vivo
1. Abre **GENERAL → Documentos**.
2. Selecciona el proyecto destino y la clasificación (*Contrato*, *Adenda*, *Informe técnico*, etc.).
3. Arrastra uno o múltiples archivos **PDF, DOCX, TXT o Markdown**.
4. Observa la barra de progreso en tiempo real (**SSE**) mientras AEGIS ejecuta las 10 fases: validación binaria, extracción/OCR, chunking estructural, embeddings, extracción de entidades/relaciones, resolución de entidades y construcción del grafo en Neo4j.
5. Puedes abrir cualquier documento en cualquier momento (icono de ojo), ver su historial de versiones y SHA-256 (icono de historial), subir una nueva versión `v+1` o reprocesarlo.

### Paso 3 — Consultar con el Asistente Inteligente GraphRAG
1. Abre **INTELIGENCIA → Asistente GraphRAG**.
2. Selecciona una consulta sugerida o escribe tu propia pregunta compleja, por ejemplo:
   > *«¿Qué proveedores comparten cláusulas de penalización similares con el Proyecto X y en qué documentos aparecen?»*
3. La interfaz de **3 paneles** muestra simultáneamente:
   - **Izquierda**: respuesta directa con etiquetas `[E1]`, hallazgos ordenados por relevancia, entidades involucradas, nivel de confianza y aviso de limitaciones.
   - **Centro**: subgrafo interactivo de Cytoscape.js correspondiente a la pregunta.
   - **Derecha**: tarjetas de evidencias verificadas con nombre de archivo, versión, página exacta y cita textual.
4. Haz clic en **`[E1]`** o en **`Abrir pág. X`** para abrir el **Visor Documental** directamente en la página exacta con la cita resaltada en amarillo (y vista PDF nativa con zoom).
5. Si no existe soporte real en los documentos autorizados, AEGIS se abstendrá de forma transparente sin inventar información.

### Paso 4 — Explorar el Grafo de Conocimiento y Revisar Entidades
- En **INTELIGENCIA → Explorador de grafos**:
  - Filtra por proyecto, documento, tipo de entidad o predicado.
  - Haz **clic** en cualquier nodo para abrir el inspector lateral con sus alias, documentos, relaciones y citas exactas.
  - Haz **doble clic** (o pulsa *Expandir relaciones vecinas*) para expandir `+1 salto` en vivo.
  - Utiliza **Resaltar ruta** para descubrir el camino más corto entre dos entidades en el grafo.
  - Exporta el grafo en **PNG** de alta resolución o **JSON**.
- En **INTELIGENCIA → Entidades y relaciones**:
  - Consulta el directorio canónico, las relaciones `:Claim` y la pestaña **Resolución de duplicados** para aprobar o rechazar fusiones ambiguas (*human-in-the-loop*) con trazabilidad `[:MERGED_INTO]`.

### Paso 5 — Auditoría Inteligente y Línea Temporal
- En **INTELIGENCIA → Comparador documental**: selecciona dos contratos y pulsa **Comparar cláusulas** para visualizar emparejamientos semánticos/léxicos y diferencias textuales exactas (montos, porcentajes, plazos), siempre enmarcados como señales analíticas.
- En **INTELIGENCIA → Hallazgos**:
  - Pulsa **Detectar inconsistencias** para identificar contradicciones entre documentos con evidencias contrapuestas lado a lado.
  - Pulsa **Detectar relaciones ocultas** para descubrir entidades conectadas indirectamente a través de documentos distintos.
  - Revisa la pestaña **Línea temporal** para visualizar fechas, vigencias, vencimientos y anomalías temporales.
  - Confirma o descarta cada hallazgo para dejar trazabilidad de auditoría.

### Paso 6 — Generar Informes PDF Ejecutivos
1. Abre **ANÁLISIS → Informes**.
2. Define el título, tipo de informe (*Auditoría ejecutiva completa*, *Expediente de proyecto* o *Resumen de inconsistencias*) y ámbito.
3. Haz clic en **Generar informe PDF**. Cuando cambie a **Listo para descarga**, pulsa **Descargar PDF** para obtener el documento firmado con huella SHA-256.
