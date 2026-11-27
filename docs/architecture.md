# Arquitectura del sistema — Norte Lúdico AI

**Proyecto:** Clasificador y Buscador Documental Inteligente  
**Tarea:** ARC-01  
**Versión:** 1.0 — Diseño arquitectónico  
**Estado:** Propuesto para revisión final del equipo

## 1. Objetivo

Norte Lúdico AI es una aplicación académica de clasificación y recuperación documental desarrollada para la empresa ficticia Norte Lúdico Studios.

El sistema permitirá organizar documentos, clasificarlos mediante aprendizaje automático y recuperarlos utilizando consultas en lenguaje natural.

La arquitectura debe permitir ampliar las funcionalidades existentes sin comprometer la compatibilidad de los modelos entrenados ni la integridad de los documentos.

## 2. Estilo arquitectónico

Se utilizará una arquitectura de monorepositorio con backend modular y frontend independiente.

La aplicación estará dividida en:

1. Presentación: Streamlit.
2. API y lógica de aplicación: FastAPI.
3. Procesamiento documental e inteligencia artificial: módulos Python reutilizables.
4. Persistencia: SQLAlchemy, Alembic y SQLite.
5. Almacenamiento: documentos originales, modelos entrenados e índices TF-IDF.

No se utilizarán microservicios independientes para clasificación y búsqueda.

El frontend no tendrá acceso directo a la base de datos ni importará los módulos internos del backend.

## 3. Tecnologías

| Componente | Tecnología |
|---|---|
| Lenguaje principal | Python 3.12 en Docker |
| API | FastAPI |
| Frontend propuesto | Streamlit |
| Clasificación | scikit-learn, TF-IDF y LinearSVC |
| Recuperación documental | TF-IDF y similitud coseno |
| Base de datos | SQLite |
| Acceso a datos | SQLAlchemy |
| Migraciones | Alembic |
| Pruebas | Pytest |
| Contenedores | Docker Compose |

## 4. Organización del código

Se conservará inicialmente el paquete `app/` en la raíz del proyecto.

Los módulos actuales de extracción, preprocesamiento, clasificación y búsqueda seguirán siendo reutilizados.

Se incorporará `frontend/` como aplicación Streamlit independiente.

La organización de scripts y la reestructuración interna del backend se realizará gradualmente durante REF-01.

No se modificarán rutas de importación utilizadas por modelos Joblib sin una migración y pruebas de compatibilidad.

## 5. Responsabilidades

### 5.1 Frontend

- Presentar el sistema al usuario.
- Permitir carga de documentos.
- Mostrar clasificaciones automáticas.
- Permitir confirmaciones y correcciones.
- Ejecutar consultas de búsqueda.
- Mostrar documentos recuperados y estadísticas.
- Comunicar errores de forma comprensible.

### 5.2 Backend

- Exponer los endpoints HTTP.
- Validar solicitudes.
- Coordinar la extracción documental.
- Ejecutar el clasificador.
- Ejecutar búsquedas.
- Gestionar documentos.
- Registrar validaciones y consultas.
- Gestionar acceso a datos y aplicar controles de seguridad.

### 5.3 Persistencia

- Almacenar metadatos documentales.
- Registrar predicciones y etiquetas validadas.
- Registrar versiones de modelos.
- Guardar consultas y eventos seleccionados según las políticas de gobernanza.
- Garantizar restricciones de integridad referencial.
- Administrar migraciones del esquema.

### 5.4 Almacenamiento de archivos

- Conservar documentos originales.
- Mantener separados los documentos nuevos del corpus inicial.
- Preservar modelos serializados.
- Conservar índices y resultados de evaluación.
- Permitir verificación mediante hashes.

## 6. Separación de colecciones documentales

### Corpus de entrenamiento

Ubicación inicial: `data/corpus/`

Contendrá documentos etiquetados para el desarrollo y evaluación del clasificador.

No se modificará automáticamente mediante predicciones.

### Documentos administrados

