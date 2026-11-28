# DAT-01 — Diseño conceptual de datos

**Proyecto:** Norte Lúdico AI  
**Motor seleccionado:** SQLite  
**Acceso a datos:** SQLAlchemy  
**Migraciones:** Alembic  
**Estado:** Diseño conceptual en revisión

## Objetivo

Definir la información persistente necesaria para administrar documentos, clasificaciones automáticas, validaciones humanas, consultas y eventos de auditoría.

## Entidades principales

| Entidad | Responsabilidad |
|---|---|
| documents | Identidad, procedencia, ubicación, hash y estado documental |
| model_versions | Versiones, algoritmos y configuración de modelos |
| classifications | Predicciones automáticas asociadas a documentos y modelos |
| validations | Confirmaciones y correcciones de etiquetas |
| search_queries | Consultas realizadas y parámetros de recuperación |
| search_results | Resultados y puntuaciones correspondientes a consultas registradas |
| audit_events | Registro de operaciones relevantes |

## Entidad complementaria

`document_relations`: referencias explícitas y relaciones inferidas entre documentos. Implementación opcional.

## Reglas iniciales

1. Cada documento tendrá un identificador interno estable.
2. Las predicciones y validaciones se almacenarán por separado.
3. Las predicciones antiguas no se sobrescribirán.
4. Los documentos originales se conservarán fuera de SQLite.
5. Los documentos nuevos no ingresarán automáticamente al dataset de entrenamiento.
6. Los documentos eliminados o despublicados no deberán aparecer en el índice activo.
7. Las consultas tendrán una política de retención.
8. Los eventos de auditoría registrarán las operaciones relevantes.
9. El corpus inicial podrá registrarse de forma idempotente.
10. La publicación será independiente de la clasificación.

## Decisiones pendientes

- Campos y tipos de datos de cada entidad.
- Identificadores y claves foráneas.
- Restricciones de unicidad.
- Estados documentales definitivos.
- Política de validación y publicación.
- Reglas de eliminación y conservación del historial.
- Tratamiento de consultas y resultados históricos.

## Criterios de aceptación de DAT-01.1

- [x] Entidades iniciales identificadas.
- [x] Responsabilidades diferenciadas.
- [x] Relaciones conceptuales propuestas.
- [x] Distinción entre clasificación y validación.
- [x] Separación entre corpus inicial y documentos nuevos.
- [ ] Decisiones de publicación y estados aprobadas por el equipo.

La implementación de tablas y migraciones corresponde a DAT-02.