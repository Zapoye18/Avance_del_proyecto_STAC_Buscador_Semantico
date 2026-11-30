# Reporte de evaluación: tfidf_baseline

- Documentos indexados: 48
- Consultas: 46 (40 con respuesta, 6 sin respuesta)
- Cortes evaluados: k = 1, 3, 5, 10
- Promedio macro: cada consulta pesa igual.
- nDCG usa siempre los grados completos (1 y 2), por eso es igual en ambos umbrales.

## Resultados globales (relevante = relevancia ≥ 1)

**MRR: 0.896**

| k | Precision | Recall | HitRate | MAP | nDCG |
|---|---|---|---|---|---|
| 1 | 0.850 | 0.479 | 0.850 | 0.850 | 0.767 |
| 3 | 0.483 | 0.706 | 0.925 | 0.687 | 0.766 |
| 5 | 0.350 | 0.815 | 0.975 | 0.722 | 0.808 |
| 10 | 0.195 | 0.883 | 0.975 | 0.749 | 0.835 |

## Resultados estrictos (relevante = relevancia 2)

**MRR: 0.800**

| k | Precision | Recall | HitRate | MAP | nDCG |
|---|---|---|---|---|---|
| 1 | 0.725 | 0.713 | 0.725 | 0.725 | 0.767 |
| 3 | 0.292 | 0.825 | 0.825 | 0.769 | 0.766 |
| 5 | 0.195 | 0.912 | 0.925 | 0.789 | 0.808 |
| 10 | 0.105 | 0.975 | 0.975 | 0.799 | 0.835 |

## Por categoría (k = 5, relevancia ≥ 1)

| Categoría | Consultas | MRR | Recall@5 | HitRate@5 | nDCG@5 |
|---|---|---|---|---|---|
| lenguaje natural | 20 | 0.963 | 0.904 | 1.000 | 0.902 |
| multi documento | 6 | 0.917 | 0.819 | 1.000 | 0.722 |
| palabra clave | 6 | 1.000 | 0.958 | 1.000 | 0.915 |
| paráfrasis/sinónimo | 8 | 0.635 | 0.479 | 0.875 | 0.558 |

## Consultas sin respuesta

Tasa de falsos positivos: **100%** (consultas fuera de dominio que aun así devuelven resultados; lo ideal es 0 %).

| Consulta | Resultados devueltos |
|---|---|
| receta de cabrito al pastor | 10 |
| cómo configurar un servidor de Minecraft | 10 |
| resultados del partido de fútbol de ayer | 10 |
| cómo declarar impuestos ante el SAT | 10 |
| mejores restaurantes de sushi en Monterrey | 10 |
| cómo instalar Windows 11 en una laptop | 10 |

## Consultas fallidas (ningún relevante en el top 10)

| ID | Consulta | Categoría | Top 3 devuelto |
|---|---|---|---|
| Q04 | la aplicación se cuelga al revisar la mochila llena | parafrasis_sinonimo | C6_01_analisis_retencion_churn, C1_05_ficha_mecanica_reanimacion, C3_04_lista_animaciones_jefe_final |

## 5 consultas con menor nDCG@5

| ID | Consulta | nDCG | RR |
|---|---|---|---|
| Q04 | la aplicación se cuelga al revisar la mochila llena | 0.000 | 0.000 |
| Q29 | ¿Cómo se autentican los jugadores y cuánto dura el token? | 0.119 | 0.250 |
| Q21 | ¿Qué riesgos pueden retrasar el lanzamiento de la actualización 1.4? | 0.248 | 0.500 |
| Q10 | el juego va lento cuando hay muchos enemigos en pantalla | 0.308 | 0.333 |
| Q11 | ¿Cuánto tarda en cargar el juego en la consola anterior? | 0.356 | 0.250 |
