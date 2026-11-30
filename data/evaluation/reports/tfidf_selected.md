# Reporte de evaluación: tfidf_selected

- Documentos indexados: 48
- Consultas: 46 (40 con respuesta, 6 sin respuesta)
- Cortes evaluados: k = 1, 3, 5, 10
- Promedio macro: cada consulta pesa igual.
- nDCG usa siempre los grados completos (1 y 2), por eso es igual en ambos umbrales.

## Resultados globales (relevante = relevancia ≥ 1)

**MRR: 0.963**

| k | Precision | Recall | HitRate | MAP | nDCG |
|---|---|---|---|---|---|
| 1 | 0.950 | 0.523 | 0.950 | 0.950 | 0.883 |
| 3 | 0.558 | 0.796 | 0.975 | 0.800 | 0.876 |
| 5 | 0.385 | 0.877 | 0.975 | 0.829 | 0.895 |
| 10 | 0.202 | 0.912 | 0.975 | 0.840 | 0.907 |

## Resultados estrictos (relevante = relevancia 2)

**MRR: 0.900**

| k | Precision | Recall | HitRate | MAP | nDCG |
|---|---|---|---|---|---|
| 1 | 0.850 | 0.825 | 0.850 | 0.850 | 0.883 |
| 3 | 0.333 | 0.938 | 0.950 | 0.890 | 0.876 |
| 5 | 0.205 | 0.950 | 0.950 | 0.896 | 0.895 |
| 10 | 0.105 | 0.975 | 0.975 | 0.900 | 0.907 |

## Por categoría (k = 5, relevancia ≥ 1)

| Categoría | Consultas | MRR | Recall@5 | HitRate@5 | nDCG@5 |
|---|---|---|---|---|---|
| lenguaje natural | 20 | 1.000 | 0.946 | 1.000 | 0.960 |
| multi documento | 6 | 1.000 | 0.958 | 1.000 | 0.870 |
| palabra clave | 6 | 1.000 | 0.958 | 1.000 | 0.944 |
| paráfrasis/sinónimo | 8 | 0.812 | 0.583 | 0.875 | 0.717 |

## Consultas sin respuesta

Tasa de falsos positivos: **100%** (consultas fuera de dominio que aun así devuelven resultados; lo ideal es 0 %).

| Consulta | Resultados devueltos |
|---|---|
| receta de cabrito al pastor | 3 |
| cómo configurar un servidor de Minecraft | 8 |
| resultados del partido de fútbol de ayer | 10 |
| cómo declarar impuestos ante el SAT | 3 |
| mejores restaurantes de sushi en Monterrey | 10 |
| cómo instalar Windows 11 en una laptop | 10 |

## Consultas fallidas (ningún relevante en el top 10)

| ID | Consulta | Categoría | Top 3 devuelto |
|---|---|---|---|
| Q04 | la aplicación se cuelga al revisar la mochila llena | parafrasis_sinonimo | C5_02_registro_de_riesgos, C1_02_especificacion_crafting_armas, C5_06_acta_retrospectiva_sprint_18 |

## 5 consultas con menor nDCG@5

| ID | Consulta | nDCG | RR |
|---|---|---|---|
| Q04 | la aplicación se cuelga al revisar la mochila llena | 0.000 | 0.000 |
| Q30 | ¿Qué pruebas cubren la migración de formatos de guardado? | 0.398 | 1.000 |
| Q10 | el juego va lento cuando hay muchos enemigos en pantalla | 0.683 | 0.500 |
| Q05 | ¿Qué pasó el 9 de octubre con las partidas guardadas? | 0.686 | 1.000 |
| Q12 | ¿Qué pasa si el emparejamiento tarda más de 10 segundos? | 0.726 | 1.000 |
