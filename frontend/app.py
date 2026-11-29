import os

import requests
import streamlit as st

# CONFIGURACIÓN
API_BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://api:8000",
).rstrip("/")

st.set_page_config(
    page_title="Norte Lúdico AI",
    page_icon="📚",
    layout="wide",
)

# COMUNICACIÓN CON FASTAPI
def api_request(method, endpoint, **kwargs):
    """Realiza peticiones al backend FastAPI."""
    try:
        response = requests.request(
            method,
            f"{API_BASE_URL}{endpoint}",
            timeout=60,
            **kwargs,
        )
        response.raise_for_status()
        return response.json()

    except requests.exceptions.RequestException as error:
        detail = str(error)

        if error.response is not None:
            try:
                body = error.response.json()
                detail = str(body.get("detail", detail))
            except ValueError:
                pass

        st.error(f"Error de API: {detail}")
        return None

    except ValueError:
        st.error("La API devolvió una respuesta no válida.")
        return None


def fetch_documents(source=None):
    """Obtiene los documentos registrados en SQLite."""
    params = {
        "limit": 100,
        "offset": 0,
    }

    if source:
        params["source"] = source

    response = api_request(
        "GET",
        "/registry/documents",
        params=params,
    )

    if response is None:
        return [], 0

    return (
        response.get("documents", []),
        response.get("total", 0),
    )

# NAVEGACIÓN
st.sidebar.title("📚 Norte Lúdico AI")
st.sidebar.caption("Sistema de gestión documental")

page = st.sidebar.radio(
    "Navegación",
    [
        "Inicio",
        "Documentos",
        "Clasificación",
        "Búsqueda semántica",
    ],
)

st.sidebar.divider()
st.sidebar.caption("FastAPI · SQLite · SVM · TF-IDF")

# INICIO
if page == "Inicio":

    st.title("Norte Lúdico AI")

    st.markdown(
        "Sistema inteligente de gestión, clasificación "
        "y búsqueda de documentos."
    )

    health = api_request("GET", "/health")

    documents, total = fetch_documents()

    uploaded = [
        document
        for document in documents
        if document.get("source") == "user_upload"
    ]

    searchable = [
        document
        for document in documents
        if document.get("is_searchable") == 1
    ]

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Documentos registrados",
        total,
    )

    col2.metric(
        "Documentos cargados",
        len(uploaded),
    )

    col3.metric(
        "Registrados habilitados para búsqueda",
        len(searchable),
    )

    if health is not None:
        st.success("Backend FastAPI disponible")

    st.info(
        "El corpus original y los documentos cargados "
        "se consultan desde una sola aplicación."
    )


# DOCUMENTOS
elif page == "Documentos":

    st.title("Gestión de documentos")

    tab1, tab2 = st.tabs([
        "Consultar documentos",
        "Cargar documento",
    ])

    # CONSULTAR DOCUMENTOS
    with tab1:

        source_filter = st.selectbox(
            "Origen",
            [
                "Todos",
                "initial_corpus",
                "user_upload",
            ],
        )

        source = (
            None
            if source_filter == "Todos"
            else source_filter
        )

        documents, total = fetch_documents(source)

        st.markdown(
            f"**Total de documentos registrados:** {total}"
        )

        if documents:

            rows = [
                {
                    "UUID": doc["id"],
                    "Nombre": doc["original_filename"],
                    "Origen": doc["source"],
                    "Estado": doc["document_status"],
                    "Buscable": bool(
                        doc["is_searchable"]
                    ),
                    "Departamento": (
                        doc.get("department") or "—"
                    ),
                }
                for doc in documents
            ]

            st.dataframe(
                rows,
                use_container_width=True,
                hide_index=True,
            )

        else:
            st.info(
                "No hay documentos para mostrar."
            )

        if total > len(documents):
            st.caption(
                "Mostrando los primeros 100 registros. "
                "La paginación se añadirá posteriormente."
            )

    # CARGAR DOCUMENTO
    with tab2:

        st.subheader("Cargar nuevo archivo TXT")

        uploaded_file = st.file_uploader(
            "Selecciona un documento",
            type=["txt"],
            accept_multiple_files=False,
        )

        if st.button(
            "Guardar documento",
            disabled=uploaded_file is None,
            type="primary",
        ):

            result = api_request(
                "POST",
                "/registry/documents",
                files={
                    "file": (
                        uploaded_file.name,
                        uploaded_file.getvalue(),
                        "text/plain",
                    )
                },
            )

            if result is not None:

                st.success(
                    "Documento registrado correctamente."
                )

                st.markdown(
                    f"**UUID:** {result['id']}"
                )

                st.markdown(
                    f"**Estado:** "
                    f"{result['document_status']}"
                )

                st.markdown(
                    f"**SHA-256:** {result['sha256']}"
                )

                st.info(
                    "El documento ya está almacenado. "
                    "Puedes clasificarlo en la "
                    "siguiente sección."
                )


