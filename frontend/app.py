import os
import json
from urllib.request import urlopen
from urllib.error import URLError

import streamlit as st


API_BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://api:8000"
).rstrip("/")


st.set_page_config(
    page_title="Norte Lúdico AI",
    layout="wide",
)


st.title("Norte Lúdico AI")

st.subheader(
    "Sistema de clasificación y búsqueda documental"
)

st.write(
    "Plataforma de gestión documental para "
    "Norte Lúdico Studios."
)

st.divider()

st.header("Estado del sistema")


def check_api_health():
    url = f"{API_BASE_URL}/health"

    try:
        with urlopen(url, timeout=5) as response:
            data = json.load(response)

            return {
                "connected": (
                    response.status == 200
                    and data.get("status") == "ok"
                ),
                "data": data,
            }

    except (URLError, TimeoutError, ValueError, OSError):
        return {
            "connected": False,
            "data": None,
        }


if st.button("Verificar conexión con FastAPI"):
    result = check_api_health()

    if result["connected"]:
        st.success(
            "Conexión establecida correctamente con FastAPI."
        )

        st.json(result["data"])

    else:
        st.error(
            "No fue posible establecer conexión con FastAPI."
        )


st.divider()

st.info(
    "Las funcionalidades de clasificación, búsqueda "
    "y gestión documental se incorporarán "
    "en los siguientes tickets."
)