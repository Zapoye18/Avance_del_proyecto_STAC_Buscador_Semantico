# DAT-01.3 — Validación del modelo de datos

**Proyecto:** Norte Lúdico AI  
**Motor:** SQLite  
**ORM:** SQLAlchemy  
**Migraciones:** Alembic  
**Estado:** Diseño validado conceptualmente; pendiente de pruebas de implementación.

## 1. Objetivo

Verificar que el modelo relacional propuesto soporta el ciclo de vida documental, la clasificación automática, la validación humana, la búsqueda y la conservación del historial.

## 2. Escenarios de aceptación

### ESC-01 — Importación inicial

**Dado** un corpus de 48 documentos organizados en seis departamentos,

**cuando** el sistema ejecute el proceso de importación,

**entonces** deberá registrar 48 documentos con su procedencia y categoría inicial.

La importación repetida no deberá duplicar registros.

### ESC-02 — Incorporación de documentos

**Dado** un archivo nuevo y válido,

**cuando** el usuario solicite su incorporación,

**entonces** deberán conservarse su archivo original, identificador, metadatos y predicción automática asociada a la versión del modelo.

### ESC-03 — Corrección de clasificación

**Dado** un documento clasificado automáticamente,

**cuando** un usuario valide o corrija su categoría,

**entonces** deberá registrarse la validación sin sobrescribir la predicción ni las validaciones históricas.

### ESC-04 — Publicación documental

**Dado** un documento validado,

**cuando** se solicite su publicación,

**entonces** deberá sincronizarse con el índice de búsqueda y quedar disponible únicamente cuando la operación se haya completado correctamente.

### ESC-05 — Archivado

**Dado** un documento publicado,

**cuando** se archive,

**entonces** no deberá aparecer en nuevas búsquedas y deberán conservarse los registros históricos definidos por la política de retención.

## 3. Decisiones del modelo

1. Los documentos tendrán identificadores internos estables.
2. Las predicciones y validaciones serán entidades independientes.
3. Las versiones de modelos serán identificables e inmutables a nivel histórico.
4. Los documentos originales se conservarán fuera de SQLite.
5. La detección de duplicados no dependerá únicamente del nombre del archivo.
6. El repositorio de búsqueda será independiente del conjunto de entrenamiento.
7. La publicación requerirá una sincronización comprobada con el índice.
8. El historial de cambios se conservará según la política de gobernanza.
9. Las consultas se almacenarán únicamente conforme a una política explícita de retención.
10. El uso de datos validados para reentrenamiento requerirá una operación separada y autorizada.

## 4. Reglas de integridad

- Las claves foráneas deberán estar habilitadas en SQLite.
- Los departamentos deberán pertenecer al catálogo autorizado.
- Una clasificación deberá referenciar un documento y una versión de modelo existentes.
- Las validaciones deberán referenciar documentos existentes.
- Si una validación referencia una predicción, ambas deberán corresponder al mismo documento.
- Los identificadores de origen del corpus deberán ser únicos.
- Las operaciones de publicación y archivado deberán ser consistentes con el índice de búsqueda.
- Se definirán restricciones para impedir resultados duplicados dentro de una consulta.

## 5. Riesgos identificados

**Persistencia de archivos:** una transacción SQLite no incluye automáticamente las operaciones del sistema de archivos. Se necesitarán mecanismos de compensación y recuperación.

**Concurrencia:** SQLite permite múltiples lecturas, pero las escrituras deben coordinarse para evitar conflictos.

**Historial:** las operaciones de eliminación deberán evitar perder evidencias necesarias para auditoría.

**Índice TF-IDF:** su contenido puede quedar desactualizado respecto de la base. Se necesita una estrategia de sincronización.

## 6. Alcance de DAT-02

La implementación inicial incluirá:

- Configuración de conexión a SQLite.
- Modelos ORM para las entidades principales.
- Migraciones Alembic.
- Restricciones de integridad.
- Pruebas de inserción, consulta y relaciones.
- Comprobación de persistencia tras reiniciar Docker.

La gestión completa de archivos, la validación de usuarios y la actualización efectiva del índice se implementarán durante DAT-03 y DAT-04.

## 7. Criterios de aceptación

- [x] Escenarios de uso definidos.
- [x] Responsabilidades de las entidades identificadas.
- [x] Reglas de integridad especificadas.
- [x] Riesgos de consistencia identificados.
- [x] Separación entre clasificación, validación y publicación establecida.
- [ ] Escenarios verificados mediante pruebas automatizadas durante DAT-02, DAT-03 y DAT-04.