Ubicación propuesta: `data/documents/`

Contendrá archivos originales incorporados por usuarios.

Cada documento tendrá un identificador estable y un registro de metadatos.

### Índice de búsqueda

Ubicación propuesta para artefactos persistidos: `indexes/`

Se construirá a partir de los documentos autorizados para su recuperación.

Deberá actualizarse o reconstruirse de forma controlada cuando cambien los documentos disponibles.

## 7. Flujos principales

### 7.1 Clasificación

1. El usuario selecciona un documento.
2. Streamlit envía el archivo a FastAPI.
3. El backend valida y extrae su contenido.
4. Se prepara el texto para clasificación.
5. El modelo SVM genera una categoría predicha.
6. Se devuelve el resultado al usuario.

### 7.2 Incorporación documental

1. El usuario solicita incorporar el documento.
2. Se verifica su contenido e integridad.
3. Se registra su información en SQLite.
4. Se conserva el archivo original.
5. Se registra la predicción automática.
6. Se habilita el proceso de validación humana.
7. El documento podrá incorporarse al índice según las reglas definidas.

### 7.3 Búsqueda

1. El usuario introduce una consulta.
2. Streamlit la envía a FastAPI.
3. El backend transforma la consulta mediante el vectorizador del índice.
4. Se calcula similitud coseno.
5. Los documentos se ordenan por relevancia.
6. Se devuelven hasta K resultados.

## 8. Persistencia y consistencia

SQLite se almacenará en un directorio persistente.

Se utilizarán transacciones para operaciones relacionales.

Debido a que SQLite y los archivos originales constituyen sistemas de almacenamiento distintos, se implementarán procedimientos de compensación y verificación para operaciones que afecten a ambos.

Los datos almacenados deberán persistir después de reiniciar los contenedores.

## 9. Seguridad

La API será responsable de validar archivos, limitar tamaños, controlar rutas y gestionar errores.

Se evitará exponer secretos en el código fuente.

Se definirán permisos para operaciones sensibles como validación, modificación y eliminación de documentos.

Los modelos Joblib solamente se cargarán desde archivos confiables.

## 10. Pruebas

Se conservarán las pruebas unitarias existentes.

Las nuevas funcionalidades incorporarán pruebas de persistencia, integración, API y seguridad.

Los cambios arquitectónicos no deberán romper el entrenamiento ni la inferencia del modelo SVM v1.

## 11. Estrategia de migración

La transición se realizará en etapas:

1. ARC-01: documentar la arquitectura.
2. ARC-02: preparar los servicios y almacenamiento persistente.
3. DAT-01: diseñar el esquema relacional.
4. DAT-02: implementar SQLite y migraciones.
5. DAT-03: implementar gestión documental.
6. DAT-04: implementar validación e indexación.
7. REF-01 y REF-02: reorganizar y ampliar pruebas.
8. SEC-01 a SEC-03: aplicar controles de seguridad e integridad.
9. UI-01 a UI-04: desarrollar y conectar la interfaz.

## 12. Decisiones y limitaciones

- SQLite está aprobado.
- SQLAlchemy y Alembic están aprobados.
- FastAPI continuará siendo el backend.
- Streamlit está propuesto como frontend.
- No se migrarán inmediatamente los directorios actuales.
- El corpus inicial permanecerá disponible durante la transición.
- La aplicación se orienta inicialmente a un despliegue académico local.
- El acceso multiusuario y la concurrencia deberán evaluarse antes de un despliegue de producción.

## 13. Criterios de aceptación de ARC-01

- [ ] Arquitectura revisada y aprobada por ambos integrantes.
- [ ] Tecnologías seleccionadas.
- [ ] Responsabilidades de componentes documentadas.
- [ ] Estrategia de persistencia definida.
- [ ] Estructura objetivo acordada.
- [ ] Compatibilidad con el prototipo contemplada.
- [ ] Diagrama de arquitectura incorporado.
- [ ] Plan de migración aceptado.