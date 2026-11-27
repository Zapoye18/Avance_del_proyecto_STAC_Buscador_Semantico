ADR-001 - Arquitectura final para Norte Lúdico AI
Estado: Propuesta

1. Contexto
Norte Lúdico AI es un sistema creado para cubrir el caso ficticio de la materia "Sistemas y tecnologías de administración del conocimiento", el objetivo del proyecto es la gestión y recuperación documental para la empresa (ficticia) Norte Lúdico Studios.

Actualmente cuenta con módulos de extracción, preprocesamiento, clasificación mediante SVM y recuperación de documentos mediante TF-IDF y similitud coseno.

Se requiere una evolucionar en el prototipo para incorporar persistencia, validación humana, seguridad e interfaz web.

2. Problema arquitectónico
Debemos incorporar nuevas funcionalidades sin comprometer el comportamiento ya validado de los modelos ni introducir complejidad innecesaria.

3. Decisión propuesta
Adoptar una arquitectura de monolito modular para el backend, manteniendo una separación lógica de responsabilidades.

El frontend se implementará como aplicación independiente y accederá al backend mediante una API HTTP.

La logicá del flujó del almacenamineto de metadatos y documentos será gestionada exclusivamente por el backend.

Todos los componentes permanecerán en un mismo repositorio, organizados en directorios independientes.

4. Componentes 

Frontend:

Responsable de presentación, navegación, formularios y visualización de resultados.

Backend

Responsable de:

- Exponer la API.

- Gestionar documentos.

- Extraer y preprocesar contenido.

- Clasificar mediante SVM.

- Ejecutar búsquedas TF-IDF.

- Gestionar validaciones.

- Aplicar reglas de seguridad y acceso.

- Coordinar operaciones de persistencia.

Base de datos

SQLite almacenará metadatos, clasificaciones, validaciones, consultas y otros registros operativos definidos durante DAT-01.

El archivo de base de datos deberá persistir fuera del sistema de archivos efímero del contenedor.

Almacenamiento documental:

Responsable de conservar los archivos originales y artefactos del sistema.

4. Principios arquitectónicos

1.Separación de responsabilidades.
2.Reutilización de componentes existentes.
3.Persistencia controlada por el backend.
4.Independencia entre clasificación y búsqueda.
5.Validación humana de etiquetas.
6.Reproducibilidad de modelos y evaluaciones.
7.Protección de documentos originales.
8.Pruebas automatizadas.
9.Actualización controlada de índices y modelos.

5. Decisiones de persistencia

- Motor: SQLite.

- Ubicación propuesta: data/db/norte_ludico.sqlite3.

- Acceso exclusivo mediante el backend.

- ORM propuesto: SQLAlchemy.

- Migraciones propuestas: Alembic.

- No se utilizará un contenedor independiente para SQLite.

- Se documentarán los procedimientos de respaldo y recuperación.

-Las operaciones relacionadas deberán mantener consistencia entre la base de datos y los archivos.

6. Organización del repositorio

Se utilizará una estructura de monorepositorio.

Se propone separar:

backend/
frontend/
data/
models/
indexes/
docs/

La migración será gradual. No se moverán módulos existentes sin comprobar sus dependencias, rutas, pruebas y compatibilidad con modelos serializados.

7. Restricciones 
- Preservar el modelo SVM v1 y su compatibilidad.

- Mantener los procesos de clasificación y búsqueda diferenciados.

- No incorporar automáticamente predicciones al conjunto de entrenamiento.

- Conservar los documentos originales.

- No exponer acceso directo a la base de datos desde el frontend.

- Utilizar Docker Compose para el entorno integrado.

- Conservar pruebas y resultados previos durante la migración.

8. Consecuencias 
Ventajas

- Separación clara de responsabilidades.

- Mayor facilidad de pruebas y mantenimiento.

- Desarrollo paralelo entre dos integrantes.

- Posibilidad de sustituir componentes posteriormente.

Costos

- Configuración adicional de frontend y persistencia.

- Necesidad de controlar las interfaces entre componentes.

- Mayor cantidad de pruebas de integración.