# CLASIFICACIÓN
elif page == "Clasificación":

    st.title("Clasificación automática SVM")

    documents, total = fetch_documents(
        "user_upload"
    )

    if not documents:

        st.info(
            "Primero carga un documento TXT "
            "en la sección Documentos."
        )

    else:

        selected = st.selectbox(
            "Selecciona un documento registrado",
            documents,
            format_func=lambda doc: (
                f"{doc['original_filename']} "
                f"({doc['id'][:8]})"
            ),
        )

        document_id = selected["id"]

        st.markdown(
            f"**UUID:** {document_id}"
        )

        st.markdown(
            f"**Estado actual:** "
            f"{selected['document_status']}"
        )

        # CLASIFICAR Y GUARDAR
        if st.button(
            "Clasificar y guardar predicción",
            type="primary",
        ):

            result = api_request(
                "POST",
                (
                    f"/registry/documents/"
                    f"{document_id}/classifications"
                ),
            )

            if result is not None:

                st.success(
                    "Clasificación guardada correctamente."
                )

                st.metric(
                    "Departamento predicho",
                    result["predicted_department"],
                )

                st.markdown(
                    f"**Modelo:** {result['model']}"
                )

                st.markdown(
                    f"**ID de clasificación:** "
                    f"{result['classification_id']}"
                )

                st.caption(
                    "Esta es una predicción automática "
                    "y no equivale a una validación humana."
                )

        # HISTORIAL DE PREDICCIONES
        st.divider()

        st.subheader(
            "Historial de predicciones"
        )

        if st.button(
            "Consultar historial"
        ):

            history = api_request(
                "GET",
                (
                    f"/registry/documents/"
                    f"{document_id}/classifications"
                ),
            )

            if history is not None:

                if history:

                    st.dataframe(
                        history,
                        use_container_width=True,
                        hide_index=True,
                    )

                else:

                    st.info(
                        "Este documento todavía no tiene "
                        "clasificaciones guardadas."
                    )


# BÚSQUEDA SEMÁNTICA
elif page == "Búsqueda semántica":

    st.title(
        "Buscador semántico TF-IDF"
    )

    query = st.text_input(
        "¿Qué información necesitas encontrar?",
        placeholder=(
            "Ejemplo: integración con Perforce P4 "
            "y control de versiones"
        ),
    )

    top_k = st.slider(
        "Número de resultados",
        min_value=1,
        max_value=20,
        value=5,
    )

    if st.button(
        "Buscar",
        type="primary",
        disabled=not query.strip(),
    ):

        result = api_request(
            "POST",
            "/search",
            json={
                "query": query.strip(),
                "top_k": top_k,
            },
        )

        if result is not None:

            results = result.get(
                "results",
                [],
            )

            st.markdown(
                f"**Resultados encontrados:** "
                f"{len(results)}"
            )

            if not results:

                st.info(
                    "No se encontraron coincidencias."
                )

            for position, item in enumerate(
                results,
                start=1,
            ):

                with st.container(
                    border=True
                ):

                    st.subheader(
                        f"{position}. {item['title']}"
                    )

                    col1, col2 = st.columns(2)

                    # CORRECCIÓN:
                    # No utilizar col1.write()
                    # con múltiples argumentos.

                    col1.markdown(
                        f"**Departamento:** "
                        f"{item['department']}"
                    )

                    col2.metric(
                        "Similitud coseno",
                        f"{item['score']:.4f}",
                    )

                    st.caption(
                        f"Archivo: {item['filename']}"
                    )

                    st.code(
                        item["document_id"],
                        language=None,
                    )

